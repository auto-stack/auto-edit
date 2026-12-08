"""Windows PLAN-1200 E2E probe: single-source remote catalog, bounded HTTP download, cache & offline fallback.

Subcommands (each <= 10s):
  prepare-remote, launch, v01-discover-install, v02-faults-offline, stop
"""
import argparse
import http.server
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import urllib.request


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

    def open(self, path):
        norm = str(path).replace("\\", "/")
        self.call("autoui_fixture", io_timeout=2.0, schema_version=1, state={"auto_open_path": norm})
        self.until(
            lambda: self.state("path_active"),
            lambda p: p.replace("\\", "/").lower().endswith(norm.lower()),
            "file opened",
        )


def stop_pid_file(session_file: Path):
    if not session_file.exists():
        return
    pid = json.loads(session_file.read_text())["pid"]
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    session_file.unlink(missing_ok=True)


def serve_forever(serve_dir: Path, port: int):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(serve_dir), **kwargs)

        def do_GET(self):
            if self.path.startswith("/redirect/"):
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/evil")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if self.path.startswith("/truncated/"):
                data = (serve_dir / "v2" / "highlight.abc").read_bytes()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data) + 64))
                self.end_headers()
                self.wfile.write(data)
                return
            super().do_GET()

        def log_message(self, format, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.serve_forever()


def atom_digest(atom_path: Path) -> str:
    text = atom_path.read_text(encoding="utf-8")
    m = re.search(r'digest\s*:\s*"([0-9a-f]{64})"', text)
    assert m, f"missing digest in {atom_path}"
    return m[1]


def prepare_remote(project, root, ape, store):
    root.mkdir(parents=True, exist_ok=True)
    serve_dir = root / "http"
    serve_dir.mkdir(exist_ok=True)

    acme_key = root / "acme.key.json"
    acme_pub = run([ape, "keygen", acme_key, "k1"])
    run([ape, "require-signed", store, "true"])
    run([ape, "trust-add", store, "acme.dev", "k1", acme_pub])

    src_v1 = (project / "plugins" / "toml" / "highlight.at").read_text(encoding="utf-8")
    src_v2 = root / "hl_v2.at"
    src_v2.write_text(
        src_v1.replace("return [5, 9, 2]", "return [5, 9, 1]").replace(
            "return [6, 10, 2]", "return [6, 10, 1]"
        ),
        encoding="utf-8",
    )
    abc_v1 = root / "hl_v1.abc"
    abc_v2 = root / "hl_v2.abc"
    run([ape, "compile", project / "plugins" / "toml" / "highlight.at", abc_v1])
    run([ape, "compile", src_v2, abc_v2])

    def make_pkg(rel_dir, ver, abc_file, signed=True):
        decl = root / f"{rel_dir}.at"
        decl.write_text(
            f'{{\n  schema: "ape.plugin/v1"\n  id: "third.toml"\n  version: "{ver}"\n'
            f'  point: "editor.syntax/v1"\n  language: "toml"\n  suffix: ".toml"\n'
            f'  payload: "abc"\n  permissions: ["code.abc"]\n}}\n',
            encoding="utf-8",
        )
        out = serve_dir / rel_dir
        run([ape, "pack", decl, abc_file, out])
        if signed:
            run([ape, "sign", acme_key, "acme.dev", out])
        return atom_digest(out / "plugin.atom")

    d1 = make_pkg("v1", "1.0.0", abc_v1, signed=True)
    d2 = make_pkg("v2", "2.0.0", abc_v2, signed=True)
    make_pkg("unsigned", "2.0.1", abc_v2, signed=False)
    # Tamper copy of v2 bytes for bad-digest route.
    bad_dir = serve_dir / "bad"
    bad_dir.mkdir(exist_ok=True)
    (bad_dir / "plugin.atom").write_bytes((serve_dir / "v2" / "plugin.atom").read_bytes())
    tampered = bytearray((serve_dir / "v2" / "highlight.abc").read_bytes())
    tampered[0] ^= 0xFF
    (bad_dir / "highlight.abc").write_bytes(bytes(tampered))

    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    catalog = {
        "schema": "ape.remote-catalog/v1",
        "source": base_url,
        "entries": [
            {
                "id": "third.toml",
                "version": "1.0.0",
                "point": "editor.syntax/v1",
                "language": "toml",
                "suffix": ".toml",
                "payload": "abc",
                "publisher": "acme.dev",
                "digest": d1,
                "manifest_path": "v1/plugin.atom",
                "payload_path": "v1/highlight.abc",
            },
            {
                "id": "third.toml",
                "version": "2.0.0",
                "point": "editor.syntax/v1",
                "language": "toml",
                "suffix": ".toml",
                "payload": "abc",
                "publisher": "acme.dev",
                "digest": d2,
                "manifest_path": "v2/plugin.atom",
                "payload_path": "v2/highlight.abc",
            },
            {
                "id": "third.toml",
                "version": "2.0.1",
                "point": "editor.syntax/v1",
                "language": "toml",
                "suffix": ".toml",
                "payload": "abc",
                "publisher": "acme.dev",
                "digest": d2,
                "manifest_path": "bad/plugin.atom",
                "payload_path": "bad/highlight.abc",
            },
            {
                "id": "third.toml",
                "version": "2.0.2",
                "point": "editor.syntax/v1",
                "language": "toml",
                "suffix": ".toml",
                "payload": "abc",
                "publisher": "acme.dev",
                "digest": d2,
                "manifest_path": "v2/plugin.atom",
                "payload_path": "truncated/highlight.abc",
            },
            {
                "id": "third.toml",
                "version": "2.0.3",
                "point": "editor.syntax/v1",
                "language": "toml",
                "suffix": ".toml",
                "payload": "abc",
                "publisher": "acme.dev",
                "digest": atom_digest(serve_dir / "unsigned" / "plugin.atom"),
                "manifest_path": "unsigned/plugin.atom",
                "payload_path": "unsigned/highlight.abc",
            },
            {
                "id": "third.toml",
                "version": "2.0.4",
                "point": "editor.syntax/v1",
                "language": "toml",
                "suffix": ".toml",
                "payload": "abc",
                "publisher": "acme.dev",
                "digest": d2,
                "manifest_path": "redirect/plugin.atom",
                "payload_path": "v2/highlight.abc",
            },
        ],
    }
    (serve_dir / "catalog.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")

    run([ape, "remote-set", store, base_url])
    (root / "document.toml").write_text("é = true\n", encoding="utf-8", newline="\n")

    with (root / "http.log").open("ab") as log:
        proc = subprocess.Popen(
            [sys.executable, __file__, "serve-http", "--serve-dir", str(serve_dir), "--port", str(port)],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    (root / "server.json").write_text(json.dumps({"pid": proc.pid, "port": port, "url": base_url}))
    with urllib.request.urlopen(f"{base_url}/catalog.json", timeout=2.0) as resp:
        assert resp.status == 200


def v01_discover_install(window, root, ape, store):
    listed = json.loads(run([ape, "remote-list", store]))
    assert any(e["version"] == "1.0.0" and e["installed_version"] is None for e in listed)
    assert any(e["version"] == "2.0.0" and e["installed_version"] is None for e in listed)

    assert run([ape, "remote-install", store, "third.toml", "1.0.0"]) == "1"
    window.open(root / "document.toml")
    window.until(window.editor, lambda s: s.get("text") == "é = true\n", "doc loaded")
    p1 = window.until(
        window.editor,
        lambda s: s.get("generation") == 1
        and s.get("tokens") == [{"start": 5, "end": 9, "category": "constant"}],
        "remote v1 constant",
    )
    assert p1["catalog"] == 1

    assert run([ape, "remote-update", store, "third.toml", "2.0.0"]) == "2"
    p2 = window.until(
        window.editor,
        lambda s: s.get("generation") == 2
        and s.get("tokens") == [{"start": 5, "end": 9, "category": "keyword"}],
        "remote v2 keyword",
    )
    assert p2["catalog"] == 2

    assert run([ape, "rollback", store, "third.toml"]) == "3"
    p3 = window.until(
        window.editor,
        lambda s: s.get("generation") == 3
        and s.get("tokens") == [{"start": 5, "end": 9, "category": "constant"}],
        "rollback to v1 constant",
    )
    assert p3["catalog"] == 3


def v02_faults_offline(window, auto, ui, project, root, ape, store):
    # Faults: bad-digest (2.0.1), truncated + mismatch (2.0.2), unsigned (2.0.3), redirect (2.0.4).
    for ver in ("2.0.1", "2.0.2", "2.0.3", "2.0.4"):
        run([ape, "remote-update", store, "third.toml", ver], succeed=False)

    assert json.loads(run([ape, "status", store]))["revision"] == 3
    leftovers = [p for p in store.iterdir() if p.name.startswith(".tmp")]
    assert not leftovers, leftovers
    assert window.editor()["tokens"] == [{"start": 5, "end": 9, "category": "constant"}]

    # Go offline (stop HTTP server), restart AutoEdit -> v1 (gen=3) keeps working offline.
    stop_pid_file(root / "server.json")
    stop_pid_file(root / "window.json")
    run([ape, "remote-list", store], succeed=False)

    win = Window.launch(auto, ui, project, root, store)
    win.open(root / "document.toml")
    win.until(
        win.editor,
        lambda s: s.get("generation") == 3
        and s.get("tokens") == [{"start": 5, "end": 9, "category": "constant"}],
        "offline restart keeps active constant",
    )

    # Known revoked version stays rejected even if cached locally.
    run([ape, "revoke-version", store, "third.toml", "2.0.0"])
    run([ape, "remote-update", store, "third.toml", "2.0.0"], succeed=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=[
        "prepare-remote", "launch", "v01-discover-install", "v02-faults-offline", "stop", "serve-http"
    ])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--serve-dir")
    parser.add_argument("--port", type=int)
    ns = parser.parse_args()

    if ns.action == "serve-http":
        serve_forever(Path(ns.serve_dir), ns.port)
        return

    auto, ui, ape, root_str = ns.args
    root = Path(root_str)
    store = root / "store"
    project = Path.cwd()

    t0 = time.monotonic()
    if ns.action == "prepare-remote":
        prepare_remote(project, root, ape, store)
    elif ns.action == "launch":
        Window.launch(auto, ui, project, root, store)
    elif ns.action == "v01-discover-install":
        v01_discover_install(Window.attach(root), root, ape, store)
    elif ns.action == "v02-faults-offline":
        v02_faults_offline(Window.attach(root), auto, ui, project, root, ape, store)
    elif ns.action == "stop":
        stop_pid_file(root / "window.json")
        stop_pid_file(root / "server.json")
    print(f"{ns.action} ok in {time.monotonic() - t0:.3f}s", flush=True)


if __name__ == "__main__":
    main()
