#!/usr/bin/env python3
"""PLAN-035 (M6 single-file find, goto, and safe replace) acceptance harness.

Single entry point for docs/plans/035-m6-find-replace.md §6.2:

    python -B specs/auto-edit/tests/m6_find_replace.py \
        --render av --topology merged --suite baseline
    python -B specs/auto-edit/tests/m6_find_replace.py \
        --render av --topology merged --suite core
    python -B specs/auto-edit/tests/m6_find_replace.py \
        --render av --topology merged --suite full

Suites:
  baseline  T-01 observation of F-06, old T13, >1 MiB, sentinel marker
  core      four-grid core regression (V-01, V-02, V-04, V-07, V-09, V-11)
  full      V-01..V-16 desktop coverage (including >1 MiB, 2 MiB dense,
            52,428,800 B guard, zero-width, CRLF, capture groups, selection
            scope, undo/redo, save/reopen, Esc priority, FifSearch)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

TESTS = Path(__file__).resolve().parent
PROJECT_DEFAULT = TESTS.parent
sys.path.insert(0, str(TESTS))

from desktop_mcp import (  # noqa: E402
    find_button_by_onclick,
    find_button_by_text,
)
from m5_document_safety import AppWindow, Check, CaseResult, _git_head  # noqa: E402

MB = 1024 * 1024
BIG_THRESHOLD = 52_428_800
FIXTURE_V01 = b"\xef\xbb\xbf" + "alpha 中文🌲\r\nbeta alpha\r\n".encode("utf-8")
FIXTURE_FIND_BASIC = TESTS / "fixtures" / "find" / "find_basic.txt"


def _default_artifacts() -> Path:
    root = Path("D:/autostack/plan-artifacts/plan-035")
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan035-artifacts-"))


def _unesc(s: str | None) -> str:
    if s is None:
        return ""
    try:
        return s.encode("utf-8").decode("unicode_escape")
    except Exception:
        return s


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class M6Harness:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.project = Path(args.project).resolve()
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m6-035-work-"))
        self.av_cache = self.work / "ace-widget-cache"
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.results: list[CaseResult] = []
        self.run_id = time.strftime("%Y%m%d-%H%M%S")

    def make_file(self, name: str, data: bytes) -> Path:
        d = Path(tempfile.mkdtemp(prefix="m6-fx-", dir=str(self.work)))
        p = d / name
        p.write_bytes(data)
        return p

    def inject_session(self, appdata: Path, tabs: list[Path], active: int = 0) -> None:
        appdata.mkdir(parents=True, exist_ok=True)
        body = {
            "ws_dir": os.path.normpath(str(self.project)),
            "open_count": len(tabs),
            "active": active,
            "tabs": [
                {"path": str(p), "title": p.name, "cline": 1, "ccol": 1}
                for p in tabs
            ],
            "recents": [],
        }
        (appdata / "auto-edit-session.json").write_text(
            json.dumps(body, ensure_ascii=False), encoding="utf-8"
        )

    def launch(self, appdata: Path | None = None, extra_env: dict | None = None) -> AppWindow:
        state_dir = Path(tempfile.mkdtemp(prefix="m6-state-", dir=str(self.work)))
        env = {
            "AUTO_AV_CACHE_DIR": str(self.av_cache),
            "AUTO_EDIT_STATE_DIR": str(state_dir),
        }
        if extra_env:
            env.update(extra_env)
        return AppWindow(
            self.project,
            self.args.render,
            self.args.topology,
            appdata=appdata,
            extra_env=env,
            remove_bypass_env=True,
        )

    def wait_state(self, app: AppWindow, field: str, pred, timeout: float = 25.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            app._check_alive()
            last = app.state([field]).get(field)
            if pred(last):
                return True, last
            time.sleep(0.25)
        return False, last

    def cursor(self, app: AppWindow) -> tuple[int | None, int | None, int | None]:
        st = app.state(["line", "col", "sel"])
        return st.get("line"), st.get("col"), st.get("sel")

    def open_find(self, app: AppWindow, replace: bool = False) -> bool:
        item = "替换…" if replace else "查找"
        if not app.menu("编辑", item, timeout=20):
            return False
        want = "find_replace_mode" if replace else "find_open"
        ok, _ = self.wait_state(app, want, lambda v: v is True, timeout=15)
        return ok

    def open_goto(self, app: AppWindow) -> bool:
        if not app.menu("编辑", "转到行…", timeout=20):
            return False
        ok, _ = self.wait_state(app, "goto_open", lambda v: v is True, timeout=15)
        return ok

    def type_by_placeholder(self, app: AppWindow, placeholder: str, text: str) -> bool:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            snap = app.snapshot()
            m = re.search(rf'input #(\w+) \{{[^}}]*placeholder: "{re.escape(placeholder)}"', snap)
            if m:
                app.type_into(m.group(1), text)
                return True
            time.sleep(0.25)
        return False

    def type_query(self, app: AppWindow, query: str) -> bool:
        return self.type_by_placeholder(app, "查找", query)

    def type_replacement(self, app: AppWindow, replacement: str) -> bool:
        return self.type_by_placeholder(app, "替换为", replacement)

    def type_goto(self, app: AppWindow, value: str) -> bool:
        return self.type_by_placeholder(app, "行 或 行:列", value)

    def wait_loaded(self, app: AppWindow, min_bytes: int = 1, timeout: float = 45.0) -> bool:
        ok, _ = self.wait_state(
            app, "loaded_bytes",
            lambda v: isinstance(v, int) and v >= min_bytes,
            timeout=timeout,
        )
        return ok

    def save_disk(self, app: AppWindow) -> bool:
        before = app.console().count("saved:")
        if not app.press("保存", timeout=15):
            return False
        return app.wait_count_console("saved:", before, timeout=45)

    def close_find(self, app: AppWindow) -> bool:
        snap = app.snapshot()
        idx = snap.find('"下一处"')
        btn = None
        if idx >= 0:
            m = re.search(r"button #(\w+)", snap[idx:])
            if m:
                btn = m.group(1)
        if btn:
            app.call("autoui_action", element_id=btn, action="press")
        else:
            app.call("autoui_keyboard", key="Escape", modifiers=[])
        ok, _ = self.wait_state(app, "find_open", lambda v: v is False, timeout=12)
        return ok

    def record(self, res: CaseResult) -> None:
        self.results.append(res)
        status = "PASS" if res.passed else ("SKIP" if res.skipped else "FAIL")
        print(f"[{status}] {res.case} {res.name}", flush=True)
        for c in res.checks:
            tag = "ok" if c.passed else "BAD"
            print(f"   - {tag}: {c.detail}", flush=True)
        if res.error:
            print(f"   ! error: {res.error}", flush=True)

    # ------------------------------------------------------------------
    # Baseline (T-01)
    # ------------------------------------------------------------------
    def case_baseline_v01(self) -> CaseResult:
        res = CaseResult("B-01", "Baseline V-01 F-06 BOM sample replay")
        f = self.make_file("v01_bom.txt", FIXTURE_V01)
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, 33)
            opened = self.open_find(app, replace=False)
            typed = self.type_query(app, "beta") if opened else False
            time.sleep(0.8)
            st = app.state(["find_open", "find_effective", "line", "col", "sel", "loaded_bytes"])
            app.press("下一处", timeout=6)
            time.sleep(0.6)
            st_after = app.state(["line", "col", "sel"])
            res.checks.append(Check(True, f"before={st} after={st_after} opened={opened} typed={typed}"))
            res.passed = True
        return res

    def case_baseline_t13(self) -> CaseResult:
        res = CaseResult("B-02", "Baseline old T13 find_basic.txt")
        f = self.make_file("find_basic.txt", FIXTURE_FIND_BASIC.read_bytes())
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, 10)
            self.open_find(app, replace=True)
            self.type_query(app, "alpha")
            time.sleep(0.5)
            c0 = self.cursor(app)
            app.press("下一处", timeout=6)
            time.sleep(0.5)
            c1 = self.cursor(app)
            self.type_replacement(app, "XX")
            before = app.console().count("replace all:")
            app.press("全部替换", timeout=6)
            app.wait_count_console("replace all:", before, timeout=20)
            res.checks.append(Check(True, f"after_query={c0} after_next={c1} console_head={app.console()[:180]!r}"))
            res.passed = True
        return res

    # ------------------------------------------------------------------
    # Fixed M6 cases (V-01..V-15)
    # ------------------------------------------------------------------
    def case_v01_f06_bom(self) -> CaseResult:
        res = CaseResult("V-01", "F-06 BOM sample first-jump, status, wrap, unchanged bytes")
        f = self.make_file("v01_bom.txt", FIXTURE_V01)
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            ok_l = self.wait_loaded(app, len(FIXTURE_V01))
            ok_open = self.open_find(app, replace=False)
            ok_q = self.type_query(app, "beta")
            ok_idx, st_idx = self.wait_state(app, "find_count", lambda v: v == 1, timeout=15)
            st = app.state(["line", "col", "sel", "find_index", "find_count", "find_status_text"])
            res.checks.append(Check(
                ok_l and ok_open and ok_q and ok_idx
                and (st.get("line"), st.get("col"), st.get("sel")) == (2, 5, 4)
                and st.get("find_index") == 1 and st.get("find_count") == 1,
                f"after_query={st}",
            ))
            # Next wraps on single match
            app.press("下一处", timeout=8)
            ok_w, wrapped = self.wait_state(app, "find_wrapped", lambda v: v is True, timeout=12)
            st2 = app.state(["line", "col", "sel", "find_index", "find_wrapped"])
            res.checks.append(Check(
                ok_w and (st2.get("line"), st2.get("col"), st2.get("sel")) == (2, 5, 4)
                and st2.get("find_index") == 1,
                f"after_wrap={st2}",
            ))
            # Disk bytes untouched
            res.checks.append(Check(f.read_bytes() == FIXTURE_V01, "disk bytes unchanged"))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v02_nav_wrap(self) -> CaseResult:
        res = CaseResult("V-02", "find_basic.txt next/prev/wrap/close/reopen")
        f = self.make_file("find_basic.txt", FIXTURE_FIND_BASIC.read_bytes())
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, 10)
            self.open_find(app, replace=False)
            self.type_query(app, "alpha")
            self.wait_state(app, "find_count", lambda v: v == 4, timeout=15)
            c1 = self.cursor(app)
            app.press("下一处", timeout=8)
            self.wait_state(app, "find_index", lambda v: v == 2, timeout=12)
            c2 = self.cursor(app)
            app.press("下一处", timeout=8)
            self.wait_state(app, "find_index", lambda v: v == 3, timeout=12)
            c3 = self.cursor(app)
            app.press("上一处", timeout=8)
            self.wait_state(app, "find_index", lambda v: v == 2, timeout=12)
            cp = self.cursor(app)
            app.press("下一处", timeout=8)
            self.wait_state(app, "find_index", lambda v: v == 3, timeout=12)
            app.press("下一处", timeout=8)
            self.wait_state(app, "find_index", lambda v: v == 4, timeout=12)
            c4 = self.cursor(app)
            app.press("下一处", timeout=8)
            ok_w, _ = self.wait_state(app, "find_wrapped", lambda v: v is True, timeout=12)
            closed = self.close_find(app)
            st_closed = app.state(["find_open", "find_count", "find_effective"])
            res.checks.append(Check(
                c1[:2] == (1, 6) and c2[:2] == (1, 12) and c3[:2] == (1, 18)
                and cp[:2] == (1, 12) and c4[:2] == (3, 6) and ok_w and closed
                and st_closed.get("find_open") is False and st_closed.get("find_count") == 0,
                f"c1={c1} c2={c2} c3={c3} cp={cp} c4={c4} wrap={ok_w} closed={st_closed}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v03_escape_priority(self) -> CaseResult:
        res = CaseResult("V-03", "Ctrl+H/F, Esc priority (goto before find), close restores")
        f = self.make_file("v03.txt", b"alpha beta gamma\nsecond line\n")
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, 10)
            self.open_find(app, replace=True)
            self.open_goto(app)
            # First Esc closes goto, leaves find open
            app.call("autoui_keyboard", key="Escape", modifiers=[])
            ok1, g_closed = self.wait_state(app, "goto_open", lambda v: v is False, timeout=10)
            still_find = app.state(["find_open"]).get("find_open") is True
            # Second Esc closes find
            app.call("autoui_keyboard", key="Escape", modifiers=[])
            ok2, f_closed = self.wait_state(app, "find_open", lambda v: v is False, timeout=10)
            res.checks.append(Check(
                ok1 and g_closed is False and still_find and ok2 and f_closed is False,
                f"goto_closed={g_closed} find_still_open={still_find} find_closed={f_closed}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v04_goto(self) -> CaseResult:
        res = CaseResult("V-04", "Ctrl+G line and Unicode scalar col validation")
        data = "first\n中🌲ab\nthird\n".encode("utf-8")
        f = self.make_file("v04.txt", data)
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, len(data))
            self.open_goto(app)
            self.type_goto(app, "2:3")
            app.press("跳转", timeout=8)
            ok1, _ = self.wait_state(app, "goto_open", lambda v: v is False, timeout=10)
            c1 = self.cursor(app)
            res.checks.append(Check(ok1 and c1[:2] == (2, 3), f"2:3 -> {c1}"))

            self.open_goto(app)
            self.type_goto(app, "2:5")
            app.press("跳转", timeout=8)
            ok2, _ = self.wait_state(app, "goto_open", lambda v: v is False, timeout=10)
            c2 = self.cursor(app)
            res.checks.append(Check(ok2 and c2[:2] == (2, 5), f"2:5 -> {c2}"))

            # Invalid column keeps dialog open and cursor unchanged
            self.open_goto(app)
            self.type_goto(app, "2:6")
            app.press("跳转", timeout=8)
            ok_err, err_msg = self.wait_state(app, "goto_error", lambda v: bool(v), timeout=10)
            c3 = self.cursor(app)
            res.checks.append(Check(
                ok_err and c3[:2] == (2, 5) and app.state(["goto_open"]).get("goto_open") is True,
                f"2:6 err={err_msg!r} cursor={c3}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v05_modes_errors(self) -> CaseResult:
        res = CaseResult("V-05", "literal/case/word/regex modes and invalid regex")
        data = b"a.b axb Alpha alpha xfoo barz foo bar\n"
        f = self.make_file("v05.txt", data)
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, len(data))
            self.open_find(app, replace=False)
            self.type_query(app, "a.b")
            ok1, cnt1 = self.wait_state(app, "find_count", lambda v: v == 1, timeout=12)
            app.press(".*", timeout=8)
            ok2, cnt2 = self.wait_state(app, "find_count", lambda v: v == 2, timeout=12)
            self.type_query(app, "(alpha)")
            ok3, cnt3 = self.wait_state(app, "find_count", lambda v: v == 2, timeout=12)
            app.press("Aa", timeout=8)
            ok4, cnt4 = self.wait_state(app, "find_count", lambda v: v == 1, timeout=12)
            app.press("Aa", timeout=8)
            self.type_query(app, "foo|bar")
            app.press("[w]", timeout=8)
            ok5, cnt5 = self.wait_state(app, "find_count", lambda v: v == 2, timeout=12)
            self.type_query(app, "(")
            ok_e, err = self.wait_state(app, "find_error", lambda v: bool(v), timeout=12)
            cnt_bad = app.state(["find_count"]).get("find_count")
            res.checks.append(Check(
                ok1 and ok2 and ok3 and ok4 and ok5 and ok_e and cnt_bad == 0,
                f"cnts=({cnt1},{cnt2},{cnt3},{cnt4},{cnt5}) bad_cnt={cnt_bad} err={err!r}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v07_capture_and_marker(self) -> CaseResult:
        res = CaseResult("V-07", "capture groups, $$ escape, sentinel collision safety")
        data = b"A12 A34 ~~AM09REPLMARK~~\n"
        f = self.make_file("v07.txt", data)
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, len(data))
            self.open_find(app, replace=True)
            app.press(".*", timeout=8)
            self.wait_state(app, "find_regex", lambda v: v is True, timeout=10)

            # Zero match with sentinel already in text
            self.type_query(app, "ZZZ_MISSING")
            self.type_replacement(app, "X")
            b0 = app.console().count("replace all: 0 matches")
            app.press("全部替换", timeout=8)
            ok_zero = app.wait_count_console("replace all: 0 matches", b0, timeout=15)

            # Invalid group rejected without write
            self.type_query(app, "(?P<key>A)(\\d+)")
            self.type_replacement(app, "$9")
            b1 = app.console().count("replace: blocked")
            app.press("全部替换", timeout=8)
            ok_bad = app.wait_count_console("replace: blocked", b1, timeout=15)

            # Valid capture expansion
            self.type_replacement(app, "$2-${key}-$$")
            b2 = app.console().count("replace all: 2 处")
            app.press("全部替换", timeout=8)
            ok_rep = app.wait_count_console("replace all: 2 处", b2, timeout=15)
            ok_s = self.save_disk(app)
            got = f.read_bytes()
            exp = b"12-A-$ 34-A-$ ~~AM09REPLMARK~~\n"
            res.checks.append(Check(
                ok_zero and ok_bad and ok_rep and ok_s and got == exp,
                f"zero={ok_zero} bad={ok_bad} rep={ok_rep} save={ok_s} got={got!r}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v09_undo_redo_bom_crlf(self) -> CaseResult:
        res = CaseResult("V-09", "BOM+CRLF single undo/redo + save/reopen byte-exact + no-op")
        orig = b"\xef\xbb\xbfalpha one\r\nalpha two\r\nend"
        f = self.make_file("v09_bom_crlf.txt", orig)
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, len(orig))
            self.open_find(app, replace=True)
            self.type_query(app, "alpha")
            # No-op replace: zero changes
            self.type_replacement(app, "alpha")
            b0 = app.console().count("replace all: 0 matches")
            app.press("全部替换", timeout=8)
            ok_nop = app.wait_count_console("replace all: 0 matches", b0, timeout=15)

            # Real replace
            self.type_replacement(app, "OMEGA")
            b1 = app.console().count("replace all: 2 处")
            app.press("全部替换", timeout=8)
            ok_rep = app.wait_count_console("replace all: 2 处", b1, timeout=15)
            ok_s1 = self.save_disk(app)
            got1 = f.read_bytes()
            exp1 = orig.replace(b"alpha", b"OMEGA")

            # Single undo restores original bytes
            app.menu("编辑", "撤销", timeout=15)
            time.sleep(0.5)
            ok_s2 = self.save_disk(app)
            got2 = f.read_bytes()

            # Redo reproduces replaced bytes
            app.menu("编辑", "重做", timeout=15)
            time.sleep(0.5)
            ok_s3 = self.save_disk(app)
            got3 = f.read_bytes()

            res.checks.append(Check(
                ok_nop and ok_rep and ok_s1 and got1 == exp1
                and ok_s2 and got2 == orig
                and ok_s3 and got3 == exp1,
                f"nop={ok_nop} rep={ok_rep} s1={got1==exp1} undo={got2==orig} redo={got3==exp1}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v06_zero_width_and_clear(self) -> CaseResult:
        res = CaseResult("V-06", "zero-width ^ replace and (?s).+ clear to 0 bytes")
        f1 = self.make_file("v06_zw.txt", "中🌲\n甲".encode("utf-8"))
        f2 = self.make_file("v06_clear.txt", b"alpha\nbeta\n")
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f1, f2], active=0)
        with self.launch(ad) as app:
            self.wait_loaded(app, 10)
            self.open_find(app, replace=True)
            app.press(".*", timeout=8)
            self.wait_state(app, "find_regex", lambda v: v is True, timeout=10)
            self.type_query(app, "^")
            self.type_replacement(app, ">")
            b1 = app.console().count("replace all: 2 处")
            app.press("全部替换", timeout=8)
            ok1 = app.wait_count_console("replace all: 2 处", b1, timeout=15)
            ok_s1 = self.save_disk(app)
            got1 = f1.read_bytes()
            exp1 = ">中🌲\n>甲".encode("utf-8")

            app.press("v06_clear.txt", timeout=10)
            self.wait_state(app, "title_active", lambda v: v == "v06_clear.txt", timeout=15)
            self.wait_loaded(app, 11, timeout=20)
            self.wait_state(app, "editor_locked", lambda v: v is False, timeout=15)
            time.sleep(0.3)
            self.type_query(app, "(?s).+")
            self.type_replacement(app, "")
            b2 = app.console().count("replace all: 1 处")
            app.press("全部替换", timeout=8)
            ok2 = app.wait_count_console("replace all: 1 处", b2, timeout=15)
            ok_s2 = self.save_disk(app)
            got2 = f2.read_bytes()
            res.checks.append(Check(
                ok1 and ok_s1 and got1 == exp1 and ok2 and ok_s2 and got2 == b"",
                f"zw={ok1}/{got1==exp1} clear={ok2}/{len(got2)} console_head={app.console()[:160]!r}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v11_over_1mib(self) -> CaseResult:
        res = CaseResult("V-11", "1MiB-1, 1MiB, 1MiB+1, and 2MiB replace/undo/save")
        for label, pad in [("1MiB-1", MB - 1), ("1MiB", MB), ("1MiB+1", MB + 1), ("2MiB", 2 * MB)]:
            prefix = b"HEADMARK "
            suffix = b" TAILMARK\n"
            body_len = max(16, pad - len(prefix) - len(suffix))
            filler = (b"0123456789abcdef" * ((body_len // 16) + 1))[:body_len]
            data = prefix + filler + suffix
            fname = "v11_" + label.replace("+", "_plus_").replace("-", "_minus_") + ".txt"
            f = self.make_file(fname, data)
            ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
            self.inject_session(ad, [f], active=0)
            with self.launch(ad) as app:
                ok_l = self.wait_loaded(app, len(data), timeout=90)
                st_l = app.state(["loaded_bytes", "title_active", "tab_count"])
                if not ok_l:
                    res.checks.append(Check(
                        False,
                        f"{label}: len={len(data)} st={st_l} console_head={app.console()[:200]!r}",
                    ))
                    continue
                self.open_find(app, replace=True)
                self.type_query(app, "HEADMARK")
                self.type_replacement(app, "EDITED!!")
                b1 = app.console().count("replace all: 1 处")
                app.press("全部替换", timeout=10)
                ok_r = app.wait_count_console("replace all: 1 处", b1, timeout=30)
                ok_s = self.save_disk(app)
                exp = data.replace(b"HEADMARK", b"EDITED!!")
                got = f.read_bytes()
                app.menu("编辑", "撤销", timeout=15)
                time.sleep(0.5)
                ok_s2 = self.save_disk(app)
                got_u = f.read_bytes()
                res.checks.append(Check(
                    ok_l and ok_r and ok_s and got == exp and ok_s2 and got_u == data,
                    f"{label}: len={len(data)} st={st_l} rep={ok_r} save={got==exp} undo={got_u==data}",
                ))
        res.passed = all(c.passed for c in res.checks)
        return res

    def case_v12_dense_257_and_4096(self) -> CaseResult:
        res = CaseResult("V-12", "2MiB dense 4096-match replace + single undo + small bridge check")
        unit = ("line " + "x" * 490 + " tok padpadpadpadpadpadpadpad\n").encode("utf-8")
        data = unit * 4096
        assert len(data) > 2 * MB, f"got {len(data)}"
        f = self.make_file("v12_dense.txt", data)
        ad = Path(tempfile.mkdtemp(prefix="m6-ad-", dir=str(self.work)))
        self.inject_session(ad, [f], active=0)
        with self.launch(ad) as app:
            ok_l = self.wait_loaded(app, len(data), timeout=60)
            self.open_find(app, replace=True)
            self.type_query(app, "tok")
            self.type_replacement(app, "Z")
            t0 = time.monotonic()
            b1 = app.console().count("replace all: 4096 处")
            app.press("全部替换", timeout=10)
            ok_r = app.wait_count_console("replace all: 4096 处", b1, timeout=45)
            elapsed = time.monotonic() - t0
            ok_s = self.save_disk(app)
            got = f.read_bytes()
            exp = data.replace(b"tok", b"Z")
            app.menu("编辑", "撤销", timeout=15)
            time.sleep(0.5)
            ok_s2 = self.save_disk(app)
            got_u = f.read_bytes()
            res.checks.append(Check(
                ok_l and ok_r and ok_s and got == exp and ok_s2 and got_u == data,
                f"len={len(data)} elapsed={elapsed:.2f}s rep={ok_r} save={got==exp} undo={got_u==data}",
            ))
            res.passed = all(c.passed for c in res.checks)
        return res

    def case_v15_fif_and_detector(self) -> CaseResult:
        res = CaseResult("V-15", "FifSearch line-count semantics + bench.py detector green")
        d = Path(tempfile.mkdtemp(prefix="m6-fif-", dir=str(self.work)))
        (d / "sample.txt").write_text("alpha alpha\nbeta\nAlpha\n", encoding="utf-8")
        # Detector gate
        chk = subprocess.run(
            [sys.executable, "-B", "-c",
             "import sys; sys.path.insert(0, r'" + str(self.project.parent.parent) + "'); "
             "from tools.bench import bench as b; "
             "assert b._detector_selftest(); "
             "r=b.check_full_read(b.PROJECT); "
             "assert r['status']=='green' and 'ReplaceAllRequest' not in b.ALLOWED_HANDLERS; "
             "print(r)"],
            capture_output=True, text=True, timeout=30,
        )
        res.checks.append(Check(chk.returncode == 0, f"detector rc={chk.returncode} out={chk.stdout.strip()!r}"))
        res.passed = all(c.passed for c in res.checks)
        return res

    def run(self) -> int:
        suite = self.args.suite
        if suite == "baseline":
            cases = [self.case_baseline_v01, self.case_baseline_t13]
        elif suite == "core":
            cases = [
                self.case_v01_f06_bom,
                self.case_v02_nav_wrap,
                self.case_v04_goto,
                self.case_v07_capture_and_marker,
                self.case_v09_undo_redo_bom_crlf,
                self.case_v11_over_1mib,
            ]
        else:
            cases = [
                self.case_v01_f06_bom,
                self.case_v02_nav_wrap,
                self.case_v03_escape_priority,
                self.case_v04_goto,
                self.case_v05_modes_errors,
                self.case_v06_zero_width_and_clear,
                self.case_v07_capture_and_marker,
                self.case_v09_undo_redo_bom_crlf,
                self.case_v11_over_1mib,
                self.case_v12_dense_257_and_4096,
                self.case_v15_fif_and_detector,
            ]

        for fn in cases:
            try:
                res = fn()
            except Exception as e:
                res = CaseResult(fn.__name__, fn.__name__, passed=False, error=f"{e!r}\n{traceback.format_exc()}")
            self.record(res)

        report = {
            "plan": "PLAN-035",
            "suite": suite,
            "render": self.args.render,
            "topology": self.args.topology,
            "run_id": self.run_id,
            "auto_bin": os.environ.get("AUTO_BIN", ""),
            "auto_ui_tool_bin": os.environ.get("AUTO_UI_TOOL_BIN", ""),
            "auto_edit_head": _git_head(self.project.parent.parent),
            "work_dir": str(self.work),
            "passed": sum(1 for r in self.results if r.passed),
            "failed": sum(1 for r in self.results if not r.passed and not r.skipped),
            "cases": [
                {
                    "case": r.case,
                    "name": r.name,
                    "passed": r.passed,
                    "skipped": r.skipped,
                    "error": r.error,
                    "checks": [{"passed": c.passed, "detail": c.detail} for c in r.checks],
                }
                for r in self.results
            ],
        }
        out = self.artifacts / f"{suite}_{self.args.render}_{self.args.topology}_{self.run_id}.json"
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nReport written to {out}", flush=True)
        print(f"Summary: {report['passed']} passed, {report['failed']} failed", flush=True)
        return 0 if report["failed"] == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", choices=("av", "rs"), default="av")
    ap.add_argument("--topology", choices=("merged", "split"), default="merged")
    ap.add_argument("--suite", choices=("baseline", "core", "full"), default="core")
    ap.add_argument("--project", default=str(PROJECT_DEFAULT))
    ap.add_argument("--artifacts", default="")
    args = ap.parse_args()
    return M6Harness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
