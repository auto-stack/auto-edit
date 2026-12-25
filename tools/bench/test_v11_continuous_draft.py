#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V-11 continuous-typing draft progression & hard-kill recovery probe (PLAN-037 T-05)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import m6_responsiveness as mr  # noqa: E402


def _find_draft_files(state_dir: Path) -> list[Path]:
    if not state_dir.exists():
        return []
    return sorted(p for p in state_dir.rglob("*") if p.is_file())


def _launch(auto_bin: str, ui_bin: str, ape_bin: str, project_dir: Path, appdata: Path, localapp: Path, port: int, log_path: Path):
    env = os.environ.copy()
    env["APPDATA"] = str(appdata)
    env["LOCALAPPDATA"] = str(localapp)
    env["AUTO_UI_TOOL_BIN"] = ui_bin
    env["AUTO_APE_BIN"] = ape_bin
    env["AUTOUI_MCP_PORT"] = str(port)
    env["AUTOUI_TEST_FIXTURES"] = "1"
    env.pop("AUTO_EDIT_STATE_DIR", None)
    env.pop("AUTO_APE_ROOT", None)
    cache = os.environ.get("AUTO_AV_CACHE_DIR", "")
    if cache:
        env["AUTO_AV_CACHE_DIR"] = cache
    logf = open(log_path, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        [auto_bin, "run", "-r", "av", str(project_dir)],
        cwd=str(project_dir), env=env, stdout=logf, stderr=subprocess.STDOUT,
    )
    return proc, logf


def main() -> int:
    auto_bin = os.environ["AUTO_BIN"]
    ui_bin = os.environ["AUTO_UI_TOOL_BIN"]
    ape_bin = os.environ["AUTO_APE_BIN"]
    project_dir = mr.ROOT / "specs" / "auto-edit"
    orig_body = b"initial line for v11 continuous draft test\n"

    with tempfile.TemporaryDirectory(prefix="m6-037-v11-", ignore_cleanup_errors=True) as td:
        td_p = Path(td)
        fx = td_p / "v11_doc.txt"
        fx.write_bytes(orig_body)
        appdata = td_p / "appdata"
        localapp = td_p / "localapp"
        appdata.mkdir()
        localapp.mkdir()
        sess = {
            "ws_dir": os.path.normpath(str(project_dir.resolve())),
            "open_count": 1,
            "active": 0,
            "tabs": [{"path": str(fx.resolve()), "title": fx.name, "cline": 1, "ccol": 1}],
            "recents": [],
        }
        (appdata / "auto-edit-session.json").write_text(json.dumps(sess, ensure_ascii=False), encoding="utf-8")

        port1 = mr._pick_free_port()
        url1 = f"http://127.0.0.1:{port1}/mcp"
        p1, lf1 = _launch(auto_bin, ui_bin, ape_bin, project_dir, appdata, localapp, port1, td_p / "run1.log")
        draft_progressed = False
        first_draft_snapshot = None
        last_draft_snapshot = None
        typed = 0
        try:
            st0 = mr._wait_ready_and_loaded(url1, fx.name, timeout=90.0)
            active_key = str(st0.get("active_key") or "tab-1")
            time.sleep(1.5)
            # Continuous typing every 350ms for ~7.5s (~20 keystrokes, spanning multiple 800ms DraftTicks!)
            t_start = time.monotonic()
            state_dir = localapp / "auto-edit-state"
            while time.monotonic() - t_start < 7.5:
                ch = chr(ord("a") + (typed % 26))
                mr._mcp_call(
                    url1, "autoui_code_editor_input",
                    {"key": active_key, "op": "key", "code": ch, "text": ch, "focus": True, "include_text": False},
                    timeout=10.0,
                )
                # Bare Control press flushes external_dirty -> SrcChanged on the widget (same as type_probe).
                try:
                    mr._mcp_call(url1, "autoui_keyboard", {"key": "Control", "modifiers": []}, timeout=5.0)
                except Exception:
                    pass
                typed += 1
                # Query draft_tick/edits and draft files written in-flight WITHOUT stopping typing
                st_cur = mr._mcp_state_int(url1, ["edits", "draft_tick"])
                files = _find_draft_files(state_dir)
                snap = [(p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in files] if files else []
                print(
                    f"  [i={typed:02d} t={time.monotonic()-t_start:4.2f}s] edits={st_cur.get('edits')} draft_tick={st_cur.get('draft_tick')} files={[x[0] for x in snap]}",
                    flush=True,
                )
                if snap:
                    if first_draft_snapshot is None:
                        first_draft_snapshot = snap
                    last_draft_snapshot = snap
                    if snap != first_draft_snapshot:
                        draft_progressed = True
                time.sleep(0.35)
            # Hard kill immediately while dirty & continuously typing (NO graceful quit!)
            mr._kill_proc_tree(p1)
        finally:
            mr._kill_proc_tree(p1)
            lf1.close()

        disk_unchanged = fx.read_bytes() == orig_body
        print(f"V11_RUN1: typed={typed} first_draft={first_draft_snapshot} last_draft={last_draft_snapshot} progressed={draft_progressed} disk_unchanged={disk_unchanged}", flush=True)

        # Restart with same APPDATA/LOCALAPPDATA and verify draft recovery!
        port2 = mr._pick_free_port()
        url2 = f"http://127.0.0.1:{port2}/mcp"
        p2, lf2 = _launch(auto_bin, ui_bin, ape_bin, project_dir, appdata, localapp, port2, td_p / "run2.log")
        recovered_text = ""
        draft_restored_log = False
        try:
            st2 = mr._wait_ready_and_loaded(url2, fx.name, timeout=90.0)
            active_key2 = str(st2.get("active_key") or "tab-1")
            deadline = time.monotonic() + 45.0
            while time.monotonic() < deadline:
                try:
                    raw_c = mr._mcp_call(url2, "autoui_state", {"fields": ["console"]}, timeout=10.0)
                    if "draft: restored" in raw_c:
                        draft_restored_log = True
                        break
                except Exception:
                    pass
                time.sleep(0.4)
            time.sleep(0.5)
            probe_raw = mr._mcp_call(
                url2, "autoui_code_editor_input",
                {"key": active_key2, "op": "probe", "include_text": True},
                timeout=10.0,
            )
            recovered_text = str(json.loads(probe_raw).get("text") or "")
        finally:
            mr._kill_proc_tree(p2)
            lf2.close()
            time.sleep(0.4)

        has_recovered_edits = recovered_text != orig_body.decode("utf-8") and len(recovered_text) > len(orig_body)
        print(f"V11_RUN2: draft_restored_log={draft_restored_log} recovered_len={len(recovered_text)} orig_len={len(orig_body)} recovered_edits={has_recovered_edits} prefix={recovered_text[:60]!r}", flush=True)
        ok = (first_draft_snapshot is not None) and draft_progressed and disk_unchanged and has_recovered_edits
        print(f"V11_RESULT: {'PASS' if ok else 'FAIL'} (progressed_while_typing={draft_progressed})")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
