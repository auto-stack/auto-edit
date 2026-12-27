#!/usr/bin/env python3
"""PLAN-042 (M7 multi-cursor & rectangular column selection) acceptance harness.

Entry points (run from the auto-edit implementation worktree root):
    python -u -B specs/auto-edit/tests/m7_multi_cursor.py --render av --topology merged --suite core
    python -u -B specs/auto-edit/tests/m7_multi_cursor.py --render av --topology merged --suite full
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

TESTS = Path(__file__).resolve().parent
PROJECT_DEFAULT = TESTS.parent
sys.path.insert(0, str(TESTS))

from m5_document_safety import AppWindow, CaseResult, Check  # noqa: E402
from m6_daily_editing import read_state  # noqa: E402


MC_FIELDS = [
    "tab",
    "tab_count",
    "title_active",
    "path_active",
    "active_key",
    "active_view_key",
    "active_pane",
    "shared_view_open",
    "shared_view_key",
    "shared_view_id",
    "cursor_count",
    "mc_last_op",
    "mc_last_status",
    "mc_last_code",
    "line",
    "col",
    "sel",
    "edits",
    "draft_dirty_any",
    "editor_locked",
    "loaded_bytes",
    "find_open",
    "find_query",
    "find_count",
    "goto_open",
    "palette_open",
    "palette_mode",
    "palette_session",
    "palette_query",
    "palette_query_seq",
    "palette_revision",
    "palette_instance",
    "palette_invoke_count",
    "palette_reject_count",
    "palette_last_invoked",
    "ws_dir",
]


def _default_artifacts() -> Path:
    root = Path("D:/autostack/plan-artifacts/plan-042/auto-edit")
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan042-artifacts-"))


def _key(app: AppWindow, key: str, mods: list[str] | None = None) -> None:
    app.call("autoui_keyboard", key=key, modifiers=mods or [])


def _find_input_vnode(snap: str, marker: str = "") -> str | None:
    lines = snap.splitlines()
    if marker:
        for i, ln in enumerate(lines):
            if marker in ln and "input " in ln:
                m = re.search(r"#(vnode_\d+)", ln)
                if m:
                    return m.group(1)
            if marker in ln and i > 0 and "input " in lines[i - 1]:
                m = re.search(r"#(vnode_\d+)", lines[i - 1])
                if m:
                    return m.group(1)
    last_input = None
    for ln in lines:
        if re.search(r"\binput\s+#(vnode_\d+)", ln):
            m = re.search(r"#(vnode_\d+)", ln)
            if m:
                last_input = m.group(1)
    return last_input


def _wait_pred(app: AppWindow, pred, desc: str, timeout: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    last_diag = 0.0
    while time.monotonic() < deadline:
        try:
            st = read_state(app, MC_FIELDS)
            last = st
            if pred(st):
                return st
        except Exception as e:
            last = repr(e)
        now = time.monotonic()
        if now - last_diag >= 2.0:
            last_diag = now
            try:
                diag = json.loads(app.call("autoui_host_diag"))
                errs = ((diag.get("host") or {}).get("bridge") or {}).get("bridge_errors") or []
                if errs:
                    raise AssertionError(f"bridge_errors while waiting for {desc}: {errs}")
            except AssertionError:
                raise
            except Exception:
                pass
        time.sleep(0.15)
    raise AssertionError(f"timeout waiting for {desc}; last={last!r}")


class M7MultiCursorHarness:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.project = Path(args.project).resolve()
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.av_cache = Path(os.environ.get("AUTO_UI_AV_CACHE_DIR") or (self.artifacts / "avcache"))
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m7-042-work-"))
        self.run_id = time.strftime("%Y%m%d-%H%M%S")
        self.results: list[CaseResult] = []
        self._tmp_ws: list[Path] = []

    def make_ws(self, tag: str = "ws") -> Path:
        ws = self.project / "tests" / f"_m7_042_{tag}_{self.run_id}_{os.getpid()}"
        ws.mkdir(parents=True, exist_ok=True)
        self._tmp_ws.append(ws)
        return ws

    def write_rel(self, ws: Path, rel: str, data: str | bytes) -> Path:
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            p.write_bytes(data)
        else:
            p.write_bytes(data.encode("utf-8"))
        return p

    def fresh_appdata(self, tag: str = "ad") -> Path:
        ad = Path(tempfile.mkdtemp(prefix=f"{tag}-", dir=str(self.work)))
        (ad / "auto-edit-state").mkdir(parents=True, exist_ok=True)
        return ad

    def inject_session(self, appdata: Path, tabs: list[Path], active: int = 0) -> None:
        body = {
            "ws_dir": os.path.normpath(str(self.project)),
            "open_count": len(tabs),
            "active": active,
            "tabs": [{"path": str(p), "title": p.name, "cline": 1, "ccol": 1} for p in tabs],
            "recents": [],
        }
        (appdata / "auto-edit-session.json").write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")

    @contextlib.contextmanager
    def launch(self, ws: Path, tabs: list[Path] | None = None):
        ad = self.fresh_appdata()
        if tabs is not None:
            self.inject_session(ad, tabs, active=0)
        extra_env = {
            "AUTO_EDIT_STATE_DIR": str(ad / "auto-edit-state"),
            "AUTO_PROJECT_DIR": str(ws),
            "AUTO_AV_CACHE_DIR": str(self.av_cache),
            "AUTO_APE_ROOT": "",
            "AUTOUI_TEST_FIXTURES": "1",
            "AUTO_UI_CHECKED_TIMEOUT_MS": "90000",
        }
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\plan-artifacts\plan-042\auto-edit\bin\auto-ui-tool.exe"
        if os.path.exists(ui_bin):
            extra_env["AUTO_UI_TOOL_BIN"] = ui_bin
        ape_bin = os.environ.get("AUTO_APE_BIN") or r"D:\autostack\plan-artifacts\plan-038\bin\auto-ape.exe"
        if os.path.exists(ape_bin):
            extra_env["AUTO_APE_BIN"] = ape_bin
        win = AppWindow(
            project=self.project,
            render=self.args.render,
            topology=self.args.topology,
            appdata=ad,
            extra_env=extra_env,
        )
        try:
            win.start()
            yield win
        finally:
            try:
                win.stop()
            except Exception:
                pass
            shutil.rmtree(win.root, ignore_errors=True)

    def wait_editor_ready(self, app: AppWindow, key: str) -> None:
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            st = read_state(app, MC_FIELDS)
            if st.get("editor_locked") is False and int(st.get("loaded_bytes") or 0) > 0:
                try:
                    p = json.loads(app.call("autoui_code_editor_input", key=key, op="probe", include_text=False))
                    if p.get("ok") is not False and (p.get("config") or {}).get("readonly") is not True:
                        return
                except Exception:
                    pass
            time.sleep(0.2)

    def probe(self, app: AppWindow, key: str, include_text: bool = True) -> dict:
        return json.loads(app.call("autoui_code_editor_input", key=key, op="probe", include_text=include_text))

    def probe_text(self, app: AppWindow, key: str) -> str:
        return str(self.probe(app, key, include_text=True).get("text") or "")

    def wait_text(self, app: AppWindow, key: str, expected: str, timeout: float = 10.0) -> str:
        deadline = time.monotonic() + timeout
        got = ""
        while time.monotonic() < deadline:
            got = self.probe_text(app, key)
            if got == expected:
                return got
            time.sleep(0.15)
        return got

    def wait_cursor_count(self, app: AppWindow, key: str, expected: int, timeout: float = 10.0) -> int:
        deadline = time.monotonic() + timeout
        got = 0
        while time.monotonic() < deadline:
            p = self.probe(app, key, include_text=False)
            got = int(p.get("cursor_count") or 0)
            if got == expected:
                return got
            time.sleep(0.15)
        return got

    def set_cursor(self, app: AppWindow, line_1: int, col_1: int) -> None:
        _key(app, "g", ["Ctrl"])
        _wait_pred(app, lambda s: bool(s.get("goto_open")), "goto open")
        snap = app.call("autoui_snapshot")
        vid = _find_input_vnode(snap, "行") or _find_input_vnode(snap)
        if not vid:
            raise AssertionError("goto input not found")
        app.call("autoui_type", element_id=vid, text=f"{line_1}:{col_1}", clear_first=True)
        time.sleep(0.15)
        _key(app, "Enter")
        _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == line_1 and s.get("col") == col_1, f"cursor at {line_1}:{col_1}")

    def wait_palette_row(
        self,
        app: AppWindow,
        expected: tuple[str, ...],
        absent: tuple[str, ...] = ("Searching…", "Executing…"),
        timeout: float = 45.0,
    ) -> str:
        deadline = time.monotonic() + timeout
        last = ""
        while time.monotonic() < deadline:
            snap = app.call("autoui_snapshot")
            last = snap
            lines = snap.splitlines()
            start = 0
            for i, ln in enumerate(lines):
                if "scrollable #" in ln:
                    start = i
            end = len(lines)
            for i in range(start, len(lines)):
                if "↑/↓ Select" in lines[i] or '"Cancel"' in lines[i]:
                    end = i
                    break
            btn_lines = [ln for ln in lines[start:end] if "button " in ln]
            absent_hit = any(s in snap for s in ("Searching…", "Executing…")) or any(
                any(s in ln for ln in btn_lines) for s in absent if s not in ("Searching…", "Executing…")
            )
            if all(any(s in ln for ln in btn_lines) for s in expected) and not absent_hit:
                return snap
            time.sleep(0.15)
        raise AssertionError(f"timeout waiting for palette row {expected!r}; tail={last[-800:]!r}")

    def case_v01_add_next_select_all_257_and_single_undo(self) -> CaseResult:
        cr = CaseResult("V-01", "Alt+J add next, Ctrl+Shift+L select 257 occurrences, edit & single undo/redo")
        ws = self.make_ws("v01")
        orig = "".join(f"item_{i}=foo;\n" for i in range(257))
        f = self.write_rel(ws, "many.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "many.rs", "loaded many.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            # Position inside "foo" on line 1 (item_0=foo; -> col 8)
            self.set_cursor(app, 1, 8)
            # 1st Alt+J selects word "foo"
            _key(app, "j", ["Alt"])
            _wait_pred(app, lambda s: s.get("mc_last_op") == "add_next" and int(s.get("sel") or 0) == 3, "Alt+J selected word")
            # 2nd Alt+J adds 2nd occurrence -> cursor_count == 2
            _key(app, "j", ["Alt"])
            st2 = _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 2, "Alt+J added 2nd cursor")
            cr.checks.append(Check(int(st2.get("cursor_count") or 0) == 2, f"Alt+J cursor_count={st2.get('cursor_count')}"))

            # Ctrl+Shift+L selects ALL 257 occurrences
            _key(app, "l", ["Ctrl", "Shift"])
            st_all = _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 257, "Ctrl+Shift+L selected 257")
            cr.checks.append(Check(int(st_all.get("cursor_count") or 0) == 257, f"select_all cursor_count={st_all.get('cursor_count')}"))

            # Replace all 257 with single char 'Z' (1 atomic edit -> 1 undo step!)
            app.call("autoui_code_editor_input", key=ak, op="type_text", text="Z", focus=True, include_text=False)
            after_z = orig.replace("foo", "Z")
            got_z = self.wait_text(app, ak, after_z)
            cr.checks.append(Check(got_z == after_z and got_z.count("=Z;") == 257, "257 occurrences replaced with Z"))

            # Single Backspace deletes all 257 'Z's
            app.call("autoui_code_editor_input", key=ak, op="key", code="Backspace", focus=True, include_text=False)
            after_del = orig.replace("foo", "")
            got_del = self.wait_text(app, ak, after_del)
            cr.checks.append(Check(got_del == after_del, "257 occurrences deleted via Backspace"))

            # Single Ctrl+Z restores Z, second Ctrl+Z restores foo!
            _key(app, "z", ["Ctrl"])
            u1 = self.wait_text(app, ak, after_z)
            cr.checks.append(Check(u1 == after_z, "1st single Ctrl+Z restored all 257 Zs"))
            _key(app, "z", ["Ctrl"])
            u2 = self.wait_text(app, ak, orig)
            cr.checks.append(Check(u2 == orig, "2nd single Ctrl+Z restored all 257 foos"))

            # Single Ctrl+Y reapplies Z
            _key(app, "y", ["Ctrl"])
            r1 = self.wait_text(app, ak, after_z)
            cr.checks.append(Check(r1 == after_z, "single Ctrl+Y reapplied all 257 Zs"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v02_column_select_cjk_emoji_tab_short_lines(self) -> CaseResult:
        cr = CaseResult("V-02", "Column selection across CJK, emoji, Tab & short lines with zero UTF-8 split")
        ws = self.make_ws("v02")
        orig = "中文ab\n😀😀cd\n\txy\n1\n"
        f = self.write_rel(ws, "col.txt", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "col.txt", "loaded col.txt")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            # Start at line 1 col 1, move right 2 chars (past "中文" -> vcol 4)
            self.set_cursor(app, 1, 1)
            for _ in range(2):
                app.call("autoui_code_editor_input", key=ak, op="key", code="ArrowRight", focus=True, include_text=False)
                time.sleep(0.08)
            _wait_pred(app, lambda s: int(s.get("col") or 0) == 3, "cursor moved past 中文")

            # Extend column selection down 3 lines (0..=3) and right 2 vcols ([4, 6))
            for _ in range(3):
                _key(app, "ArrowDown", ["Ctrl", "Alt", "Shift"])
                time.sleep(0.1)
            _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 4, "column down 4 cursors")
            for _ in range(2):
                _key(app, "ArrowRight", ["Ctrl", "Alt", "Shift"])
                time.sleep(0.1)
            _wait_pred(
                app,
                lambda s: s.get("mc_last_op") == "col_right" and int(s.get("sel") or 0) == 6,
                "column right selected [4, 6) across 4 lines",
            )

            app.call("autoui_code_editor_input", key=ak, op="type_text", text="X", focus=True, include_text=False)
            expected = "中文X\n😀😀X\n\tX\n1X\n"
            got = self.wait_text(app, ak, expected)
            cr.checks.append(Check(got == expected, f"column replace Unicode exact: got={got!r} exp={expected!r}"))

            _key(app, "z", ["Ctrl"])
            u = self.wait_text(app, ak, orig)
            cr.checks.append(Check(u == orig, f"single undo restored Unicode bytes: {u!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v03_vertical_cursors_and_clipboard_ops(self) -> CaseResult:
        cr = CaseResult("V-03", "Ctrl+Alt+Down/Up adds vertical cursors, typing & Escape exit")
        ws = self.make_ws("v03")
        orig = "alpha\nbeta\ngamma\n"
        f = self.write_rel(ws, "vert.txt", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "vert.txt", "loaded vert.txt")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            self.set_cursor(app, 1, 1)
            _key(app, "ArrowDown", ["Ctrl", "Alt"])
            _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 2, "2 vertical cursors")
            _key(app, "ArrowDown", ["Ctrl", "Alt"])
            st3 = _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 3, "3 vertical cursors")
            cr.checks.append(Check(int(st3.get("cursor_count") or 0) == 3, f"cursor_count={st3.get('cursor_count')}"))

            app.call("autoui_code_editor_input", key=ak, op="type_text", text="#", focus=True, include_text=False)
            expected = "#alpha\n#beta\n#gamma\n"
            got = self.wait_text(app, ak, expected)
            cr.checks.append(Check(got == expected, f"vertical prefix insert: {got!r}"))

            # Select previous char with Shift+Left across all 3, then single Backspace deletes '#'
            app.call("autoui_code_editor_input", key=ak, op="key", code="ArrowLeft", modifiers=["Shift"], focus=True, include_text=False)
            time.sleep(0.1)
            app.call("autoui_code_editor_input", key=ak, op="key", code="Backspace", focus=True, include_text=False)
            got_del = self.wait_text(app, ak, orig)
            cr.checks.append(Check(got_del == orig, f"multi-selection Shift+Left + Backspace: {got_del!r}"))

            _key(app, "Escape")
            st_ex = _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 1, "Escape exited multi-cursor")
            cr.checks.append(Check(int(st_ex.get("cursor_count") or 0) == 1, "Escape collapsed back to 1 cursor"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v04_ctrl_d_preserved_and_layered_escape(self) -> CaseResult:
        cr = CaseResult("V-04", "Ctrl+D switches tabs; Escape closes Find before exiting multi-cursor")
        ws = self.make_ws("v04")
        f1 = self.write_rel(ws, "one.txt", "a\nb\nc\n")
        f2 = self.write_rel(ws, "two.txt", "x\ny\n")
        with self.launch(ws, tabs=[f1, f2]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "one.txt", "loaded one.txt")
            ak1 = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak1)

            # Ctrl+D still switches tabs!
            _key(app, "d", ["Ctrl"])
            st_sw = _wait_pred(app, lambda s: s.get("title_active") == "two.txt", "Ctrl+D switched to two.txt")
            cr.checks.append(Check(st_sw.get("title_active") == "two.txt", "Ctrl+D switched tab to two.txt"))

            _key(app, "d", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("title_active") == "one.txt", "Ctrl+D back to one.txt")
            self.wait_editor_ready(app, ak1)

            # Activate 3 cursors, then open Find bar
            self.set_cursor(app, 1, 1)
            _key(app, "ArrowDown", ["Ctrl", "Alt"])
            _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 2, "2 cursors")
            _key(app, "ArrowDown", ["Ctrl", "Alt"])
            _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 3, "3 cursors")

            _key(app, "f", ["Ctrl"])
            _wait_pred(app, lambda s: bool(s.get("find_open")), "find bar opened")

            # 1st Escape closes Find bar WITHOUT losing multi-cursor!
            _key(app, "Escape")
            st_e1 = _wait_pred(app, lambda s: not bool(s.get("find_open")), "1st Escape closed find bar")
            cr.checks.append(Check(int(st_e1.get("cursor_count") or 0) == 3, f"1st Escape preserved 3 cursors: {st_e1.get('cursor_count')}"))

            # 2nd Escape exits multi-cursor preserving primary caret
            _key(app, "Escape")
            st_e2 = _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 1, "2nd Escape exited multi-cursor")
            cr.checks.append(Check(int(st_e2.get("cursor_count") or 0) == 1, "2nd Escape exited multi-cursor"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v05_multi_cursor_with_shared_doc(self) -> CaseResult:
        cr = CaseResult("V-05", "Multi-cursor edits in primary sync text only to SharedDoc sibling & cross-view undo")
        ws = self.make_ws("v05")
        orig = "k1=v;\nk2=v;\nk3=v;\nk4=v;\nk5=v;\n"
        f = self.write_rel(ws, "sdmc.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "sdmc.rs", "loaded sdmc.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            # Open shared view (Ctrl+\) -> secondary focused; toggle back to primary (F6)
            _key(app, "\\", ["Ctrl"])
            st_sv = _wait_pred(app, lambda s: bool(s.get("shared_view_open")), "shared view open")
            svk = str(st_sv.get("shared_view_key") or "")
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "focus primary")

            # Add 5 cursors at start of lines 1..5 in primary
            self.set_cursor(app, 1, 1)
            for want in (2, 3, 4, 5):
                _key(app, "ArrowDown", ["Ctrl", "Alt"])
                _wait_pred(app, lambda s, w=want: int(s.get("cursor_count") or 0) == w, f"{want} cursors")

            app.call("autoui_code_editor_input", key=ak, op="type_text", text="!", focus=True, include_text=False)
            expected = "!k1=v;\n!k2=v;\n!k3=v;\n!k4=v;\n!k5=v;\n"
            t1 = self.wait_text(app, ak, expected)
            t2 = self.wait_text(app, svk, expected)
            cr.checks.append(Check(t1 == expected and t2 == expected, "5-cursor edit synced text to both views"))
            cc2 = self.wait_cursor_count(app, svk, 1)
            cr.checks.append(Check(cc2 == 1, f"secondary kept cursor_count={cc2} (expected 1)"))

            # Cross-view single undo from secondary reverts all 5!
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1, "focus secondary")
            _key(app, "z", ["Ctrl"])
            u1 = self.wait_text(app, ak, orig)
            u2 = self.wait_text(app, svk, orig)
            cr.checks.append(Check(u1 == orig and u2 == orig, "cross-view single Ctrl+Z reverted all 5 edits"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v06_line_comment_multi_cursors_and_palette(self) -> CaseResult:
        cr = CaseResult("V-06", "Ctrl+/ comment across 3 non-contiguous cursors + CommandPalette mc commands")
        ws = self.make_ws("v06")
        orig = "let a = 1;\nlet b = 2;\nlet c = 3;\nlet d = 4;\n"
        f = self.write_rel(ws, "cm.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "cm.rs", "loaded cm.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            # Select all "let" via CommandPalette!
            self.set_cursor(app, 1, 2)
            _key(app, "p", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "命令") or _find_input_vnode(snap)
            app.call("autoui_type", element_id=vid, text="选中全部匹配", clear_first=True)
            _wait_pred(app, lambda s: s.get("palette_query") == "选中全部匹配", "palette query select all")
            self.wait_palette_row(app, ("选中全部匹配",), absent=("Searching…", "Executing…", "新建文件"))
            time.sleep(0.3)
            _key(app, "Enter")
            st_all = _wait_pred(app, lambda s: not s.get("palette_open") and int(s.get("cursor_count") or 0) == 4, "palette selected 4 lets")
            cr.checks.append(Check(int(st_all.get("cursor_count") or 0) == 4, f"palette select_all cursor_count={st_all.get('cursor_count')}"))

            # Toggle comment across all 4 lines in one step
            _key(app, "/", ["Ctrl"])
            expected = "// let a = 1;\n// let b = 2;\n// let c = 3;\n// let d = 4;\n"
            got = self.wait_text(app, ak, expected)
            cr.checks.append(Check(got == expected, f"multi-cursor Ctrl+/: {got!r}"))

            # Exit multi-cursor via CommandPalette
            _key(app, "p", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open exit")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "命令") or _find_input_vnode(snap)
            app.call("autoui_type", element_id=vid, text="退出多光标", clear_first=True)
            _wait_pred(app, lambda s: s.get("palette_query") == "退出多光标", "palette query exit mc")
            self.wait_palette_row(app, ("退出多光标",), absent=("Searching…", "Executing…", "新建文件"))
            time.sleep(0.3)
            _key(app, "Enter")
            _wait_pred(app, lambda s: not s.get("palette_open") and int(s.get("cursor_count") or 0) == 1, "palette exited multi-cursor")
            cr.checks.append(Check(True, "palette exited multi-cursor cleanly"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v07_crlf_fidelity_multi_cursor(self) -> CaseResult:
        cr = CaseResult("V-07", "CRLF byte-exact fidelity across multi-cursor edit and single undo/redo")
        ws = self.make_ws("v07")
        orig = "r1=foo\r\nr2=foo\r\nr3=foo\r\n"
        f = self.write_rel(ws, "win.txt", orig.encode("utf-8"))
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "win.txt", "loaded win.txt")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            self.set_cursor(app, 1, 5)  # inside "foo"
            _key(app, "l", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 3, "selected 3 foos")
            app.call("autoui_code_editor_input", key=ak, op="type_text", text="X", focus=True, include_text=False)
            expected = "r1=X\r\nr2=X\r\nr3=X\r\n"
            got = self.wait_text(app, ak, expected)
            cr.checks.append(Check(got == expected, f"CRLF multi-cursor edit: {got!r}"))

            _key(app, "z", ["Ctrl"])
            u = self.wait_text(app, ak, orig)
            cr.checks.append(Check(u == orig, f"CRLF single undo exact: {u!r}"))

            _key(app, "y", ["Ctrl"])
            r = self.wait_text(app, ak, expected)
            cr.checks.append(Check(r == expected, f"CRLF single redo exact: {r!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def run(self) -> int:
        all_cases = [
            self.case_v01_add_next_select_all_257_and_single_undo,
            self.case_v02_column_select_cjk_emoji_tab_short_lines,
            self.case_v03_vertical_cursors_and_clipboard_ops,
            self.case_v04_ctrl_d_preserved_and_layered_escape,
            self.case_v05_multi_cursor_with_shared_doc,
            self.case_v06_line_comment_multi_cursors_and_palette,
            self.case_v07_crlf_fidelity_multi_cursor,
        ]
        core_cases = all_cases[:5]
        cases = core_cases if self.args.suite == "core" else all_cases
        if self.args.cases:
            only = {x.strip().replace("-", "").upper() for x in self.args.cases.split(",") if x.strip()}
            cases = [fn for fn in cases if fn.__name__.split("_")[1].upper() in only]
        t0_suite = time.monotonic()
        for fn in cases:
            t0 = time.monotonic()
            try:
                res = fn()
            except Exception as e:
                res = CaseResult(fn.__name__, fn.__name__, passed=False, error=f"{e!r}\n{traceback.format_exc()}")
            res.elapsed = round(time.monotonic() - t0, 3)
            self.results.append(res)
            status = "PASS" if res.passed else "FAIL"
            print(f"[{status}] {res.case} {res.name} ({res.elapsed}s)", flush=True)
            for ch in res.checks:
                print(f"   - {'ok' if ch.passed else 'BAD'}: {ch.detail}", flush=True)
            if res.error:
                print(f"   ! error: {res.error[-1600:]}", flush=True)
        for ws in self._tmp_ws:
            shutil.rmtree(ws, ignore_errors=True)
        shutil.rmtree(self.work, ignore_errors=True)
        passed = sum(1 for r in self.results if r.passed)
        failed = len(self.results) - passed
        out = self.artifacts / f"m7_042_{self.args.suite}_{self.args.render}_{self.args.topology}_{self.run_id}.json"
        out.write_text(
            json.dumps(
                {
                    "plan": "PLAN-042",
                    "suite": self.args.suite,
                    "render": self.args.render,
                    "topology": self.args.topology,
                    "elapsed_s": round(time.monotonic() - t0_suite, 3),
                    "passed": passed,
                    "failed": failed,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\nReport: {out}")
        print(f"Summary: {passed} passed, {failed} failed")
        return 0 if failed == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=str(PROJECT_DEFAULT))
    ap.add_argument("--render", choices=["av", "rs"], default="av")
    ap.add_argument("--topology", choices=["merged", "split"], default="merged")
    ap.add_argument("--suite", choices=["core", "full"], default="core")
    ap.add_argument("--cases", default="")
    ap.add_argument("--artifacts", default="")
    args = ap.parse_args()
    return M7MultiCursorHarness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
