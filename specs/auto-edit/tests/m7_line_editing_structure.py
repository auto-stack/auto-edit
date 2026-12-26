#!/usr/bin/env python3
"""PLAN-040 (M7 line editing & code structure operations) acceptance harness.

Entry points (run from the auto-edit implementation worktree root):
    python -u -B specs/auto-edit/tests/m7_line_editing_structure.py --render av --topology merged --suite core
    python -u -B specs/auto-edit/tests/m7_line_editing_structure.py --render av --topology merged --suite full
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


STRUCT_FIELDS = [
    "tab",
    "tab_count",
    "title_active",
    "path_active",
    "active_key",
    "line",
    "col",
    "sel",
    "edits",
    "draft_dirty_any",
    "editor_locked",
    "loaded_bytes",
    "lang_active",
    "can_edit_active",
    "can_comment_active",
    "pref_insert_spaces",
    "pref_tab_width",
    "fold_hidden",
    "struct_last_op",
    "struct_last_status",
    "struct_last_code",
    "struct_last_mode",
    "nav_back_count",
    "nav_forward_count",
    "nav_last_unfolded",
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
    root = Path("D:/autostack/plan-artifacts/plan-040")
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan040-artifacts-"))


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
            st = read_state(app, STRUCT_FIELDS)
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


class M7StructureHarness:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.project = Path(args.project).resolve()
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.av_cache = self.artifacts / "avcache"
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m7-040-work-"))
        self.run_id = time.strftime("%Y%m%d-%H%M%S")
        self.results: list[CaseResult] = []
        self._tmp_ws: list[Path] = []

    def make_ws(self, tag: str = "ws") -> Path:
        ws = self.project / "tests" / f"_m7_040_{tag}_{self.run_id}_{os.getpid()}"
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
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\plan-artifacts\plan-040\bin\auto-ui-tool.exe"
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
            st = read_state(app, STRUCT_FIELDS)
            if st.get("editor_locked") is False and int(st.get("loaded_bytes") or 0) > 0:
                try:
                    p = json.loads(app.call("autoui_code_editor_input", key=key, op="probe", include_text=False))
                    if p.get("ok") is not False and (p.get("config") or {}).get("readonly") is not True:
                        return
                except Exception:
                    pass
            time.sleep(0.2)

    def probe_text(self, app: AppWindow, key: str) -> str:
        p = json.loads(app.call("autoui_code_editor_input", key=key, op="probe", include_text=True))
        return str(p.get("text") or "")

    def set_cursor(self, app: AppWindow, key: str, line_1: int, col_1: int) -> None:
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

    def select_range(self, app: AppWindow, key: str, line_1: int, col_1: int, shifts: list[str]) -> None:
        self.set_cursor(app, key, line_1, col_1)
        for sh in shifts:
            app.call("autoui_code_editor_input", key=key, op="key", key_name=sh, modifiers=["Shift"], focus=True, include_text=False)
            time.sleep(0.08)

    def case_v01_comment_indent_outdent_and_col0(self) -> CaseResult:
        cr = CaseResult("V-01", "Toggle comment, indent/outdent, col=0 boundary, CRLF & undo")
        ws = self.make_ws("v01")
        orig = "fn demo() {\r\n    let a = 1;\r\n    let b = 2;\r\n}"
        f = self.write_rel(ws, "demo.rs", orig.encode("utf-8"))
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "demo.rs", "loaded demo.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)
            cr.checks.append(Check(bool(read_state(app, STRUCT_FIELDS).get("can_comment_active")), "can_comment_active=True for rust"))

            # Select line 2 down to line 3 col 1 (0-based col=0): MUST affect ONLY line 2!
            self.select_range(app, ak, 2, 1, ["ArrowDown"])
            _key(app, "/", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 1 and s.get("struct_last_op") == "toggle_comment", "comment applied")
            txt1 = self.probe_text(app, ak)
            cr.checks.append(Check(txt1 == "fn demo() {\r\n    // let a = 1;\r\n    let b = 2;\r\n}", f"after Ctrl+/ col0 boundary: {txt1!r}"))

            # Toggle comment off -> exact CRLF roundtrip
            _key(app, "/", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 2, "uncomment applied")
            txt2 = self.probe_text(app, ak)
            cr.checks.append(Check(txt2 == orig, f"uncomment roundtrip CRLF exact: {txt2!r}"))

            # Indent then outdent
            _key(app, "]", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 3, "indent applied")
            txt_ind = self.probe_text(app, ak)
            cr.checks.append(Check(txt_ind == "fn demo() {\r\n        let a = 1;\r\n    let b = 2;\r\n}", f"after Ctrl+]: {txt_ind!r}"))

            _key(app, "[", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 4, "outdent applied")
            txt_out = self.probe_text(app, ak)
            cr.checks.append(Check(txt_out == orig, f"after Ctrl+[: {txt_out!r}"))

            # Single undo reverts outdent in one step
            undone = app.menu("编辑", "撤销", timeout=20)
            cr.checks.append(Check(undone, "menu 编辑->撤销 succeeded"))
            deadline_u = time.monotonic() + 10.0
            txt_u = ""
            while time.monotonic() < deadline_u:
                txt_u = self.probe_text(app, ak)
                if txt_u == txt_ind:
                    break
                time.sleep(0.25)
            cr.checks.append(Check(txt_u == txt_ind, f"single undo restored indented state: {txt_u!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v02_move_and_duplicate_lines(self) -> CaseResult:
        cr = CaseResult("V-02", "Move lines up/down and duplicate down preserving EOF no-newline")
        ws = self.make_ws("v02")
        orig = "alpha\nbeta\ngamma"
        f = self.write_rel(ws, "lines.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "lines.rs", "loaded lines.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            self.set_cursor(app, ak, 1, 2)
            _key(app, "ArrowDown", ["Alt"])
            st_d = _wait_pred(app, lambda s: int(s.get("edits") or 0) == 1 and s.get("line") == 2, "moved down")
            txt_d = self.probe_text(app, ak)
            cr.checks.append(Check(txt_d == "beta\nalpha\ngamma" and st_d.get("col") == 2, f"after Alt+Down: {txt_d!r} col={st_d.get('col')}"))

            _key(app, "ArrowUp", ["Alt"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 2 and s.get("line") == 1, "moved back up")
            txt_u = self.probe_text(app, ak)
            cr.checks.append(Check(txt_u == orig, f"after Alt+Up: {txt_u!r}"))

            # Duplicate EOF line without trailing newline
            self.set_cursor(app, ak, 3, 1)
            _key(app, "ArrowDown", ["Alt", "Shift"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 3 and s.get("line") == 4, "duplicated EOF line")
            txt_dup = self.probe_text(app, ak)
            cr.checks.append(Check(txt_dup == "alpha\nbeta\ngamma\ngamma", f"after Alt+Shift+Down: {txt_dup!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v03_bracket_match_syntax_and_plain(self) -> CaseResult:
        cr = CaseResult("V-03", "Bracket match skips strings/comments in code and falls back to text in plain")
        ws = self.make_ws("v03")
        rs_src = "fn demo<'a>() {\n    let s = \"}\";\n    // }\n    let x = 1;\n}\n"
        txt_src = "(a \"(\" b))\n"
        f_rs = self.write_rel(ws, "br.rs", rs_src)
        f_txt = self.write_rel(ws, "br.txt", txt_src)
        with self.launch(ws, tabs=[f_rs, f_txt]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "br.rs", "loaded br.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)
            edits0 = int(read_state(app, STRUCT_FIELDS).get("edits") or 0)

            self.set_cursor(app, ak, 1, 15)  # '{'
            _key(app, "\\", ["Ctrl", "Shift"])
            st_m = _wait_pred(app, lambda s: s.get("struct_last_op") == "bracket_match" and s.get("line") == 5, "jumped to matching }")
            cr.checks.append(Check(st_m.get("struct_last_mode") == "syntax" and st_m.get("col") == 1, f"rs mode={st_m.get('struct_last_mode')} pos=({st_m.get('line')},{st_m.get('col')})"))
            cr.checks.append(Check(not bool(st_m.get("draft_dirty_any")) and int(st_m.get("edits") or 0) == edits0, "zero dirty on bracket jump"))
            cr.checks.append(Check(int(st_m.get("nav_back_count") or 0) >= 1, f"bracket jump pushed nav_back={st_m.get('nav_back_count')}"))

            # Back returns to line 1 col 15
            _key(app, "ArrowLeft", ["Alt"])
            st_bk = _wait_pred(app, lambda s: s.get("line") == 1 and s.get("col") == 15, "nav back from bracket jump")
            cr.checks.append(Check(st_bk.get("line") == 1 and st_bk.get("col") == 15, f"nav back pos=({st_bk.get('line')},{st_bk.get('col')})"))

            # Plain text fallback: menu or tab switch -> mode=text
            _key(app, "Tab", ["Ctrl"])
            st_t = _wait_pred(app, lambda s: s.get("title_active") == "br.txt", "switched to br.txt")
            ak_t = str(st_t.get("active_key") or "tab-2")
            self.wait_editor_ready(app, ak_t)
            self.set_cursor(app, ak_t, 1, 1)
            _key(app, "\\", ["Ctrl", "Shift"])
            st_mt = _wait_pred(app, lambda s: s.get("struct_last_mode") == "text" and s.get("col") == 10, "plain text bracket fallback")
            cr.checks.append(Check(st_mt.get("struct_last_mode") == "text" and st_mt.get("col") == 10, f"txt mode={st_mt.get('struct_last_mode')} col={st_mt.get('col')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v04_fold_at_cursor_and_find_reveal(self) -> CaseResult:
        cr = CaseResult("V-04", "Fold/unfold innermost region at cursor, zero dirty, and find reveal")
        ws = self.make_ws("v04")
        src = "mod outer {\n    fn inner() {\n        let needle_val = 42;\n    }\n    fn peer() {}\n}\n"
        f = self.write_rel(ws, "nested.rs", src)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "nested.rs", "loaded nested.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            self.set_cursor(app, ak, 3, 9)  # inside inner()
            _key(app, "[", ["Ctrl", "Shift"])
            st_f = _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) == 2 and s.get("line") == 2, "innermost block folded")
            cr.checks.append(Check(int(st_f.get("fold_hidden") or 0) == 2 and not bool(st_f.get("draft_dirty_any")), f"folded hidden={st_f.get('fold_hidden')} dirty={st_f.get('draft_dirty_any')}"))

            # Unfold explicitly with Ctrl+Shift+]
            _key(app, "]", ["Ctrl", "Shift"])
            st_u = _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) == 0, "innermost block unfolded")
            cr.checks.append(Check(int(st_u.get("fold_hidden") or 0) == 0, "unfold cleared fold_hidden"))

            # Re-fold and verify Ctrl+F reveals hidden match and refreshes fold_hidden
            self.set_cursor(app, ak, 3, 9)
            _key(app, "[", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) == 2, "re-folded")
            _key(app, "f", ["Ctrl"])
            _wait_pred(app, lambda s: bool(s.get("find_open")), "find open")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "查找") or _find_input_vnode(snap)
            app.call("autoui_type", element_id=vid, text="needle_val", clear_first=True)
            time.sleep(0.25)
            _key(app, "Enter")
            st_r = _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) == 0 and int(s.get("find_count") or 0) >= 1, "find revealed hidden match")
            cr.checks.append(Check(int(st_r.get("fold_hidden") or 0) == 0 and not bool(st_r.get("draft_dirty_any")), f"find revealed: hidden={st_r.get('fold_hidden')} dirty={st_r.get('draft_dirty_any')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v05_comment_disabled_on_plain_and_json(self) -> CaseResult:
        cr = CaseResult("V-05", "Comment command disabled & rejected on plain/json documents")
        ws = self.make_ws("v05")
        f_txt = self.write_rel(ws, "notes.txt", "hello world\n")
        f_json = self.write_rel(ws, "cfg.json", "{\"a\": 1}\n")
        with self.launch(ws, tabs=[f_txt, f_json]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "notes.txt", "loaded notes.txt")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)
            cr.checks.append(Check(not bool(read_state(app, STRUCT_FIELDS).get("can_comment_active")), "plain can_comment_active=False"))

            # Direct forged call via fixture to verify host rejection
            _key(app, "p", ["Ctrl", "Shift"])
            st_p = _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open")
            rej0 = int(st_p.get("palette_reject_count") or 0)
            forged = json.dumps({
                "instanceToken": st_p.get("palette_instance"),
                "session": st_p.get("palette_session"),
                "seq": 999,
                "querySeq": st_p.get("palette_query_seq"),
                "baseRevision": st_p.get("palette_revision"),
                "query": st_p.get("palette_query"),
                "commandId": "edit.toggle-comment",
            })
            app.call("autoui_fixture", schema_version=1, state={"palette_open": True}, trigger={"widget": "App", "event": "PaletteInvoke", "input": forged})
            st_rej = _wait_pred(app, lambda s: int(s.get("palette_reject_count") or 0) > rej0, "toggle-comment rejected")
            cr.checks.append(Check(int(st_rej.get("palette_reject_count") or 0) > rej0 and self.probe_text(app, ak) == "hello world\n", "plain comment rejected cleanly"))
            _key(app, "Escape")

            # JSON also disabled
            _key(app, "Tab", ["Ctrl"])
            st_j = _wait_pred(app, lambda s: s.get("title_active") == "cfg.json", "switched to cfg.json")
            self.wait_editor_ready(app, str(st_j.get("active_key") or "tab-2"))
            cr.checks.append(Check(not bool(read_state(app, STRUCT_FIELDS).get("can_comment_active")), "json can_comment_active=False"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v06_python_hash_comment_and_indent_prefs(self) -> CaseResult:
        cr = CaseResult("V-06", "Python # comment and tab-width/tabs preference integration")
        ws = self.make_ws("v06")
        f_py = self.write_rel(ws, "app.py", "def run():\n    return 1\n")
        with self.launch(ws, tabs=[f_py]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "app.py", "loaded app.py")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)
            cr.checks.append(Check(bool(read_state(app, STRUCT_FIELDS).get("can_comment_active")), "py can_comment_active=True"))

            self.set_cursor(app, ak, 2, 5)
            _key(app, "/", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 1, "py commented")
            txt1 = self.probe_text(app, ak)
            cr.checks.append(Check(txt1 == "def run():\n    # return 1\n", f"py hash comment: {txt1!r}"))

            # Switch to Tab width 2 via menu and indent
            app.menu("视图", "Tab 宽度 2", timeout=20)
            _wait_pred(app, lambda s: int(s.get("pref_tab_width") or 0) == 2, "tab width 2")
            _key(app, "]", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 2, "indented 2 spaces")
            txt2 = self.probe_text(app, ak)
            cr.checks.append(Check(txt2 == "def run():\n      # return 1\n", f"after 2-space indent: {txt2!r}"))

            # Switch to Tabs and indent
            app.menu("视图", "使用 Tab 缩进", timeout=20)
            _wait_pred(app, lambda s: s.get("pref_insert_spaces") is False, "insert tabs")
            _key(app, "]", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("edits") or 0) == 3, "indented tab")
            txt3 = self.probe_text(app, ak)
            cr.checks.append(Check(txt3 == "def run():\n\t      # return 1\n", f"after tab indent: {txt3!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v07_palette_queued_struct_ops(self) -> CaseResult:
        cr = CaseResult("V-07", "Execute line edit command through CommandPalette struct:<op> queue")
        ws = self.make_ws("v07")
        f = self.write_rel(ws, "pal.rs", "fn a() {\n    let x = 1;\n}\n")
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "pal.rs", "loaded pal.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)
            self.set_cursor(app, ak, 2, 5)

            _key(app, "p", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "命令") or _find_input_vnode(snap)
            app.call("autoui_type", element_id=vid, text="切换行注释", clear_first=True)
            _wait_pred(
                app,
                lambda s: s.get("palette_open") and s.get("palette_query") == "切换行注释",
                "palette query settled",
            )
            self.wait_palette_row(app, ("切换行注释",), absent=("Searching…", "Executing…", "新建文件"))
            time.sleep(0.3)
            _key(app, "Enter")
            _wait_pred(app, lambda s: not s.get("palette_open") and int(s.get("edits") or 0) == 1, "palette executed toggle_comment")
            txt = self.probe_text(app, ak)
            cr.checks.append(Check(txt == "fn a() {\n    // let x = 1;\n}\n", f"palette toggle_comment: {txt!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def run(self) -> int:
        all_cases = [
            self.case_v01_comment_indent_outdent_and_col0,
            self.case_v02_move_and_duplicate_lines,
            self.case_v03_bracket_match_syntax_and_plain,
            self.case_v04_fold_at_cursor_and_find_reveal,
            self.case_v05_comment_disabled_on_plain_and_json,
            self.case_v06_python_hash_comment_and_indent_prefs,
            self.case_v07_palette_queued_struct_ops,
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
        out = self.artifacts / f"m7_040_{self.args.suite}_{self.args.render}_{self.args.topology}_{self.run_id}.json"
        out.write_text(
            json.dumps(
                {
                    "plan": "PLAN-040",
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
    return M7StructureHarness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
