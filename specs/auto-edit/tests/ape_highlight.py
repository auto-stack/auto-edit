"""Windows AutoEdit acceptance against prepared auto, auto-ui-tool and auto-ape.

Run prepare, launch, plain, activate, update, stop, launch, rollback, uninstall,
and stop in order. Launch and stop manage the prepared test window.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import urllib.request


def run(arguments, succeed=True):
    proc = subprocess.run(arguments, capture_output=True, text=True, timeout=4)
    if succeed:
        assert not proc.returncode, proc.stderr
    else:
        assert proc.returncode, proc.stdout
    return proc.stdout.strip() if succeed else proc.stderr.strip()


class Window:
    def __init__(self, root, port):
        self.root = root
        self.url = f"http://127.0.0.1:{port}/mcp"

    @classmethod
    def launch(cls, auto, ui, project, root, store):
        profile = root / "profile"
        profile.mkdir(exist_ok=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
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
                [auto, "run", "-r", "vm"], cwd=project, env=env,
                stdout=log, stderr=subprocess.STDOUT,
            )
        session.write_text(json.dumps({"port": port, "pid": process.pid}))
        return cls(root, port)

    @classmethod
    def attach(cls, root):
        return cls(root, json.loads((root / "window.json").read_text())["port"])

    def call(self, name, *, io_timeout=0.5, **args):
        request = urllib.request.Request(
            self.url,
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": name, "arguments": args}}).encode(),
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=io_timeout) as response:
            result = json.load(response)["result"]
        if result.get("isError"):
            raise RuntimeError(result["content"][0]["text"])
        return result["content"][0]["text"] if "content" in result else result

    def until(self, observe, predicate, label, timeout=3):
        start = time.monotonic()
        last = None
        while time.monotonic() - start < timeout:
            try:
                last = observe()
                if predicate(last):
                    print(f"{label}: {time.monotonic() - start:.3f}s {last}", flush=True)
                    return last
            except (OSError, KeyError, ValueError, RuntimeError) as err:
                last = str(err)
            time.sleep(0.05)
        raise AssertionError(f"{label}: {last}")

    def state(self, field):
        text = self.call("autoui_state", fields=[field])
        match = re.search(rf'\b{field}:\s*("[^"]*"|[^\n]+)', text)
        return match[1].strip().strip('"') if match else ""

    def editor(self, key=None, **args):
        return json.loads(self.call("autoui_ape_state", key=key or self.state("active_key"), **args))

    def dispatch(self, handler, state):
        result = self.call("autoui_fixture", io_timeout=2.0, schema_version=1, state=state, trigger={"widget": "App", "event": handler})
        assert result.get("ok") is not False, result

    def open(self, path):
        path = str(path).replace("\\", "/")
        self.call("autoui_fixture", io_timeout=2.0, schema_version=1, state={"auto_open_path": path})
        self.until(lambda: self.state("path_active"),
                   lambda p: p.replace("\\", "/").lower().endswith(path.lower()), "file opened")

    def tokens(self, generation, category, label, timeout=3, offset=0):
        expected = [{"start": 5 + offset, "end": 9 + offset, "category": category}]
        return self.until(
            self.editor, lambda p: p["generation"] == generation and p["tokens"] == expected and
            p["catalog"] == generation, label, timeout,
        )


def prepare(project, root, ape, catalog):
    root.mkdir()
    fixture = project / "plugins" / "toml"
    declaration = fixture / "plugin.at"
    rules = fixture / "syntax.json"
    updated = root / "updated.at"
    updated.write_text(declaration.read_text(encoding="utf-8").replace("1.0.0", "2.0.0"), encoding="utf-8")
    updated_rules = root / "updated.json"
    updated_rules.write_text(rules.read_text(encoding="utf-8").replace('"constant"', '"keyword"'), encoding="utf-8")
    first = root / "v1"
    second = root / "v2"
    broken = root / "broken"
    run([ape, "pack", declaration, rules, first])
    run([ape, "pack", updated, updated_rules, second])
    broken.mkdir()
    bad = b"invalid rules with a valid digest"
    manifest = (second / "plugin.atom").read_text(encoding="utf-8")
    old_hash = hashlib.sha256(updated_rules.read_bytes()).hexdigest()
    assert old_hash in manifest
    manifest = manifest.replace(old_hash, hashlib.sha256(bad).hexdigest())
    (broken / "plugin.atom").write_text(manifest, encoding="utf-8")
    (broken / "syntax.json").write_bytes(bad)
    assert run([ape, "install", catalog, first]) == "1"
    for name in ("control.txt", "document.TOML", "second.toml"):
        (root / name).write_bytes("é = true\n".encode("utf-8"))


    block = b"enabled = true    \n" * 4096
    with (root / "large.toml").open("wb") as file:
        for _ in range(50 * 1024 * 1024 // len(block) + 1):
            file.write(block)


def plain(window, root):
    window.open(root / "large.toml")
    window.until(
        lambda: window.state("big_active"),
        lambda value: value.startswith("true"),
        "plain by file size",
        timeout=6,
    )
    probe = window.editor()
    assert probe["tokens"] is None and probe["stats"]["payload_reads"] == 0


def activate(window, root):
    assert window.editor()["stats"]["payload_reads"] == 0
    window.open(root / "control.txt")
    assert window.editor()["stats"]["payload_reads"] == 0
    window.open(root / "document.TOML")
    opened = window.tokens(1, "constant", "first TOML")
    assert all(opened["stats"][name] == 1 for name in ("payload_reads", "activations", "live_providers"))
    assert opened["stats"]["source_compiles"] == opened["stats"]["code_calls"] == 0
    (root / "first-key.txt").write_text(window.state("active_key"))
    window.open(root / "second.toml")
    assert window.tokens(1, "constant", "second TOML")["stats"]["payload_reads"] == 1


def update(window, root, ape, catalog):
    window.editor(type_key=" ")
    before = window.tokens(1, "constant", "edited TOML", offset=1)
    assert before["text"] == " é = true\n"
    window.dispatch("ActSelectAll", {"auto_open_path": ""})
    selected = window.until(window.editor, lambda state: state["selected"] > 0, "selection")
    assert run([ape, "update", catalog, root / "v2"]) == "2"
    after = window.tokens(2, "keyword", "v2 hot update", offset=1)
    assert after["revision"] == before["revision"]
    assert after["text"] == before["text"]
    assert after["selected"] == selected["selected"]
    inactive_key = (root / "first-key.txt").read_text()
    window.until(lambda: window.editor(inactive_key), lambda p: p["catalog"] == 2 and
                 p["generation"] is None, "inactive tab releases retired result")
    assert "ape.resource" in run([ape, "update", catalog, root / "broken"], succeed=False)
    window.tokens(2, "keyword", "failed update kept v2", offset=1)
    window.dispatch("ActUndo", {"auto_open_path": ""})
    assert window.tokens(2, "keyword", "undo after update")["text"] == "é = true\n"


def rollback(window, ape, catalog):
    window.tokens(2, "keyword", "restart restores v2")
    assert run([ape, "rollback", catalog, "autoedit.toml"]) == "3"
    window.tokens(3, "constant", "explicit rollback")


def uninstall(window, ape, catalog):
    assert run([ape, "uninstall", catalog, "autoedit.toml"]) == "4"
    window.until(window.editor,
                 lambda p: p["catalog"] == 4 and p["tokens"] is None
                 and p["stats"]["live_providers"] == 0, "uninstall")
    assert run([ape, "uninstall", catalog, "autoedit.toml"]) == "4"
    assert not list(catalog.glob("*.blob"))
    window.dispatch("ActSelectAll", {"auto_open_path": ""})
    window.until(window.editor, lambda state: state["selected"] > 0, "selection after uninstall")
    window.editor(type_key="x")
    window.until(window.editor, lambda state: state["text"] == "x", "editing after uninstall")


def prepare_code(project, root, ape, catalog, payload):
    root.mkdir()
    fixture = project / "plugins" / "toml"
    original = fixture / "highlight.at"
    for version, expected in ((1, 2), (2, 1)):
        declaration = root / "plugin.at"
        declaration.write_text(
            (fixture / "plugin.at").read_text(encoding="utf-8")
            .replace('"resource"', json.dumps(payload))
            .replace('"1.0.0"', json.dumps(f"{version}.0.0")),
            encoding="utf-8",
        )
        source = root / "provider.at"
        source.write_text(
            original.read_text(encoding="utf-8")
            .replace("return [5, 9, 2]", f"return [5, 9, {expected}]")
            .replace("return [6, 10, 2]", f"return [6, 10, {expected}]"),
            encoding="utf-8",
        )
        artifact = source
        if payload == "abc":
            artifact = root / "provider.abc"
            run([ape, "compile", source, artifact])
        out = root / f"v{version}"
        run([ape, "pack", declaration, artifact, out])
        source.unlink()
        declaration.unlink()
        if payload == "abc":
            artifact.unlink()
            assert sorted(item.name for item in out.iterdir()) == ["highlight.abc", "plugin.atom"]
    assert run([ape, "install", catalog, root / "v1"]) == "1"
    for name, text in [("gold.toml", "é = true\n"), ("empty.toml", ""),
                       ("bad.toml", "bad\n"), ("spin.toml", "spin\n")]:
        (root / name).write_bytes(text.encode("utf-8"))


def code(window, root, ape, catalog, payload):
    initial = window.editor()["stats"]
    assert initial["source_compiles"] == initial["code_calls"] == 0
    window.open(root / "gold.toml")
    first = window.tokens(1, "constant", f"{payload} Unicode gold")
    assert first["stats"]["code_calls"] > 0
    assert first["stats"]["source_compiles"] == (1 if payload == "source" else 0)
    window.editor(type_key=" ")
    window.tokens(1, "constant", f"{payload} edited UTF-8 gold", offset=1)
    assert run([ape, "update", catalog, root / "v2"]) == "2"
    updated = window.tokens(2, "keyword", f"{payload} changed Auto implementation", offset=1)
    assert updated["stats"]["source_compiles"] == (2 if payload == "source" else 0)
    window.open(root / "empty.toml")
    window.until(window.editor, lambda state: state["text"] == "" and state["tokens"] == [],
                 f"{payload} empty input")


def code_negative(window, root):
    for file, diagnostic in (("bad.toml", "ape.result:"), ("spin.toml", "ape.budget:")):
        window.open(root / file)
        window.until(
            window.editor,
            lambda state: state["tokens"] is None and
            (state["stats"]["last_error"] or "").startswith(diagnostic),
            diagnostic,
        )
    window.dispatch("ActSelectAll", {"auto_open_path": ""})
    window.editor(type_key="x")
    window.until(window.editor, lambda state: state["text"] == "x" and state["tokens"] == [],
                 "editor continues after code refusal")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=["prepare", "launch", "plain", "activate", "update", "rollback",
                                         "uninstall", "stop", "prepare-code", "code", "code-negative"])
    for name in ("auto", "ui", "ape", "root"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--payload", choices=["source", "abc"])
    args = parser.parse_args()
    root = args.root.resolve()
    project = Path(__file__).resolve().parent.parent
    catalog = root / "installed"
    start = time.monotonic()
    if args.case == "prepare":
        prepare(project, root, args.ape, catalog)
    elif args.case == "prepare-code":
        assert args.payload
        prepare_code(project, root, args.ape, catalog, args.payload)
    elif args.case == "launch":
        window = Window.launch(args.auto, args.ui, project, root, catalog)
        window.until(window.editor, lambda probe: (probe["catalog"] or 0) >= 1, "ready", 8)
    elif args.case == "stop":
        session = root / "window.json"
        pid = json.loads(session.read_text())["pid"]
        run(["taskkill", "/pid", str(pid), "/t", "/f"])
        session.unlink()
    else:
        window = Window.attach(root)
        if args.case == "plain":
            plain(window, root)
        elif args.case == "activate":
            activate(window, root)
        elif args.case == "update":
            update(window, root, args.ape, catalog)
        elif args.case == "rollback":
            rollback(window, args.ape, catalog)
        elif args.case == "uninstall":
            uninstall(window, args.ape, catalog)
        elif args.case == "code":
            assert args.payload
            code(window, root, args.ape, catalog, args.payload)
        elif args.case == "code-negative":
            code_negative(window, root)
    elapsed = time.monotonic() - start
    print(f"{args.case}: {elapsed:.6f}s", flush=True)
    assert elapsed <= 10, f"case exceeded 10 seconds: {args.case}"


if __name__ == "__main__":
    main()
