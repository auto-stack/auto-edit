"""PLAN-039 Linux Desktop V-07/V-08 with the real AutoEdit window and LSP.

Prepare once (outside the daily test) with --case prepare. Run --case real
then --case restart against the same isolated profile. The fault-injection
cases use a separate test executable, never the positive LSP oracle.
For retained over-budget diagnostics --trace-all keeps collecting evidence
after the daily deadline. Any run above 10 seconds still exits with failure.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import platform
import shutil
import socket
import subprocess
import tempfile
import time

import psutil
from Xlib import X, XK, display as xdisplay
from Xlib.ext.xtest import fake_input

from ape_highlight import Window
from ape_language_packs_e2e import check, display_server, read_state, screenshot
from desktop_mcp import find_button_by_text

PROJECT = Path(__file__).resolve().parents[1]
PLUGIN = "autoedit.auto-lang-dev"
FIELDS = ["active_key", "lang_active", "path_active", "ws_dir", "lsp_phase",
          "lsp_pid", "lsp_err", "lsp_outline_source", "lsp_symbol_count", "lsp_symbols",
          "lsp_locations", "lsp_hover", "lsp_format_edits", "lsp_pending", "lsp_nav_count", "lsp_nav_target_line",
          "readonly_active", "last_save_status", "save_notice", "edits", "line", "col", "outline_json", "lsp_nav_uri", "lsp_nav_mode"]


# Faults only. Report receipt and release through files in an isolated
# directory, so late replies can be ordered deterministically after input.
SLOW_RESPONSE = r"""import json, pathlib, sys, time
root = pathlib.Path(__file__).parent

def send(msg, result):
    raw = json.dumps(dict(jsonrpc="2.0", id=msg["id"], result=result)).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(raw) + raw)
    sys.stdout.buffer.flush()

while True:
    length = 0
    for line in sys.stdin.buffer:
        if not line.strip(): break
        if line.lower().startswith(b"content-length:"): length = int(line.split(b":")[1])
    if not length: break
    msg = json.loads(sys.stdin.buffer.read(length))
    method = msg.get("method")
    if method == "initialize":
        send(msg, {"capabilities":{"documentSymbolProvider":True, "documentFormattingProvider":True}})
    elif "id" in msg:
        (root / "received").write_text(method)
        if root.name == "blocked":
            time.sleep(20)
        while not (root / "release").exists():
            time.sleep(.01)
        point = {"line":0, "character":0}
        send(msg, [{"range":{"start":point,"end":point}, "newText":"stale "}])
        (root / "sent").touch()
"""
FAULTS = {"hung": "import time; time.sleep(20)", "crash": "raise SystemExit(31)",
          "blocked": SLOW_RESPONSE, "stale": SLOW_RESPONSE}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*args):
    proc = subprocess.run(list(map(str, args)), capture_output=True, text=True, timeout=4)
    if proc.returncode:
        raise RuntimeError(f"{proc.args}: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def prepare(args):
    # This stage does not run inside any test. The private test key only
    # exists while signing and is never part of a candidate or a receipt.
    root = args.artifacts
    root.mkdir(exist_ok=False, parents=True)
    source = PROJECT / "plugins" / "auto-lang-dev"
    bundle = root / (PLUGIN + ".apepkg")
    run(args.ape, "pack-pkg", source / "pac.at", source, bundle)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        key = Path(tmp) / "key"
        pub = run(args.ape, "keygen", key, "v07")
        run(args.ape, "sign-pkg", key, "test-v07", bundle)
    store = root / "data" / "AutoEdit" / "ape"
    host = [args.ape, "--host", "autoedit"]
    run(*host, "trust-add", store, "test-v07", "v07", pub)
    run(*host, "install", store, bundle)
    status = json.loads(run(*host, "status", store))
    installed = status["plugins"][PLUGIN]
    check(installed["authorized"] and "process.lsp" in installed["granted_permissions"], installed)
    for name in ("workspace A", "workspace B"):
        folder = root / name
        folder.mkdir()
        (folder / "example.at").write_text(
            "fn helper() int {\n    return 7\n}\nfn caller() {\n    helper()\n}\n",
            encoding="utf-8")
    # A symlink models a real second project reached through the workspace
    # file picker. Its canonical path is outside the authorized project.
    (root / "workspace A" / "outside.at").symlink_to(root / "workspace B" / "example.at")
    for case, body in FAULTS.items():
        stub = root / "faults" / case / "auto-lsp"
        stub.parent.mkdir(parents=True)
        stub.write_text("#!/usr/bin/python3\n" + body + "\n", encoding="utf-8")
        stub.chmod(0o700)
    (root / "prepared.json").write_text(json.dumps({
        "ape": digest(args.ape), "lsp": digest(args.lsp), "bundle": digest(bundle),
        "source": {file.name: digest(file) for file in source.iterdir() if file.is_file()},
        "authorized": True, "permissions": installed["granted_permissions"],
        "faults": {c: digest(root / "faults" / c / "auto-lsp") for c in FAULTS},
        "sample": digest(root / "workspace A" / "example.at"),
    }, indent=2), encoding="utf-8")


def verify_preparation(args):
    root = args.artifacts
    receipt = json.loads((root / "prepared.json").read_text(encoding="utf-8"))
    source = PROJECT / "plugins" / "auto-lang-dev"
    if (receipt["ape"] != digest(args.ape) or receipt["lsp"] != digest(args.lsp)
            or receipt["bundle"] != digest(root / (PLUGIN + ".apepkg"))
            or receipt["faults"] != {c: digest(root / "faults" / c / "auto-lsp") for c in FAULTS}
            or receipt["sample"] != digest(root / "workspace A" / "example.at")
            or receipt["source"] != {f.name: digest(f) for f in source.iterdir() if f.is_file()}):
        raise RuntimeError("Stale test input. Repeat --case prepare in a fresh directory.")
    return receipt


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=["prepare", "real", "restart", "revoke", "missing",
                                           "denied", "readonly", "workspace", *FAULTS], required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--ape", type=Path, required=True)
    parser.add_argument("--lsp", type=Path, required=True)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--trace-all", action="store_true")
    parser.add_argument("--auto", type=Path, default=os.environ.get("AUTO_BIN"))
    parser.add_argument("--ui", type=Path, default=os.environ.get("AUTO_UI_TOOL_BIN"))
    args = parser.parse_args()
    for field in ["artifacts", "ape", "lsp", "binary", "auto", "ui"]:
        val = getattr(args, field)
        if val is not None:
            setattr(args, field, val.resolve())
    return args


def change_permission(args, command):
    store = args.artifacts / "data" / "AutoEdit" / "ape"
    run(args.ape, "--host", "autoedit", command, store, PLUGIN)
    status = json.loads(run(args.ape, "--host", "autoedit", "status", store))
    check(status["plugins"][PLUGIN]["authorized"] == (command == "authorize"), status)


@contextmanager
def launch(args, out, sample, display, report, *, start_dir=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    root = args.artifacts
    # Keep one real user profile per prepared root. This exercises restart
    # and workspace isolation without seeding the engine cache.
    home = root / "home"
    report["prior_session"] = (home / "auto-edit-session.json").exists()
    report["prior_cache"] = (home / "auto-lang/ace-widget-cache").exists()
    home.mkdir(mode=0o700, exist_ok=True)
    # Keep failed fault/timeout drafts out of later sessions. A restart
    # reuses the recovery store of the last real run of this exact binary.
    recovery = out / "state"
    desktop_sha256 = digest(args.binary or args.ui)
    if args.case == "restart":
        previous = sorted(root.glob("real-*/case.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for receipt in previous:
            data = json.loads(receipt.read_bytes())
            if data.get("functional") and data.get("desktop_sha256") == desktop_sha256:
                recovery = receipt.parent / "state"
                report["restart_of"] = receipt.parent.name
                break
        else:
            raise AssertionError("restart must follow a completed real session of this binary")
    env = dict(os.environ)
    for key in ["AUTO_APE_ROOT", "AUTO_APE_HOST", "AUTO_SAVE_PATH", "AUTOUI_TEST_FIXTURES",
                "AUTO_BENCH", "WAYLAND_DISPLAY", "WAYLAND_SOCKET"]:
        env.pop(key, None)
    if args.binary:
        env = {k: v for k, v in env.items() if not k.startswith(("AUTO_", "AUTOUI_"))}
        env.update(HOME=str(home), USERPROFILE=str(home), PATH="/usr/bin:/bin")
        cmd, cwd = [str(args.binary), str(sample)], start_dir or sample.parent
    else:
        cmd, cwd = [str(args.auto), "run", "-r", "av"], PROJECT
        env["AUTO_UI_TOOL_BIN"] = str(args.ui)
        env["AUTO_OPEN_PATH"] = str(sample)
    if args.case == "missing":
        env["PATH"] = "/usr/bin:/bin"
        check(not shutil.which("auto-lsp", path=env["PATH"]), "unexpected system auto-lsp")
    elif args.lsp:
        folder = root / "faults" / args.case if args.case in FAULTS else args.lsp.parent
        env["PATH"] = str(folder) + ":" + env["PATH"]
    # Avoid a machine-specific Vulkan adapter on the virtual X screen.
    env.setdefault("ICED_BACKEND", "tiny-skia")
    report["iced_backend"] = env["ICED_BACKEND"]
    env.update(DISPLAY=display, AUTO_PROJECT_DIR=str(sample.parent),
               APPDATA=str(home), LOCALAPPDATA=str(home), XDG_RUNTIME_DIR=str(home),
               XDG_DATA_HOME=str(root / "data"), XDG_CONFIG_HOME=str(home / "config"),
               AUTO_EDIT_STATE_DIR=str(recovery), AUTOUI_MCP_PORT=str(port))
    # Trace successful and failed execs, even servers that exit between two frames.
    traced = ["strace", "--seccomp-bpf", "-f", "-ttt", "-s", "512",
              "-e", "trace=execve,execveat,kill,wait4,waitid", "-o", str(out / "exec.log"), *cmd]
    report.update(argv=cmd, cwd=str(cwd), sample=str(sample),
                  desktop_sha256=desktop_sha256)
    with (out / "program.log").open("wb") as log:
        proc = subprocess.Popen(traced, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            yield Window(out, port), proc
        finally:
            try:
                children = psutil.Process(proc.pid).children(recursive=True)
            except psutil.NoSuchProcess:
                children = []
            for child in reversed(children):
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            try:
                proc.wait(timeout=0.45)
            except subprocess.TimeoutExpired:
                for child in children:
                    try:
                        child.kill()
                    except psutil.NoSuchProcess:
                        pass
                proc.kill()
                proc.wait(timeout=0.5)
            report["launcher_exit"] = proc.returncode


class TestWindow:
    def __init__(self, args, sample, out, display, win, proc, report, deadline):
        self.args, self.sample, self.out, self.display = args, sample, out, display
        self.win, self.proc, self.report, self.deadline = win, proc, report, deadline
        self.x = xdisplay.Display(display)
        self.encoder = ThreadPoolExecutor(max_workers=1)
        self.frames = []

    def until(self, probe, label, timeout=1.4):
        if self.args.trace_all:
            timeout = 23 if label == "startup" else max(6, timeout)
        deadline = min(self.deadline, time.monotonic() + timeout)
        last = None
        while time.monotonic() < deadline:
            check(self.proc.poll() is None, f"window terminated: {self.proc.returncode}")
            try:
                value = probe()
                if value:
                    return value
            except (OSError, RuntimeError, KeyError, ValueError) as error:
                last = str(error)
            # Start with slower connection probes. Once connected, sample
            # on the native frame interval so fast state changes are seen.
            time.sleep(.055 if last and "Connection refused" in last else .025)
        raise AssertionError(f"timeout waiting for {label}: {last}")

    def state(self):
        state = read_state(self.win, FIELDS)
        self.report["last"] = state
        return state

    def expect(self, label, predicate, timeout=2.6):
        def probe():
            state = self.state()
            if predicate(state):
                return state
        state = self.until(probe, label, timeout)
        self.report["states"].append(dict(event=label, observed=state, time=time.time()))
        return state

    def image(self, name):
        frame = screenshot(self.display, self.proc)
        self.frames.append(self.encoder.submit(frame.save, self.out / (name + ".png"), compress_level=1))

    def close(self):
        self.x.close()
        self.encoder.shutdown(wait=True)
        for frame in self.frames:
            frame.result()

    def paint(self, label):
        def probe():
            state = self.state()
            if state.get("lang_active") != "ape:.at":
                return
            paint = json.loads(self.win.call("autoui_editor_state",
                                             code_editor_key=state["active_key"]))["paint"]
            self.report["last_paint"] = paint
            if paint.get("source") == "apg_cst" and paint.get("painted_runs", 0) > 0:
                return paint
        paint = self.until(probe, label, 6.7 if label == "startup" else 1.4)
        self.report["paint"][label] = paint
        self.image(label)
        return paint["revision"]

    def click(self, label):
        def button():
            snapshot = self.win.call("autoui_snapshot")
            (self.out / "snapshot.txt").write_text(snapshot, encoding="utf-8")
            return find_button_by_text(snapshot, label)
        element = self.until(button, "button " + label)
        # Use the rendered, currently visible control and normal press
        # dispatch so validation also covers the translated button labels.
        self.win.call("autoui_action", element_id=element, action="press",
                      io_timeout=6 if self.args.trace_all else 2.5)
        self.report["operations"].append(label)

    def key(self, name, ctrl=False):
        code = self.x.keysym_to_keycode(XK.string_to_keysym(name))
        control = self.x.keysym_to_keycode(XK.string_to_keysym("Control_L"))
        if ctrl:
            fake_input(self.x, X.KeyPress, control)
        fake_input(self.x, X.KeyPress, code)
        fake_input(self.x, X.KeyRelease, code)
        if ctrl:
            fake_input(self.x, X.KeyRelease, control)
        self.x.sync()
        self.report["operations"].append(("Ctrl+" if ctrl else "") + name)

    def focus(self, x=329, y=158):
        for child in self.x.screen().root.query_tree().children:
            if child.get_geometry().width > 500:
                self.x.set_input_focus(child, X.RevertToParent, X.CurrentTime)
        fake_input(self.x, X.MotionNotify, x=x, y=y)
        self.x.sync()
        time.sleep(0.03)
        fake_input(self.x, X.ButtonPress, 1)
        self.x.sync()
        time.sleep(0.02)
        fake_input(self.x, X.ButtonRelease, 1)
        self.x.sync()
        self.report["operations"].append(["click", x, y])

    def revision(self):
        data = self.win.call("autoui_editor_state", code_editor_key=self.state()["active_key"])
        return json.loads(data)["paint"]["revision"]

    def edit(self, save=False):
        before = self.sample.read_bytes()
        edits = self.state()["edits"]
        revision = self.revision()
        if save:
            self.focus()
            self.expect("call site", lambda s: s["line"] == 5)
            self.key("End")
        else:
            # One leading space moves the first lexical token by exactly
            # one byte. Verify the rendered token offsets before/after undo.
            self.focus(292, 76)
            self.key("Home")
        self.key("space")
        self.expect("edited", lambda s: s["edits"] > edits and self.revision() > revision)
        self.paint("edited")
        if save:
            self.key("s", True)
            expected = before.replace(b"    helper()\n", b"    helper() \n")
            self.expect("saved", lambda s: s["last_save_status"] == "ok"
                        and self.sample.read_bytes() == expected, 5)
            self.paint("saved")
        else:
            paint = self.report["paint"]
            original = paint["startup"]["tokens"]
            check(paint["edited"]["tokens"][0]["start"] == original[0]["start"] + 1,
                  "keypress did not shift the first rendered token")
            self.key("z", True)
            self.expect("undo", lambda s: s["edits"] == edits + 2 and self.revision() == revision + 2)
            self.paint("undo")
            check(paint["undo"]["tokens"] == original, "undo failed to restore token offsets")
            check(before == self.sample.read_bytes(), "unexpected write on undo")

    def executions(self):
        lines = (self.out / "exec.log").read_text(errors="replace").splitlines()
        return [line for line in lines if re.search(r'execve(?:at)?\([^"]*"[^"]*/auto-lsp"', line)]

    def no_process(self):
        events = self.executions()
        self.report["before_enable"] = events
        check(not events, f"launch before request: {events}")

    def symbols(self, source, timeout=2.6):
        self.click("文档符号")
        state = self.expect(source + " symbols", lambda s: s["lsp_outline_source"] == source and
                            s["lsp_symbol_count"] >= 2 and not s["lsp_pending"], timeout)
        snapshot = self.win.call("autoui_snapshot")
        (self.out / (source + ".txt")).write_text(snapshot, encoding="utf-8")
        check(find_button_by_text(snapshot, "helper") and find_button_by_text(snapshot, "caller"),
              "symbol buttons not visible")
        symbols = json.loads(state["outline_json"])
        check([(s["title"], s["line"], s["column"]) for s in symbols] ==
              [("helper", 0, 3), ("caller", 3, 3)], f"unexpected declaration anchors {symbols}")
        return state

    def unavailable_format(self):
        rev = self.revision()
        before = self.sample.read_bytes()
        self.click("格式化文档")
        result = self.expect("format unavailable", lambda s: s["lsp_err"] and not s["lsp_pending"])
        check(result["lsp_format_edits"] == 0 and self.revision() == rev
              and before == self.sample.read_bytes(), "formatting changed protected document")

    def definition(self):
        self.focus(326, 154)
        self.expect("helper call", lambda s: s["line"] == 5 and 5 <= s["col"] <= 10)
        self.click("转到定义")
        self.expect("definition", lambda s: s["line"] == 1 and s["col"] == 4
                    and s["lsp_nav_target_line"] == 1 and s["lsp_nav_count"] == 1)
        self.paint("definition")

    def enable(self):
        self.click("启用 LSP")
        self.expect("enabled without process", lambda s: s["lsp_phase"] == "enabled" and not s["lsp_pid"])
        self.no_process()

    def verify_server(self):
        self.symbols("lsp", timeout=3.2)
        state = self.expect("ready", lambda s: s["lsp_phase"] == "ready" and s["lsp_pid"] > 0)
        pid = state["lsp_pid"]
        proc = Path("/proc") / str(pid)
        exe, cwd = (proc / "exe").resolve(strict=True), (proc / "cwd").resolve(strict=True)
        self.report["server"] = dict(pid=pid, exe=str(exe), cwd=str(cwd))
        check(exe.samefile(self.args.lsp), "unexpected language server executable")
        check(cwd == self.sample.parent, f"wrong server workspace {cwd}")
        check(len(self.executions()) == 1, "server not launched exactly once")
        self.paint("ready")
        return pid

    def shutdown(self, pid):
        if self.args.case == "revoke":
            change_permission(self.args, "revoke")
            self.report["operations"].append("revoke")
        else:
            self.click("关闭 LSP")
        self.expect("off", lambda s: s["lsp_phase"] == "off" and not s["lsp_pid"], timeout=2.2)
        self.until(lambda: not Path("/proc", str(pid)).exists(), "process reaped")
        self.symbols("tier_a")
        self.paint("disabled")
        check(len(self.executions()) == 1, "unexpected server restart")

    def run(self):
        self.expect("startup", lambda s: s.get("path_active") == str(self.sample)
                    and s.get("lsp_phase") == "off" and not s.get("lsp_pid"), timeout=7.9)
        self.paint("startup")
        self.report["paint_time"] = time.time()
        case = self.args.case
        if case == "real":
            self.edit(save=True)
        self.click("语言服务")
        self.until(lambda: "文档符号" in self.win.call("autoui_snapshot"), "language panel", 3)
        self.symbols("tier_a")
        if case == "real":
            self.definition()
        if case in ("real", "readonly"):
            self.unavailable_format()
        self.no_process()
        if case == "restart":
            return
        if case == "denied":
            self.click("启用 LSP")
            self.expect("rejected", lambda s: s["lsp_phase"] == "off" and s["lsp_err"])
            self.edit()
            self.no_process()
            return
        self.enable()
        if case == "stale":
            folder = self.args.artifacts / "faults" / case
            initial = self.revision()
            self.click("格式化文档")
            self.until(lambda: (folder / "received").read_text() == "textDocument/formatting",
                       "format request received", 2.5)
            self.edit()
            (folder / "release").touch()
            self.until(lambda: (folder / "sent").exists(), "server sent obsolete edits")
            state = self.expect("stale rejection", lambda s: s["lsp_phase"] == "ready" and not s["lsp_pending"])
            self.paint("stale_reply")
            check(state["lsp_format_edits"] == 0 and self.revision() == initial + 2, "stale edits applied")
            self.shutdown(state["lsp_pid"])
            check(self.revision() == initial + 2, "obsolete formatting changed revision after shutdown")
            return
        if case in ("missing", "hung", "crash", "blocked"):
            self.click("文档符号")
            self.until(lambda: self.executions() or self.state()["lsp_phase"] == "failed", "process attempt", 2.5)
            if case == "blocked":
                marker = self.args.artifacts / "faults" / case / "received"
                self.until(lambda: marker.read_text() == "textDocument/documentSymbol", "symbols received")
            self.edit()
            self.expect("failure", lambda s: s["lsp_phase"] == "failed" and s["lsp_err"], timeout=4)
            self.symbols("tier_a")
            self.unavailable_format()
            self.paint("fallback")
            events = self.executions()
            if case == "missing":
                check(not any("= 0" in line for line in events), "unexpected real server")
            else:
                check(len(events) == 1, f"unexpected executions {events}")
                pid = events[0].split()[0]
                self.until(lambda: not Path("/proc", pid).exists(), "failed process reaped")
            return
        pid = self.verify_server()
        if case == "readonly":
            self.unavailable_format()
            self.expect("readonly", lambda s: s["lsp_err"] == "readonly")
        elif case == "workspace":
            target = self.sample.parent / "outside.at"
            check(self.args.binary, "workspace selection needs a prepared native binary")
            self.focus(78, 122)  # Explorer: outside.at -> project B
            self.expect("project B", lambda s: Path(s["path_active"]).resolve() == target.resolve()
                        and s["lsp_phase"] == "off" and s["lang_active"] == "ape:.at", 4)
            self.symbols("tier_a")
            self.paint("workspace_b")
            self.key("w", True)
            self.expect("project A", lambda s: s["path_active"] == str(self.sample) and s["lsp_pid"] == pid)
        elif case == "real":
            self.click("查找引用")
            self.expect("reuse", lambda s: s["lsp_nav_mode"] == "references" and
                        s["lsp_nav_count"] == 2 and s["lsp_pid"] == pid
                        and "workspace%20A" in s["lsp_nav_uri"] and not s["lsp_pending"], 3)
            self.paint("reused")
        self.shutdown(pid)
        if case == "real":
            check_navigation_revisions(self.report["paint"])


def check_navigation_revisions(paint):
    # Only the single space typed before saving may change the buffer.
    edited = paint["startup"]["revision"] + 1
    for name in ("edited", "saved", "definition", "ready", "reused", "disabled"):
        actual = paint[name]["revision"]
        check(actual == edited, f"{name}: document revision {actual}, expected {edited}")


def main():
    started = time.monotonic()
    args = parse_args()
    if args.case == "prepare":
        prepare(args)
        print(f"Prepared {args.artifacts} in {time.monotonic()-started:.3f}s")
        return
    check(args.binary or (args.auto and args.ui), "supply --binary or --auto and --ui")
    out = Path(tempfile.mkdtemp(prefix=args.case+"-", dir=args.artifacts))
    sample = args.artifacts / "workspace A" / "example.at"
    original = sample.read_bytes()
    old_mode = sample.stat().st_mode
    report = dict(case=args.case, platform=platform.platform(), states=[], operations=[],
                  trace_all=args.trace_all, script_sha256=digest(Path(__file__)),
                  paint={}, ok=False, revision=run("git", "-C", PROJECT, "rev-parse", "HEAD"))
    try:
        report["inputs"] = verify_preparation(args)
        if args.case in ("stale", "blocked"):
            for marker in ("received", "release", "sent"):
                (args.artifacts / "faults" / args.case / marker).unlink(missing_ok=True)
        if args.case == "denied":
            change_permission(args, "revoke")
        if args.case == "readonly":
            sample.chmod(0o444)
        with display_server() as display, launch(args, out, sample, display, report) as (win, proc):
            test = TestWindow(args, sample, out, display, win, proc, report, started + (60 if args.trace_all else 9.45))
            try:
                test.run()
            finally:
                try:
                    test.image("end")
                finally:
                    test.close()
        report.update(ok=True, functional=True)
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
    finally:
        if args.case in ("revoke", "denied"):
            change_permission(args, "authorize")
        if args.case == "readonly":
            sample.chmod(old_mode)
        if sample.read_bytes() != original:
            sample.write_bytes(original)
        report["seconds"] = time.monotonic() - started
        if report["seconds"] > 10:
            report.update(ok=False, over_budget=True)
            report.setdefault("error", "10-second wall-clock limit exceeded")
        (out / "case.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{out} {report['seconds']:.3f}s {'PASS' if report['ok'] else 'FAIL'} {report.get('error', '')}")
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
