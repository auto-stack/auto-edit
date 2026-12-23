"""PLAN-030 Real Windows AutoEdit Desktop MCP E2E for APE Wave VI-A1 Diff:
  1. Pack & install `autoedit.diff-filters` (diff.filter/v1) and
     `autoedit.diff-json-toml` (diff.provider/v1) into an isolated AUTO_APE_ROOT.
  2. Verify `DiffApeCatalogRefresh` discovers 1 provider + 1 filter.
  3. JSON key-order-insensitive semantic diff: reordered keys + 1 real change
     -> 1 hunk (+1/-1), toggle native -> >1 changes, toggle back -> 1 hunk;
     `DiffEditJumpB` -> opens b.json at original line 3 -> edit + `ActSave`
     -> `DiffSaveHook` automatically re-opens semantic diff with updated counts.
  4. TOML key-order-insensitive semantic diff: reordered sections + comments
     + 1 value change -> 1 hunk (+1/-1).
  5. `.at` file with `diff.filter/v1`: unimportant comment/ws hunk + important
     code hunk -> toggle `DiffToggleHideUnimportant` hides unimportant hunk
     and `DiffNext` skips it.
  6. Invalid JSON -> automatic fallback to native text diff with visible
     `provider_diagnostic` notice (never silent).
  7. `DiffClose` clears all APE diff state cleanly.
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
    proc = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=30)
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
            "AUTO_UI_ENGINE": os.environ.get("AUTO_UI_ENGINE", "ace"),
            "AUTOUI_MCP_PORT": str(port),
            "AUTOUI_TEST_FIXTURES": "1",
        }
        env.pop("AUTO_OPEN_PATH", None)
        env.pop("AUTO_DIFF_A", None)
        env.pop("AUTO_DIFF_B", None)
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
        try:
            win.until(lambda: win.state("lang_active"), lambda v: v != "", "mcp ready", timeout=180.0)
        except Exception:
            win.stop()
            raise
        return win

    def call(self, name, *, io_timeout=6.0, **args):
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

    def until(self, observe, predicate, label, timeout=20.0):
        start = time.monotonic()
        last = None
        while time.monotonic() - start < timeout:
            if self.proc.poll() is not None:
                log_tail = ""
                try:
                    log_tail = (self.root / "window.log").read_text(encoding="utf-8", errors="replace")[-1500:]
                except OSError:
                    pass
                raise RuntimeError(f"window exited early (code={self.proc.returncode}):\n{log_tail}")
            try:
                last = observe()
                if predicate(last):
                    print(f"  PASS  {label} ({time.monotonic() - start:.3f}s)", flush=True)
                    return last
            except (OSError, KeyError, ValueError, RuntimeError) as err:
                last = str(err)
            time.sleep(0.08)
        raise AssertionError(f"TIMEOUT {label}: last={last!r}")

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
        res = self.call(
            "autoui_fixture",
            io_timeout=10.0,
            schema_version=1,
            state=state if state else {"diff_provider_id": "auto"},
            trigger={"widget": "App", "event": event_name},
        )
        return res

    def stop(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=4)
        except Exception:
            self.proc.kill()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--auto", required=True)
    parser.add_argument("--ui", required=True)
    parser.add_argument("--ape", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--work-dir", required=True)
    ns = parser.parse_args()

    auto_bin = Path(ns.auto)
    ui_bin = Path(ns.ui)
    ape_bin = Path(ns.ape)
    project = Path(ns.project)
    work = Path(ns.work_dir)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    store = work / "ape-store"
    store.mkdir(parents=True, exist_ok=True)

    # 1. Pack & install both first-party plugins into isolated AUTO_APE_ROOT
    filters_dir = project / "plugins" / "diff-filters"
    prov_dir = project / "plugins" / "diff-json-toml"
    filters_pkg = work / "autoedit.diff-filters-1.0.0.apepkg"
    prov_pkg = work / "autoedit.diff-json-toml-1.0.0.apepkg"

    run_cmd([ape_bin, "pack-pkg", filters_dir / "pac.at", filters_dir, filters_pkg])
    run_cmd([ape_bin, "pack-pkg", prov_dir / "pac.at", prov_dir, prov_pkg])
    run_cmd([ape_bin, "--host", "autoedit", "install", store, filters_pkg])
    run_cmd([ape_bin, "--host", "autoedit", "install", store, prov_pkg])

    # Prepare fixture files
    fix = work / "fixtures"
    fix.mkdir(parents=True, exist_ok=True)

    a_json = fix / "a.json"
    b_json = fix / "b.json"
    a_json.write_text('{\n  "z": 1,\n  "a": 10,\n  "m": 20\n}\n', encoding="utf-8")
    b_json.write_text('{\n  "a": 10,\n  "m": 30,\n  "z": 1\n}\n', encoding="utf-8")

    a_toml = fix / "a.toml"
    b_toml = fix / "b.toml"
    a_toml.write_text(
        '[server]\n# left comment\nhost = "127.0.0.1"\nport = 8080\n\n[database]\nname = "app"\n',
        encoding="utf-8",
    )
    b_toml.write_text(
        '[database]\nname = "app"\n\n[server]\n# right comment\nport   = 9090\nhost = "127.0.0.1"\n',
        encoding="utf-8",
    )

    a_at = fix / "a.at"
    b_at = fix / "b.at"
    common_mid = "\n".join(f"let keep_{i} int = {i}" for i in range(10))
    a_at.write_text(f"// old comment\n{common_mid}\nlet target int = 1\n", encoding="utf-8")
    b_at.write_text(f"// new comment\n{common_mid}\nlet target int = 2\n", encoding="utf-8")

    broken_json = fix / "broken.json"
    ok_json = fix / "ok.json"
    broken_json.write_text('{"a": ', encoding="utf-8")
    ok_json.write_text('{"a": 1}', encoding="utf-8")

    win = Window.launch(auto_bin, ui_bin, project, work / "win", store)
    try:
        # Check 1: Catalog discovery
        win.dispatch("DiffApeCatalogRefresh")
        win.until(lambda: win.state("diff_catalog_providers"), lambda v: v == 1, "catalog providers == 1")
        assert win.state("diff_catalog_filters") == 1, win.state("diff_catalog_filters")

        # Check 2: JSON key-order-insensitive semantic diff + toggle + original-line edit-loop
        win.dispatch("DiffCompute", {
            "diff_a": str(a_json).replace("\\", "/"),
            "diff_b": str(b_json).replace("\\", "/"),
            "diff_provider_id": "auto",
            "diff_filter_id": "auto",
            "diff_hide_unimportant": False,
        })
        win.until(lambda: win.state("diff_open"), lambda v: v is True, "json diff opened")
        assert win.state("diff_active_provider") == "autoedit.diff-json-toml", win.state("diff_active_provider")
        assert win.state("diff_ape_degraded") is False, win.state("diff_ape_notice")
        assert win.state("diff_adds") == 1 and win.state("diff_dels") == 1, (
            win.state("diff_adds"), win.state("diff_dels")
        )
        assert win.state("diff_hunk_count") == 1, win.state("diff_hunk_count")

        # Toggle to native text diff -> reordered keys show more diffs
        win.dispatch("DiffToggleProvider")
        win.until(lambda: win.state("diff_provider_native"), lambda v: v is True, "toggled to native text")
        assert win.state("diff_active_provider") == ""
        assert win.state("diff_adds") > 1 or win.state("diff_dels") > 1

        # Toggle back to semantic diff -> back to 1 hunk
        win.dispatch("DiffToggleProvider")
        win.until(lambda: win.state("diff_provider_native"), lambda v: v is False, "toggled back to semantic")
        assert win.state("diff_active_provider") == "autoedit.diff-json-toml"
        assert win.state("diff_adds") == 1 and win.state("diff_dels") == 1

        # Jump to B side -> opens b.json at original line 3 ("m": 30)
        win.dispatch("DiffEditJumpB")
        win.until(lambda: win.state("diff_open"), lambda v: v is False, "edit jump hid diff view")
        win.until(lambda: win.state("diff_edit_pend"), lambda v: v is False, "b.json loaded and cursor placed")
        assert win.state("line") == 3, f"expected original line 3 in b.json, got {win.state('line')}"

        # Modify b.json back to "m": 20 via ReplaceAllRequest + ActSave -> DiffSaveHook auto-reopens diff with 0 diffs!
        win.dispatch("FindReplaceInput", {"find_effective": "30", "find_replacement": "20"})
        win.dispatch("ReplaceAllRequest")
        win.dispatch("ActSave")
        win.until(lambda: win.state("diff_open"), lambda v: v is True, "DiffSaveHook auto-reopened diff")
        assert win.state("diff_active_provider") == "autoedit.diff-json-toml"
        assert win.state("diff_adds") == 0 and win.state("diff_dels") == 0, (
            "after editing m=20, key-order-insensitive JSON diff should have 0 changes",
            win.state("diff_adds"), win.state("diff_dels"),
        )

        # Check 3: TOML semantic diff
        win.dispatch("DiffCompute", {
            "diff_a": str(a_toml).replace("\\", "/"),
            "diff_b": str(b_toml).replace("\\", "/"),
            "diff_provider_id": "auto",
            "diff_filter_id": "auto",
            "diff_hide_unimportant": False,
        })
        win.until(lambda: win.state("diff_title_a"), lambda v: v == "a.toml", "toml semantic diff opened")
        assert win.state("diff_active_provider") == "autoedit.diff-json-toml", win.state("diff_active_provider")
        assert win.state("diff_ape_degraded") is False
        assert win.state("diff_adds") == 1 and win.state("diff_dels") == 1

        # Check 4: `.at` file with `diff.filter/v1` + hide unimportant + F7 skip
        win.dispatch("DiffCompute", {
            "diff_a": str(a_at).replace("\\", "/"),
            "diff_b": str(b_at).replace("\\", "/"),
            "diff_provider_id": "auto",
            "diff_filter_id": "auto",
            "diff_hide_unimportant": False,
        })
        win.until(lambda: win.state("diff_title_a"), lambda v: v == "a.at", ".at filter diff opened")
        assert win.state("diff_active_filter") == "autoedit.diff-filters", win.state("diff_active_filter")
        assert win.state("diff_hunk_count") == 2, win.state("diff_hunk_count")
        assert win.state("diff_unimportant_hunks") == 1, win.state("diff_unimportant_hunks")
        assert win.state("diff_important_adds") == 1 and win.state("diff_important_dels") == 1
        rows_before = win.state("diff_rows_count")

        win.dispatch("DiffToggleHideUnimportant")
        win.until(lambda: win.state("diff_hide_unimportant"), lambda v: v is True, "hide unimportant enabled")
        rows_after = win.state("diff_rows_count")
        assert rows_after < rows_before, (rows_before, rows_after)
        assert win.state("diff_hunk_idx") == 1, f"expected initial hunk_idx=1 skipping unimportant hunk 0, got {win.state('diff_hunk_idx')}"
        win.dispatch("DiffNext")
        assert win.state("diff_hunk_idx") == 1, "DiffNext should skip unimportant hunk 0 and wrap to 1"

        # Check 5: Invalid JSON automatic fallback (never silent)
        win.dispatch("DiffCompute", {
            "diff_a": str(broken_json).replace("\\", "/"),
            "diff_b": str(ok_json).replace("\\", "/"),
            "diff_provider_id": "auto",
            "diff_filter_id": "auto",
            "diff_hide_unimportant": False,
        })
        win.until(lambda: win.state("diff_title_a"), lambda v: v == "broken.json", "invalid json diff opened")
        win.until(lambda: win.state("diff_ape_degraded"), lambda v: v is True, "invalid json fallback triggered")
        assert win.state("diff_active_provider") == ""
        assert "provider_diagnostic" in str(win.state("diff_ape_notice")), win.state("diff_ape_notice")
        assert win.state("diff_err") == ""

        # Check 6: Clean close
        win.dispatch("DiffClose")
        win.until(lambda: win.state("diff_open"), lambda v: v is False, "diff closed cleanly")
        assert win.state("diff_active_provider") == ""
        assert win.state("diff_ape_notice") == ""
        print("ALL PLAN-030 E2E CHECKS PASSED", flush=True)
    finally:
        win.stop()


if __name__ == "__main__":
    main()
