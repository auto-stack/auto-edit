"""Prepare AV program files in isolation by exercising actual AutoEdit commands."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "specs/auto-edit/tests"))
from desktop_mcp import McpClient, state_bool, state_str


def close_app(proc):
    user = ctypes.windll.user32

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == proc.pid and user.IsWindowVisible(hwnd) and user.GetWindowTextLengthW(hwnd):
            user.PostMessageW(hwnd, 16, 0, 0)
        return True

    user.EnumWindows(visit, 0)
    try:
        proc.wait(timeout=6)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise


def prepare(exe, cache, home):
    work = home / "docs"
    for name in ("docs", "state", "temp", "roaming", "local"):
        (home / name).mkdir()
    document = work / "测试文件.txt"
    document.write_text("Native desktop\nSecond line\n", encoding="utf8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("AUTO", "ACE_", "RUST", "CARGO", "NODE_"))}
    env.update(PATH=r"C:\Windows\System32;C:\Windows", HOME=str(home), USERPROFILE=str(home),
               TEMP=str(home / "temp"), TMP=str(home / "temp"), APPDATA=str(home / "roaming"),
               LOCALAPPDATA=str(home / "local"), AUTO_EDIT_STATE_DIR=str(home / "state"),
               AUTO_AV_CACHE_DIR=str(cache), AUTO_AV_CACHE_DIAG="1",
               AUTOUI_TEST_FIXTURES="1", AUTOUI_MCP_PORT=str(port))
    proc = subprocess.Popen([exe, document], cwd=work, env=env)
    client = McpClient(f"http://127.0.0.1:{port}/mcp")

    def wait_for(label, predicate):
        start = time.monotonic()
        while proc.poll() is None and time.monotonic() - start < 150:
            if predicate():
                print(label, round(time.monotonic() - start, 2), flush=True)
                return
            time.sleep(0.15)
        raise RuntimeError(label)

    def connected():
        try:
            with socket.create_connection(("127.0.0.1", port), 0.1):
                return True
        except OSError:
            return False

    def field(name):
        return state_str(client.state(name), name)

    def flag(name):
        return state_bool(client.state(name), name)

    def text(key):
        raw = client.call("autoui_code_editor_input", key=key, op="probe", include_text=True)
        return json.loads(raw).get("text", "") if raw.startswith("{") else ""

    try:
        wait_for("native window", connected)
        wait_for("document", lambda: field("title_active") == document.name)
        first = field("active_key")
        wait_for("load", lambda: "Native desktop" in text(first))
        client.call("autoui_keyboard", key="p", modifiers=["Ctrl", "Shift"])
        wait_for("palette", lambda: flag("palette_open"))
        client.call("autoui_keyboard", key="Escape", modifiers=[])
        wait_for("dismiss", lambda: not flag("palette_open"))
        client.call("autoui_keyboard", key="\\", modifiers=["Ctrl"])
        wait_for("dual pane", lambda: flag("split_open"))
        second = field("shared_view_key")
        wait_for("shared document", lambda: "Native desktop" in text(second))
        client.call("autoui_code_editor_input", key=second, op="type_text", text="!", focus=True)
        wait_for("edit", lambda: "!" in text(first))
        client.call("autoui_keyboard", key="s", modifiers=["Ctrl"])
        wait_for("save", lambda: document.read_text(encoding="utf8") == "!Native desktop\nSecond line\n")
    finally:
        close_app(proc)
    if proc.returncode:
        raise RuntimeError(f"AutoEdit exited {proc.returncode}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    if args.cache.exists():
        parser.error("Use a new directory for the prepared program")
    with tempfile.TemporaryDirectory(prefix="edit-build-") as tmp:
        prepare(args.exe.resolve(), args.cache.resolve(), Path(tmp))
