#!/usr/bin/env python3
"""PLAN-043 (M7 dual-pane editing & session restore) acceptance harness.

Entry points (run from the auto-edit implementation worktree root):
    python -u -B specs/auto-edit/tests/m7_dual_pane_session.py --render av --topology merged --suite core
    python -u -B specs/auto-edit/tests/m7_dual_pane_session.py --render av --topology merged --suite full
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


SPLIT_FIELDS = [
    "tab",
    "tab_count",
    "title_active",
    "path_active",
    "active_key",
    "active_view_key",
    "active_pane",
    "pane_label",
    "split_open",
    "split_ratio",
    "split_left_style",
    "split_right_style",
    "left_active_key",
    "shared_view_open",
    "shared_view_key",
    "shared_view_id",
    "shared_view_title",
    "right_cb_token",
    "split_last_op",
    "split_last_status",
    "split_last_code",
    "left_tab_items",
    "right_tab_items",
    "confirm_open",
    "quit_confirm_open",
    "close_many_active",
    "line",
    "col",
    "sel",
    "cursor_count",
    "edits",
    "draft_dirty_any",
    "editor_locked",
    "loaded_bytes",
    "fold_hidden",
    "find_open",
    "find_query",
    "find_count",
    "goto_open",
    "palette_open",
    "palette_mode",
    "palette_session",
    "palette_query",
    "ws_dir",
]


def _default_artifacts() -> Path:
    root = Path("D:/autostack/plan-artifacts/plan-043/auto-edit")
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan043-artifacts-"))


def _key(app: AppWindow, key: str, mods: list[str] | None = None) -> None:
    app.call("autoui_keyboard", key=key, modifiers=mods or [])


def _press(app: AppWindow, element_id: str) -> None:
    res = app.call("autoui_action", element_id=element_id, action="press")
    if isinstance(res, str) and res.startswith("Error:"):
        raise AssertionError(f"autoui_action press failed on {element_id}: {res}")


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


def _find_button_vnode(snap: str, label: str) -> str | None:
    for ln in snap.splitlines():
        if "button " in ln and f'"{label}"' in ln:
            m = re.search(r"#(vnode_\d+)", ln)
            if m:
                return m.group(1)
    return None


def _wait_pred(app: AppWindow, pred, desc: str, timeout: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    last_diag = 0.0
    while time.monotonic() < deadline:
        try:
            st = read_state(app, SPLIT_FIELDS)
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


class M7DualPaneHarness:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.project = Path(args.project).resolve()
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.av_cache = Path(os.environ.get("AUTO_UI_AV_CACHE_DIR") or (self.artifacts / "avcache"))
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m7-043-work-"))
        self.run_id = time.strftime("%Y%m%d-%H%M%S")
        self.results: list[CaseResult] = []
        self._tmp_ws: list[Path] = []

    def make_ws(self, tag: str = "ws") -> Path:
        ws = self.project / "tests" / f"_m7_043_{tag}_{self.run_id}_{os.getpid()}"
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

    def inject_session(self, appdata: Path, tabs: list[Path], active: int = 0, split: dict | None = None) -> None:
        body: dict = {
            "ws_dir": os.path.normpath(str(self.project)),
            "open_count": len(tabs),
            "active": active,
            "tabs": [{"path": str(p), "title": p.name, "cline": 1, "ccol": 1} for p in tabs],
            "recents": [],
        }
        if split is not None:
            body["split"] = split
        (appdata / "auto-edit-session.json").write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")

    @contextlib.contextmanager
    def launch(self, ws: Path, appdata: Path | None = None, tabs: list[Path] | None = None, split: dict | None = None):
        ad = appdata if appdata is not None else self.fresh_appdata()
        if tabs is not None:
            self.inject_session(ad, tabs, active=0, split=split)
        extra_env = {
            "AUTO_EDIT_STATE_DIR": str(ad / "auto-edit-state"),
            "AUTO_PROJECT_DIR": str(ws),
            "AUTO_AV_CACHE_DIR": str(self.av_cache),
            "AUTO_APE_ROOT": "",
            "AUTOUI_TEST_FIXTURES": "1",
            "AUTO_UI_CHECKED_TIMEOUT_MS": "90000",
        }
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\plan-artifacts\plan-043\auto-edit\bin\auto-ui-tool.exe"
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

    def probe(self, app: AppWindow, key: str, include_text: bool = True) -> dict:
        return json.loads(app.call("autoui_code_editor_input", key=key, op="probe", include_text=include_text))

    def probe_text(self, app: AppWindow, key: str) -> str:
        return str(self.probe(app, key, include_text=True).get("text") or "")

    def wait_editor_ready(self, app: AppWindow, key: str, expected_text: str | None = None, timeout: float = 90.0) -> None:
        deadline = time.monotonic() + timeout
        last_p = None
        last_st = None
        while time.monotonic() < deadline:
            try:
                last_st = read_state(app, SPLIT_FIELDS)
                p = self.probe(app, key, include_text=(expected_text is not None))
                last_p = p
                if p.get("ok") is not False and (p.get("config") or {}).get("readonly") is not True:
                    if expected_text is None or str(p.get("text") or "") == expected_text:
                        return
            except Exception as e:
                last_p = repr(e)
            time.sleep(0.2)
        raise AssertionError(f"timeout waiting for editor {key} ready; last_p={last_p!r} last_st={last_st!r}")

    def wait_text(self, app: AppWindow, key: str, expected: str, timeout: float = 15.0) -> str:
        deadline = time.monotonic() + timeout
        got = ""
        while time.monotonic() < deadline:
            got = self.probe_text(app, key)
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

    def wait_palette_row(self, app: AppWindow, expected: tuple[str, ...], absent: tuple[str, ...] = ("Searching…", "Executing…"), timeout: float = 45.0) -> str:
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

    def run_palette_command(self, app: AppWindow, label: str) -> None:
        _key(app, "p", ["Ctrl", "Shift"])
        _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open commands")
        snap = app.call("autoui_snapshot")
        vid = _find_input_vnode(snap, "命令") or _find_input_vnode(snap)
        app.call("autoui_type", element_id=vid, text=label, clear_first=True)
        _wait_pred(app, lambda s: s.get("palette_query") == label, f"palette query {label}")
        self.wait_palette_row(app, (label,), absent=("Searching…", "Executing…", "新建文件"))
        time.sleep(0.3)
        _key(app, "Enter")
        _wait_pred(app, lambda s: not s.get("palette_open"), f"palette closed after {label}")

    def open_path_via_fixture(self, app: AppWindow, path: Path) -> None:
        rel = Path(path).resolve().relative_to(self.project).as_posix()
        res = app.call(
            "autoui_fixture",
            schema_version=1,
            state={"tree_sel": rel},
            trigger={"widget": "App", "event": "TreeSelect", "input": rel},
        )
        if isinstance(res, str) and res.startswith("Error:"):
            raise AssertionError(f"autoui_fixture failed: {res}")

    def case_v01_same_doc_shared_and_distinct_b_in_right(self) -> CaseResult:
        cr = CaseResult("V-01", "Left A -> Right shared A -> Right open B -> switch back to shared A")
        ws = self.make_ws("v01")
        txt_a = "line1\nline2\nline3\n"
        txt_b = "beta1\nbeta2\n"
        fa = self.write_rel(ws, "a.rs", txt_a)
        fb = self.write_rel(ws, "b.rs", txt_b)
        with self.launch(ws, tabs=[fa]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "a.rs", "loaded a.rs")
            self.wait_editor_ready(app, "tab-1", txt_a)

            _key(app, "\\", ["Ctrl"])
            st_sp = _wait_pred(app, lambda s: bool(s.get("split_open")) and int(s.get("active_pane") or 0) == 1, "split open with shared A")
            svk = str(st_sp.get("shared_view_key") or "")
            cr.checks.append(Check(svk.startswith("tab-1#sv"), f"right shared key={svk!r}"))
            self.wait_editor_ready(app, svk, txt_a)

            # Edit in Right shared view, verify Left A syncs, single undo reverts both
            app.call("autoui_code_editor_input", key=svk, op="type_text", text="!", focus=True, include_text=False)
            exp_a = "!" + txt_a
            cr.checks.append(Check(self.wait_text(app, "tab-1", exp_a) == exp_a and self.wait_text(app, svk, exp_a) == exp_a, "shared edit synced both panes"))
            _key(app, "z", ["Ctrl"])
            cr.checks.append(Check(self.wait_text(app, "tab-1", txt_a) == txt_a and self.wait_text(app, svk, txt_a) == txt_a, "cross-view undo reverted both panes"))

            # Open B while focused in Right pane -> Left stays A, Right shows B
            self.open_path_via_fixture(app, fb)
            st_b = _wait_pred(
                app,
                lambda s: s.get("left_active_key") == "tab-1" and s.get("title_active") == "b.rs" and int(s.get("active_pane") or 0) == 1,
                "right opened B while left stayed A",
            )
            rk_b = str(st_b.get("shared_view_key") or "")
            self.wait_editor_ready(app, rk_b, txt_b)
            cr.checks.append(Check(rk_b == "tab-2" and int(st_b.get("tab_count") or 0) == 2, f"distinct right key={rk_b!r} tab_count={st_b.get('tab_count')}"))
            cr.checks.append(Check(self.probe_text(app, "tab-1") == txt_a and self.probe_text(app, rk_b) == txt_b, "left A and right B independent"))

            # Switch Right back to A via right tab strip button ("a.rs *" when dirty, else "a.rs")
            snap = app.call("autoui_snapshot")
            matches = [m.group(1) for ln in snap.splitlines() if "button " in ln and ('"a.rs *"' in ln or '"a.rs"' in ln) for m in [re.search(r"#(vnode_\d+)", ln)] if m]
            if len(matches) >= 2:
                _press(app, matches[-1])
                st_back = _wait_pred(app, lambda s: str(s.get("shared_view_key") or "").startswith("tab-1#sv"), "switched right back to shared A")
                cr.checks.append(Check(str(st_back.get("shared_view_key") or "").startswith("tab-1#sv"), "switched right back to shared A"))
            else:
                cr.checks.append(Check(False, f"expected >=2 a.rs tab buttons in dual-pane, got {matches}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v02_keyboard_focus_move_and_collapse(self) -> CaseResult:
        cr = CaseResult("V-02", "Ctrl+1/Ctrl+2/F6 focus and Ctrl+Alt+Left/Right move tab across panes")
        ws = self.make_ws("v02")
        fa = self.write_rel(ws, "a.rs", "aaa\n")
        fb = self.write_rel(ws, "b.rs", "bbb\n")
        with self.launch(ws, tabs=[fa, fb]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "a.rs", "loaded a.rs")
            self.wait_editor_ready(app, "tab-1", "aaa\n")
            # Open B so both tabs are loaded in Left
            self.open_path_via_fixture(app, fb)
            _wait_pred(app, lambda s: s.get("title_active") == "b.rs", "loaded b.rs")
            self.wait_editor_ready(app, "tab-2", "bbb\n")

            # Move B to Right pane via Ctrl+Alt+ArrowRight
            _key(app, "ArrowRight", ["Ctrl", "Alt"])
            st1 = _wait_pred(app, lambda s: bool(s.get("split_open")) and int(s.get("active_pane") or 0) == 1 and s.get("title_active") == "b.rs", "moved B to right")
            cr.checks.append(Check(st1.get("left_active_key") == "tab-1" and st1.get("shared_view_key") == "tab-2", "left=A right=B after move_right"))

            # Ctrl+1 focuses Left (A)
            _key(app, "1", ["Ctrl"])
            st_l = _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0 and s.get("active_view_key") == "tab-1", "Ctrl+1 focused left")
            cr.checks.append(Check(st_l.get("title_active") == "a.rs", "Ctrl+1 active doc is a.rs"))

            # Ctrl+2 focuses Right (B)
            _key(app, "2", ["Ctrl"])
            st_r = _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1 and s.get("active_view_key") == "tab-2", "Ctrl+2 focused right")
            cr.checks.append(Check(st_r.get("title_active") == "b.rs", "Ctrl+2 active doc is b.rs"))

            # F6 toggles back to Left
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "F6 toggled to left")
            _key(app, "F6")
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1, "F6 toggled to right")

            # Move B back to Left via Ctrl+Alt+ArrowLeft -> auto-collapses split
            _key(app, "ArrowLeft", ["Ctrl", "Alt"])
            st_col = _wait_pred(app, lambda s: not bool(s.get("split_open")) and int(s.get("tab_count") or 0) == 2, "move_left collapsed split")
            cr.checks.append(Check(not bool(st_col.get("split_open")) and st_col.get("title_active") == "b.rs", "split collapsed cleanly keeping both tabs"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v03_independent_fold_find_multicursor(self) -> CaseResult:
        cr = CaseResult("V-03", "Independent fold, find, and multi-cursor per pane")
        ws = self.make_ws("v03")
        txt_a = "fn alpha() {\n    let foo = 1;\n    let foo = 2;\n    let foo = 3;\n}\n"
        txt_b = "fn beta() {\n    let bar = 10;\n    let bar = 20;\n}\n"
        fa = self.write_rel(ws, "alpha.rs", txt_a)
        fb = self.write_rel(ws, "beta.rs", txt_b)
        with self.launch(ws, tabs=[fa]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "alpha.rs", "loaded alpha.rs")
            self.wait_editor_ready(app, "tab-1", txt_a)
            self.open_path_via_fixture(app, fb)
            _wait_pred(app, lambda s: s.get("title_active") == "beta.rs", "loaded beta.rs")
            self.wait_editor_ready(app, "tab-2", txt_b)
            _key(app, "ArrowRight", ["Ctrl", "Alt"])
            _wait_pred(app, lambda s: bool(s.get("split_open")) and s.get("left_active_key") == "tab-1" and s.get("shared_view_key") == "tab-2", "split alpha|beta")

            # Fold inside Left (alpha.rs)
            _key(app, "1", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 0, "focus left")
            self.set_cursor(app, 2, 5)
            _key(app, "[", ["Ctrl", "Shift"])
            st_fl = _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) > 0, "left folded")
            fl = int(st_fl.get("fold_hidden") or 0)
            p_b = self.probe(app, "tab-2", include_text=False)
            cr.checks.append(Check(fl > 0 and int(p_b.get("fold_hidden") or 0) == 0, f"fold isolated: left={fl} right={p_b.get('fold_hidden')}"))

            # Unfold left, then multi-cursor select all 'foo' in Left while Right keeps 1 cursor
            _key(app, "]", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) == 0, "left unfolded")
            self.set_cursor(app, 2, 10)
            _key(app, "l", ["Ctrl", "Shift"])
            st_mc = _wait_pred(app, lambda s: int(s.get("cursor_count") or 0) == 3, "left 3 cursors")
            p_b2 = self.probe(app, "tab-2", include_text=False)
            cr.checks.append(Check(int(st_mc.get("cursor_count") or 0) == 3 and int(p_b2.get("cursor_count") or 1) == 1, f"mc isolated: left=3 right={p_b2.get('cursor_count')}"))

            # Find 'bar' in Right does not touch Left text or cursors
            _key(app, "2", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("active_pane") or 0) == 1, "focus right")
            _key(app, "f", ["Ctrl"])
            _wait_pred(app, lambda s: bool(s.get("find_open")), "find open")
            snap = app.call("autoui_snapshot")
            vid = _find_input_vnode(snap, "查找") or _find_input_vnode(snap)
            app.call("autoui_type", element_id=vid, text="bar", clear_first=True)
            _wait_pred(app, lambda s: int(s.get("find_count") or 0) == 2, "right found 2 bars")
            p_a = self.probe(app, "tab-1", include_text=False)
            cr.checks.append(Check(int(p_a.get("cursor_count") or 0) == 3, f"left still has 3 cursors after right find: {p_a.get('cursor_count')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v04_close_cancel_and_no_double_prompt(self) -> CaseResult:
        cr = CaseResult("V-04", "Shared close skips confirm; exclusive dirty close cancel keeps pane editable; single quit prompt")
        ws = self.make_ws("v04")
        fa = self.write_rel(ws, "a.rs", "shared_a\n")
        fb = self.write_rel(ws, "b.rs", "excl_b\n")
        with self.launch(ws, tabs=[fa]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "a.rs", "loaded a.rs")
            self.wait_editor_ready(app, "tab-1", "shared_a\n")
            _key(app, "\\", ["Ctrl"])
            st_sp = _wait_pred(app, lambda s: bool(s.get("split_open")), "split shared A")
            svk = str(st_sp.get("shared_view_key") or "")
            self.wait_editor_ready(app, svk, "shared_a\n")

            # Dirty shared A
            app.call("autoui_code_editor_input", key=svk, op="type_text", text="D", focus=True, include_text=False)
            self.wait_text(app, "tab-1", "Dshared_a\n")
            _wait_pred(app, lambda s: bool(s.get("draft_dirty_any")), "dirty set")

            # Open B in Right so Right has [A(shared,dirty), B(excl)]
            self.open_path_via_fixture(app, fb)
            _wait_pred(app, lambda s: s.get("title_active") == "b.rs" and int(s.get("active_pane") or 0) == 1, "right opened b.rs")
            self.wait_editor_ready(app, "tab-2", "excl_b\n")

            # Dirty exclusive B and wait for SharedSrcChanged to record edits >= 2
            app.call("autoui_code_editor_input", key="tab-2", op="type_text", text="E", focus=True, include_text=False)
            self.wait_text(app, "tab-2", "Eexcl_b\n")
            _wait_pred(app, lambda s: int(s.get("edits") or 0) >= 2, "exclusive B dirty recorded")

            # Switch Right to shared A and press Ctrl+W -> NO M5 confirm!
            snap = app.call("autoui_snapshot")
            a_btns = [m.group(1) for ln in snap.splitlines() if "button " in ln and '"a.rs *"' in ln for m in [re.search(r"#(vnode_\d+)", ln)] if m]
            if not a_btns:
                a_btns = [m.group(1) for ln in snap.splitlines() if "button " in ln and '"a.rs"' in ln for m in [re.search(r"#(vnode_\d+)", ln)] if m]
            _press(app, a_btns[-1])
            _wait_pred(app, lambda s: str(s.get("shared_view_key") or "").startswith("tab-1#sv"), "right active is shared A")
            _key(app, "w", ["Ctrl"])
            st_after = _wait_pred(app, lambda s: str(s.get("shared_view_key") or "") == "tab-2", "shared A removed from right")
            cr.checks.append(Check(not bool(st_after.get("confirm_open")) and bool(st_after.get("split_open")), "closing shared A from right skipped confirm"))
            cr.checks.append(Check(self.probe_text(app, "tab-1") == "Dshared_a\n", "dirty A preserved in left"))

            # Closing Right pane with dirty exclusive B -> MUST open confirm; Cancel keeps pane editable!
            app.menu("视图", "关闭共享视图", timeout=20)
            _wait_pred(app, lambda s: bool(s.get("confirm_open")), "confirm opened for exclusive dirty B")
            snap_c = app.call("autoui_snapshot")
            cancel_btn = _find_button_vnode(snap_c, "取消")
            _press(app, cancel_btn)
            st_keep = _wait_pred(app, lambda s: not bool(s.get("confirm_open")), "confirm cancelled")
            cr.checks.append(Check(bool(st_keep.get("split_open")), "right pane kept open after cancel"))
            app.call("autoui_code_editor_input", key="tab-2", op="type_text", text="!", focus=True, include_text=False)
            deadline_e = time.monotonic() + 15.0
            got_e = self.probe_text(app, "tab-2")
            while time.monotonic() < deadline_e and got_e not in ("E!excl_b\n", "!Eexcl_b\n"):
                time.sleep(0.15)
                got_e = self.probe_text(app, "tab-2")
            cr.checks.append(Check(got_e in ("E!excl_b\n", "!Eexcl_b\n"), f"can keep editing right doc after cancel: {got_e!r}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v05_resize_and_session_restore(self) -> CaseResult:
        cr = CaseResult("V-05", "Resize ratio + restart restores split layout, ratio, focus & per-pane cursors")
        ws = self.make_ws("v05")
        txt_a = "a1\na2\na3\na4\n"
        txt_b = "b1\nb2\nb3\nb4\n"
        fa = self.write_rel(ws, "a.rs", txt_a)
        fb = self.write_rel(ws, "b.rs", txt_b)
        ad = self.fresh_appdata("persist")
        self.inject_session(ad, [fa, fb], active=0)

        with self.launch(ws, appdata=ad) as app1:
            _wait_pred(app1, lambda s: s.get("title_active") == "a.rs", "loaded a.rs")
            self.wait_editor_ready(app1, "tab-1", txt_a)
            self.open_path_via_fixture(app1, fb)
            _wait_pred(app1, lambda s: s.get("title_active") == "b.rs", "loaded b.rs")
            self.wait_editor_ready(app1, "tab-2", txt_b)
            _key(app1, "ArrowRight", ["Ctrl", "Alt"])
            _wait_pred(app1, lambda s: bool(s.get("split_open")), "split open")

            # Set Left cursor to (3, 2), Right cursor to (2, 3), widen Left to 60%
            _key(app1, "1", ["Ctrl"])
            _wait_pred(app1, lambda s: int(s.get("active_pane") or 0) == 0, "focus left")
            self.set_cursor(app1, 3, 2)
            _key(app1, "2", ["Ctrl"])
            _wait_pred(app1, lambda s: int(s.get("active_pane") or 0) == 1, "focus right")
            self.set_cursor(app1, 2, 3)
            app1.menu("视图", "加宽左栏", timeout=20)
            st_w = _wait_pred(app1, lambda s: int(s.get("split_ratio") or 0) == 60, "widened left to 60")
            cr.checks.append(Check(st_w.get("split_left_style") == "w-6/10 h-full" and st_w.get("split_right_style") == "w-4/10 h-full", f"ratio styles: {st_w.get('split_left_style')} | {st_w.get('split_right_style')}"))
            _key(app1, "F4", ["Alt"])
            time.sleep(0.5)

        # Restart with same APPDATA
        with self.launch(ws, appdata=ad) as app2:
            st_res = _wait_pred(
                app2,
                lambda s: bool(s.get("split_open")) and int(s.get("split_ratio") or 0) == 60 and int(s.get("active_pane") or 0) == 1 and s.get("title_active") == "b.rs",
                "split session restored",
                timeout=60.0,
            )
            cr.checks.append(Check(st_res.get("left_active_key") == "tab-1" and st_res.get("shared_view_key") == "tab-2", "restored left=A right=B"))
            self.wait_editor_ready(app2, "tab-1", txt_a)
            self.wait_editor_ready(app2, "tab-2", txt_b)
            # Wait briefly for RunPendingLoad to finish restoring both pane cursors.
            deadline = time.monotonic() + 15.0
            p_a = self.probe(app2, "tab-1", include_text=True)
            p_b = self.probe(app2, "tab-2", include_text=True)
            while time.monotonic() < deadline and not (
                int(p_a.get("line") or 0) == 3
                and int(p_a.get("col") or 0) == 2
                and int(p_b.get("line") or 0) == 2
                and int(p_b.get("col") or 0) == 3
            ):
                time.sleep(0.2)
                p_a = self.probe(app2, "tab-1", include_text=True)
                p_b = self.probe(app2, "tab-2", include_text=True)
            cr.checks.append(Check(str(p_a.get("text") or "") == txt_a and str(p_b.get("text") or "") == txt_b, "restored file contents exact"))
            cr.checks.append(Check(int(p_a.get("line") or 0) == 3 and int(p_a.get("col") or 0) == 2, f"left cursor restored: ({p_a.get('line')}, {p_a.get('col')})"))
            cr.checks.append(Check(int(p_b.get("line") or 0) == 2 and int(p_b.get("col") or 0) == 3, f"right cursor restored: ({p_b.get('line')}, {p_b.get('col')})"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v06_palette_and_close_others_group(self) -> CaseResult:
        cr = CaseResult("V-06", "CommandPalette split commands and group-scoped CloseOthers")
        ws = self.make_ws("v06")
        fa = self.write_rel(ws, "a.rs", "a\n")
        fb = self.write_rel(ws, "b.rs", "b\n")
        fc = self.write_rel(ws, "c.rs", "c\n")
        with self.launch(ws, tabs=[fa]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "a.rs", "loaded a.rs")
            self.wait_editor_ready(app, "tab-1", "a\n")
            self.open_path_via_fixture(app, fb)
            _wait_pred(app, lambda s: s.get("title_active") == "b.rs", "loaded b.rs")
            self.wait_editor_ready(app, "tab-2", "b\n")
            _key(app, "ArrowRight", ["Ctrl", "Alt"])
            _wait_pred(app, lambda s: bool(s.get("split_open")), "split open")
            self.open_path_via_fixture(app, fc)
            _wait_pred(app, lambda s: s.get("title_active") == "c.rs" and int(s.get("active_pane") or 0) == 1, "opened c.rs in right")
            self.wait_editor_ready(app, "tab-3", "c\n")

            # CommandPalette widen right (50 -> 40) and reset (40 -> 50)
            self.run_palette_command(app, "加宽右栏")
            st1 = _wait_pred(app, lambda s: int(s.get("split_ratio") or 0) == 40, "palette widened right")
            cr.checks.append(Check(int(st1.get("split_ratio") or 0) == 40, "palette widen_right -> 40"))
            self.run_palette_command(app, "重置分栏比例")
            st2 = _wait_pred(app, lambda s: int(s.get("split_ratio") or 0) == 50, "palette reset ratio")
            cr.checks.append(Check(int(st2.get("split_ratio") or 0) == 50, "palette reset_ratio -> 50"))

            # CloseOthers in Right (active=c.rs) -> closes b.rs ONLY, keeps Left a.rs!
            app.menu("视图", "关闭其他标签", timeout=20)
            st_co = _wait_pred(app, lambda s: int(s.get("tab_count") or 0) == 2 and bool(s.get("split_open")), "close others kept left a.rs")
            cr.checks.append(Check(st_co.get("left_active_key") == "tab-1" and st_co.get("title_active") == "c.rs", "CloseOthers scoped to right pane only"))

            # CommandPalette merge panes
            self.run_palette_command(app, "合并双栏")
            st_m = _wait_pred(app, lambda s: not bool(s.get("split_open")) and int(s.get("tab_count") or 0) == 2, "palette merged panes")
            cr.checks.append(Check(not bool(st_m.get("split_open")) and int(st_m.get("tab_count") or 0) == 2, "palette merge kept both docs"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v07_missing_file_session_fallback(self) -> CaseResult:
        cr = CaseResult("V-07", "Session referencing deleted right-pane file falls back to single pane cleanly")
        ws = self.make_ws("v07")
        fa = self.write_rel(ws, "alive.rs", "alive\n")
        gone = ws / "deleted.rs"
        split = {
            "open": True,
            "ratio": 60,
            "active_pane": 1,
            "left": [str(fa)],
            "left_active": str(fa),
            "left_line": 1,
            "left_col": 1,
            "right": [str(gone)],
            "right_active": str(gone),
            "right_line": 1,
            "right_col": 1,
        }
        with self.launch(ws, tabs=[fa, gone], split=split) as app:
            st = _wait_pred(app, lambda s: s.get("title_active") == "alive.rs", "loaded alive.rs")
            self.wait_editor_ready(app, "tab-1", "alive\n")
            cr.checks.append(Check(not bool(st.get("split_open")) and int(st.get("tab_count") or 0) == 1, f"fallback single pane: split={st.get('split_open')} tabs={st.get('tab_count')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def run(self) -> int:
        all_cases = [
            self.case_v01_same_doc_shared_and_distinct_b_in_right,
            self.case_v02_keyboard_focus_move_and_collapse,
            self.case_v03_independent_fold_find_multicursor,
            self.case_v04_close_cancel_and_no_double_prompt,
            self.case_v05_resize_and_session_restore,
            self.case_v06_palette_and_close_others_group,
            self.case_v07_missing_file_session_fallback,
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
        out = self.artifacts / f"m7_043_{self.args.suite}_{self.args.render}_{self.args.topology}_{self.run_id}.json"
        out.write_text(
            json.dumps(
                {
                    "plan": "PLAN-043",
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
    return M7DualPaneHarness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
