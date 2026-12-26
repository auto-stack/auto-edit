#!/usr/bin/env python3
"""PLAN-039 (M7 current-file symbols & unified navigation history) acceptance harness.

Entry points (run from the auto-edit implementation worktree root):
    python -u -B specs/auto-edit/tests/m7_symbols_navigation.py --render av --topology merged --suite core
    python -u -B specs/auto-edit/tests/m7_symbols_navigation.py --render av --topology merged --suite full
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


NAV_FIELDS = [
    "palette_open",
    "palette_mode",
    "palette_filter_mode",
    "palette_revision",
    "palette_query",
    "palette_count",
    "palette_notice",
    "palette_last_invoked",
    "palette_invoke_count",
    "palette_reject_count",
    "palette_instance",
    "palette_session",
    "palette_query_seq",
    "palette_results_session",
    "palette_results_query_seq",
    "palette_results_query",
    "palette_symbols_count",
    "palette_symbols_source",
    "palette_symbols_rev",
    "fold_hidden",
    "nav_back_count",
    "nav_forward_count",
    "nav_last_status",
    "nav_last_reason",
    "nav_last_relocated",
    "nav_last_unfolded",
    "nav_last_scroll_line",
    "nav_pending_active",
    "goto_open",
    "goto_error",
    "fif_open",
    "fif_count",
    "tab",
    "tab_count",
    "title_active",
    "path_active",
    "active_key",
    "line",
    "col",
    "edits",
    "draft_dirty_any",
    "editor_locked",
    "loaded_bytes",
    "ws_dir",
]


def _default_artifacts() -> Path:
    root = Path("D:/autostack/plan-artifacts/plan-039")
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan039-artifacts-"))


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


def _find_button_vnode(snap: str, substr: str) -> str | None:
    for ln in snap.splitlines():
        if substr in ln and "button " in ln:
            m = re.search(r"#(vnode_\d+)", ln)
            if m:
                return m.group(1)
    return None


def _wait_pred(app: AppWindow, pred, desc: str, timeout: float = 75.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    last_diag = 0.0
    while time.monotonic() < deadline:
        try:
            st = read_state(app, NAV_FIELDS)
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


class M7SymbolsNavHarness:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.project = Path(args.project).resolve()
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m7-039-work-"))
        self.av_cache = self.artifacts / "avcache"
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.run_id = time.strftime("%Y%m%d-%H%M%S")
        self.results: list[CaseResult] = []
        self._tmp_ws: list[Path] = []

    def make_ws(self, tag: str = "ws") -> Path:
        ws = self.project / "tests" / f"_m7_039_{tag}_{self.run_id}_{os.getpid()}"
        ws.mkdir(parents=True, exist_ok=True)
        self._tmp_ws.append(ws)
        return ws

    def write_rel(self, ws: Path, rel: str, data: str) -> Path:
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data, encoding="utf-8")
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
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\plan-artifacts\plan-039\bin\auto-ui-tool.exe"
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

    def wait_snapshot(self, app: AppWindow, expected: tuple[str, ...], absent: tuple[str, ...] = ("Searching…",), timeout: float = 45.0) -> str:
        deadline = time.monotonic() + timeout
        last = ""
        while time.monotonic() < deadline:
            snap = app.call("autoui_snapshot")
            last = snap
            if all(s in snap for s in expected) and not any(s in snap for s in absent):
                return snap
            time.sleep(0.15)
        raise AssertionError(f"timeout waiting for snapshot expected={expected!r} absent={absent!r}; tail={last[-800:]!r}")

    def wait_palette_row(
        self,
        app: AppWindow,
        expected: tuple[str, ...],
        absent: tuple[str, ...] = ("Searching…", "Executing…"),
        absent_rows: tuple[str, ...] = (),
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
            if (
                all(any(s in ln for ln in btn_lines) for s in expected)
                and not any(s in snap for s in absent)
                and not any(any(s in ln for ln in btn_lines) for s in absent_rows)
            ):
                return snap
            time.sleep(0.15)
        raise AssertionError(
            f"timeout waiting for palette button row expected={expected!r} absent={absent!r} absent_rows={absent_rows!r}; tail={last[-800:]!r}"
        )

    def type_palette(self, app: AppWindow, query: str) -> dict:
        st0 = _wait_pred(app, lambda s: bool(s.get("palette_open")) and int(s.get("palette_session") or 0) > 0, "palette session ready")
        snap = app.call("autoui_snapshot")
        vid = _find_input_vnode(snap, "输入") or _find_input_vnode(snap)
        if not vid:
            raise AssertionError("palette input not found in snapshot")
        app.call("autoui_type", element_id=vid, text=query, clear_first=True)
        return _wait_pred(
            app,
            lambda s: (
                s.get("palette_open")
                and s.get("palette_query") == query
                and (
                    s.get("palette_filter_mode") != "provided"
                    or (
                        s.get("palette_results_query") == query
                        and s.get("palette_results_query_seq") == s.get("palette_query_seq")
                        and s.get("palette_results_session") == s.get("palette_session")
                    )
                )
            ),
            f"palette query={query!r}",
        )

    def goto_line(self, app: AppWindow, target: str) -> dict:
        _key(app, "g", ["Ctrl"])
        _wait_pred(app, lambda s: bool(s.get("goto_open")), "goto open")
        deadline = time.monotonic() + 12.0
        vid = None
        while time.monotonic() < deadline:
            snap = app.call("autoui_snapshot")
            m = re.search(r'input #(\w+) \{[^}]*placeholder: "行 或 行:列"', snap)
            if m:
                vid = m.group(1)
                break
            time.sleep(0.15)
        if not vid:
            raise AssertionError("goto input not found")
        app.type_into(vid, target)
        time.sleep(0.15)
        app.press("跳转", timeout=10)
        return read_state(app, NAV_FIELDS)

    def wait_editor_ready(self, app: AppWindow, key: str) -> None:
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            st = read_state(app, NAV_FIELDS)
            if st.get("editor_locked") is False and int(st.get("loaded_bytes") or 0) > 0:
                try:
                    p = json.loads(app.call("autoui_code_editor_input", key=key, op="probe", include_text=False))
                    if p.get("ok") is not False and (p.get("config") or {}).get("readonly") is not True:
                        return
                except Exception:
                    pass
            time.sleep(0.2)

    def case_v01_unicode_crossfile_symbol_and_history(self) -> CaseResult:
        cr = CaseResult("V-01", "CJK+emoji pos A -> lazy B -> 2nd duplicate symbol -> Back -> Forward")
        ws = self.make_ws("v01")
        f_a = self.write_rel(ws, "alpha.txt", "line1\n中文😀after\nline3\n")
        f_b = self.write_rel(
            ws,
            "beta.rs",
            "mod sample {\n    impl Alpha {\n        fn helper() {\n            let a = 1;\n        }\n    }\n    impl Beta {\n        fn helper() {\n            let b = 2;\n        }\n    }\n}\n",
        )
        with self.launch(ws, tabs=[f_a, f_b]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "alpha.txt", "loaded alpha.txt")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)
            # Place cursor after 中文😀 (line 2, Unicode scalar col 4).
            self.goto_line(app, "2:4")
            st_a = _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == 2 and s.get("col") == 4, "cursor at 2:4 in alpha.txt")
            cr.checks.append(Check(st_a.get("line") == 2 and st_a.get("col") == 4, f"A start=(line={st_a.get('line')}, col={st_a.get('col')})"))

            # Ctrl+P to lazy-unloaded beta.rs.
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "files", "quick open")
            self.type_palette(app, "beta.rs")
            self.wait_palette_row(app, ("beta.rs",), absent_rows=("alpha.txt",))
            time.sleep(0.35)
            _key(app, "Enter")
            st_b = _wait_pred(app, lambda s: not s.get("palette_open") and s.get("title_active") == "beta.rs" and not s.get("nav_pending_active"), "beta.rs opened and loaded")
            cr.checks.append(Check(int(st_b.get("nav_back_count") or 0) >= 1, f"back stack after Ctrl+P: {st_b.get('nav_back_count')}"))

            # Ctrl+Shift+O symbols in beta.rs -> pick SECOND duplicate helper (Beta, line 8).
            _key(app, "o", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols", "symbols palette open")
            st_sym = self.type_palette(app, "helper")
            snap_sym = self.wait_palette_row(app, ("Alpha", "Beta"))
            cr.checks.append(Check("Alpha" in snap_sym and "Beta" in snap_sym, f"both duplicate helpers disambiguated src={st_sym.get('palette_symbols_source')}"))
            time.sleep(0.35)
            _key(app, "ArrowDown")
            time.sleep(0.25)
            _key(app, "Enter")
            st_h2 = _wait_pred(app, lambda s: not s.get("palette_open") and s.get("line") == 8, "jumped to second helper line 8")
            cr.checks.append(Check(st_h2.get("line") == 8, f"second helper landed at line={st_h2.get('line')} col={st_h2.get('col')}"))

            # Back twice: first to beta.rs entry, second to alpha.txt (line 2, col 4).
            _key(app, "ArrowLeft", ["Alt"])
            st_bk1 = _wait_pred(app, lambda s: s.get("title_active") == "beta.rs" and s.get("line") == 1, "back to beta.rs top")
            _key(app, "ArrowLeft", ["Alt"])
            st_bk2 = _wait_pred(app, lambda s: s.get("title_active") == "alpha.txt" and s.get("line") == 2 and s.get("col") == 4, "back to alpha.txt 2:4")
            cr.checks.append(Check(st_bk2.get("line") == 2 and st_bk2.get("col") == 4, f"back to CJK+emoji exact pos: ({st_bk2.get('line')}, {st_bk2.get('col')})"))

            # Forward twice: back to beta.rs line 8.
            _key(app, "ArrowRight", ["Alt"])
            _wait_pred(app, lambda s: s.get("title_active") == "beta.rs" and s.get("line") == 1, "forward 1")
            _key(app, "ArrowRight", ["Alt"])
            st_fw2 = _wait_pred(app, lambda s: s.get("title_active") == "beta.rs" and s.get("line") == 8, "forward to second helper")
            cr.checks.append(Check(st_fw2.get("line") == 8, f"forward landed at beta.rs line={st_fw2.get('line')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v02_relocate_and_stale_reject(self) -> CaseResult:
        cr = CaseResult("V-02", "Relocate after line insertion & reject deleted stale symbol")
        ws = self.make_ws("v02")
        src = "fn top() {}\n" + "".join(f"// pad {i}\n" for i in range(10)) + "fn target_sym() {}\n"
        f = self.write_rel(ws, "reloc.rs", src)
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "reloc.rs", "loaded reloc.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)

            # Open symbols, read palette_symbols_rev (keep palette open to test relocation!).
            _key(app, "o", ["Ctrl", "Shift"])
            st_sym = _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols" and int(s.get("palette_symbols_count") or 0) >= 2 and int(s.get("palette_session") or 0) > 0, "symbols opened")
            rev0 = int(st_sym.get("palette_symbols_rev") or 0)
            self.type_palette(app, "target_sym")
            self.wait_palette_row(app, ("target_sym",), absent_rows=("top",))

            # Insert 3 lines at top via host code_editor_input while symbols palette holds rev0!
            app.call("autoui_code_editor_input", key=ak, op="type_text", text="\n\n\n", focus=True, include_text=False)
            _wait_pred(app, lambda s: int(s.get("line") or 0) >= 4, "inserted 3 lines")

            # Pressing Enter on stale symbol list (rev0) must relocate target_sym 12 -> 15!
            time.sleep(0.2)
            _key(app, "Enter")
            st_hit = _wait_pred(app, lambda s: not s.get("palette_open") and int(s.get("line") or 0) == 15, "jumped to relocated line 15")
            cr.checks.append(Check(st_hit.get("line") == 15 and bool(st_hit.get("nav_last_relocated")), f"relocated: line={st_hit.get('line')} relocated={st_hit.get('nav_last_relocated')} rev0={rev0}"))

            # Direct stale/deleted symbol rejection without moving cursor or pushing history.
            self.goto_line(app, "1")
            _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == 1, "at line 1")
            rej_before = int(read_state(app, NAV_FIELDS).get("palette_reject_count") or 0)
            back_before = int(read_state(app, NAV_FIELDS).get("nav_back_count") or 0)
            _key(app, "o", ["Ctrl", "Shift"])
            st_p2 = _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols" and int(s.get("palette_session") or 0) > 0, "open symbols for stale reject")
            forged = json.dumps({
                "instanceToken": st_p2.get("palette_instance"),
                "session": st_p2.get("palette_session"),
                "seq": 999,
                "querySeq": st_p2.get("palette_query_seq"),
                "baseRevision": st_p2.get("palette_revision"),
                "query": st_p2.get("palette_query"),
                "commandId": "sym:nonexistent_deleted",
            })
            app.call("autoui_fixture", schema_version=1, state={"palette_open": True}, trigger={"widget": "App", "event": "PaletteInvokeNav", "input": forged})
            st_rej = _wait_pred(app, lambda s: int(s.get("palette_reject_count") or 0) > rej_before, "stale/missing symbol rejected", timeout=95.0)
            cr.checks.append(Check(st_rej.get("line") == 1 and int(st_rej.get("nav_back_count") or 0) == back_before and bool(st_rej.get("palette_open")), f"rejected cleanly: line={st_rej.get('line')} back={st_rej.get('nav_back_count')} open={st_rej.get('palette_open')}"))
            _key(app, "Escape")
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v03_closed_reopen_and_deleted_missing(self) -> CaseResult:
        cr = CaseResult("V-03", "Reopen closed file on Back/Forward & missing deleted file")
        ws = self.make_ws("v03")
        f_a = self.write_rel(ws, "a_src.rs", "fn a_one() {}\n" + "".join(f"// a{i}\n" for i in range(15)) + "fn a_two() {}\n")
        f_b = self.write_rel(ws, "b_dst.rs", "fn b_one() {}\n" + "".join(f"// b{i}\n" for i in range(15)) + "fn b_two() {}\n")
        with self.launch(ws, tabs=[f_a, f_b]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "a_src.rs", "loaded a_src.rs")
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "files", "quick open")
            self.type_palette(app, "b_dst.rs")
            self.wait_snapshot(app, ("b_dst.rs",))
            time.sleep(0.25)
            _key(app, "Enter")
            _wait_pred(app, lambda s: not s.get("palette_open") and s.get("title_active") == "b_dst.rs" and not s.get("nav_pending_active"), "opened b_dst.rs")
            self.goto_line(app, "17")
            _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == 17, "at b_dst.rs line 17")

            # Go back to a_src.rs, then close b_dst.rs? Simpler: go to line 1 in a_src.rs via Back, close a_src.rs, Forward!
            _key(app, "ArrowLeft", ["Alt"])
            _wait_pred(app, lambda s: s.get("title_active") == "b_dst.rs" and s.get("line") == 1, "back to b_dst.rs line 1")
            _key(app, "ArrowLeft", ["Alt"])
            _wait_pred(app, lambda s: s.get("title_active") == "a_src.rs", "back to a_src.rs")
            # Close a_src.rs with Ctrl+W, then Back won't have a_src.rs; instead close b_dst.rs while on a_src.rs by switching first.
            _key(app, "ArrowRight", ["Alt"])
            _wait_pred(app, lambda s: s.get("title_active") == "b_dst.rs", "forward to b_dst.rs")
            _key(app, "w", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("tab_count") or 0) == 1 and s.get("title_active") == "a_src.rs", "closed b_dst.rs")

            # Forward should reopen b_dst.rs automatically (Wait: top of fwd is b_dst.rs line 17 if we went forward once -> b_dst.rs line 1).
            _key(app, "ArrowRight", ["Alt"])
            st_re = _wait_pred(app, lambda s: s.get("title_active") == "b_dst.rs" and int(s.get("tab_count") or 0) == 2 and not s.get("nav_pending_active"), "reopened closed b_dst.rs")
            cr.checks.append(Check(int(st_re.get("line") or 0) == 17, f"reopened b_dst.rs at line={st_re.get('line')}"))

            # Delete b_dst.rs from disk, close tab, then Forward -> graceful missing!
            _key(app, "ArrowLeft", ["Alt"])
            _wait_pred(app, lambda s: s.get("title_active") == "a_src.rs", "back to a_src.rs")
            _key(app, "Tab", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("title_active") == "b_dst.rs", "switched to b_dst.rs")
            _key(app, "w", ["Ctrl"])
            _wait_pred(app, lambda s: int(s.get("tab_count") or 0) == 1 and s.get("title_active") == "a_src.rs", "closed b_dst.rs again")
            f_b.unlink()
            _key(app, "ArrowRight", ["Alt"])
            st_miss = _wait_pred(app, lambda s: s.get("nav_last_status") == "missing", "graceful missing status")
            cr.checks.append(Check(st_miss.get("title_active") == "a_src.rs" and int(st_miss.get("tab_count") or 0) == 1, f"missing handled safely: tab={st_miss.get('title_active')} status={st_miss.get('nav_last_status')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v04_fold_unfold_and_readonly(self) -> CaseResult:
        cr = CaseResult("V-04", "Jump into folded region unfolds and scrolls with zero dirty")
        ws = self.make_ws("v04")
        # ActFold calls code_editor_fold_toggle(key, 2) which is 1-based (line 2).
        lines = ["// line 1", "mod folded_block {"]
        lines += [f"    // pad {i}" for i in range(5)]
        lines.append("    fn inside_folded() {}")
        lines += [f"    // pad_after {i}" for i in range(30)]
        lines.append("}")
        lines += [f"// tail {i}" for i in range(30)]
        lines.append("fn bottom_sym() {}")
        f = self.write_rel(ws, "fold.rs", "\n".join(lines) + "\n")
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "fold.rs", "loaded fold.rs")
            ak = str(st0.get("active_key") or "tab-1")
            self.wait_editor_ready(app, ak)
            edits0 = int(read_state(app, NAV_FIELDS).get("edits") or 0)

            ok_fold = app.menu("视图", "折叠切换", timeout=20)
            st_f = _wait_pred(app, lambda s: int(s.get("fold_hidden") or 0) > 0, f"folded block (menu={ok_fold})")
            cr.checks.append(Check(int(st_f.get("fold_hidden") or 0) > 0, f"fold_hidden={st_f.get('fold_hidden')}"))

            _key(app, "o", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols", "symbols open for inside_folded")
            self.type_palette(app, "inside_folded")
            self.wait_palette_row(app, ("inside_folded",), absent_rows=("bottom_sym",))
            time.sleep(0.35)
            _key(app, "Enter")
            st_in = _wait_pred(app, lambda s: not s.get("palette_open") and int(s.get("line") or 0) == 8, "jumped inside folded block")
            cr.checks.append(Check(bool(st_in.get("nav_last_unfolded")) and int(st_in.get("fold_hidden") or 0) == 0, f"unfolded={st_in.get('nav_last_unfolded')} fold_hidden={st_in.get('fold_hidden')}"))

            _key(app, "o", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols" and int(s.get("palette_session") or 0) > 0, "symbols open for bottom_sym")
            self.type_palette(app, "bottom_sym")
            self.wait_palette_row(app, ("bottom_sym",), absent_rows=("inside_folded",))
            time.sleep(0.35)
            _key(app, "Enter")
            try:
                st_bot = _wait_pred(app, lambda s: not s.get("palette_open") and int(s.get("line") or 0) >= 70, "jumped to bottom_sym", timeout=45.0)
            except AssertionError as e:
                snap_dbg = app.call("autoui_snapshot")
                raise AssertionError(f"{e}\nsnap_tail={snap_dbg[-1000:]!r}") from e
            cr.checks.append(Check(int(st_bot.get("nav_last_scroll_line") or 0) > 0, f"scrolled to bottom_sym: line={st_bot.get('line')} scroll={st_bot.get('nav_last_scroll_line')}"))
            cr.checks.append(Check(not bool(st_bot.get("draft_dirty_any")) and int(st_bot.get("edits") or 0) == edits0, f"readonly jump: draft_dirty={st_bot.get('draft_dirty_any')} edits={edits0}->{st_bot.get('edits')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v05_history_hygiene_and_branch_clear(self) -> CaseResult:
        cr = CaseResult("V-05", "Cancel/invalid/cursor move don't push; new jump clears forward")
        ws = self.make_ws("v05")
        f = self.write_rel(ws, "hygiene.rs", "".join(f"// line {i + 1}\n" for i in range(50)))
        with self.launch(ws, tabs=[f]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "hygiene.rs", "loaded")
            # Cancel Ctrl+Shift+O with Escape
            _key(app, "o", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open"), "palette open")
            _key(app, "Escape")
            st_c = _wait_pred(app, lambda s: not s.get("palette_open"), "palette cancelled")
            cr.checks.append(Check(int(st_c.get("nav_back_count") or 0) == 0, f"cancel no push: back={st_c.get('nav_back_count')}"))

            # Invalid Ctrl+G line 999
            self.goto_line(app, "999")
            st_err = _wait_pred(app, lambda s: str(s.get("goto_error") or "") != "", "invalid goto error")
            cr.checks.append(Check(int(st_err.get("nav_back_count") or 0) == 0, f"invalid goto no push: back={st_err.get('nav_back_count')}"))
            _key(app, "Escape")
            _wait_pred(app, lambda s: not s.get("goto_open"), "goto closed")

            # Valid chain: 1 -> 20 -> 40
            self.goto_line(app, "20")
            _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == 20, "at line 20")
            self.goto_line(app, "40")
            st_40 = _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == 40, "at line 40")
            cr.checks.append(Check(int(st_40.get("nav_back_count") or 0) == 2, f"chain back_count={st_40.get('nav_back_count')}"))

            # Back to 20 (fwd=1), then new jump to 5 -> fwd cleared!
            _key(app, "ArrowLeft", ["Alt"])
            st_20 = _wait_pred(app, lambda s: s.get("line") == 20 and int(s.get("nav_forward_count") or 0) == 1, "back to 20")
            cr.checks.append(Check(int(st_20.get("nav_forward_count") or 0) == 1, f"after back fwd={st_20.get('nav_forward_count')}"))
            self.goto_line(app, "5")
            st_5 = _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == 5, "new jump to 5")
            cr.checks.append(Check(int(st_5.get("nav_forward_count") or 0) == 0, f"new jump cleared fwd={st_5.get('nav_forward_count')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v06_plain_text_no_external_service(self) -> CaseResult:
        cr = CaseResult("V-06", "Plain text shows no-symbols notice without external service; Ctrl+G works")
        ws = self.make_ws("v06")
        f = self.write_rel(ws, "notes.txt", "first line\nsecond line\nthird line\n")
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "notes.txt", "loaded")
            self.wait_editor_ready(app, str(st0.get("active_key") or "tab-1"))
            _key(app, "o", ["Ctrl", "Shift"])
            st_s = _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols", "symbols open")
            cr.checks.append(Check(st_s.get("palette_symbols_source") == "none" and int(st_s.get("palette_symbols_count") or 0) == 0 and "Ctrl+G" in str(st_s.get("palette_notice") or ""), f"source={st_s.get('palette_symbols_source')} count={st_s.get('palette_symbols_count')} notice={st_s.get('palette_notice')!r}"))
            _key(app, "Escape")
            _wait_pred(app, lambda s: not s.get("palette_open"), "palette closed")
            self.goto_line(app, "3")
            st_g = _wait_pred(app, lambda s: not s.get("goto_open") and s.get("line") == 3, "goto line 3")
            cr.checks.append(Check(int(st_g.get("nav_back_count") or 0) == 1, f"Ctrl+G history back={st_g.get('nav_back_count')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v07_multilang_nested_and_mixed_history(self) -> CaseResult:
        cr = CaseResult("V-07", "Nested Python/Markdown symbols & unified goto/symbol stack")
        ws = self.make_ws("v07")
        f_py = self.write_rel(ws, "demo.py", "class Runner:\n    def execute(self):\n        return 1\n\ndef standalone():\n    return 2\n")
        f_md = self.write_rel(ws, "guide.md", "# Title\n## Section A\n### Deep\n")
        with self.launch(ws, tabs=[f_py, f_md]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "demo.py", "loaded demo.py")
            self.wait_editor_ready(app, str(st0.get("active_key") or "tab-1"))
            _key(app, "o", ["Ctrl", "Shift"])
            st_py = _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols" and int(s.get("palette_symbols_count") or 0) == 3, "py symbols")
            snap_py = self.wait_snapshot(app, ("Runner", "execute", "standalone"))
            cr.checks.append(Check("execute" in snap_py and "Runner" in snap_py, f"py count={st_py.get('palette_symbols_count')}"))
            _key(app, "Escape")
            _wait_pred(app, lambda s: not s.get("palette_open"), "closed")

            # Jump via Ctrl+P to guide.md, inspect Markdown heading symbols, jump to Deep (line 3), Back to demo.py!
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "files", "quick open")
            self.type_palette(app, "guide.md")
            self.wait_palette_row(app, ("guide.md",), absent_rows=("demo.py",))
            time.sleep(0.35)
            _key(app, "Enter")
            _wait_pred(app, lambda s: not s.get("palette_open") and s.get("title_active") == "guide.md" and not s.get("nav_pending_active") and int(s.get("nav_back_count") or 0) >= 1, "opened guide.md")
            _key(app, "o", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "symbols" and int(s.get("palette_symbols_count") or 0) == 3, "md symbols")
            self.type_palette(app, "Deep")
            self.wait_palette_row(app, ("Deep",), absent_rows=("Title",))
            time.sleep(0.35)
            _key(app, "Enter")
            st_md = _wait_pred(app, lambda s: not s.get("palette_open") and s.get("line") == 3 and int(s.get("nav_back_count") or 0) >= 2, "jumped to Deep line 3")
            cr.checks.append(Check(int(st_md.get("nav_back_count") or 0) >= 2, f"unified back stack={st_md.get('nav_back_count')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def run(self) -> int:
        all_cases = [
            self.case_v01_unicode_crossfile_symbol_and_history,
            self.case_v02_relocate_and_stale_reject,
            self.case_v03_closed_reopen_and_deleted_missing,
            self.case_v04_fold_unfold_and_readonly,
            self.case_v05_history_hygiene_and_branch_clear,
            self.case_v06_plain_text_no_external_service,
            self.case_v07_multilang_nested_and_mixed_history,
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
            for c in res.checks:
                print(f"   - {'ok' if c.passed else 'BAD'}: {c.detail[:400]}", flush=True)
            if res.error:
                print(f"   ! error: {res.error[-1800:]}", flush=True)
        shutil.rmtree(self.work, ignore_errors=True)
        for _w in self._tmp_ws:
            shutil.rmtree(_w, ignore_errors=True)
        passed = sum(1 for r in self.results if r.passed)
        failed = sum(1 for r in self.results if not r.passed)
        report = {
            "plan": "PLAN-039",
            "suite": self.args.suite,
            "render": self.args.render,
            "topology": self.args.topology,
            "elapsed_s": round(time.monotonic() - t0_suite, 2),
            "passed": passed,
            "failed": failed,
        }
        out = self.artifacts / f"m7_039_{self.args.suite}_{self.args.render}_{self.args.topology}_{self.run_id}.json"
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nReport: {out}\nSummary: {passed} passed, {failed} failed", flush=True)
        return 0 if failed == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", choices=("av", "rs"), default="av")
    ap.add_argument("--topology", choices=("merged", "split"), default="merged")
    ap.add_argument("--suite", choices=("core", "full"), default="core")
    ap.add_argument("--cases", default="")
    ap.add_argument("--project", default=str(PROJECT_DEFAULT))
    ap.add_argument("--artifacts", default="")
    args = ap.parse_args()
    return M7SymbolsNavHarness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
