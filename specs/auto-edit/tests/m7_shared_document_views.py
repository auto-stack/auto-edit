#!/usr/bin/env python3
"""PLAN-041 (M7 shared document & independent views) acceptance harness.

Entry points (run from the auto-edit implementation worktree root):
    python -u -B specs/auto-edit/tests/m7_shared_document_views.py --render av --topology merged --suite core
    python -u -B specs/auto-edit/tests/m7_shared_document_views.py --render av --topology merged --suite full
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


SHARED_FIELDS = [
    "tab",
    "tab_count",
    "title_active",
    "path_active",
    "active_key",
    "active_view_key",
    "active_pane",
    "shared_view_open",
    "shared_view_key",
    "shared_view_doc_key",
    "shared_view_doc_id",
    "shared_view_gen",
    "shared_view_id",
    "shared_view_title",
    "shared_view_lang",
    "shared_view_readonly",
    "shared_last_status",
    "shared_last_code",
    "line",
    "col",
    "sel",
    "edits",
    "draft_dirty_any",
    "editor_locked",
    "loaded_bytes",
    "fold_hidden",
    "struct_last_op",
    "find_open",
    "find_query",
    "find_count",
    "goto_open",
    "confirm_open",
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
    "ape_doc_last_kind",
    "ape_doc_last_rev",
    "ws_dir",
]


def _default_artifacts() -> Path:
    root = Path("D:/autostack/plan-artifacts/plan-041/auto-edit")
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan041-artifacts-"))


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
            st = read_state(app, SHARED_FIELDS)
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


class M7SharedDocHarness:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.project = Path(args.project).resolve()
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.av_cache = Path(os.environ.get("AUTO_UI_AV_CACHE_DIR") or (self.artifacts / "avcache"))
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m7-041-work-"))
        self.run_id = time.strftime("%Y%m%d-%H%M%S")
        self.results: list[CaseResult] = []
        self._tmp_ws: list[Path] = []

    def make_ws(self, tag: str = "ws") -> Path:
        ws = self.project / "tests" / f"_m7_041_{tag}_{self.run_id}_{os.getpid()}"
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
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\plan-artifacts\plan-041\auto-edit\bin\auto-ui-tool.exe"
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
            st = read_state(app, SHARED_FIELDS)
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

    def step_history(self, app: AppWindow, key: str, chord_key: str, target: str, max_steps: int = 8) -> str:
        cur = self.probe_text(app, key)
        for _ in range(max_steps):
            if cur == target:
                return cur
            _key(app, chord_key, ["Ctrl"])
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                nxt = self.probe_text(app, key)
                if nxt != cur:
                    cur = nxt
                    break
                time.sleep(0.1)
        return cur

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

    def open_shared(self, app: AppWindow) -> dict:
        _key(app, "\\", ["Ctrl"])
        st = _wait_pred(
            app,
            lambda s: bool(s.get("shared_view_open")) and int(s.get("shared_view_id") or 0) > 0,
            "shared view opened via Ctrl+\\",
        )
        svk = str(st.get("shared_view_key") or "")
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            p = self.probe(app, svk, include_text=False)
            if p.get("ok") is not False:
                break
            time.sleep(0.15)
        return st

    def case_v01_head_tail_sync_and_cross_view_undo_redo(self) -> CaseResult:
        cr = CaseResult("V-01", "Open shared view, head/tail sync & cross-view undo/redo")
        ws = self.make_ws("v01")
        orig = "line1\nline2\nline3\nline4\nline5\n"
        f = self.write_rel(ws, "shared.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "shared.rs", "loaded shared.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            st_sv = self.open_shared(app)
            svk = str(st_sv.get("shared_view_key") or "")
            cr.checks.append(Check(svk != "" and svk != ak, f"distinct shared_view_key={svk!r} vs primary={ak!r}"))

            # Secondary is focused after open -> position at line 5 col 2
            self.set_cursor(app, 5, 2)
            # Toggle focus to primary (F6) -> position at line 1 col 1
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "focus primary")
            self.set_cursor(app, 1, 1)

            # Insert at head in primary
            app.call("autoui_code_editor_input", key=ak, op="type_text", text="PRE\n", focus=True, include_text=False)
            expected = "PRE\n" + orig
            t1 = self.wait_text(app, ak, expected)
            t2 = self.wait_text(app, svk, expected)
            cr.checks.append(Check(t1 == expected and t2 == expected, f"both views synced: p={t1!r} s={t2!r}"))

            p2 = self.probe(app, svk, include_text=False)
            line_v = p2.get("line")
            col_v = p2.get("col")
            cr.checks.append(
                Check(
                    line_v == 6 and col_v == 2,
                    f"secondary caret relocated down by 1 line: line={line_v} col={col_v}",
                )
            )

            # Cross-view undo from secondary (type_text dispatches 1 keystroke per char: P, R, E, \n)
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1, "focus secondary for undo")
            _key(app, "z", ["Ctrl"])
            mid = "PRE" + orig
            m1 = self.wait_text(app, ak, mid)
            m2 = self.wait_text(app, svk, mid)
            cr.checks.append(Check(m1 == mid and m2 == mid, f"cross-view 1st undo reverted newline on both: p={m1!r} s={m2!r}"))
            u2 = self.step_history(app, svk, "z", orig)
            u1 = self.wait_text(app, ak, orig)
            cr.checks.append(Check(u1 == orig and u2 == orig, f"cross-view undo reverted both to orig: p={u1!r} s={u2!r}"))

            # Cross-view redo from primary
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "focus primary for redo")
            r1 = self.step_history(app, ak, "y", expected)
            r2 = self.wait_text(app, svk, expected)
            cr.checks.append(Check(r1 == expected and r2 == expected, f"cross-view redo reapplied both: p={r1!r} s={r2!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v02_prior_single_view_history_undoable_in_secondary(self) -> CaseResult:
        cr = CaseResult("V-02", "Single-view edit history undoable from newly bound secondary view")
        ws = self.make_ws("v02")
        orig = "hello\nworld\n"
        f = self.write_rel(ws, "prior.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "prior.rs", "loaded prior.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            self.set_cursor(app, 1, 1)
            app.call("autoui_code_editor_input", key=ak, op="type_text", text="A", focus=True, include_text=False)
            edited = "A" + orig
            self.wait_text(app, ak, edited)

            st_sv = self.open_shared(app)
            svk = str(st_sv.get("shared_view_key") or "")
            cr.checks.append(Check(self.wait_text(app, svk, edited) == edited, "secondary sees prior edit"))

            # Undo from secondary reverts pre-bind edit across BOTH views
            _key(app, "z", ["Ctrl"])
            u1 = self.wait_text(app, ak, orig)
            u2 = self.wait_text(app, svk, orig)
            cr.checks.append(Check(u1 == orig and u2 == orig, f"prior edit undone cross-view: p={u1!r} s={u2!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v03_independent_folds_and_search(self) -> CaseResult:
        cr = CaseResult("V-03", "Per-view independent folding and search state")
        ws = self.make_ws("v03")
        src = "fn alpha() {\n    let a = 1;\n}\nfn beta() {\n    let b = 2;\n}\n"
        f = self.write_rel(ws, "ind.rs", src)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "ind.rs", "loaded ind.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            st_sv = self.open_shared(app)
            svk = str(st_sv.get("shared_view_key") or "")

            # Focus primary, fold alpha()
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "focus primary")
            self.set_cursor(app, 2, 5)
            _key(app, "[", ["Ctrl", "Shift"])
            st_f = _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) > 0, "primary folded alpha")
            cr.checks.append(Check(int(st_f.get("fold_hidden") or 0) > 0, f"primary fold_hidden={st_f.get('fold_hidden')}"))

            # Switch to secondary -> fold beta() independently (fold_hidden == 2, NOT 4!) and run Ctrl+F for beta
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1, "focus secondary")
            self.set_cursor(app, 5, 5)
            _key(app, "[", ["Ctrl", "Shift"])
            st_f2 = _wait_pred(app, lambda s: s.get("struct_last_op") == "fold" and s.get("line") == 4, "secondary folded beta")
            cr.checks.append(Check(int(st_f2.get("fold_hidden") or 0) == 2, f"secondary independent fold_hidden={st_f2.get('fold_hidden')} (expected 2, not 4)"))

            _key(app, "f", ["Ctrl"])
            _wait_pred(app, lambda s: bool(s.get("find_open")), "find open in secondary")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "查找") or _find_input_vnode(snap)
            app.call("autoui_type", element_id=vid, text="beta", clear_first=True)
            st_find = _wait_pred(app, lambda s: int(s.get("find_count") or 0) == 1, "find count=1 in secondary")
            cr.checks.append(Check(int(st_find.get("find_count") or 0) == 1, f"secondary find_count={st_find.get('find_count')}"))
            cr.checks.append(Check(not bool(st_find.get("draft_dirty_any")), "fold and find kept doc clean"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v04_close_one_side_keeps_draft_and_promotes_survivor(self) -> CaseResult:
        cr = CaseResult("V-04", "Closing one side skips M5 confirm/preserves dirty; closing last triggers M5")
        ws = self.make_ws("v04")
        orig = "base line\n"
        f = self.write_rel(ws, "life.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "life.rs", "loaded life.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            app.call("autoui_code_editor_input", key=ak, op="type_text", text="DIRTY ", focus=True, include_text=False)
            dirty_text = "DIRTY " + orig
            self.wait_text(app, ak, dirty_text)
            _wait_pred(app, lambda s: bool(s.get("draft_dirty_any")), "dirty set")

            # Open shared view, then close secondary via menu -> no confirm, dirty intact
            self.open_shared(app)
            app.menu("视图", "关闭共享视图", timeout=20)
            st_c1 = _wait_pred(app, lambda s: not bool(s.get("shared_view_open")), "secondary closed")
            cr.checks.append(Check(not bool(st_c1.get("confirm_open")) and bool(st_c1.get("draft_dirty_any")), "close secondary skipped M5 confirm & kept dirty"))
            cr.checks.append(Check(self.wait_text(app, ak, dirty_text) == dirty_text, "text preserved after closing secondary"))

            # Re-open shared view, then close PRIMARY tab via Ctrl+W -> promotes secondary, skips confirm
            st_sv2 = self.open_shared(app)
            svk2 = str(st_sv2.get("shared_view_key") or "")
            _key(app, "w", ["Ctrl"])
            st_prom = _wait_pred(
                app,
                lambda s: not bool(s.get("shared_view_open")) and str(s.get("active_key") or "") == svk2,
                "primary closed and secondary promoted",
            )
            cr.checks.append(Check(not bool(st_prom.get("confirm_open")) and int(st_prom.get("tab_count") or 0) == 1, "close primary promoted survivor without M5 confirm"))
            cr.checks.append(Check(self.wait_text(app, svk2, dirty_text) == dirty_text, "promoted view kept dirty text"))

            # Close the LAST remaining view -> MUST open M5 confirm dialog
            _key(app, "w", ["Ctrl"])
            st_m5 = _wait_pred(app, lambda s: bool(s.get("confirm_open")), "M5 confirm opened on last view close")
            cr.checks.append(Check(bool(st_m5.get("confirm_open")), "last view close triggered M5 dirty confirm"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v05_released_view_late_event_rejected(self) -> CaseResult:
        cr = CaseResult("V-05", "Stale/released view_id callbacks are dropped without harming new view")
        ws = self.make_ws("v05")
        orig = "stable content\n"
        f = self.write_rel(ws, "stale.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "stale.rs", "loaded stale.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            st_sv1 = self.open_shared(app)
            old_vid = int(st_sv1.get("shared_view_id") or 0)
            old_svk = str(st_sv1.get("shared_view_key") or "")

            app.menu("视图", "关闭共享视图", timeout=20)
            _wait_pred(app, lambda s: not bool(s.get("shared_view_open")), "first shared view closed")

            # Open a new shared view (must get a distinct view_id)
            st_sv2 = self.open_shared(app)
            new_vid = int(st_sv2.get("shared_view_id") or 0)
            new_svk = str(st_sv2.get("shared_view_key") or "")
            cr.checks.append(Check(new_vid != old_vid and new_svk != old_svk, f"rebind issued fresh view_id={new_vid} (old={old_vid})"))

            edits0 = int(st_sv2.get("edits") or 0)
            # Forge stale SharedSrcChanged & SharedCursorMoved carrying old_vid
            app.call(
                "autoui_fixture",
                schema_version=1,
                state={"shared_view_open": True},
                trigger={"widget": "App", "event": "SharedSrcChanged", "input": old_vid},
            )
            app.call(
                "autoui_fixture",
                schema_version=1,
                state={"shared_view_open": True},
                trigger={"widget": "App", "event": "SharedCursorMoved", "input": old_vid},
            )
            time.sleep(0.4)
            st_after = read_state(app, SHARED_FIELDS)
            cr.checks.append(Check(int(st_after.get("edits") or 0) == edits0, f"stale SharedSrcChanged dropped: edits={st_after.get('edits')} vs {edits0}"))
            cr.checks.append(Check(int(st_after.get("shared_view_id") or 0) == new_vid and not bool(st_after.get("draft_dirty_any")), "new shared view unaffected by stale vid"))
            cr.checks.append(Check(self.probe_text(app, new_svk) == orig, "new shared view text untouched"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v06_f6_focus_and_palette_commands(self) -> CaseResult:
        cr = CaseResult("V-06", "F6 focus toggle, CommandPalette shared-view commands & single dirty mark")
        ws = self.make_ws("v06")
        orig = "fn p() {}\n"
        f = self.write_rel(ws, "pal.rs", orig)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "pal.rs", "loaded pal.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            # Open via CommandPalette
            _key(app, "p", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "命令") or _find_input_vnode(snap)
            if not vid:
                raise AssertionError("palette input not found for open shared")
            app.call("autoui_type", element_id=vid, text="在共享视图中打开", clear_first=True)
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_query") == "在共享视图中打开", "palette query open shared")
            self.wait_palette_row(app, ("在共享视图中打开",), absent=("Searching…", "Executing…", "新建文件"))
            time.sleep(0.3)
            _key(app, "Enter")
            st_sv = _wait_pred(app, lambda s: bool(s.get("shared_view_open")), "palette opened shared view")
            svk = str(st_sv.get("shared_view_key") or "")
            cr.checks.append(Check(int(st_sv.get("active_pane") or 0) == 1 and str(st_sv.get("active_view_key") or "") == svk, "active_view_key routed to secondary"))

            # F6 toggles focus to primary and back
            _key(app, "F6")
            st_p0 = _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "F6 -> primary")
            cr.checks.append(Check(str(st_p0.get("active_view_key") or "") == ak, "active_view_key routed to primary"))
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1, "F6 -> secondary")

            # Edit in secondary -> edits increments by 1
            edits0 = int(read_state(app, SHARED_FIELDS).get("edits") or 0)
            app.call("autoui_code_editor_input", key=svk, op="type_text", text="// s\n", focus=True, include_text=False)
            st_ed = _wait_pred(app, lambda s: int(s.get("edits") or 0) > edits0, "secondary edit registered")
            cr.checks.append(Check(int(st_ed.get("edits") or 0) >= edits0 + 1 and bool(st_ed.get("draft_dirty_any")), f"secondary edit registered: {st_ed.get('edits')} vs {edits0}"))

            # Close via CommandPalette
            _key(app, "p", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open for close")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "命令") or _find_input_vnode(snap)
            if not vid:
                raise AssertionError("palette input not found for close shared")
            app.call("autoui_type", element_id=vid, text="关闭共享视图", clear_first=True)
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_query") == "关闭共享视图", "palette query close shared")
            self.wait_palette_row(app, ("关闭共享视图",), absent=("Searching…", "Executing…", "新建文件"))
            time.sleep(0.3)
            _key(app, "Enter")
            _wait_pred(app, lambda s: not bool(s.get("shared_view_open")), "palette closed shared view")
            cr.checks.append(Check(True, "palette closed shared view cleanly"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v07_crlf_fidelity_across_views(self) -> CaseResult:
        cr = CaseResult("V-07", "Byte-exact CRLF preservation across dual-view edit and undo/redo")
        ws = self.make_ws("v07")
        orig = "first\r\nsecond\r\nthird\r\n"
        f = self.write_rel(ws, "win.rs", orig.encode("utf-8"))
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "win.rs", "loaded win.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            st_sv = self.open_shared(app)
            svk = str(st_sv.get("shared_view_key") or "")

            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "focus primary")
            self.set_cursor(app, 1, 1)
            app.call("autoui_code_editor_input", key=ak, op="type_text", text="HDR\r\n", focus=True, include_text=False)
            expected = "HDR\r\n" + orig
            t1 = self.wait_text(app, ak, expected)
            t2 = self.wait_text(app, svk, expected)
            cr.checks.append(Check(t1 == expected and t2 == expected, f"CRLF edit exact: p={t1!r} s={t2!r}"))

            # Undo from secondary (H, D, R, \r\n = 4 keystrokes)
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1, "focus secondary")
            _key(app, "z", ["Ctrl"])
            mid = "HDR" + orig
            m1 = self.wait_text(app, ak, mid)
            m2 = self.wait_text(app, svk, mid)
            cr.checks.append(Check(m1 == mid and m2 == mid, f"CRLF 1st undo reverted newline on both: p={m1!r} s={m2!r}"))
            u2 = self.step_history(app, svk, "z", orig)
            u1 = self.wait_text(app, ak, orig)
            cr.checks.append(Check(u1 == orig and u2 == orig, f"CRLF undo exact: p={u1!r} s={u2!r}"))

            # Redo from primary
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "focus primary")
            r1 = self.step_history(app, ak, "y", expected)
            r2 = self.wait_text(app, svk, expected)
            cr.checks.append(Check(r1 == expected and r2 == expected, f"CRLF redo exact: p={r1!r} s={r2!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def run(self) -> int:
        all_cases = [
            self.case_v01_head_tail_sync_and_cross_view_undo_redo,
            self.case_v02_prior_single_view_history_undoable_in_secondary,
            self.case_v03_independent_folds_and_search,
            self.case_v04_close_one_side_keeps_draft_and_promotes_survivor,
            self.case_v05_released_view_late_event_rejected,
            self.case_v06_f6_focus_and_palette_commands,
            self.case_v07_crlf_fidelity_across_views,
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
        out = self.artifacts / f"m7_041_{self.args.suite}_{self.args.render}_{self.args.topology}_{self.run_id}.json"
        out.write_text(
            json.dumps(
                {
                    "plan": "PLAN-041",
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
    return M7SharedDocHarness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
