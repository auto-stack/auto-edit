#!/usr/bin/env python3
"""PLAN-038 (M7 command palette & quick open) acceptance harness.

Entry points (run from the auto-edit implementation worktree root):
    python -u -B specs/auto-edit/tests/m7_command_palette.py --render av --topology merged --suite core
    python -u -B specs/auto-edit/tests/m7_command_palette.py --render av --topology merged --suite full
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

from desktop_mcp import find_button_by_text, pick_free_port  # noqa: E402
from m5_document_safety import AppWindow, CaseResult, Check, AUTO_DEFAULT  # noqa: E402
from m6_daily_editing import read_state  # noqa: E402


PALETTE_FIELDS = [
    "palette_open",
    "palette_mode",
    "palette_filter_mode",
    "palette_revision",
    "palette_query",
    "palette_count",
    "palette_truncated",
    "palette_scanned",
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
    "palette_error",
    "tab",
    "tab_count",
    "title_active",
    "path_active",
    "active_key",
    "pref_wrap",
    "console_open",
    "find_open",
    "edits",
    "ws_dir",
]


def _default_artifacts() -> Path:
    root = Path("D:/autostack/plan-artifacts/plan-038")
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan038-artifacts-"))


def _find_palette_input(snap: str) -> str | None:
    # Match an input node inside the CommandPalette dialog (either placeholder or last input in snapshot).
    lines = snap.splitlines()
    last_input = None
    for ln in lines:
        if "输入命令名或关键字" in ln or "输入文件名或相对路径" in ln:
            m = re.search(r"#(vnode_\d+)", ln)
            if m:
                return m.group(1)
        if re.search(r"\binput\s+#(vnode_\d+)", ln):
            m = re.search(r"#(vnode_\d+)", ln)
            if m:
                last_input = m.group(1)
    return last_input


def _find_item_button(snap: str, substr: str) -> str | None:
    for ln in snap.splitlines():
        if substr in ln and "button" in ln:
            m = re.search(r"#(vnode_\d+)", ln)
            if m:
                return m.group(1)
    # Also scan button blocks where label is on a child text line
    lines = snap.splitlines()
    cur_btn = None
    for ln in lines:
        mb = re.search(r"\bbutton\s+#(vnode_\d+)", ln)
        if mb:
            cur_btn = mb.group(1)
        if substr in ln and cur_btn:
            return cur_btn
    return None


def _key(app: AppWindow, key: str, mods: list[str] | None = None) -> None:
    app.call("autoui_keyboard", key=key, modifiers=mods or [])


def _wait_pred(app: AppWindow, pred, desc: str, timeout: float = 60.0):
    deadline = time.monotonic() + timeout
    last = None
    last_diag_check = 0.0
    while time.monotonic() < deadline:
        try:
            st = read_state(app, PALETTE_FIELDS)
            last = st
            if pred(st):
                return st
        except Exception as e:
            last = repr(e)
        now = time.monotonic()
        if now - last_diag_check >= 2.0:
            last_diag_check = now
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
    try:
        diag = json.loads(app.call("autoui_host_diag"))
        errs = ((diag.get("host") or {}).get("bridge") or {}).get("bridge_errors") or []
    except Exception:
        errs = []
    raise AssertionError(f"timeout waiting for {desc}; bridge_errors={errs!r}; last={last!r}")


class M7PaletteHarness:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.project = Path(args.project).resolve()
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m7-038-work-"))
        self.av_cache = self.artifacts / "avcache"
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.run_id = time.strftime("%Y%m%d-%H%M%S")
        self.results: list[CaseResult] = []
        self._tmp_ws: list[Path] = []

    def make_ws(self, tag: str = "ws") -> Path:
        ws = self.project / "tests" / f"_m7_tmp_{tag}_{self.run_id}_{os.getpid()}"
        ws.mkdir(parents=True, exist_ok=True)
        self._tmp_ws.append(ws)
        return ws

    def write_rel(self, ws: Path, rel: str, data: bytes | str) -> Path:
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        return p

    def fresh_appdata(self, tag: str = "ad") -> Path:
        ad = Path(tempfile.mkdtemp(prefix=f"{tag}-", dir=str(self.work)))
        (ad / "auto-edit-state").mkdir(parents=True, exist_ok=True)
        return ad

    def inject_session(self, appdata: Path, ws: Path, tabs: list[Path], active: int = 0, recents: list[Path] | None = None) -> None:
        body = {
            "ws_dir": os.path.normpath(str(self.project)),
            "open_count": len(tabs),
            "active": active,
            "tabs": [{"path": str(p), "title": p.name, "cline": 1, "ccol": 1} for p in tabs],
            "recents": [{"path": str(p), "title": p.name} for p in (recents or [])],
        }
        (appdata / "auto-edit-session.json").write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")

    @contextlib.contextmanager
    def launch(self, ws: Path, appdata: Path | None = None, tabs: list[Path] | None = None, recents: list[Path] | None = None):
        ad = appdata or self.fresh_appdata()
        if tabs is not None or recents is not None:
            self.inject_session(ad, ws, tabs or [], active=0, recents=recents)
        extra_env = {
            "AUTO_EDIT_STATE_DIR": str(ad / "auto-edit-state"),
            "AUTO_PROJECT_DIR": str(ws),
            "AUTO_AV_CACHE_DIR": str(self.av_cache),
            "AUTO_APE_ROOT": "",
            "AUTOUI_TEST_FIXTURES": "1",
            "AUTO_UI_CHECKED_TIMEOUT_MS": "90000",
        }
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\plan-artifacts\plan-038\bin\auto-ui-tool.exe"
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

    def wait_snapshot(self, app: AppWindow, expected: tuple[str, ...], absent: tuple[str, ...] = ("Searching…",), timeout: float = 40.0) -> str:
        deadline = time.monotonic() + timeout
        last = ""
        while time.monotonic() < deadline:
            snap = app.call("autoui_snapshot")
            last = snap
            if all(s in snap for s in expected) and not any(s in snap for s in absent):
                return snap
            time.sleep(0.15)
        raise AssertionError(f"timeout waiting for snapshot expected={expected!r} absent={absent!r}; tail={last[-800:]!r}")

    def type_editor_ready(self, app: AppWindow, key: str, text: str, pre_edits: int = 0) -> dict:
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            st = read_state(app, ["editor_locked", "loaded_bytes", "edits"])
            if st.get("editor_locked") is False:
                try:
                    p = json.loads(app.call("autoui_code_editor_input", key=key, op="probe", include_text=False))
                    cfg = p.get("config") or {}
                    if cfg.get("readonly") is not True:
                        break
                except Exception:
                    pass
            time.sleep(0.25)
        app.call("autoui_code_editor_input", key=key, op="type_text", text=text, focus=True, include_text=False)
        ed_deadline = time.monotonic() + 20.0
        while time.monotonic() < ed_deadline:
            _key(app, "Control")
            time.sleep(0.5)
            st = read_state(app, PALETTE_FIELDS)
            if int(st.get("edits") or 0) > pre_edits:
                return st
        raise AssertionError(f"timeout waiting for edits > {pre_edits}")

    def type_palette_query(self, app: AppWindow, query: str) -> dict:
        _wait_pred(
            app,
            lambda s: bool(s.get("palette_open")) and int(s.get("palette_session") or 0) > 0,
            "palette session initialized before typing",
            timeout=40.0,
        )
        deadline = time.monotonic() + 20.0
        inp_id = None
        while time.monotonic() < deadline:
            snap = app.call("autoui_snapshot")
            inp_id = _find_palette_input(snap)
            if inp_id:
                break
            time.sleep(0.15)
        if not inp_id:
            raise AssertionError("CommandPalette input not found in snapshot")
        app.call("autoui_type", element_id=inp_id, text=query, clear_first=True)
        st = _wait_pred(
            app,
            lambda s: s.get("palette_open")
            and s.get("palette_query") == query
            and (
                s.get("palette_filter_mode") != "provided"
                or (
                    s.get("palette_results_query") == query
                    and s.get("palette_results_query_seq") == s.get("palette_query_seq")
                    and s.get("palette_results_session") == s.get("palette_session")
                )
            ),
            f"palette query settled={query!r}",
            timeout=40.0,
        )
        return st

    # ---- Cases ----
    def case_v01_commands_and_focus(self) -> CaseResult:
        cr = CaseResult("V-01", "Ctrl+Shift+P bilingual search, execute parity, focus restore")
        ws = self.make_ws("v01")
        f = self.write_rel(ws, "hello.txt", "hello world\n")
        with self.launch(ws, tabs=[f]) as app:
            st0 = _wait_pred(app, lambda s: s.get("tab_count", 0) >= 1 and s.get("title_active") == "hello.txt", "loaded hello.txt")
            wrap0 = bool(st0.get("pref_wrap"))
            _key(app, "p", ["Ctrl", "Shift"])
            st_open = _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette commands open")
            cr.checks.append(Check(True, "Ctrl+Shift+P opens commands mode", st_open.get("palette_count")))
            self.type_palette_query(app, "软换行")
            self.wait_snapshot(app, ("切换软换行",), absent=("Searching…", "新建文件"))
            time.sleep(0.25)
            _key(app, "Enter")
            st_after = _wait_pred(app, lambda s: not s.get("palette_open") and bool(s.get("pref_wrap")) != wrap0, "wrap toggled via Chinese query")
            cr.checks.append(Check(st_after.get("palette_last_invoked") == "view.toggle-wrap", f"invoked={st_after.get('palette_last_invoked')} wrap={wrap0}->{st_after.get('pref_wrap')}"))

            # Toggle back via English keyword "wrap"
            _key(app, "p", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "reopen palette")
            self.type_palette_query(app, "wrap")
            self.wait_snapshot(app, ("切换软换行",), absent=("Searching…", "新建文件"))
            time.sleep(0.25)
            _key(app, "Enter")
            st_back = _wait_pred(app, lambda s: not s.get("palette_open") and bool(s.get("pref_wrap")) == wrap0, "wrap toggled back via English query")
            cr.checks.append(Check(True, f"English keyword toggled wrap back to {st_back.get('pref_wrap')}"))

            # Editor focus restore check (direct input after closing palette)
            edits0 = int(st_back.get("edits") or 0)
            ak = str(st_back.get("active_key") or "tab-1")
            st_ed = self.type_editor_ready(app, ak, "x", pre_edits=edits0)
            cr.checks.append(Check(True, f"edits {edits0}->{st_ed.get('edits')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v02_disabled_commands(self) -> CaseResult:
        cr = CaseResult("V-02", "Zero-tab disabled commands reject direct/forged invocation")
        ws = self.make_ws("v02")
        with self.launch(ws, tabs=[]) as app:
            st0 = _wait_pred(app, lambda s: s.get("ws_dir") != "", "workspace ready")
            # Close startup blank tab if present
            if int(st0.get("tab_count") or 0) > 0:
                _key(app, "w", ["Ctrl"])
                st0 = _wait_pred(app, lambda s: int(s.get("tab_count") or 0) == 0, "zero tabs")
            _key(app, "p", ["Ctrl", "Shift"])
            st_open = _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "commands" and int(s.get("palette_session") or 0) > 0, "palette open at zero tabs")
            self.type_palette_query(app, "file.save")
            time.sleep(0.25)
            snap = app.call("autoui_snapshot")
            btn = _find_item_button(snap, "保存")
            cr.checks.append(Check(btn is not None, f"save item visible (disabled) btn={btn}"))
            # Direct Enter should NOT run disabled command
            inv0 = int(st_open.get("palette_invoke_count") or 0)
            _key(app, "Enter")
            time.sleep(0.4)
            st_after = read_state(app, PALETTE_FIELDS)
            cr.checks.append(Check(bool(st_after.get("palette_open")) and int(st_after.get("palette_invoke_count") or 0) == inv0, f"disabled save not invoked: open={st_after.get('palette_open')} inv={st_after.get('palette_invoke_count')}"))

            # Forged handler call via registered autoui_fixture trigger (PaletteInvoke)
            rej0 = int(st_after.get("palette_reject_count") or 0)
            forged = json.dumps({
                "instanceToken": st_after.get("palette_instance"),
                "session": st_after.get("palette_session"),
                "seq": 999,
                "querySeq": st_after.get("palette_query_seq"),
                "baseRevision": st_after.get("palette_revision"),
                "query": st_after.get("palette_query"),
                "commandId": "file.save",
            })
            fx_res = app.call("autoui_fixture", schema_version=1, state={"palette_open": True}, trigger={"widget": "App", "event": "PaletteInvoke", "input": forged})
            st_rej = _wait_pred(app, lambda s: int(s.get("palette_reject_count") or 0) > rej0, f"forged disabled command rejected (fx={fx_res!r})", timeout=95.0)
            cr.checks.append(Check(int(st_rej.get("palette_invoke_count") or 0) == inv0, f"reject_count {rej0}->{st_rej.get('palette_reject_count')} invoke_count={st_rej.get('palette_invoke_count')}"))
            _key(app, "Escape")
            _wait_pred(app, lambda s: not s.get("palette_open"), "palette closed")
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v03_deep_duplicate_and_dirty_tab(self) -> CaseResult:
        cr = CaseResult("V-03", "Quick Open >4-level deep duplicate filenames & dirty tab preservation")
        ws = self.make_ws("v03")
        f1 = self.write_rel(ws, "level1/level2/level3/level4/level5/shared.txt", "FIRST_SHARED\n")
        f2 = self.write_rel(ws, "other/sub/deep/a/b/shared.txt", "SECOND_SHARED\n")
        with self.launch(ws, tabs=[f1]) as app:
            st0 = _wait_pred(app, lambda s: s.get("title_active") == "shared.txt", "loaded f1")
            ak = str(st0.get("active_key") or "tab-1")
            # Dirty f1 without saving
            self.type_editor_ready(app, ak, "DIRTY_", pre_edits=0)

            # Open Quick Open via Ctrl+P
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "files" and int(s.get("palette_session") or 0) > 0, "quick open opened")
            st_q = self.type_palette_query(app, "shared.txt")
            snap = self.wait_snapshot(app, ("level1/level2/level3/level4/level5", "other/sub/deep/a/b"), absent=("Searching…",))
            has_dir1 = "level1/level2/level3/level4/level5" in snap
            has_dir2 = "other/sub/deep/a/b" in snap
            has_dirty = "●" in snap
            cr.checks.append(Check(has_dir1 and has_dir2, f"both deep dirs disambiguated: d1={has_dir1} d2={has_dir2} count={st_q.get('palette_count')}"))
            cr.checks.append(Check(has_dirty, f"dirty marker shown: {has_dirty}"))

            # Select the second (unopened) shared.txt
            time.sleep(0.25)
            _key(app, "ArrowDown")
            time.sleep(0.35)
            _key(app, "Enter")
            st_f2 = _wait_pred(app, lambda s: not s.get("palette_open") and int(s.get("tab_count") or 0) == 2 and "other" in str(s.get("path_active") or "").replace("\\", "/"), "second shared.txt opened")
            cr.checks.append(Check(True, f"opened f2: {st_f2.get('path_active')}"))

            # Reopen Quick Open, select dirty f1 (ranked first!) and verify unsaved DIRTY_ edit survived!
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and s.get("palette_mode") == "files" and int(s.get("palette_session") or 0) > 0, "quick open reopened")
            self.type_palette_query(app, "shared.txt")
            self.wait_snapshot(app, ("level1/level2/level3/level4/level5", "●"), absent=("Searching…",))
            time.sleep(0.25)
            _key(app, "Enter")
            st_f1 = _wait_pred(app, lambda s: not s.get("palette_open") and "level5" in str(s.get("path_active") or "").replace("\\", "/"), "returned to dirty f1")
            ak1 = str(st_f1.get("active_key") or "tab-1")
            probe = json.loads(app.call("autoui_code_editor_input", key=ak1, op="probe", include_text=True))
            txt = str(probe.get("text") or "")
            cr.checks.append(Check("DIRTY_" in txt and "FIRST_SHARED" in txt, f"dirty edit preserved: {txt[:40]!r}"))
            cr.checks.append(Check(f1.read_bytes() == b"FIRST_SHARED\n", "disk untouched"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v04_stale_query_cancel_reopen(self) -> CaseResult:
        cr = CaseResult("V-04", "Fast query rewrite, cancel & reopen stale-result guard")
        ws = self.make_ws("v04")
        self.write_rel(ws, "alpha_one.txt", "a\n")
        self.write_rel(ws, "beta_two.txt", "b\n")
        self.write_rel(ws, "gamma_three.txt", "g\n")
        with self.launch(ws, tabs=[]) as app:
            _wait_pred(app, lambda s: s.get("ws_dir") != "", "ready")
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and int(s.get("palette_session") or 0) > 0, "open quick open")
            self.type_palette_query(app, "alpha")
            self.type_palette_query(app, "beta")
            st_mid = self.type_palette_query(app, "gamma")
            snap_g = self.wait_snapshot(app, ("gamma_three.txt",), absent=("Searching…", "alpha_one.txt"))
            cr.checks.append(Check("gamma_three.txt" in snap_g and "alpha_one.txt" not in snap_g, f"latest query wins: qseq={st_mid.get('palette_query_seq')}"))
            # Cancel & reopen with new query
            _key(app, "Escape")
            _wait_pred(app, lambda s: not s.get("palette_open"), "cancelled")
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and int(s.get("palette_session") or 0) > 0, "reopened")
            st_re = self.type_palette_query(app, "beta")
            snap_b = self.wait_snapshot(app, ("beta_two.txt",), absent=("Searching…", "gamma_three.txt"))
            cr.checks.append(Check("beta_two.txt" in snap_b and "gamma_three.txt" not in snap_b, f"reopen isolated: sess={st_re.get('palette_session')}"))
            _key(app, "Enter")
            st_open = _wait_pred(app, lambda s: not s.get("palette_open") and s.get("title_active") == "beta_two.txt", "opened beta_two.txt")
            cr.checks.append(Check(True, f"active={st_open.get('title_active')}"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v05_exclusions_and_invalid_utf8(self) -> CaseResult:
        cr = CaseResult("V-05", "Directory exclusions & invalid-UTF-8 metadata-only safety")
        ws = self.make_ws("v05")
        self.write_rel(ws, "valid_needle.txt", "ok\n")
        self.write_rel(ws, "badutf8_needle.bin", b"\xff\xfe\x80\x81\x00invalid")
        for exc in (".git", "node_modules", "target", "build", "dist", "__pycache__"):
            self.write_rel(ws, f"{exc}/hidden_needle_{exc.strip('.')}.txt", "excluded\n")
        with self.launch(ws, tabs=[]) as app:
            _wait_pred(app, lambda s: s.get("ws_dir") != "", "ready")
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and int(s.get("palette_session") or 0) > 0, "open quick open")
            st_q = self.type_palette_query(app, "needle")
            snap = self.wait_snapshot(app, ("valid_needle.txt", "badutf8_needle.bin"), absent=("Searching…",))
            cr.checks.append(Check("valid_needle.txt" in snap, "valid file present"))
            cr.checks.append(Check("badutf8_needle.bin" in snap, "invalid UTF-8 file enumerated safely"))
            leaked = [e for e in (".git", "node_modules", "target", "build", "dist", "__pycache__") if f"hidden_needle_{e.strip('.')}.txt" in snap]
            cr.checks.append(Check(not leaked, f"excluded dirs absent: leaked={leaked} count={st_q.get('palette_count')}"))
            _key(app, "Escape")
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v06_truncation(self) -> CaseResult:
        cr = CaseResult("V-06", "Bounded return & truncation notice (>70 matches)")
        ws = self.make_ws("v06")
        for i in range(75):
            self.write_rel(ws, f"bulk/bulk_{i:03d}.txt", f"{i}\n")
        with self.launch(ws, tabs=[]) as app:
            _wait_pred(app, lambda s: s.get("ws_dir") != "", "ready")
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: s.get("palette_open") and int(s.get("palette_session") or 0) > 0, "open quick open")
            st_q = self.type_palette_query(app, "bulk_")
            cr.checks.append(Check(int(st_q.get("palette_count") or 0) <= 60 and bool(st_q.get("palette_truncated")), f"bounded count={st_q.get('palette_count')} trunc={st_q.get('palette_truncated')} notice={st_q.get('palette_notice')!r}"))
            st_n = self.type_palette_query(app, "bulk_065")
            snap = self.wait_snapshot(app, ("bulk_065.txt",), absent=("Searching…",))
            cr.checks.append(Check("bulk_065.txt" in snap and not bool(st_n.get("palette_truncated")), f"narrowed exact hit count={st_n.get('palette_count')} trunc={st_n.get('palette_truncated')}"))
            _key(app, "Escape")
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v07_escape_layering(self) -> CaseResult:
        cr = CaseResult("V-07", "Escape layering closes palette before find bar")
        ws = self.make_ws("v07")
        f = self.write_rel(ws, "esc.txt", "hello escape test\n")
        with self.launch(ws, tabs=[f]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "esc.txt", "loaded")
            _key(app, "f", ["Ctrl"])
            _wait_pred(app, lambda s: bool(s.get("find_open")), "find bar open")
            _key(app, "p", ["Ctrl", "Shift"])
            _wait_pred(app, lambda s: bool(s.get("palette_open")) and bool(s.get("find_open")) and int(s.get("palette_session") or 0) > 0, "palette open over find bar")
            _key(app, "Escape")
            st1 = _wait_pred(app, lambda s: not bool(s.get("palette_open")), "first Escape closed palette")
            cr.checks.append(Check(bool(st1.get("find_open")), f"find bar preserved after first Escape: find_open={st1.get('find_open')}"))
            _key(app, "Escape")
            st2 = _wait_pred(app, lambda s: not bool(s.get("find_open")), "second Escape closed find bar")
            cr.checks.append(Check(not bool(st2.get("find_open")), "find bar closed on second Escape"))
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def case_v08_recents_mru_dedup(self) -> CaseResult:
        cr = CaseResult("V-08", "Open tabs + recents MRU deduplicated ordering")
        ws = self.make_ws("v08")
        f_open = self.write_rel(ws, "opened_doc.txt", "open\n")
        f_rec = self.write_rel(ws, "recent_doc.txt", "recent\n")
        with self.launch(ws, tabs=[f_open], recents=[f_rec, f_open]) as app:
            _wait_pred(app, lambda s: s.get("title_active") == "opened_doc.txt", "loaded")
            _key(app, "p", ["Ctrl"])
            _wait_pred(app, lambda s: bool(s.get("palette_open")) and s.get("palette_mode") == "files" and int(s.get("palette_session") or 0) > 0, "quick open opened")
            self.type_palette_query(app, "")
            snap = self.wait_snapshot(app, ("opened_doc.txt", "recent_doc.txt"), absent=("Searching…",))
            # Inspect ONLY the CommandPalette dialog rows (exclude tab bar / status bar outside the dialog)
            pal_lines = snap.splitlines()
            start_idx = next((i for i, ln in enumerate(pal_lines) if "快速打开" in ln), 0)
            end_idx = next((i for i in range(start_idx, len(pal_lines)) if '"Cancel"' in pal_lines[i]), len(pal_lines))
            pal_slice = pal_lines[start_idx:end_idx]
            open_rows = [i for i, ln in enumerate(pal_slice) if "button " in ln and "opened_doc.txt" in ln]
            rec_rows = [i for i, ln in enumerate(pal_slice) if "button " in ln and "recent_doc.txt" in ln]
            cr.checks.append(Check(len(open_rows) == 1 and len(rec_rows) == 1, f"deduped palette rows: open_rows={len(open_rows)} rec_rows={len(rec_rows)}"))
            cr.checks.append(Check(bool(open_rows and rec_rows and open_rows[0] < rec_rows[0]), f"open tab precedes recent: open_idx={open_rows} rec_idx={rec_rows}"))
            _key(app, "Escape")
        cr.passed = all(c.passed for c in cr.checks)
        return cr

    def run(self) -> int:
        all_cases = [
            self.case_v01_commands_and_focus,
            self.case_v02_disabled_commands,
            self.case_v03_deep_duplicate_and_dirty_tab,
            self.case_v04_stale_query_cancel_reopen,
            self.case_v05_exclusions_and_invalid_utf8,
            self.case_v06_truncation,
            self.case_v07_escape_layering,
            self.case_v08_recents_mru_dedup,
        ]
        core_cases = [
            self.case_v01_commands_and_focus,
            self.case_v02_disabled_commands,
            self.case_v03_deep_duplicate_and_dirty_tab,
            self.case_v05_exclusions_and_invalid_utf8,
            self.case_v07_escape_layering,
        ]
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
            "plan": "PLAN-038",
            "suite": self.args.suite,
            "render": self.args.render,
            "topology": self.args.topology,
            "elapsed_s": round(time.monotonic() - t0_suite, 2),
            "passed": passed,
            "failed": failed,
        }
        out = self.artifacts / f"m7_{self.args.suite}_{self.args.render}_{self.args.topology}_{self.run_id}.json"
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
    return M7PaletteHarness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
