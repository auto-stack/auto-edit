"""Windows PLAN-1199 E2E probes: Ed25519 publisher trust, permission escalation, revocation & ABC isolation.

Subcommands (each <= 10s):
  prepare-trust, launch, v01-signed-abc, v02-escalation-revoke, v02-restart, stop
"""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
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


def stop_window(root: Path):
    session = root / "window.json"
    if not session.exists():
        return
    pid = json.loads(session.read_text())["pid"]
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    session.unlink(missing_ok=True)


def prepare_trust(project, root, ape, store):
    root.mkdir(parents=True, exist_ok=True)
    acme_key = root / "acme.key.json"
    rogue_key = root / "rogue.key.json"
    acme_pub = run([ape, "keygen", acme_key, "k1"])
    run([ape, "keygen", rogue_key, "k-rogue"])

    # Configure store trust policy: require_signed=true, trust acme.dev:k1.
    run([ape, "require-signed", store, "true"])
    run([ape, "trust-add", store, "acme.dev", "k1", acme_pub])

    # Compile v1 (constant=2) and v2 (keyword=1) ABCs from highlight.at.
    src_v1 = (project / "plugins" / "toml" / "highlight.at").read_text(encoding="utf-8")
    src_v2_file = root / "hl_v2.at"
    src_v2_file.write_text(
        src_v1.replace("return [5, 9, 2]", "return [5, 9, 1]").replace(
            "return [6, 10, 2]", "return [6, 10, 1]"
        ),
        encoding="utf-8",
    )
    abc_v1 = root / "hl_v1.abc"
    abc_v2 = root / "hl_v2.abc"
    run([ape, "compile", project / "plugins" / "toml" / "highlight.at", abc_v1])
    run([ape, "compile", src_v2_file, abc_v2])

    def pack_and_sign(name, ver, perms, abc_file, key_file=None, pub=None):
        decl = root / f"{name}.at"
        perms_atom = "[" + ", ".join(f'"{p}"' for p in perms) + "]"
        decl.write_text(
            f'{{\n  schema: "ape.plugin/v1"\n  id: "third.toml"\n  version: "{ver}"\n'
            f'  point: "editor.syntax/v1"\n  language: "toml"\n  suffix: ".toml"\n'
            f'  payload: "abc"\n  permissions: {perms_atom}\n}}\n',
            encoding="utf-8",
        )
        out = root / name
        run([ape, "pack", decl, abc_file, out])
        if key_file and pub:
            run([ape, "sign", key_file, pub, out])
        return out

    pkg_v1 = pack_and_sign("pkg_v1", "1.0.0", ["code.abc"], abc_v1, acme_key, "acme.dev")
    pack_and_sign("pkg_v2", "2.0.0", ["code.abc", "net.fetch"], abc_v2, acme_key, "acme.dev")
    wrong_key = pack_and_sign("wrong_key", "1.0.0", ["code.abc"], abc_v1, rogue_key, "acme.dev")
    unknown_pub = pack_and_sign("unknown_pub", "1.0.0", ["code.abc"], abc_v1, rogue_key, "rogue.dev")
    unsigned = pack_and_sign("unsigned", "1.0.0", ["code.abc"], abc_v1)

    # Tampered ABC bytes after signing.
    tampered = pack_and_sign("tampered", "1.0.0", ["code.abc"], abc_v1, acme_key, "acme.dev")
    bad_bytes = bytearray((tampered / "highlight.abc").read_bytes())
    bad_bytes[0] ^= 0xFF
    (tampered / "highlight.abc").write_bytes(bytes(bad_bytes))

    # Manifest field replay after signing.
    replayed = pack_and_sign("replayed", "1.0.0", ["code.abc"], abc_v1, acme_key, "acme.dev")
    atom = (replayed / "plugin.atom").read_text(encoding="utf-8")
    (replayed / "plugin.atom").write_text(atom.replace('".toml"', '".json"'), encoding="utf-8")

    # Third-party signed source package rejected.
    src_decl = root / "src_only.at"
    src_decl.write_text(
        '{\n  schema: "ape.plugin/v1"\n  id: "third.src"\n  version: "1.0.0"\n'
        '  point: "editor.syntax/v1"\n  language: "toml"\n  suffix: ".toml"\n'
        '  payload: "source"\n  permissions: ["code.abc"]\n}\n',
        encoding="utf-8",
    )
    pkg_src = root / "pkg_src"
    run([ape, "pack", src_decl, project / "plugins" / "toml" / "highlight.at", pkg_src])
    run([ape, "sign", acme_key, "acme.dev", pkg_src])

    for bad in (wrong_key, unknown_pub, unsigned, tampered, replayed, pkg_src):
        run([ape, "install", store, bad], succeed=False)
    assert json.loads(run([ape, "status", store]))["revision"] == 0

    assert run([ape, "install", store, pkg_v1]) == "1"
    (root / "document.toml").write_text("é = true\n", encoding="utf-8", newline="\n")
    (root / "spin.toml").write_text("spin\n", encoding="utf-8", newline="\n")


def v01_signed_abc(window, root):
    window.open(root / "document.toml")
    window.until(window.editor, lambda s: s.get("text") == "é = true\n", "doc loaded")
    probe = window.until(
        window.editor,
        lambda s: s.get("generation") == 1
        and s.get("tokens") == [{"start": 5, "end": 9, "category": "constant"}],
        "signed abc constant",
    )
    assert probe["stats"]["code_calls"] >= 1

    # Over-budget spin.toml hits budget_rejections and leaves document/editing clean.
    window.open(root / "spin.toml")
    window.until(window.editor, lambda s: s.get("text") == "spin\n", "spin loaded")
    spin_probe = window.until(
        window.editor,
        lambda s: s["stats"]["budget_rejections"] >= 1,
        "budget rejection recorded",
    )
    assert spin_probe["tokens"] is None

    # Return to document.toml and verify editing remains functional.
    window.open(root / "document.toml")
    window.until(
        window.editor,
        lambda s: s.get("tokens") == [{"start": 5, "end": 9, "category": "constant"}],
        "restored constant after budget fault",
    )
    window.editor(type_key=" ")
    edited = window.until(
        window.editor,
        lambda s: s.get("tokens") == [{"start": 6, "end": 10, "category": "constant"}],
        "edit after budget fault",
    )
    assert edited["text"] == " é = true\n"


def v02_escalation_revoke(window, root, ape, store):
    # Update with new permission "net.fetch" -> stays pending; v1 keeps serving.
    assert run([ape, "update", store, root / "pkg_v2"]) == "2"
    cat = json.loads(run([ape, "status", store]))
    assert cat["plugins"]["third.toml"]["pending"]["declaration"]["version"] == "2.0.0"
    pending_probe = window.until(
        window.editor,
        lambda s: s.get("catalog") == 2 and s.get("generation") == 1,
        "v1 kept active while v2 pending",
    )
    assert pending_probe["tokens"] == [{"start": 6, "end": 10, "category": "constant"}]

    # Approve update -> v2 promotes to generation 3 (keyword).
    assert run([ape, "approve-update", store, "third.toml"]) == "3"
    window.call("autoui_fixture", io_timeout=1.0, schema_version=1, state={"auto_open_path": ""})
    promoted = window.until(
        window.editor,
        lambda s: s.get("generation") == 3
        and s.get("tokens") == [{"start": 6, "end": 10, "category": "keyword"}],
        "v2 approved and active",
    )
    assert promoted["catalog"] == 3

    # Revoke v1 version -> rollback to v1 rejected.
    run([ape, "revoke-version", store, "third.toml", "1.0.0"])
    run([ape, "rollback", store, "third.toml"], succeed=False)

    # Revoke publisher -> active v2 drops provider & clears tokens while text remains intact.
    run([ape, "revoke-publisher", store, "acme.dev"])
    revoked = window.until(
        window.editor,
        lambda s: s.get("generation") is None
        and s.get("tokens") is None
        and s["stats"]["live_providers"] == 0
        and s["stats"]["dropped_providers"] >= 1,
        "publisher revoked & provider dropped",
    )
    assert revoked["text"] == " é = true\n"


def v02_restart(auto, ui, project, root, store):
    stop_window(root)
    win = Window.launch(auto, ui, project, root, store)
    win.open(root / "document.toml")
    win.until(win.editor, lambda s: s.get("text") == "é = true\n", "doc reloaded")
    probe = win.editor()
    assert probe["tokens"] is None
    assert probe["stats"]["activations"] == 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=[
        "prepare-trust", "launch", "v01-signed-abc", "v02-escalation-revoke", "v02-restart", "stop"
    ])
    parser.add_argument("auto")
    parser.add_argument("ui")
    parser.add_argument("ape")
    parser.add_argument("root")
    args = parser.parse_args()
    root = Path(args.root)
    store = root / "store"
    project = Path.cwd()

    t0 = time.monotonic()
    if args.action == "prepare-trust":
        prepare_trust(project, root, args.ape, store)
    elif args.action == "launch":
        Window.launch(args.auto, args.ui, project, root, store)
    elif args.action == "v01-signed-abc":
        v01_signed_abc(Window.attach(root), root)
    elif args.action == "v02-escalation-revoke":
        v02_escalation_revoke(Window.attach(root), root, args.ape, store)
    elif args.action == "v02-restart":
        v02_restart(args.auto, args.ui, project, root, store)
    elif args.action == "stop":
        stop_window(root)
    print(f"{args.action} ok in {time.monotonic() - t0:.3f}s", flush=True)


if __name__ == "__main__":
    main()
