#!/usr/bin/env python3
"""PLAN-039 V-02 and first-frame V-03 checks on a prepared native AutoEdit.

  python -B ape_language_packs_e2e.py --suite release --binary <unpacked exe> --artifacts <new dir>
  python -B ape_language_packs_e2e.py --suite full --render av --topology merged --artifacts <new dir>
  python -B ape_language_packs_e2e.py --case hello.py --binary <unpacked exe> --artifacts <new dir>

Uses Pillow, psutil and (on Linux) a fresh Xvfb per window. Each file
opens through the real startup path or Ctrl+P. No language, plugin store,
handler, synthetic document or precomputed coloring is supplied to the app.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import select
import shutil
import socket
import subprocess
import tempfile
from threading import Event, Thread
import time

import psutil
from PIL import ImageGrab

from ape_highlight import Window

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FIXTURES = HERE / "fixtures" / "ape_languages" / "cases.json"
CORE = {"hello.py", "colors.json", "greet.rs", "calc.at", "panel.at", "panel.au", "pac.at", "unknown.xyzzy"}
FIELDS = ["active_key", "title_active", "path_active", "lang_active", "lang_label", "lang_generation",
          "lang_source", "lang_plugin_id", "lang_reason", "ape_syn2_token_count",
          "big_active", "ws_dir", "dirty_active", "lsp_outline_source", "lsp_err", "lsp_phase", "lsp_pid"]
LSP = re.compile(r"(?:^|[/\\\s])(auto-lsp|clangd|pyright-langserver|rust-analyzer|gopls|"
                 r"typescript-language-server|pylsp|jdtls|lua-language-server|bash-language-server)(?:\.exe)?(?:\s|$)", re.I)


def check(ok, detail):
    if not ok:
        raise AssertionError(detail)


def sha256(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_state(window, fields=FIELDS):
    raw = window.call("autoui_state", fields=fields, io_timeout=0.75)
    data = {}
    for key, value in re.findall(r'^\s*(?:store\.)?(\w+):[ \t]*(.*?)\s+\(\w+\)\s*$', raw, re.M):
        try:
            data[key] = json.loads(value)
        except ValueError:
            data[key] = value.strip('"')
    return data


@contextmanager
def display_server():
    if os.name == "nt":
        yield None
        return
    # Xvfb chooses a free display and reports it only once the server is ready.
    r, w = os.pipe()
    try:
        server = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "1440x900x24",
                                   "-nolisten", "tcp"], pass_fds=(w,))
    finally:
        os.close(w)
    try:
        check(select.select([r], [], [], 2)[0], "Xvfb did not start")
        display = os.read(r, 32).strip().decode()
        check(display.isdigit(), "Xvfb did not supply a display")
        yield ":" + display
    finally:
        os.close(r)
        server.terminate()
        try:
            server.wait(timeout=1)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def screenshot(display, process):
    if display:
        return ImageGrab.grab(xdisplay=display).convert("RGB")
    import ctypes
    from ctypes import wintypes
    win = ctypes.windll.user32
    win.SetProcessDPIAware()
    pids = {process.pid, *(p.pid for p in psutil.Process(process.pid).children(recursive=True))}
    windows = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def find_window(hwnd, _):
        pid = wintypes.DWORD()
        win.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and win.IsWindowVisible(hwnd):
            rect = wintypes.RECT()
            origin = wintypes.POINT()
            win.GetClientRect(hwnd, ctypes.byref(rect))
            win.ClientToScreen(hwnd, ctypes.byref(origin))
            windows.append((rect.right * rect.bottom, origin.x, origin.y, rect.right, rect.bottom))
        return True

    win.EnumWindows(find_window, 0)
    check(windows, "no visible native client")
    _, x, y, width, height = max(windows)
    return ImageGrab.grab(bbox=(x, y, x + width, y + height), all_screens=True).convert("RGB")


def check_pixels(frame, name, evidence):
    """Only sample the editor text, excluding tabs, menus and the active caret."""
    check(frame.width >= 600 and frame.height >= 300, "editor area is too small")
    scale = float(os.environ.get("AUTO_EDIT_TEST_SCALE", "1"))

    def glyphs(label, box):
        bounds = tuple(round(x * scale) for x in box)
        sample = frame.crop(bounds)
        # Report the actual color of a high-coverage glyph, avoiding the anti-aliased fringe.
        bg = sample.getpixel((sample.width - 1, sample.height - 1))
        rgb = list(sample.getdata())
        distance = lambda p: sum(abs(a - b) for a, b in zip(p, bg))
        ink = [pixel for pixel in rgb if distance(pixel) >= 110]
        evidence[label] = dict(bounds=bounds, background=bg, ink=len(ink))
        check(len(ink) >= 8, f"{label} has no visible text in {bounds}")
        main = max(ink, key=distance)
        evidence[label]["rgb"] = main
        return main

    glyphs("editor", (272, 67, 545, 121))
    if name == "hello.py":
        keyword = glyphs("def", (272, 68, 295, 83))
        value = glyphs("Welcome", (379, 88, 437, 103))
        check(max(keyword) - min(keyword) >= 30, "Python keyword lost its syntax color")
        check(sum(abs(x - y) for x, y in zip(keyword, value)) >= 65, "keyword and string are the same color")
    elif name == "colors.json":
        key = glyphs("title", (295, 88, 345, 103))
        value = glyphs("Welcome", (379, 88, 437, 103))
        check(sum(abs(x - y) for x, y in zip(key, value)) >= 35, "JSON key and value are the same color")
    elif name == "greet.rs":
        value = glyphs("Welcome", (428, 88, 484, 103))
    else:
        return
    r, g, b = value
    check(g >= max(r, b) + 18, f"expected green string glyphs, observed {value}")


def watch_processes(process, event, seen, started):
    owner = psutil.Process(process.pid)
    while not event.is_set():
        try:
            for child in owner.children(recursive=True):
                try:
                    info = seen.setdefault(child.pid, {"start": time.monotonic() - started})
                    info.update(name=child.name(), argv=child.cmdline(), last=time.monotonic() - started)
                except psutil.NoSuchProcess:
                    continue
        except psutil.NoSuchProcess:
            break
        except psutil.AccessDenied:
            seen["error"] = "could not read child processes"
            break
        event.wait(0.075)


@contextmanager
def launch(args, out, sample, display, report):
    home = out / "home"
    home.mkdir(mode=0o700)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ)
    for k in ("AUTO_APE_ROOT", "AUTO_APE_HOST", "AUTO_OPEN_PATH", "AUTO_SAVE_PATH",
              "AUTOUI_TEST_FIXTURES", "AUTO_BENCH", "WAYLAND_DISPLAY", "WAYLAND_SOCKET"):
        env.pop(k, None)
    if args.binary:
        # Keep the release candidate independent of development tool and plugin paths.
        env = {k:v for k, v in env.items() if not k.startswith(("AUTO_", "AUTOUI_"))}
        cmd = [str(args.binary), str(sample if args.open == "startup" else sample.parent)]
        cwd = sample.parent
    else:
        cmd = [str(args.auto), "run", "-r", args.render]
        if args.topology == "split":
            cmd.append("--no-merge")
        cwd = args.project
    if display:
        env["DISPLAY"] = display
    env.update(APPDATA=str(home), LOCALAPPDATA=str(home), XDG_DATA_HOME=str(home / "data"),
               XDG_CONFIG_HOME=str(home / "config"), XDG_RUNTIME_DIR=str(home),
               AUTOUI_MCP_PORT=str(port), AUTO_EDIT_STATE_DIR=str(home / "state"),
               AUTO_PROJECT_DIR=str(sample.parent))
    if args.binary:
        env.update(HOME=str(home), USERPROFILE=str(home))
    if args.open == "startup" and not args.binary:
        env["AUTO_OPEN_PATH"] = sample.as_posix()
    report.update(argv=cmd, cwd=str(cwd), processes={})
    with (out / "program.log").open("wb") as log:
        proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
        report["pid"] = proc.pid
        done = Event()
        watcher = Thread(target=watch_processes, args=(proc, done, report["processes"], time.monotonic()))
        watcher.start()
        try:
            yield Window(out, port), proc
        finally:
            done.set()
            watcher.join()
            # auto, auto-ui-tool and the Iced VM use different process groups.
            try:
                children = psutil.Process(proc.pid).children(recursive=True)
            except psutil.NoSuchProcess:
                children = []
            for child in reversed(children):
                try:
                    child.terminate()
                    try:
                        child.wait(timeout=0.2)
                    except psutil.TimeoutExpired:
                        pass
                except psutil.NoSuchProcess:
                    pass
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            report["exit"] = proc.returncode
            _, alive = psutil.wait_procs(children, timeout=0.4)
            for child in alive:
                try:
                    child.kill()
                except psutil.NoSuchProcess:
                    pass
            _, alive = psutil.wait_procs(alive, timeout=0.4)
            check(not alive, f"surviving descendants: {alive}")


def poll(proc, deadline, query, label):
    last = None
    while time.monotonic() < deadline:
        check(proc.poll() is None, f"application exited with code {proc.returncode}")
        try:
            value = query()
            last = None
            if value:
                return value
        except (OSError, RuntimeError, KeyError, ValueError) as exc:
            last = str(exc)
        time.sleep(0.055)
    raise AssertionError(f"timeout waiting for {label}, last error {last}")


def quick_open(window, proc, sample, deadline, report):
    from m7_command_palette import _find_palette_input, _find_item_button
    ws = poll(proc, deadline, lambda: read_state(window, ["ws_dir"]).get("ws_dir"), "workspace")
    query = sample.relative_to(ws).as_posix()
    window.call("autoui_keyboard", key="p", modifiers=["Ctrl"], io_timeout=4.0)
    report["operations"].append("Ctrl+P")

    def ready():
        state = read_state(window, ["palette_mode", "palette_session", "palette_open"])
        return (state.get("palette_mode") == "files" and state.get("palette_open")
                and state.get("palette_session", 0) > 0)
    poll(proc, deadline, ready, "quick-open session")
    inp = poll(proc, deadline, lambda: _find_palette_input(window.call("autoui_snapshot")), "palette input")
    window.call("autoui_type", element_id=inp, text=query, clear_first=True, io_timeout=4.0)
    report["operations"].append(query)

    def result():
        state = read_state(window, ["palette_results_query", "palette_count", "palette_query_seq",
                                    "palette_results_query_seq", "palette_results_session", "palette_session"])
        report["palette"] = state
        if (state.get("palette_results_query") != query or state.get("palette_count", 0) <= 0
                or state.get("palette_query_seq") != state.get("palette_results_query_seq")
                or state.get("palette_session") != state.get("palette_results_session")):
            return
        snap = window.call("autoui_snapshot")
        if "Searching…" not in snap:
            return _find_item_button(snap[snap.find("快速打开"):], '"' + sample.name + '"')
    button = poll(proc, deadline, result, "quick-open result")
    window.call("autoui_action", element_id=button, action="press", io_timeout=6.0)
    report["operations"].append(f"click {button}")


def observe(window, proc, sample, expected, deadline, report):
    def probe():
        state = read_state(window)
        report["observed"] = state
        if not state.get("active_key") or not state.get("path_active"):
            return
        if os.path.normcase(os.path.normpath(state["path_active"])) != os.path.normcase(str(sample)):
            return
        editor = json.loads(window.call("autoui_editor_state", code_editor_key=state["active_key"]))
        report["document"] = editor["document"]
        if editor["document"]["bytes"] != len(expected["text"].encode()):
            return
        paint = editor["paint"]
        report["paint"] = paint
        if state.get("lang_active") != expected["tag"] or paint.get("lang") != expected["tag"]:
            return
        if not paint.get("revision"):
            return
        if expected["lang"] == "plain":
            return (paint["source"] == state.get("lang_source") == "plain"
                    and not state.get("lang_plugin_id") and not paint.get("token_count"))
        if (paint.get("plugin_id") == state.get("lang_plugin_id") == expected["plugin_id"]
                and state.get("lang_source") == paint.get("source") == "apg_cst"
                and state.get("lang_generation") == paint.get("generation")
                and paint.get("start_line") == 0 and paint.get("end_line", 0) > 0
                and paint.get("painted_runs", 0) > 0 and paint["token_count"] > 0
                and state.get("ape_syn2_token_count") == paint["token_count"]):
            return True
    poll(proc, deadline, probe, "matching active document and drawn syntax")


def verify_frame(window, proc, display, sample, expected, deadline, out, report, quick):
    try:
        if quick:
            quick_open(window, proc, sample, deadline, report)
        observe(window, proc, sample, expected, deadline, report)
    finally:
        frame = screenshot(display, proc)
        frame.save(out / "window.png", compress_level=2)
    # The compositor can still be showing the previous frame after the paint callback.
    # Retain the original deadline and the last screenshot even on failure.
    while True:
        try:
            check_pixels(frame, sample.name, report["pixels"])
            break
        except AssertionError:
            if time.monotonic() >= deadline or proc.poll() is not None:
                raise
            time.sleep(0.055)
            frame = screenshot(display, proc)
            frame.save(out / "window.png", compress_level=2)
    previous = report["paint"]
    # Assert independent capture boundaries and categories alongside screen colors.
    expected_tokens = {
        "hello.py": [("def", "keyword"), ('"Welcome!"', "string")],
        "colors.json": [('"title"', "variable"), ('"Welcome!"', "string")],
        "greet.rs": [('"Welcome!"', "string")],
    }
    if expected["lang"] == "markdown":
        expected_tokens[sample.name] = [
            ("```python\n", "comment"), ("def", "keyword"), ("greet", "function"),
            ("```rust\n", "comment"), ("fn", "keyword"), ("main", "function"),
        ]
    for text, category in expected_tokens.get(sample.name, []):
        start = expected["text"].encode().index(text.encode())
        check(any((t["start"], t["end"], t["category"]) == (start, start + len(text), category)
                  for t in previous["tokens"]), f"wrong capture for {text}")
    observe(window, proc, sample, expected, deadline, report)
    for field in ["key", "revision", "generation", "source", "tokens"]:
        check(report["paint"].get(field) == previous.get(field), f"{field} changed across screenshot")
    check(not report["paint"].get("diagnostics"), "valid sample reported syntax errors")
    state = report["observed"]
    check(state.get("lang_label") == expected["display"], f"unexpected label {state.get('lang_label')}")
    check(state.get("lsp_phase") == "off" and state.get("lsp_pid") == 0, "LSP active by default")
    check(sample.read_bytes() == expected["text"].encode(), "input changed on disk")


def write_report(out, report):
    (out / "case.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def run_window(args, group, root, index):
    started = time.monotonic()
    quick = args.open == "quick"
    shared = len(group) > 1
    out = root / (f"window-{index}" if shared else group[0]["file"])
    out.mkdir()
    session = {}
    reports = {}
    staging = None
    try:
        if quick and not args.binary:
            # auto run fixes AUTO_PROJECT_DIR to pac.at's parent directory.
            staging = tempfile.TemporaryDirectory(dir=args.project, prefix="quick-")
            workspace = Path(staging.name)
        else:
            workspace = out / "project"
            workspace.mkdir()
        for expected in group:
            (workspace / expected["file"]).write_bytes(expected["text"].encode())
        first = workspace / group[0]["file"]
        with display_server() as display, launch(args, out, first, display, session) as (window, proc):
            if quick:
                poll(proc, started + args.timeout,
                     lambda: read_state(window, ["ws_dir"]).get("ws_dir"), "workspace ready")
                session["ready_seconds"] = time.monotonic() - started
            for expected in group:
                case_start = time.monotonic()
                sample = workspace / expected["file"]
                folder = root / sample.name
                if shared:
                    folder.mkdir()
                report = dict(expect=expected, operations=[args.open], ok=False, pixels={}, session=out.name)
                reports[sample.name] = report
                try:
                    verify_frame(window, proc, display, sample, expected, case_start + args.timeout,
                                 folder, report, quick)
                    report["ok"] = True
                except Exception as exc:
                    report["error"] = f"{type(exc).__name__}: {exc}"
                    if quick and proc.poll() is None:
                        try:
                            window.call("autoui_keyboard", key="Escape", modifiers=[])
                        except (OSError, RuntimeError):
                            pass
                report["seconds"] = time.monotonic() - case_start
                write_report(folder, report)
                if shared:
                    print(f"{sample.name} {report['seconds']:.6f}s {report.get('error','verified')}", flush=True)
        check("error" not in session["processes"], "process monitoring unavailable")
        for child in session["processes"].values():
            check(not LSP.search(" ".join(child.get("argv", []))), f"LSP started: {child}")
    except Exception as exc:
        session["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if staging:
            staging.cleanup()
    session["elapsed"] = time.monotonic() - started
    session["over_budget"] = session["elapsed"] > 10
    (out / "session.json").write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")
    results = []
    for expected in group:
        name = expected["file"]
        directory = root / name
        directory.mkdir(exist_ok=True)
        report = reports.get(name, dict(expect=expected, ok=False, seconds=0, session=out.name))
        if "error" in session:
            report.update(ok=False, session_error=session["error"])
        if not shared:
            report.update(session)
            report["seconds"] = session["elapsed"]
        report["functional"] = report["ok"]
        if report["seconds"] > 10:
            report.update(ok=False, over_budget=True)
            report.setdefault("error", "Exceeded 10s case budget")
        write_report(directory, report)
        results.append(dict(file=name, ok=report["ok"], functional=report["functional"],
                            seconds=report["seconds"], session=out.name))
        if not shared or not report["ok"]:
            print(f"{name} {report['seconds']:.6f}s {'PASS' if report['ok'] else 'FAIL'} "
                  f"{report.get('error',report.get('session_error',''))}", flush=True)
    return results


def cases():
    rows = []
    for item in json.loads(FIXTURES.read_bytes()):
        for name in item["paths"]:
            lang = item["lang"]
            rows.append(dict(file=name, text=item["text"], lang=lang, display=item["display"],
                             id=item.get("id", lang),
                             tag=item.get("tag", "ape:" + Path(name).suffix.lower()),
                             plugin_id=None if lang == "plain" else "auto.lang." + lang))
    check(len(rows) == len({r["file"] for r in rows}) == 43, "incomplete fixture matrix")
    check(len({r["lang"] for r in rows} - {"plain"}) == 23, "missing language pack")
    return rows


def main():
    started = time.monotonic()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--suite", choices=["core", "full", "release"], default="core")
    cli.add_argument("--case", action="append", help="select a fixture by filename, repeatable")
    cli.add_argument("--render", choices=["av", "rs"], default="av")
    cli.add_argument("--topology", choices=["merged", "split"], default="merged")
    cli.add_argument("--binary", type=Path, help="path to extracted executable or prepared rs build")
    cli.add_argument("--project", type=Path, default=PROJECT, help="prepared AV project directory")
    cli.add_argument("--auto", type=Path, default=os.environ.get("AUTO_BIN") or shutil.which("auto"))
    cli.add_argument("--artifacts", type=Path, required=True)
    cli.add_argument("--manifest", type=Path, help="prepared build manifest, recorded only in the test report")
    cli.add_argument("--open", choices=["startup", "quick"], default="quick",
                     help="Ctrl+P in a shared workspace (default) or fresh process per startup file")
    cli.add_argument("--timeout", type=float, default=30.0)
    cli.add_argument("--jobs", type=int, choices=range(1, 9), default=1)
    args = cli.parse_args()
    if not args.binary and (args.suite == "release" or args.render == "rs"):
        cli.error("prepare the program and pass --binary")
    if args.binary:
        args.binary = args.binary.resolve(strict=True)
    elif args.auto:
        args.auto = args.auto.resolve(strict=True)
        args.project = args.project.resolve(strict=True)
    else:
        cli.error("supply --binary or a prepared AV launcher via --auto")
    if args.jobs > 1 and (os.name == "nt" or not args.binary):
        cli.error("parallel windows require independent Linux binaries and displays")
    matrix = cases()
    names = set(args.case or (CORE if args.suite == "core" else [r["file"] for r in matrix]))
    selected = [row for row in matrix if row["file"] in names]
    check(selected and len(selected) == len(names), f"unknown fixture in {names}")
    root = args.artifacts.absolute()
    root.mkdir(parents=True, exist_ok=False)
    identity = {"platform": platform.platform(), "script_sha256": sha256(Path(__file__)), "render": args.render if args.suite != "release" else "release",
                "topology": args.topology, "suite": args.suite, "fixture_sha256": sha256(FIXTURES),
                "executable_sha256": sha256(args.binary or args.auto), "selected": len(selected)}
    if args.manifest:
        identity["manifest_sha256"] = sha256(args.manifest)
        packages = json.loads(args.manifest.read_bytes())["packages"]
        by_lang = {p["language"]: p["sha256"] for p in packages}
        for row in selected:
            if row["lang"] != "plain":
                row["package_sha256"] = by_lang[row["lang"]]
    if not args.binary and os.environ.get("AUTO_UI_TOOL_BIN"):
        identity["ui_sha256"] = sha256(Path(os.environ["AUTO_UI_TOOL_BIN"]))
    groups = ([selected[i::args.jobs] for i in range(min(args.jobs, len(selected)))]
              if args.open == "quick" else [[row] for row in selected])
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        tasks = [executor.submit(run_window, args, group, root, i) for i, group in enumerate(groups)]
        results = [item for task in tasks for item in task.result()]
    identity.update(cases=results, elapsed=time.monotonic() - started, passed=sum(r["ok"] for r in results))
    identity.update(functional=sum(r["functional"] for r in results), over_budget=identity["elapsed"] > 10)
    (root / "summary.json").write_text(json.dumps(identity, indent=2), encoding="utf-8")
    print(f"{identity['functional']}/{len(results)} functional, "
          f"{identity['passed']}/{len(results)} within budget in {identity['elapsed']:.6f}s")
    if identity["over_budget"]:
        print("Wrapper exceeded 10s")
    raise SystemExit(0 if identity["passed"] == len(results) and not identity["over_budget"] else 1)


if __name__ == "__main__":
    main()
