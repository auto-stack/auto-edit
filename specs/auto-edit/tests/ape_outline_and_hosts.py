"""Windows PLAN-1198 dual-host E2E probes: editor.outline/v1 + autoedit & autodown isolation.

Subcommands (each <= 10s):
  prepare-hosts, launch-both, v01-outline, v02-dual-host, v02-restart, stop-both
"""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request


UNICODE_MD = "# 章节一\n\n正文段落\n## 二级标题\n\n内容\n### 三级\n"


def run(arguments, succeed=True):
    proc = subprocess.run(arguments, capture_output=True, text=True, timeout=5)
    if succeed:
        assert not proc.returncode, proc.stderr or proc.stdout
    else:
        assert proc.returncode, proc.stdout
    return proc.stdout.strip() if succeed else (proc.stderr.strip() or proc.stdout.strip())


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http_json(url, method="GET", body=None, timeout=2.0):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


class Window:
    def __init__(self, root, port):
        self.root = root
        self.url = f"http://127.0.0.1:{port}/mcp"

    @classmethod
    def launch(cls, auto, ui, project, root, store):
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
        session = root / "window.json"
        assert not session.exists(), "stop the previous probe window first"
        with (root / "window.log").open("ab") as log:
            process = subprocess.Popen(
                [auto, "run", "-r", os.environ.get("AUTO_RENDER", "av")],
                cwd=project,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        session.write_text(json.dumps({"port": port, "pid": process.pid}))
        win = cls(root, port)
        win.until(lambda: win.state("lang_active"), lambda v: v != "", "mcp ready", timeout=120.0)
        return win

    @classmethod
    def attach(cls, root):
        return cls(root, json.loads((root / "window.json").read_text())["port"])

    def call(self, name, *, io_timeout=0.8, **args):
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

    def until(self, observe, predicate, label, timeout=4.0):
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
            time.sleep(0.05)
        raise AssertionError(f"{label}: {last}")

    def state(self, field):
        text = self.call("autoui_state", fields=[field])
        match = re.search(rf'\b{field}:\s*"((?:[^"\\]|\\.)*)"', text)
        if match:
            return match[1].replace('\\"', '"')
        match = re.search(rf'\b{field}:\s*([^\s\n]+)', text)
        return match[1].strip('"') if match else ""

    def editor(self, key=None, **args):
        return json.loads(self.call("autoui_ape_state", key=key or self.state("active_key"), **args))

    def dispatch(self, handler, state):
        result = self.call(
            "autoui_fixture",
            io_timeout=2.0,
            schema_version=1,
            state=state,
            trigger={"widget": "App", "event": handler},
        )
        assert result.get("ok") is not False, result

    def open(self, path):
        norm = str(path).replace("\\", "/")
        self.call("autoui_fixture", io_timeout=2.0, schema_version=1, state={"auto_open_path": norm})
        self.until(
            lambda: self.state("path_active"),
            lambda p: p.replace("\\", "/").lower().endswith(norm.lower()),
            "file opened",
        )


def stop_pid(session_file: Path):
    if not session_file.exists():
        return
    data = json.loads(session_file.read_text())
    pid = data["pid"]
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    session_file.unlink(missing_ok=True)


def launch_autodown(jade_bin, root, store):
    port = free_port()
    session = root / "autodown.json"
    assert not session.exists(), "stop the previous autodown server first"
    ws = root / "wiki-ws"
    (ws / "wiki").mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "AUTO_APE_ROOT": str(store),
        "JADE_GARDEN_PORT": str(port),
        "JADE_GARDEN_DEFAULT_WORKSPACE": str(ws),
    }
    with (root / "autodown.log").open("ab") as log:
        process = subprocess.Popen(
            [str(jade_bin)],
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    session.write_text(json.dumps({"port": port, "pid": process.pid, "workspace": str(ws)}))
    base_url = f"http://127.0.0.1:{port}"
    start = time.monotonic()
    while time.monotonic() - start < 5.0:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=0.5) as resp:
                if resp.status == 200:
                    return base_url, ws
        except OSError:
            time.sleep(0.05)
    raise AssertionError("jade-garden-back failed to start")


def autodown_url(root):
    port = json.loads((root / "autodown.json").read_text())["port"]
    return f"http://127.0.0.1:{port}"


def prepare_hosts(project, root, ape, store):
    root.mkdir(parents=True, exist_ok=True)
    plugin_dir = project / "plugins" / "outline"
    decl_v1 = plugin_dir / "plugin.at"
    rules_v1 = plugin_dir / "outline.json"
    pkg_v1 = root / "outline-v1"
    run([ape, "pack", decl_v1, rules_v1, pkg_v1])

    decl_v2 = root / "outline-v2.at"
    decl_v2.write_text(decl_v1.read_text(encoding="utf-8").replace("0.1.0", "0.2.0"), encoding="utf-8")
    rules_v2 = root / "outline-v2.json"
    rules_data = json.loads(rules_v1.read_text(encoding="utf-8"))
    rules_data.append({"prefix": "##### ", "level": 5})
    rules_v2.write_text(json.dumps(rules_data), encoding="utf-8")
    pkg_v2 = root / "outline-v2"
    run([ape, "pack", decl_v2, rules_v2, pkg_v2])

    # autoedit-only package & unknown major version package
    ae_only_decl = root / "ae-only.at"
    ae_only_decl.write_text(
        '{\n  schema: "ape.plugin/v1"\n  id: "autoedit.only.outline"\n  version: "0.1.0"\n'
        '  point: "editor.outline/v1"\n  host: "autoedit"\n  language: "markdown"\n'
        '  suffix: ".md"\n  payload: "resource"\n}\n',
        encoding="utf-8",
    )
    pkg_ae_only = root / "outline-ae-only"
    run([ape, "pack", ae_only_decl, rules_v1, pkg_ae_only])

    bad_major_decl = root / "bad-major.at"
    bad_major_decl.write_text(
        decl_v1.read_text(encoding="utf-8").replace("editor.outline/v1", "editor.outline/v2"),
        encoding="utf-8",
    )
    run([ape, "pack", bad_major_decl, rules_v1, root / "bad-major"], succeed=False)

    # Install v1 into both autoedit and autodown under the same AUTO_APE_ROOT.
    assert run([ape, "--host", "autoedit", "install", store, pkg_v1]) == "1"
    assert run([ape, "--host", "autodown", "install", store, pkg_v1]) == "1"
    # Reject autoedit-only package on autodown.
    run([ape, "--host", "autodown", "install", store, pkg_ae_only], succeed=False)

    # Write Unicode Markdown fixtures in both workspaces.
    (root / "notes.md").write_text(UNICODE_MD, encoding="utf-8", newline="\n")
    wiki_dir = root / "wiki-ws" / "wiki"
    wiki_dir.mkdir(parents=True, exist_ok=True)
    (wiki_dir / "notes.md").write_text(UNICODE_MD, encoding="utf-8", newline="\n")


def v01_outline(window, root):
    md_path = root / "notes.md"
    window.open(md_path)
    window.until(window.editor, lambda s: s.get("text") == UNICODE_MD, "md text loaded")
    probe = window.until(
        window.editor,
        lambda s: s.get("outline_generation") == 1 and len(s.get("outline") or []) == 3,
        "outline populated",
    )
    items = probe["outline"]
    assert [i["title"] for i in items] == ["章节一", "二级标题", "三级"], items
    assert [i["level"] for i in items] == [1, 2, 3], items

    # Refresh outline via store VM native (9924) and jump to heading 2.
    window.dispatch("ActRefreshOutline", {"auto_open_path": ""})
    window.until(lambda: window.state("outline_json"), lambda v: "章节一" in v, "outline_json")

    line2 = UNICODE_MD.encode("utf-8")[: items[1]["start"]].count(b"\n")
    assert line2 == 3
    window.dispatch("ActOutlineJump", {"auto_open_path": "", "outline_jump_line": line2})
    jumped = window.until(
        window.editor,
        lambda s: s.get("cursor_line") == line2,
        "outline jump cursor",
    )
    assert jumped["text"] == UNICODE_MD

    # Live edit on empty line 1 adds a new heading -> outline refreshes without stale revision.
    window.dispatch("ActOutlineJump", {"auto_open_path": "", "outline_jump_line": 1})
    window.until(window.editor, lambda s: s.get("cursor_line") == 1, "jump to empty line 1")
    for ch in "#### extra":
        window.editor(type_key=ch)
    updated = window.until(
        window.editor,
        lambda s: s.get("revision", 0) > jumped["revision"]
        and len(s.get("outline") or []) == 4,
        "live outline edit",
    )
    assert updated["outline"][1]["title"] == "extra"


def v02_dual_host(window, root, ape, store):
    base_url = autodown_url(root)
    ws = root / "wiki-ws"
    http_json(f"{base_url}/api/workspace/open", method="POST", body={"root": str(ws)})
    ad_out = http_json(f"{base_url}/api/ape/outline/notes.md")
    assert ad_out["host"] == "autodown"
    assert [i["title"] for i in ad_out["items"]] == ["章节一", "二级标题", "三级"]
    assert [i["line"] for i in ad_out["items"]] == [0, 3, 6]

    # Revoke on autodown -> autodown empty, autoedit unaffected.
    assert run([ape, "--host", "autodown", "revoke", store, "ape.outline.markdown"]) == "2"
    ad_revoked = http_json(f"{base_url}/api/ape/outline/notes.md")
    assert ad_revoked["items"] == []
    ae_probe = window.editor()
    assert ae_probe["outline_generation"] == 1 and len(ae_probe["outline"]) == 4

    # Update + authorize v2 on autodown -> autodown advances to rev 4 / gen 4, autoedit stays gen 1.
    assert run([ape, "--host", "autodown", "update", store, root / "outline-v2"]) == "3"
    assert run([ape, "--host", "autodown", "authorize", store, "ape.outline.markdown"]) == "4"
    (ws / "wiki" / "notes.md").write_text(UNICODE_MD + "##### 五级\n", encoding="utf-8", newline="\n")
    ad_v2 = http_json(f"{base_url}/api/ape/outline/notes.md")
    assert ad_v2["revision"] == 4 and len(ad_v2["items"]) == 4
    assert ad_v2["items"][-1]["title"] == "五级"
    assert window.editor()["outline_generation"] == 1


def v02_restart(auto, ui, jade_bin, project, root, store):
    base_url = autodown_url(root)
    ad_before = http_json(f"{base_url}/api/ape/status")
    ae_before = Window.attach(root).editor()

    stop_pid(root / "autodown.json")
    stop_pid(root / "window.json")

    new_url, _ = launch_autodown(jade_bin, root, store)
    ad_after = http_json(f"{new_url}/api/ape/status")
    assert ad_after["revision"] == ad_before["revision"]
    assert len(ad_after["packages"]) == len(ad_before["packages"])

    win = Window.launch(auto, ui, project, root, store)
    win.until(lambda: win.state("title_active") or "ready", lambda _: True, "restarted")
    win.open(root / "notes.md")
    win.until(window_outline_len(win, 3), lambda ok: ok, "autoedit outline persisted after restart")
    assert ae_before["host"] == "autoedit"


def window_outline_len(win, n):
    def _check():
        probe = win.editor()
        return probe.get("outline_generation") == 1 and len(probe.get("outline") or []) == n
    return _check


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=[
        "prepare-hosts", "launch-both", "v01-outline", "v02-dual-host", "v02-restart", "stop-both"
    ])
    parser.add_argument("--auto")
    parser.add_argument("--ui")
    parser.add_argument("--ape")
    parser.add_argument("--jade")
    parser.add_argument("--project")
    parser.add_argument("--root", required=True)
    parser.add_argument("--store", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    store = Path(args.store)

    t0 = time.monotonic()
    if args.action == "prepare-hosts":
        prepare_hosts(Path(args.project), root, args.ape, store)
    elif args.action == "launch-both":
        Window.launch(args.auto, args.ui, Path(args.project), root, store)
        launch_autodown(args.jade, root, store)
    elif args.action == "v01-outline":
        v01_outline(Window.attach(root), root)
    elif args.action == "v02-dual-host":
        v02_dual_host(Window.attach(root), root, args.ape, store)
    elif args.action == "v02-restart":
        v02_restart(args.auto, args.ui, args.jade, Path(args.project), root, store)
    elif args.action == "stop-both":
        stop_pid(root / "window.json")
        stop_pid(root / "autodown.json")
    print(f"{args.action} ok in {time.monotonic() - t0:.3f}s", flush=True)


if __name__ == "__main__":
    main()
