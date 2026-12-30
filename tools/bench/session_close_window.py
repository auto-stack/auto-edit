"""Windows native Edit regression. Requires Python and pywin32, a prepared
desktop EXE, a fresh output directory and an interactive Windows desktop.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import win32con
import win32gui
import win32process


def ensure(condition, message):
    if not condition:
        raise AssertionError(message)


def owned_window(hwnd, pid):
    return (win32gui.IsWindow(hwnd)
            and win32process.GetWindowThreadProcessId(hwnd)[1] == pid
            and win32gui.IsWindowVisible(hwnd))


def find_editor(pid):
    candidates = []

    def inspect(hwnd, _):
        if owned_window(hwnd, pid):
            _, _, width, height = win32gui.GetClientRect(hwnd)
            if width > 240 and height > 100 and win32gui.GetWindowText(hwnd):
                candidates.append(hwnd)

    win32gui.EnumWindows(inspect, None)
    return candidates[0] if len(candidates) == 1 else None


def check_snapshot(blob, document):
    data = json.loads(blob)
    index = data["active"]
    ensure(type(index) is int and 0 <= index < len(data["tabs"]), "missing active file")
    tab = data["tabs"][index]
    ensure(Path(tab["path"]) == document, "snapshot selected the wrong file")
    for field in ("cline", "ccol"):
        ensure(type(tab[field]) is int and tab[field] > 0, f"invalid {field}")
    return data


def check(exe, work):
    start = time.monotonic()
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    work.mkdir(parents=True, exist_ok=False)
    session = work / "auto-edit-session.json"
    document = work / "document.txt"
    body = "persistent 文档".encode("utf8")
    document.write_bytes(body)

    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("AUTO_", "ICED_", "RUST", "CARGO_", "A2X_"))}
    for name in "TMP TEMP APPDATA LOCALAPPDATA HOME USERPROFILE AUTO_PROJECT_DIR AUTO_HOME".split():
        env[name] = str(work)
    env.update(AUTO_OPEN_PATH=str(document), AUTO_VM_STORAGE_FILE=str(work / "store.json"),
               ICED_BACKEND="tiny-skia", RUST_MIN_STACK=str(128 << 20),
               PATH=os.environ["SystemRoot"] + r"\System32;" + os.environ["SystemRoot"])
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= win32con.STARTF_USESHOWWINDOW
    startup.wShowWindow = win32con.SW_SHOWNOACTIVATE
    with (work / "trace.log").open("wb") as log:
        proc = subprocess.Popen([exe], cwd=work, env=env, stdout=log, stderr=log, startupinfo=startup)
        try:
            while time.monotonic() - start < 5:
                ensure(proc.poll() is None, "editor exited during launch")
                hwnd = find_editor(proc.pid)
                if hwnd and session.is_file() and session.stat().st_size > 5:
                    break
                time.sleep(.025)
            else:
                raise TimeoutError("no visible editor with an initial snapshot")
            time.sleep(.23)
            blob = session.read_bytes()
            original = check_snapshot(blob, document)
            # Whitespace keeps the document valid and makes a same-value
            # rewrite detectable. A spontaneous save must not pass this test.
            marked = blob + b"\n  "
            session.write_bytes(marked)
            stamp = session.stat().st_mtime_ns
            time.sleep(.13)
            ensure(session.stat().st_mtime_ns == stamp and session.read_bytes() == marked,
                   "session changed before the close request")
            ensure(proc.poll() is None and owned_window(hwnd, proc.pid),
                   "editor window lost visibility or ownership")
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            ensure(proc.wait(timeout=2.8) == 0, "editor did not exit cleanly")
            final = session.read_bytes()
            saved = check_snapshot(final, document)
            ensure(session.stat().st_mtime_ns != stamp and final != marked,
                   "WM_CLOSE did not write a fresh session")
            ensure(document.read_bytes() == body, "document changed during close")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=1)

    proof = dict(exe=str(exe), sha256=digest, pid=proc.pid, hwnd=hwnd, exit=proc.returncode,
                 original=original, saved=saved, elapsed=time.monotonic() - start)
    (work / "verified.json").write_text(json.dumps(proof, indent=2, ensure_ascii=False), "utf8")
    ensure(time.monotonic() - start <= 10, "window regression exceeded 10 seconds")
    print(f"PASS WM_CLOSE {exe} {proof['elapsed']:.4f}s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    check(args.exe.resolve(strict=True), args.out.resolve())
