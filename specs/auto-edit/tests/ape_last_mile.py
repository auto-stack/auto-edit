"""PLAN-1227 Real Windows AutoEdit Desktop MCP E2E:
  1. Sideload signed .apepkg with ui.panel/v1 -> mounts Demo Panel / Hello APE UI in live window.
  2. Update v2 adding editor.edit -> pending approval visible -> .ActApeApprove activates v2.
  3. .ActApeRevoke tears down panel cleanly; .ActApeAuthorize restores panel.
  4. Spawn real `auto.exe ape dev --watch` -> edit pac.at (0.2.0) -> running AutoEdit reflects
     [DEV] gen=2 without restart -> write SYNTAX_ERROR -> gen=2 preserved + ape_dev_diag visible
     -> fix plugin.at -> gen=3 & ape_dev_diag == "" & trust.json has zero dev keys.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import urllib.request


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_cmd(args):
    proc = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0, f"{args} failed: {proc.stderr or proc.stdout}"
    return proc.stdout.strip()


class Window:
    def __init__(self, root: Path, port: int, proc: subprocess.Popen):
        self.root = root
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.proc = proc

    @classmethod
    def launch(cls, auto: Path, ui: Path, project: Path, root: Path, store: Path):
        profile = root / "profile"
        profile.mkdir(parents=True, exist_ok=True)
        port = free_port()
        env = {
            **os.environ,
            "APPDATA": str(profile),
            "LOCALAPPDATA": str(profile),
            "AUTO_APE_ROOT": str(store),
            "AUTO_APE_HOST": "autoedit",
            "AUTO_UI_TOOL_BIN": str(ui),
            "AUTOUI_MCP_PORT": str(port),
            "AUTOUI_TEST_FIXTURES": "1",
        }
        env.pop("AUTO_OPEN_PATH", None)
        log_path = root / "window.log"
        log_f = log_path.open("ab")
        process = subprocess.Popen(
            [str(auto), "run", "-r", os.environ.get("AUTO_RENDER", "av")],
            cwd=str(project),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_f,
            stderr=subprocess.STDOUT,
        )
        win = cls(root, port, process)
        win.until(lambda: win.state("lang_active"), lambda v: v != "", "mcp ready", timeout=120.0)
        return win

    def call(self, name, *, io_timeout=1.5, **args):
        request = urllib.request.Request(
            self.url,
            json.dumps({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            }).encode(),
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=io_timeout) as response:
            result = json.load(response)["result"]
        if result.get("isError"):
            raise RuntimeError(result["content"][0]["text"])
        return result["content"][0]["text"] if "content" in result else result

    def until(self, observe, predicate, label, timeout=6.0):
        start = time.monotonic()
        last = None
        while time.monotonic() - start < timeout:
            try:
                last = observe()
                if predicate(last):
                    print(f"{label}: {time.monotonic() - start:.3f}s", flush=True)
                    return last
            except (OSError, KeyError, ValueError, RuntimeError) as err:
                last = str(err)
            time.sleep(0.08)
        raise AssertionError(f"{label}: last={last!r}")

    def state(self, field):
        text = self.call("autoui_state", fields=[field])
        match = re.search(rf'\b{field}:\s*"((?:[^"\\]|\\.)*)"', text)
        if match:
            return json.loads(f'"{match.group(1)}"')
        match = re.search(rf"\b{field}:\s*(-?\d+|true|false)", text)
        if match:
            raw = match.group(1)
            return True if raw == "true" else False if raw == "false" else int(raw)
        return ""

    def dispatch(self, event_name, state=None):
        self.call(
            "autoui_fixture",
            io_timeout=2.0,
            schema_version=1,
            state=state or {"ape_target_id": "acme.uipkg"},
            trigger={"widget": "App", "event": event_name},
        )

    def stop(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=4)
        except Exception:
            self.proc.kill()


def build_panel_apepkg(ape_bin: Path, key_path: Path, pkg_dir: Path, version: str, permissions: list[str], out_pkg: Path):
    shutil.rmtree(pkg_dir, ignore_errors=True)
    payload_dir = pkg_dir / "payload"
    payload_dir.mkdir(parents=True, exist_ok=True)
    (payload_dir / "panel.json").write_text(
        json.dumps({
            "id": "demo.panel",
            "title": "Demo Panel",
            "location": "left",
            "view": {"kind": "text", "value": "Hello APE UI"},
        }),
        encoding="utf-8",
    )
    decl = pkg_dir / "pac.at"
    perms_json = json.dumps(permissions)
    decl.write_text(
        f'{{\n  schema: "ape.plugin/v2"\n  id: "acme.uipkg"\n  version: "{version}"\n'
        f'  host: "autoedit"\n  host_api: "1.0.0"\n  permissions: {perms_json}\n'
        f'  contributes: [{{ id: "p", point: "ui.panel/v1", language: "all", suffixes: [".any"], payload: "resource", file: "panel.json" }}]\n}}\n',
        encoding="utf-8",
    )
    run_cmd([ape_bin, "pack-pkg", decl, payload_dir, out_pkg])
    run_cmd([ape_bin, "sign-pkg", key_path, "acme", out_pkg])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--auto", required=True)
    parser.add_argument("--ui", required=True)
    parser.add_argument("--ape", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--work-dir", required=True)
    ns = parser.parse_args()

    t_start = time.monotonic()
    auto_bin = Path(ns.auto)
    ui_bin = Path(ns.ui)
    ape_bin = Path(ns.ape)
    project = Path(ns.project)
    work = Path(ns.work_dir)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    store = work / "ape-store"
    store.mkdir(parents=True, exist_ok=True)
    key_path = work / "pub.key.json"
    pub_hex = run_cmd([ape_bin, "keygen", key_path, "k1"])
    run_cmd([ape_bin, "--host", "autoedit", "trust-add", store, "acme", "k1", pub_hex])

    v1_pkg = work / "acme.uipkg-1.0.0.apepkg"
    v2_pkg = work / "acme.uipkg-2.0.0.apepkg"
    build_panel_apepkg(ape_bin, key_path, work / "src-v1", "1.0.0", ["ui.render"], v1_pkg)
    build_panel_apepkg(ape_bin, key_path, work / "src-v2", "2.0.0", ["ui.render", "editor.edit"], v2_pkg)

    win = Window.launch(auto_bin, ui_bin, project, work / "win", store)
    watch_proc = None
    try:
        # 1. Sideload v1 .apepkg inside running AutoEdit -> UI panel mounts
        win.dispatch("ActApeSideload", {"ape_sideload_path": str(v1_pkg).replace("\\", "/")})
        win.until(lambda: win.state("ape_panel_title"), lambda v: v == "Demo Panel", "v1 panel mounted")
        assert win.state("ape_panel_text") == "Hello APE UI"

        # 2. Update v2 with new permission -> pending approval appears -> approve activates v2
        run_cmd([ape_bin, "--host", "autoedit", "update", store, v2_pkg])
        win.dispatch("ActApeRefresh")
        win.until(lambda: win.state("ape_pending_id"), lambda v: v == "acme.uipkg", "pending approval visible")
        assert "editor.edit" in str(win.state("ape_pending_perms"))
        win.dispatch("ActApeApprove")
        win.until(lambda: win.state("ape_pending_id"), lambda v: v == "", "pending approved")
        assert win.state("ape_panel_title") == "Demo Panel"

        # 3. Revoke tears down panel cleanly; Authorize restores it
        win.dispatch("ActApeRevoke", {"ape_target_id": "acme.uipkg"})
        win.until(lambda: win.state("ape_panel_title"), lambda v: v == "", "revoked panel torn down")
        win.dispatch("ActApeAuthorize", {"ape_target_id": "acme.uipkg"})
        win.until(lambda: win.state("ape_panel_title"), lambda v: v == "Demo Panel", "authorized panel restored")

        # 4. Real `auto.exe ape dev --watch` pushing [DEV] state live into running AutoEdit
        dev_proj = work / "dev-plugin"
        run_cmd([auto_bin, "ape", "init", dev_proj, "acme.live", "--template", "command"])
        host_autoedit_root = store / "hosts" / "autoedit"
        watch_proc = subprocess.Popen(
            [str(auto_bin), "ape", "dev", str(dev_proj), "--sandbox", str(store), "--watch", "--debounce-ms", "40"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        win.until(
            lambda: (win.dispatch("ActApeRefresh"), win.state("ape_dev_gen"))[1],
            lambda g: isinstance(g, int) and g >= 1,
            "dev initial gen=1",
        )
        assert win.state("ape_dev_badge") == "[DEV]"

        # Edit pac.at -> 0.2.0 -> live reload without restarting AutoEdit
        pac = dev_proj / "pac.at"
        pac.write_text(pac.read_text(encoding="utf-8").replace("0.1.0", "0.2.0"), encoding="utf-8")
        gen2 = win.until(
            lambda: (win.dispatch("ActApeRefresh"), win.state("ape_dev_gen"))[1],
            lambda g: isinstance(g, int) and g >= 2,
            "dev live gen>=2",
        )

        # Write broken plugin.at -> gen preserved + diagnostic visible
        plugin_at = dev_proj / "plugin.at"
        plugin_at.write_text("fn broken() {\n SYNTAX_ERROR\n", encoding="utf-8")
        win.until(
            lambda: (win.dispatch("ActApeRefresh"), win.state("ape_dev_diag"))[1],
            lambda d: isinstance(d, str) and len(d) > 0,
            "dev broken diagnostic preserved",
        )
        assert win.state("ape_dev_gen") == gen2

        # Fix plugin.at -> gen increments & diagnostic clears
        plugin_at.write_text('fn run_command(arg str) str {\n    return "ok"\n}\n', encoding="utf-8")
        win.until(
            lambda: (win.dispatch("ActApeRefresh"), win.state("ape_dev_gen"))[1],
            lambda g: isinstance(g, int) and g > gen2,
            "dev fixed recovered",
        )
        assert win.state("ape_dev_diag") == ""

        # Verify trust.json was not polluted by [DEV]
        trust_json = json.loads((host_autoedit_root / "trust.json").read_text(encoding="utf-8"))
        assert "acme.live" not in json.dumps(trust_json)

        print(f"ape_last_mile ok in {time.monotonic() - t_start:.3f}s", flush=True)
    finally:
        if watch_proc is not None:
            watch_proc.terminate()
            try:
                watch_proc.wait(timeout=3)
            except Exception:
                watch_proc.kill()
        win.stop()


if __name__ == "__main__":
    main()
