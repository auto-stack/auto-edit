"""PLAN-039 signed loopback marketplace with a real, isolated AutoEdit desktop.

prepare creates a throwaway test publisher using the prepared APE CLI and
builds two parser packages. No builder is invoked by the window scenarios.
"""
import argparse
import contextlib
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from PIL import Image

from ape_highlight import Window
from ape_language_packs_e2e import display_server, read_state, screenshot
from desktop_mcp import find_button_by_text

PLUGIN = "fixture.python"
EXT = ".py039"
FIELDS = ["active_key", "path_active", "lang_source", "lang_plugin_id", "lang_active",
          "lang_label", "lang_reason", "lang_panel", "market_busy", "market_status",
          "lang_rev", "lang_generation", "dirty_active", "lsp_phase", "ape_summary"]


def prepare(args):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    root = args.prepare
    root.mkdir(parents=True, exist_ok=False)
    source = root / "source"
    shutil.copytree(args.grammars / "python", source)
    fixture = root / "www"
    fixture.mkdir()
    def call(*cmd):
        return subprocess.check_output(cmd, text=True, timeout=6).strip()
    with tempfile.TemporaryDirectory() as temp:
        key = Path(temp) / "test-only.json"
        pub = call(args.ape, "keygen", key, "fixture")
        private = Ed25519PrivateKey.generate()
        catalog_key = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        call(args.ape, "--host", "autoedit", "trust-add", root / "profile/data/AutoEdit/ape",
             "market-test", "fixture", pub)
        url = f"http://127.0.0.1:{args.port}/"
        folder = root / "profile/data/AutoEdit/ape/hosts/autoedit"
        registry = dict(schema="ape.sources/v1", sources=[dict(
            id="fixture", url=url+"catalog.json", priority=1, root_key_id="fixture", root_pubkey_hex=catalog_key)])
        (folder / "remote_sources.json").write_text(json.dumps(registry))
        for version in [1, 2]:
            if version == 2:
                query = source / "highlights.at"
                query.write_text(query.read_text().replace('of: "kw-def", capture: "keyword"',
                                                             'of: "kw-def", capture: "string"'))
            pkg = fixture / f"{version}.apepkg"
            ver = f"0.{version}.0"
            call(args.parser, "pack", source, "--id", PLUGIN, "--version", ver, "--suffix", EXT,
                 "--publisher", "market-test", "--sign-key", key, "-o", pkg, "--json")
            row = dict(id=PLUGIN, version=ver, point="editor.parser/v1", language="python",
                       suffix=EXT, payload="resource", publisher="market-test",
                       digest=hashlib.sha256(pkg.read_bytes()).hexdigest(), manifest_path="",
                       payload_path=url+pkg.name)
            for suffix in ("", "-expired", "-bad"):
                expires = int(time.time()) + (86400 if suffix != "-expired" else -1)
                rows = [dict(row, digest="a"*64) if suffix=="-bad" else row]
                pre = ("ape.tuf-catalog/v1\nsource_id=fixture\ncatalog_version="
                       f"{version}\nexpires_at={expires}\nkey_id=fixture\nentries="
                       + json.dumps(rows, separators=(",",":")) + "\n")
                cat = dict(schema="ape.tuf-catalog/v1", source_id="fixture", catalog_version=version,
                           expires_at=expires, key_id="fixture", entries=rows,
                           signature_hex=private.sign(pre.encode()).hex())
                (fixture / f"{version}{suffix}.json").write_text(json.dumps(cat))
    (root / "port").write_text(str(args.port))


@contextlib.contextmanager
def serve(folder, port):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(folder), **kwargs)
    class Server(http.server.ThreadingHTTPServer):
        allow_reuse_address = True
    with Server(("127.0.0.1", port), Handler) as server:
        t = threading.Thread(target=server.serve_forever, kwargs=dict(poll_interval=0.02))
        t.start()
        try:
            yield server
        finally:
            server.shutdown()
            t.join(1)


def run(args):
    root = args.fixtures
    port = int((root / "port").read_text())
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    profile = out / "profile"
    shutil.copytree(root / "profile", profile)
    www = out / "www"
    shutil.copytree(root / "www", www)
    workspace = out / "workspace"
    workspace.mkdir()
    f = workspace / ("hello" + EXT)
    f.write_text('def greet(name):\n    return "Welcome!"\n')
    report = []
    def catalog(name):
        shutil.copyfile(www / f"{name}.json", www / "catalog.json")
    with display_server() as display, serve(www,port) as server:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            mcp = sock.getsockname()[1]
        window = Window(out, mcp)
        env = {k:v for k,v in os.environ.items() if not k.startswith(("AUTO", "CARGO"))}
        env.update(HOME=str(profile), APPDATA=str(profile), LOCALAPPDATA=str(profile),
                   XDG_DATA_HOME=str(profile/"data"), AUTOUI_MCP_PORT=str(mcp),AUTO_AV_CACHE_DIAG="1")
        if display:
            env.update(DISPLAY=display)
        def state():
            return read_state(window, FIELDS)
        def shot(label):
            def capture():
                screenshot(display, proc).save(out / (label+".png"), compress_level=1)
                if label in ("dirty", "rollback"):
                    return color(label)==color("installed")
                if label == "updated":
                    return sum(abs(a-b) for a,b in zip(color(label),color("installed")))>60 and color(label)[1]>color(label)[0]+18
                return True
            # The host can publish a completed paint between X11 presents.
            # Require the visible glyphs to reach the expected frame.
            wait(capture, 2.0)
            snapshot = window.call("autoui_snapshot")
            (out / (label+".txt")).write_text(snapshot)
            s = state()
            paint = json.loads(window.call("autoui_editor_state",code_editor_key=s["active_key"]))["paint"]
            report.append(dict(event=label, elapsed=time.perf_counter()-started, state=s, paint=paint))
            print(label,round(report[-1]["elapsed"],3),s["market_status"],s["lang_active"],s["lang_source"],flush=True)
            assert s["lsp_phase"]=="off"
            if label in ("dirty","updated","rollback","revoked"):
                assert f.read_text()=='def greet(name):\n    return "Welcome!"\n'
                assert paint["revision"]>1
            return paint
        def color(label):
            with Image.open(out/(label+".png")) as frame:
                box=frame.crop((269,67,295,83))
                bg=box.getpixel((25,15))
                return max(box.getdata(),key=lambda px: sum(abs(a-b) for a,b in zip(px,bg)))
        def edit():
            from Xlib import display as xd, X, XK
            from Xlib.ext.xtest import fake_input
            with contextlib.closing(xd.Display(display)) as d:
                for child in d.screen().root.query_tree().children:
                    if child.get_geometry().width>500:
                        d.set_input_focus(child,X.RevertToParent,X.CurrentTime)
                fake_input(d,X.MotionNotify,x=345,y=97)
                d.sync()
                time.sleep(0.05)
                fake_input(d,X.ButtonPress,1)
                d.sync()
                time.sleep(0.05)
                fake_input(d,X.ButtonRelease,1)
                d.sync()
                time.sleep(0.05)
                wait(lambda: read_state(window,["line"])["line"]==2)
                for key in ["End","space"]:
                    code=d.keysym_to_keycode(XK.string_to_keysym(key))
                    fake_input(d,X.KeyPress,code)
                    fake_input(d,X.KeyRelease,code)
                d.sync()
            wait(lambda: json.loads(window.call("autoui_editor_state",code_editor_key=state()["active_key"]))["paint"]["revision"]>1)
        def wait(condition, timeout=8):
            end = time.perf_counter()+timeout
            while time.perf_counter()<end and proc.poll() is None:
                try:
                    result = condition()
                    if result:
                        return result
                except (ValueError, OSError, RuntimeError, KeyError, AssertionError):
                    pass
                time.sleep(0.055)
            raise AssertionError(str(condition)+" timed out")
        def click(label):
            button = wait(lambda: find_button_by_text(window.call("autoui_snapshot"),label))
            opstart=time.perf_counter()
            window.call("autoui_action", element_id=button, action="press",io_timeout=7)
            print(label,round(time.perf_counter()-opstart,4),flush=True)
            time.sleep(.12)
        def market_action(label):
            previous = state()["market_status"]
            click(label)
            def finished():
                s = state()
                return not s["market_busy"] and s["market_status"] != previous
            wait(finished)
        def fetch(name):
            catalog(name)
            market_action("刷新签名市场")
        def start():
            nonlocal started
            started = time.perf_counter()
            return subprocess.Popen([args.binary,f], env=env, cwd=workspace,
                                    stdout=log,stderr=subprocess.STDOUT)
        def stop():
            if proc.poll() is None:
                proc.terminate()
                proc.wait(3)
        def ready():
            return state().get("lang_rev",-1)>=0
        def apg():
            return state().get("lang_source")=="apg_cst"
        started = 0
        with (out/"program.log").open("wb") as log:
            proc = start()
            try:
                wait(ready,20)
                shot("initial")
                click("语言包市场")
                shot("packages")
                fetch("1")
                shot("available")
                market_action("安装或更新")
                wait(apg)
                assert shot("installed")["plugin_id"] == PLUGIN
                edit()
                wait(apg)
                rev = shot("dirty")["revision"]
                assert rev>1
                fetch("2")
                before=state()["lang_generation"]
                # Truncated download leaves the active generation and dirty
                # buffer intact. Retry using the same verified catalog entry.
                artifact = www/"2.apepkg"
                good = artifact.read_bytes()
                artifact.write_bytes(good[:128])
                market_action("安装或更新")
                wait(lambda: not state()["market_busy"])
                assert "integrity" in state()["market_status"]
                assert state()["lang_generation"]==before
                assert shot("truncated")["revision"]==rev
                artifact.write_bytes(good)
                market_action("安装或更新")
                wait(lambda: apg() and state()["lang_generation"]!=before)
                assert shot("updated")["revision"]==rev
                assert sum(abs(a-b) for a,b in zip(color("updated"),color("dirty")))>60
                before=state()["lang_generation"]
                for bad,reason in [("1","downgrade"),("2-expired","expired"),("2-bad","integrity")]:
                    fetch(bad)
                    if bad=="2-bad":
                        market_action("安装或更新")
                        wait(lambda: not state()["market_busy"])
                    assert reason in state()["market_status"],state()
                    assert state()["lang_generation"]==before
                    assert shot(bad)["revision"]==rev
                click("回滚")
                wait(lambda: apg() and state()["lang_generation"]!=before)
                assert shot("rollback")["revision"]==rev
                assert color("rollback")==color("dirty")
                click("停用")
                wait(lambda: state()["lang_active"]=="plain")
                assert shot("revoked")["revision"]==rev
                stop()
                proc=start()
                wait(ready,20)
                assert shot("restart")["source"]=="plain"
                click("语言包市场")
                click("启用")
                wait(apg)
                shot("restored")
                click("卸载")
                wait(lambda: state()["lang_active"]=="plain")
                shot("uninstalled")
                server.shutdown()
                server.server_close()
                market_action("刷新签名市场")
                wait(lambda: not state()["market_busy"])
                assert state()["market_status"] and "可用包" not in state()["market_status"]
                shot("offline")
                click("选择语言")
                click("Python")
                wait(apg)
                assert shot("manual")["plugin_id"]=="auto.lang.python"
                stop()
                proc=start()
                wait(apg,20)
                assert shot("session")["plugin_id"]=="auto.lang.python"
            except Exception:
                with contextlib.suppress(Exception):
                    shot("failure")
                raise
            finally:
                stop()
                (out/"events.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prepare",type=Path)
    p.add_argument("--parser",type=Path)
    p.add_argument("--ape",type=Path)
    p.add_argument("--grammars",type=Path)
    p.add_argument("--port",type=int,default=28391)
    p.add_argument("--binary",type=Path)
    p.add_argument("--fixtures",type=Path)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    if a.prepare and not (a.ape and a.parser and a.grammars):
        p.error("--prepare requires --ape, --parser and --grammars")
    if not a.prepare and not (a.binary and a.fixtures and a.out):
        p.error("supply --binary, --fixtures and --out")
    for name in ("binary","ape","parser","grammars","out","fixtures","prepare"):
        path = getattr(a,name)
        if path: setattr(a,name,path.resolve())
    t=time.perf_counter()
    (prepare if a.prepare else run)(a)
    print(f"{time.perf_counter()-t:.6f}s")
