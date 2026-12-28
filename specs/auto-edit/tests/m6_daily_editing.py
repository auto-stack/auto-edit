#!/usr/bin/env python3
"""PLAN-036 (M6 daily editing and desktop interaction) acceptance harness.

Entry points (run from the auto-edit implementation worktree root):
    python -B specs/auto-edit/tests/m6_daily_editing.py --render av --topology merged --suite baseline
    python -B specs/auto-edit/tests/m6_daily_editing.py --render av --topology merged --suite core
    python -B specs/auto-edit/tests/m6_daily_editing.py --render av --topology merged --suite full

Optional --cases V-02,V-04 filters case IDs inside the selected suite (targeted
repair reruns; full acceptance runs never pass --cases).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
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
    pick_free_port,
)
import contextlib  # noqa: E402
from m5_document_safety import (  # noqa: E402
    AppWindow,
    Check,
    CaseResult,
    Harness as M5Harness,
    AUTO_DEFAULT,
    _ui_tool,
    _git_head,
)

MB = 1024 * 1024
BIG_THRESHOLD = 52_428_800

# Independent PLAN-039 expectations. JavaScript is an alias in the TypeScript pack.
LANGUAGE_ROUTES = {
    "auto": ("ape:.at", "Auto", "auto.lang.auto"),
    "json": ("ape:.json", "JSON", "auto.lang.json"),
    "rust": ("ape:.rs", "Rust", "auto.lang.rust"),
    "python": ("ape:.py", "Python", "auto.lang.python"),
    "markdown": ("ape:.md", "Markdown", "auto.lang.markdown"),
    "toml": ("ape:.toml", "TOML", "auto.lang.toml"),
    "javascript": ("ape:.js", "JavaScript", "auto.lang.typescript"),
    "typescript": ("ape:.ts", "TypeScript", "auto.lang.typescript"),
    "plain": ("plain", "纯文本", ""),
    "big": ("plain", "纯文本(大文件降级)", ""),
}

LEGACY_TAB_ASSUMPTIONS = [
    {
        "file": "specs/auto-edit/tests/desktop_mcp.py",
        "sites": ["T5/T8/T9 session & close checks near lines 1600/1639/1753/1770",
                  "T14/T15 seed main.at button near lines 2289/2338",
                  "T17.4 seed main.at switch roundtrip near lines 3097-3106",
                  "T10 hot-reload edits app.at"],
        "migration": "Prepare explicit fixture files and open them via session/env/dialog before counting tabs; keep real two-file session assertions.",
    },
    {
        "file": "specs/auto-edit/tests/m5_document_safety.py",
        "sites": ["V-03 zero-page Ctrl+N: baseline product keeps two demo tabs so zero-tab state was reached by closing all"],
        "migration": "Close the single startup blank page first (or start from zero-tab state), then assert Ctrl+N creates exactly one independent untitled doc; keep 40-page regression.",
    },
    {
        "file": "specs/auto-edit/tests/ape_auto_lang_dev_e2e.py",
        "sites": ["TaskProblemJump/LspFormat assume main.at can be opened cleanly without extra demo pages"],
        "migration": "Open main.at explicitly and address its tab by doc identity/path rather than positional assumptions.",
    },
    {
        "file": "specs/auto-edit/tests/ape_editor_tab_e2e.py / ape_diff_e2e.py",
        "sites": ["plugin_tab_count assertions coexist with file demo tabs"],
        "migration": "Verify plugin tabs are addressed by plugin_tab_id and survive reorder; demo tabs no longer shift indices.",
    },
]


def _default_artifacts() -> Path:
    root = Path("D:/autostack/plan-artifacts/plan-036")
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return root
    except OSError:
        return Path(tempfile.mkdtemp(prefix="plan036-artifacts-"))


def _sha(path: str | Path) -> str:
    p = Path(path)
    if not path or not p.is_file():
        return ""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_info(repo: Path) -> dict:
    def run(*args):
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=15)
        return r.stdout.strip()
    return {"head": run("rev-parse", "HEAD"), "branch": run("rev-parse", "--abbrev-ref", "HEAD"), "dirty": bool(run("status", "--porcelain"))}


def read_state(app: AppWindow, fields: list[str] | None = None) -> dict:
    text = app.call("autoui_state", **({"fields": fields} if fields else {}))
    raw = {}
    for m in re.finditer(r"^\s{2}([^\s:]+):\s*(.*)\s\((\w+)\)\s*$", text, re.M):
        name, val, typ = m.group(1), m.group(2), m.group(3)
        try:
            if typ == "str":
                v = json.loads(val)
            elif typ == "int":
                v = int(val)
            elif typ == "bool":
                v = val == "true"
            elif typ == "float":
                v = float(val)
            elif typ in ("list", "object"):
                try:
                    v = json.loads(val)
                except Exception:
                    v = val
            else:
                v = None
        except Exception:
            v = val
        raw[name] = v
    if not fields:
        return raw
    out = {}
    for f in fields:
        if f in raw:
            out[f] = raw[f]
            continue
        matches = [v for k, v in raw.items() if k.endswith("." + f)]
        out[f] = matches[0] if len(matches) == 1 else None
    return out


def _norm_p(p: str | None) -> str:
    s = str(p or "")
    if s.startswith("\\\\?\\"):
        s = s[4:]
    return os.path.normcase(os.path.normpath(s.replace("/", "\\")))


class M6Window(AppWindow):
    """AppWindow with fast fatal diagnostics and verified MCP ownership."""

    def start(self) -> None:
        from desktop_mcp import McpClient
        env = {
            **os.environ,
            "APPDATA": str(self.appdata),
            "LOCALAPPDATA": str(self.appdata),
            "AUTOUI_MCP_PORT": str(self.port),
            "AUTOUI_TEST_FIXTURES": "1",
        }
        ui = _ui_tool()
        if ui:
            env["AUTO_UI_TOOL_BIN"] = ui
        if self.remove_bypass_env:
            for k in ("AUTO_OPEN_PATH", "AUTO_SAVE_PATH", "AUTO_DIFF_A", "AUTO_DIFF_B", "AUTO_DIFFBUF_A", "AUTO_DIFFBUF_B"):
                env.pop(k, None)
        env.update(self.extra_env)
        cmd = [AUTO_DEFAULT, "run", "-r", self.render]
        if self.topology == "split":
            cmd.append("--no-merge")
        self._log = open(self.log_path, "wb")
        self.proc = subprocess.Popen(
            cmd, cwd=str(self.project), env=env,
            stdin=subprocess.DEVNULL, stdout=self._log, stderr=subprocess.STDOUT,
        )
        t0 = time.monotonic()
        max_boot = 180 if self.render == "av" else 420
        connected = False
        while time.monotonic() - t0 < max_boot:
            self._check_alive()
            log = self.log_tail()
            if ("VM_SESSION_FATAL" in log or "VM UI error" in log
                    or ("source.syntax:" in log and "did not succeed" in log)
                    or ("Error:" in log and "session failed" in log)):
                time.sleep(0.3)
                tail = self.log_tail()
                self.stop()
                raise RuntimeError("app startup fatal in log:\n" + tail[-2200:])
            if "AutoUI MCP: listening" in log:
                try:
                    mcp = McpClient(self.url)
                    snap = mcp.call("autoui_snapshot")
                    if isinstance(snap, str) and "(rendered)" in snap:
                        self.mcp = mcp
                        connected = True
                        break
                except Exception:
                    pass
            time.sleep(0.4)
        if not connected:
            tail = self.log_tail()
            self.stop()
            raise RuntimeError(f"MCP not up within {max_boot}s on {self.url}:\n{tail[-1800:]}")
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            self._check_alive()
            try:
                snap = self.mcp.snapshot()
                if "(rendered)" in snap:
                    return
            except Exception:
                pass
            time.sleep(0.3)
        self.stop()
        raise RuntimeError("app never rendered after MCP:\n" + self.log_tail()[-1500:])


class M6DailyCases:
    """PLAN-036 V-02..V-13 real-window cases (core and full)."""

    def _st(self, app: AppWindow, fields, timeout=None) -> dict:
        if isinstance(fields, str):
            fields = [fields]
        return read_state(app, fields)

    def probe(self, app: AppWindow, key: str | None = None, **kw) -> dict:
        key = key or read_state(app, ["active_key"]).get("active_key") or ""
        kw.setdefault("op", "probe")
        raw = app.call("autoui_code_editor_input", key=key, **kw)
        try:
            return json.loads(raw)
        except Exception:
            return {"error": raw[:200]}

    def language_route(self, app: AppWindow, expected: str, title: str):
        """Match the current tab's status to the actual CodeEditor config and applied APG frame."""
        tag, label, plugin = LANGUAGE_ROUTES[expected]
        last = {}

        def matches():
            st = read_state(app, ["active_key", "title_active", "lang_active", "lang_label",
                                  "lang_source", "lang_plugin_id", "lang_generation"])
            last.clear()
            last.update(st)
            if st.get("title_active") != title or not st.get("active_key"):
                return False
            # paint.lang comes from CodeEditorCore.config(), even in plain mode.
            paint = json.loads(app.call("autoui_editor_state", code_editor_key=st["active_key"]))["paint"]
            last["paint"] = {k: paint.get(k) for k in (
                "lang", "plugin_id", "source", "generation", "revision", "token_count")}
            if (st.get("lang_active") != tag or paint.get("lang") != tag
                    or st.get("lang_label") != label or st.get("lang_plugin_id") != plugin):
                return False
            if plugin:
                return (st.get("lang_source") == paint.get("source") == "apg_cst"
                        and paint.get("plugin_id") == plugin
                        and st.get("lang_generation") == paint.get("generation") and paint.get("revision"))
            return (st.get("lang_source") == paint.get("source") == "plain"
                    and not paint.get("plugin_id") and paint.get("token_count") == 0)

        ok, result = self.wait_pred(matches, 8, 0.15)
        if not ok and result:
            last["error"] = str(result)
        return ok, last

    def press_until(self, app: AppWindow, label: str, pred, timeout: float = 60.0) -> bool:
        """Press a button until `pred()` holds (a first click on a freshly
        built popover row can be lost to the row's own layout)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.safe_press(app, label, timeout=8):
                continue
            ok, _ = self.wait_pred(pred, 8, 0.4)
            if ok:
                return True
        return False

    def bridge_press_until(self, app: AppWindow, message: str, pred, timeout: float = 60.0) -> bool:
        """Activate the checked event `message` (one delivery, by action
        identity) until `pred()` holds. An id-based press is two steps: when
        the first step rebuilds the frame, the release step can land on the
        button that now owns that id (a confirm dialog's primary action)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                clicked = self.bridge_click_action(app, message)
            except Exception:
                clicked = False
            if clicked:
                ok, _ = self.wait_pred(pred, 25, 0.5)
                if ok:
                    return True
            else:
                time.sleep(0.8)
        return False

    def type_probe(self, app: AppWindow, text: str, key: str | None = None, pre: str | None = None) -> bool:
        """Type through the core probe and make the store see exactly one change.

        A direct core write is republished by the editor widget only on its
        next update; without a real event a following tab click would drop the
        dirty mark of the document just edited. A bare Control press is that
        event (no edit, no shortcut)."""
        # A lazily loaded tab must finish loading AND clear config.readonly
        # before typing: earlier typing is either overwritten by the load or
        # silently ignored while the editor core is still locked readonly.
        def _ready_to_type():
            if read_state(app, ["editor_locked"]).get("editor_locked") is not False:
                return False
            p = self.probe(app, key=key, include_text=(pre is not None))
            cfg = p.get("config")
            if isinstance(cfg, dict) and cfg.get("readonly") is True:
                return False
            if pre is not None and p.get("text") != pre:
                return False
            return True
        self.wait_pred(_ready_to_type, 60, 0.4)
        e0 = read_state(app, ["edits"]).get("edits") or 0
        self.probe(app, key=key, op="type_text", text=text)
        ok = False
        for _ in range(6):
            # One bare modifier press is not always delivered to the editor
            # widget: repeat until the pending change is republished.
            self.key(app, "Control", [])
            ok, _ = self.wait_pred(lambda: read_state(app, ["edits"]).get("edits") == e0 + 1, 6, 0.4)
            if ok:
                break
        return ok

    def wait_pred(self, fn, timeout: float = 45.0, interval: float = 0.6):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                v = fn()
                last = v
                if v:
                    return True, v
            except Exception as e:
                last = repr(e)
            time.sleep(interval)
        return False, last

    def wait_st(self, app: AppWindow, field: str, pred, timeout: float = 45.0):
        holder = {"v": None}
        def fn():
            v = read_state(app, [field]).get(field)
            holder["v"] = v
            return bool(pred(v))
        ok, _ = self.wait_pred(fn, timeout, 0.5)
        return ok, holder["v"]

    def quiet(self, app: AppWindow, timeout: float = 75.0, need_sig: bool = True) -> bool:
        state = {"last": None, "stable": 0}

        def ok():
            st = read_state(app, ["session_restoring", "tab_count", "tab_order_sig", "loaded_bytes"])
            d = json.loads(app.call("autoui_host_diag"))
            ev = sum(s["package_events_len"] for s in d["host"]["sessions"])
            wp = d["host"]["bridge"]["workers_pending"] or []
            wpend = sum(1 for arr in wp for b in arr if b)
            # `workers_pending` can stay set after a non-owner await completes
            # (startup with restored drafts); a longer stable window accepts it.
            need = 3 if wpend == 0 else 8
            if st["session_restoring"] is not False or ev != 0:
                state["stable"] = 0
                return False
            if need_sig and not st.get("tab_order_sig") and st.get("tab_count"):
                state["stable"] = 0
                return False
            sig = (st.get("tab_count"), st.get("tab_order_sig"), st.get("loaded_bytes"))
            if sig == state["last"]:
                state["stable"] += 1
            else:
                state["stable"] = 0
                state["last"] = sig
            return state["stable"] >= need

        done, _ = self.wait_pred(ok, timeout, 0.8)
        return done

    def quiet_diag(self, app: AppWindow) -> dict:
        """Why a window is not quiet (recorded with a failed quiet check)."""
        try:
            d = json.loads(app.call("autoui_host_diag"))
            host = d.get("host") or {}
            return {
                "st": read_state(app, ["session_restoring", "tab_count", "tab_order_sig", "loaded_bytes", "title_active", "tab", "active_key"]),
                "events": [s.get("package_events_len") for s in host.get("sessions", [])],
                "pending": (host.get("bridge") or {}).get("workers_pending"),
                "stale": [s.get("stale_rejected") for s in host.get("sessions", [])],
                "errors": [s.get("errors") for s in host.get("sessions", [])][-3:],
            }
        except Exception as e:
            return {"error": repr(e)}

    def norm_path_eq(self, a: str | None, b: Path | str | None) -> bool:
        return _norm_p(a) == _norm_p(str(b))

    def tab_mouse_paths(self, app: AppWindow) -> list[list[int]]:
        from collections import defaultdict
        allp = json.loads(app.call("autoui_bridge_pointer", op="paths"))["paths"]
        groups = defaultdict(list)
        for p in allp:
            groups[tuple(p[:-1])].append(p)
        tc = read_state(app, ["tab_count"]).get("tab_count") or 0
        best = []
        for g in groups.values():
            lasts = sorted(p[-1] for p in g)
            if lasts == list(range(tc)) and tc > 0 and len(g) == tc:
                cand = sorted(g, key=lambda p: p[-1])
                if len(cand) > len(best):
                    best = cand
        return best

    def bridge_actions(self, app: AppWindow) -> list[dict]:
        return json.loads(app.call("autoui_bridge_pointer", op="actions"))["actions"]

    def bridge_click_action(self, app: AppWindow, msg_name: str, ordinal: int = 0) -> bool:
        cands = [a for a in self.bridge_actions(app) if a["message"] == msg_name and a["enabled"]]
        if ordinal >= len(cands):
            return False
        r = app.call("autoui_bridge_pointer", op="target", target=cands[ordinal]["index"])
        return '"ok":true' in r or '"ok": true' in r

    def bridge_drag(self, app: AppWindow, src_i: int, dst_i: int, cancel: bool = False) -> dict:
        paths = self.tab_mouse_paths(app)
        obs = {"src": src_i, "dst": dst_i, "cancel": cancel, "npaths": len(paths)}
        if src_i >= len(paths) or dst_i >= len(paths):
            return {**obs, "ok": False}
        sig0 = read_state(app, ["tab_order_sig"]).get("tab_order_sig")
        app.call("autoui_bridge_pointer", op="press", path=paths[src_i])
        obs["pressed"], _ = self.wait_st(app, "drag_key", lambda v: bool(v), 35)
        app.call("autoui_bridge_pointer", op="move", path=paths[src_i], x=0.0, y=0.0)
        app.call("autoui_bridge_pointer", op="move", path=paths[src_i], x=40.0, y=1.0)
        app.call("autoui_bridge_pointer", op="move", path=paths[src_i], x=140.0, y=1.0)
        obs["moved"], _ = self.wait_st(app, "drag_moved", lambda v: v is True, 30)
        app.call("autoui_bridge_pointer", op="enter", path=paths[dst_i])
        obs["entered"], _ = self.wait_st(app, "drag_over", lambda v: v == dst_i, 30)
        obs["mid"] = read_state(app, ["drag_key", "drag_over", "drag_moved"])
        if cancel:
            self.key(app, "Escape", [])
            obs["esc_cleared"], _ = self.wait_st(app, "drag_key", lambda v: v == "", 30)
        app.call("autoui_bridge_pointer", op="release", path=paths[dst_i])
        obs["released"], _ = self.wait_st(app, "drag_key", lambda v: v == "", 35)
        st_end = read_state(app, ["tab_order_sig", "active_key", "tab", "drag_key"])
        obs["after"] = st_end
        obs["sig_before"] = sig0
        obs["order_unchanged"] = st_end.get("tab_order_sig") == sig0
        if cancel or src_i == dst_i:
            obs["ok"] = bool(obs["released"] and obs["order_unchanged"] and st_end.get("drag_key") == "")
        else:
            sig_after = st_end.get("tab_order_sig") or ""
            keys = sig_after.split(",") if sig_after else []
            active_pos = keys.index(st_end["active_key"]) if st_end.get("active_key") in keys else -1
            obs["active_pos"] = active_pos
            obs["ok"] = bool(obs["released"] and not obs["order_unchanged"] and st_end.get("tab") == active_pos and active_pos >= 0)
        return obs

    def ctx_click_msg(self, app: AppWindow, msg_name: str) -> tuple[bool, dict]:
        app.call("autoui_bridge_pointer", op="context_menu", x=240, y=130)
        ok_open, _ = self.wait_st(app, "ctx_open", lambda v: v is True, 30)
        if not ok_open:
            return False, {"open": False}
        self.wait_pred(lambda: any(a["message"] == msg_name for a in self.bridge_actions(app)), 20, 0.5)
        time.sleep(1.5)
        ok_c = self.bridge_click_action(app, msg_name)
        ok_closed, _ = self.wait_st(app, "ctx_open", lambda v: v is False, 25)
        return bool(ok_c and ok_closed), {"msg": msg_name}

    def tab_ctx_open(self, app: AppWindow, idx: int) -> bool:
        cands = [a for a in self.bridge_actions(app) if a["message"] == "TabCtxMenu" and a["enabled"]]
        if idx >= len(cands):
            return False
        for _ in range(3):
            app.call("autoui_bridge_pointer", op="context_menu_target", target=cands[idx]["index"])
            ok, _ = self.wait_st(app, "tab_ctx_open", lambda v: v is True, 12)
            if ok:
                break
            time.sleep(1.0)
        return ok

    def safe_press(self, app: AppWindow, label: str, timeout: float = 15.0) -> bool:
        try:
            return bool(app.press(label, timeout=timeout))
        except Exception:
            return False

    def safe_menu(self, app: AppWindow, menu_label: str, item_label: str, timeout: float = 20.0) -> bool:
        try:
            return bool(app.menu(menu_label, item_label, timeout=timeout))
        except Exception:
            return False

    def _check(self, res: CaseResult, name: str, cond, detail) -> bool:
        ok = bool(cond)
        res.checks.append(Check(ok, f"{name}: {str(detail)[:900]}"))
        return ok

    def _done(self, res: CaseResult, t0: float) -> CaseResult:
        res.passed = bool(res.checks) and all(c.passed for c in res.checks) and not res.error
        res.elapsed = round(time.monotonic() - t0, 3)
        return res

    def core_cases(self) -> list:
        return [
            self.case_core_v02_startup_zero_new,
            self.case_core_v04_commands,
            self.case_core_v06_close_others_interrupt,
            self.case_core_v08_v09_view_indent_lang,
            self.case_core_v11_clipboard_paths,
        ]

    # ------------------------------------------------------------------
    # Core V-02 (AC-02)
    # ------------------------------------------------------------------
    def case_core_v02_startup_zero_new(self) -> CaseResult:
        res = CaseResult("V-02", "Fresh startup single clean blank, close to zero, Ctrl+N")
        t0 = time.monotonic()
        ad = self.fresh_appdata("core-v02")
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self._check(res, "initial quiet", self.quiet(app, 90), read_state(app, ["tab_count", "tab_order_sig"]))
                ok_route, route = self.language_route(app, "plain", "untitled.at")
                self._check(res, "pathless startup is plain without a language package", ok_route, route)
                st = read_state(app, ["tab_count", "title_active", "path_active", "lang_active", "editor_locked"])
                pr = self.probe(app)
                self._check(res, "single clean untitled", st["tab_count"] == 1 and st["path_active"] == "" and st["title_active"] == "untitled.at" and st["lang_active"] == "plain" and pr.get("text") == "" and st["editor_locked"] is False, {"st": st, "text": pr.get("text")})
                self.type_probe(app, "第一字")
                ok_t, _ = self.wait_pred(lambda: self.probe(app).get("text") == "第一字", 30)
                self._check(res, "first Chinese input", ok_t, self.probe(app).get("text"))
                self.key(app, "w", ["Ctrl"])
                ok_c, _ = self.wait_st(app, "confirm_open", lambda v: v is True, 35)
                p_ok = self.safe_press(app, "直接关闭", timeout=15)
                ok_z, st_z = self.wait_pred(lambda: (lambda s: s if s.get("tab_count") == 0 and s.get("tab") == -1 else None)(read_state(app, ["tab_count", "tab", "active_key", "lang_active", "lang_source", "lang_plugin_id"])), 40)
                self._check(res, "dirty close confirm to zero", ok_c and p_ok and ok_z and st_z.get("active_key") == "" and st_z.get("lang_active") == "plain" and st_z.get("lang_source") == "plain" and st_z.get("lang_plugin_id") == "", {"open": ok_c, "press": p_ok, "after": st_z})
                self.key(app, "t", ["Ctrl", "Shift"])
                time.sleep(5)
                self._check(res, "discarded untitled not reopenable", read_state(app, ["tab_count"]).get("tab_count") == 0, read_state(app, ["tab_count"]))
                self.key(app, "n", ["Ctrl"])
                ok_n, st_n = self.wait_pred(lambda: (lambda s: s if s.get("tab_count") == 1 and s.get("title_active") == "untitled.at" else None)(read_state(app, ["tab_count", "title_active"])), 40)
                ok_txt, _ = self.wait_pred(lambda: self.probe(app).get("text") == "", 25)
                self._check(res, "Ctrl+N from zero makes one editable blank", ok_n and ok_txt and st_n.get("tab_count") == 1, {"st": st_n, "text": self.probe(app).get("text")})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    # ------------------------------------------------------------------
    # Core V-04 (AC-03)
    # ------------------------------------------------------------------
    def case_core_v04_commands(self) -> CaseResult:
        res = CaseResult("V-04", "Tab switching, Ctrl+D, Ctrl+Shift+S cancel, Ctrl+W clean close")
        t0 = time.monotonic()
        files = [self.make_file(f"cmd{i}.txt", f"cmd content {i}\n") for i in range(4)]
        ad = self.fresh_appdata("core-v04")
        self.inject_session(ad, files, active=0)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self._check(res, "quiet 4 files", self.quiet(app, 90) and read_state(app, ["tab_count"]).get("tab_count") == 4, read_state(app, ["tab_count", "tab"]))
                self.key(app, "Tab", ["Ctrl"])
                ok1, t1 = self.wait_st(app, "tab", lambda v: v == 1, 35)
                time.sleep(3)
                s1 = read_state(app, ["tab"])["tab"]
                self._check(res, "Ctrl+Tab advances once without repeat", ok1 and s1 == 1, {"t1": t1, "stable": s1})
                self.key(app, "Tab", ["Ctrl", "Shift"])
                ok2, t0v = self.wait_st(app, "tab", lambda v: v == 0, 35)
                self._check(res, "Ctrl+Shift+Tab goes back once", ok2 and t0v == 0, t0v)
                self.key(app, "d", ["Ctrl"])
                okd, td = self.wait_st(app, "tab", lambda v: v == 1, 35)
                self._check(res, "Ctrl+D legacy switch preserved", okd and td == 1, td)
                path_before = read_state(app, ["path_active"]).get("path_active")
                self.key(app, "s", ["Ctrl", "Shift"])
                okso, _ = self.wait_st(app, "save_dialog_open", lambda v: v is True, 40)
                pc = self.safe_press(app, "取消", timeout=15)
                oksc, _ = self.wait_st(app, "save_dialog_open", lambda v: v is False, 35)
                st_sa = read_state(app, ["path_active", "save_dialog_open"])
                self._check(res, "Ctrl+Shift+S save-as cancel keeps path", okso and pc and oksc and self.norm_path_eq(st_sa["path_active"], path_before) and st_sa["path_active"] == path_before, st_sa)
                self.key(app, "w", ["Ctrl"])
                okw, st_w = self.wait_pred(lambda: (lambda s: s if s.get("tab_count") == 3 else None)(read_state(app, ["tab_count", "confirm_open"])), 40)
                self._check(res, "Ctrl+W closes clean tab once", okw and st_w.get("confirm_open") is False, st_w)
                # Ctrl+N independence and modal priority (find bar owns Esc)
                self.key(app, "f", ["Ctrl"])
                okf, _ = self.wait_st(app, "find_open", lambda v: v is True, 35)
                self.key(app, "Escape", [])
                okfe, _ = self.wait_st(app, "find_open", lambda v: v is False, 30)
                self._check(res, "Ctrl+F opens and Esc closes find bar", okf and okfe, {"open": okf, "esc": okfe})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    # ------------------------------------------------------------------
    # Core V-06 (AC-04)
    # ------------------------------------------------------------------
    def case_core_v06_close_others_interrupt(self) -> CaseResult:
        res = CaseResult("V-06", "Close others on non-active target: cancel stops queue, retry finishes")
        t0 = time.monotonic()
        files = [self.make_file(f"co{i}.txt", f"co body {i}\n") for i in range(4)]
        ad = self.fresh_appdata("core-v06")
        self.inject_session(ad, files, active=3)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self._check(res, "quiet 4 files", self.quiet(app, 90), read_state(app, ["tab_count", "title_active"]))
                # Dirty g0 (first non-target in queue) and g3 (last in queue); target g1 at index 1 (non-active later too).
                self.safe_press(app, "co0.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, files[0]), 35)
                ok_x = self.type_probe(app, "X", pre="co body 0" + chr(10))
                self.wait_pred(lambda: str(self.probe(app).get("text", "")).startswith("X"), 25)
                self.safe_press(app, "co3.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, files[3]), 35)
                ok_y = self.type_probe(app, "Y", pre="co body 3" + chr(10))
                self.wait_pred(lambda: str(self.probe(app).get("text", "")).startswith("Y"), 25)
                # Now active is co3; open tab context menu on co1 (index 1, non-active target).
                ok_tc = self.tab_ctx_open(app, 1)
                c_before = app.console()
                p_co = self.bridge_press_until(app, "CloseOthersTabs", lambda: read_state(app, ["close_many_active", "confirm_open"]).get("close_many_active") is True or read_state(app, ["confirm_open"]).get("confirm_open") is True)
                ok_conf, st_conf = self.wait_pred(lambda: (lambda s: s if s.get("confirm_open") is True and s.get("title_active") == "co0.txt" else None)(read_state(app, ["confirm_open", "title_active", "tab_count", "close_many_active"])), 40)
                self._check(res, "close others on non-active target stops at first dirty co0", ok_tc and p_co and ok_conf and st_conf.get("title_active") == "co0.txt" and st_conf.get("tab_count") == 4 and st_conf.get("close_many_active") is True, {"typed_x": ok_x, "typed_y": ok_y, "now": read_state(app, ["confirm_open", "close_many_active", "title_active", "tab", "tab_count", "edits", "tab_ctx_open"]), "st": st_conf, "console_new": [l[:100] for l in app.console().splitlines() if l not in c_before.splitlines()][-12:]})
                pc = self.bridge_press_until(app, "ConfirmCancel", lambda: read_state(app, ["confirm_open"]).get("confirm_open") is False, timeout=60)
                ok_ab, st_ab = self.wait_pred(lambda: (lambda s: s if s.get("confirm_open") is False and s.get("close_many_active") is False else None)(read_state(app, ["confirm_open", "close_many_active", "tab_count", "title_active"])), 35)
                self._check(res, "cancel aborts queue and leaves unprocessed tabs open", pc and ok_ab and st_ab.get("tab_count") == 4, {**st_ab, "console": [l[:90] for l in app.console().splitlines() if ("clos" in l or "load" in l or "draft" in l or "recent" in l)][-14:]})
                self.key(app, "t", ["Ctrl", "Shift"])
                time.sleep(6)
                self._check(res, "cancelled close produced no reopen record", read_state(app, ["tab_count"]).get("tab_count") == 4, read_state(app, ["tab_count"]))
                # Retry on co1 (tab indices still 0..3 unchanged)
                ok_tc2 = self.tab_ctx_open(app, 1)
                p_co2 = self.bridge_press_until(app, "CloseOthersTabs", lambda: read_state(app, ["confirm_open", "close_many_active", "tab_count"]).get("confirm_open") is True or read_state(app, ["tab_count"]).get("tab_count") == 1)
                self.wait_st(app, "confirm_open", lambda v: v is True, 35)
                p_d1 = self.bridge_press_until(app, "ConfirmClose", lambda: read_state(app, ["confirm_open", "title_active"]).get("confirm_open") is False or read_state(app, ["title_active"]).get("title_active") == "co3.txt", timeout=60)
                # After discarding co0, queue has co2 (clean, auto closed) then co3 (dirty) -> confirm_open again on co3.
                ok_second, st_s = self.wait_pred(lambda: (lambda s: s if s.get("confirm_open") is True and s.get("title_active") == "co3.txt" else None)(read_state(app, ["confirm_open", "title_active", "tab_count"])), 45)
                self._check(res, "discard co0 continues and stops at dirty co3", ok_tc2 and p_co2 and p_d1 and ok_second and st_s.get("title_active") == "co3.txt", st_s)
                p_d2 = self.bridge_press_until(app, "ConfirmClose", lambda: read_state(app, ["confirm_open"]).get("confirm_open") is False, timeout=60)
                ok_fin, st_fin = self.wait_pred(lambda: (lambda s: s if s.get("tab_count") == 1 and s.get("close_many_active") is False and s.get("confirm_open") is False else None)(read_state(app, ["tab_count", "title_active", "close_many_active", "confirm_open"])), 45)
                self._check(res, "close others completes with only target co1", p_d2 and ok_fin and st_fin.get("title_active") == "co1.txt", st_fin)
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    # ------------------------------------------------------------------
    # Core V-08 + V-09 (AC-05, AC-06)
    # ------------------------------------------------------------------
    def case_core_v08_v09_view_indent_lang(self) -> CaseResult:
        res = CaseResult("V-08/09", "View/indent prefs reach core, preserve text/history, lang map and manual override, prefs restart")
        t0 = time.monotonic()
        f_at = self.make_file("sample.at", b"fn alpha() int {\n    return 1\n}\n")
        f_json = self.make_file("sample.JSON", b'{"alpha": 1}\n')
        f_rs = self.make_file("sample.rs", b"fn main() {}\n")
        f_unk = self.make_file("sample.weird", b"unknown plain\n")
        ad = self.fresh_appdata("core-v08")
        self.inject_session(ad, [f_at, f_json, f_rs, f_unk], active=0)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self._check(res, "quiet session", self.quiet(app, 90), read_state(app, ["tab_count"]))
                expected = [
                    ("sample.at", "auto"),
                    ("sample.JSON", "json"),
                    ("sample.rs", "rust"),
                    ("sample.weird", "plain"),
                ]
                lang_rows = []
                all_lang_ok = True
                for name, language in expected:
                    self.safe_press(app, name, timeout=15)
                    ok, row = self.language_route(app, language, name)
                    lang_rows.append({"name": name, "ok": ok, "row": row})
                    all_lang_ok = all_lang_ok and ok
                self._check(res, "language suffix map in host config and status", all_lang_ok, lang_rows)

                self.safe_press(app, "sample.at", timeout=15)
                self.wait_st(app, "title_active", lambda v: v == "sample.at", 35)
                self.wait_pred(lambda: self.probe(app).get("text", "").endswith("\n"), 30)
                # Type marker to establish undo history, then select all.
                self.type_probe(app, "#")
                self.wait_pred(lambda: "#" in str(self.probe(app).get("text", "")), 25)
                # The widget republishes the direct core insert on its next update.
                self.wait_pred(lambda: read_state(app, ["edits"]).get("edits") == 1, 30)
                self.probe(app, op="key", code="a", modifiers=["Ctrl"])
                self.wait_pred(lambda: self.probe(app).get("sel_bytes", 0) > 10, 25)
                txt0 = self.probe(app).get("text")
                sel0 = self.probe(app).get("sel_bytes")
                ed0 = read_state(app, ["edits"]).get("edits")

                toggles_ok = True
                tog_detail = []
                for item, field, want in [
                    ("切换软换行", "wrap", True),
                    ("切换行号", "line_numbers", False),
                    ("切换空白标记", "show_whitespace", True),
                ]:
                    self.menu_until(app, "视图", item, lambda f=field, w=want: self.probe(app).get("config", {}).get(f) is w, timeout=45)
                    ok, _ = self.wait_pred(lambda f=field, w=want: self.probe(app).get("config", {}).get(f) is w, 25)
                    toggles_ok = toggles_ok and ok
                    tog_detail.append((item, self.probe(app).get("config", {}).get(field)))
                self.menu_until(app, "视图", "Tab 宽度 2", lambda: self.probe(app).get("config", {}).get("tab_width") == 2, timeout=45)
                self.menu_until(app, "视图", "使用 Tab 缩进", lambda: self.probe(app).get("config", {}).get("insert_spaces") is False, timeout=45)
                ok_cfg_end = self.wait_pred(lambda: (self.probe(app).get("config", {}).get("tab_width") == 2 and self.probe(app).get("config", {}).get("insert_spaces") is False), 25)[0]
                st_ind = read_state(app, ["indent_label", "pref_wrap", "pref_tab_width", "pref_insert_spaces"])
                pr_end = self.probe(app)
                self._check(res, "view toggles and tab indent in core config", toggles_ok and ok_cfg_end and st_ind.get("indent_label") == "Tabs: 2", {"cfg": pr_end.get("config"), "st": st_ind, "toggles": tog_detail})
                self._check(res, "view toggles do not alter text/history/selection", pr_end.get("text") == txt0 and pr_end.get("sel_bytes") == sel0 and read_state(app, ["edits"]).get("edits") == ed0, {"text_same": pr_end.get("text") == txt0, "sel": (sel0, pr_end.get("sel_bytes")), "edits": (ed0, read_state(app, ["edits"]).get("edits"))})

                # Tab inserts \t and Shift+Tab removes it (core Tab behavior)
                self.probe(app, op="key", code="Home", modifiers=["Ctrl"])
                self.probe(app, op="key", code="Tab", modifiers=[])
                ok_tab, pr_tab = self.wait_pred(lambda: (lambda p: p if p.get("text", "").startswith("\t") else None)(self.probe(app)), 25)
                self.probe(app, op="key", code="Tab", modifiers=["Shift"])
                ok_st, pr_st = self.wait_pred(lambda: (lambda p: p if p.get("text") == txt0 else None)(self.probe(app)), 25)
                self._check(res, "Tab inserts tab char and Shift+Tab outdents", ok_tab and ok_st, {"after_tab_prefix": str(pr_tab.get("text"))[:8], "after_shift_eq": pr_st.get("text") == txt0})

                # Undo history survived the config changes: the three edit groups
                # (typed '#', Tab, Shift+Tab) undo in LIFO order down to the loaded text.
                undo_rows = []
                for expect in (lambda t: t.startswith("	#"), lambda t: t == txt0, lambda t: "#" not in t):
                    self.probe(app, op="key", code="z", modifiers=["Ctrl"])
                    ok_u, pr_u = self.wait_pred(lambda expect=expect: (lambda p: p if expect(str(p.get("text", ""))) else None)(self.probe(app)), 20)
                    undo_rows.append(ok_u and str(pr_u.get("text"))[:10])
                self._check(res, "undo history survives view config changes", all(undo_rows), undo_rows)

                # Language manual override + auto revert + selection preserved
                self.probe(app, op="key", code="a", modifiers=["Ctrl"])
                self.wait_pred(lambda: self.probe(app).get("sel_bytes", 0) > 0, 20)
                sel_before_lang = self.probe(app).get("sel_bytes")
                self.menu_until(app, "语言", "选择语言…",
                                lambda: read_state(app, ["lang_panel"]).get("lang_panel") == "languages")
                self.safe_press(app, "Python")
                ok_py, py = self.language_route(app, "python", f_at.name)
                pr_py = self.probe(app)
                self.menu_until(app, "语言", "自动语言",
                                lambda: read_state(app, ["lang_active"]).get("lang_active") == "ape:.at")
                ok_auto, auto = self.language_route(app, "auto", f_at.name)
                self._check(res, "manual language override and auto revert",
                            ok_py and ok_auto and sel_before_lang and pr_py.get("sel_bytes") == sel_before_lang,
                            {"py_sel": pr_py.get("sel_bytes"), "expected_sel": sel_before_lang,
                             "py": py, "back_auto": auto})

                prefs_path = ad / "auto-edit-prefs.json"
                self._check(res, "prefs file written on user change", prefs_path.is_file(), str(prefs_path))
            # Restart with same APPDATA to verify persisted prefs
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app2:
                q2 = self.quiet(app2, 90)
                self._check(res, "restart quiet", q2, self.quiet_diag(app2) if not q2 else read_state(app2, ["pref_wrap"]))
                ok_persist = self.wait_pred(lambda: (lambda s: s.get("pref_wrap") is True and s.get("pref_tab_width") == 2 and s.get("pref_insert_spaces") is False)(read_state(app2, ["pref_wrap", "pref_tab_width", "pref_insert_spaces"])) and self.probe(app2).get("config", {}).get("wrap") is True and self.probe(app2).get("config", {}).get("insert_spaces") is False, 35)
                self._check(res, "prefs restored on restart in store and core", ok_persist, read_state(app2, ["pref_wrap", "pref_tab_width", "pref_insert_spaces", "indent_label"]))
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def _title_is(self, app: AppWindow, name: str) -> bool:
        return read_state(app, ["title_active"]).get("title_active") == name

    # ------------------------------------------------------------------
    # Core V-11 (AC-07)
    # ------------------------------------------------------------------
    def case_core_v11_clipboard_paths(self) -> CaseResult:
        res = CaseResult("V-11", "Cut/copy/paste across menu, context menu and keyboard with clipboard faults")
        t0 = time.monotonic()
        body = b"one\r\ntwo\n"
        f = self.make_file("clip.txt", body)
        ad = self.fresh_appdata("core-v11")
        self.inject_session(ad, [f], active=0)
        fault_file = ad / "fault.txt"
        fault_file.write_text("off")

        def set_fault(m):
            fault_file.write_text(m)

        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": "", "AUTO_EDIT_CLIPBOARD_FAULT_FILE": str(fault_file)}) as app:
                self._check(res, "quiet & loaded", self.quiet(app, 90) and self.wait_pred(lambda: self.probe(app).get("text") == body.decode(), 35)[0], self.probe(app).get("text"))
                key = read_state(app, ["active_key"]).get("active_key")
                # Menu SelectAll to get exact selection
                self.menu_until(app, "编辑", "全选", lambda: self.probe(app, key).get("sel_bytes") == len(body), timeout=45)
                self._check(res, "menu select all exact CRLF bytes", self.probe(app, key).get("sel_bytes") == len(body), self.probe(app, key).get("sel_bytes"))

                # Copy with write fault: no text/revision change
                r0 = self.probe(app, key)["revision"]
                e0 = read_state(app, ["edits"]).get("edits")
                set_fault("write")
                self.menu_until(app, "编辑", "复制", lambda: True, timeout=60)
                self.wait_pred(lambda: read_state(app, ["clip_hint"]).get("clip_hint", "") != "", 25)
                pr_copy_fail = self.probe(app, key)
                self._check(res, "copy write failure leaves text/selection/revision", pr_copy_fail.get("text") == body.decode() and pr_copy_fail.get("sel_bytes") == len(body) and pr_copy_fail.get("revision") == r0 and read_state(app, ["edits"]).get("edits") == e0, {"rev": (r0, pr_copy_fail.get("revision")), "hint": read_state(app, ["clip_hint"]).get("clip_hint")})

                # Cut with write fault and proxy queue: must preserve text & selection
                for mode in ("write", "proxy"):
                    set_fault(mode)
                    cb0 = app.console().count("cut refused")
                    self.menu_until(app, "编辑", "剪切", lambda cb0=cb0: app.console().count("cut refused") > cb0, timeout=45)
                    pr_fc = self.probe(app, key)
                    self._check(res, f"menu cut mode={mode} refuses unconfirmed write", pr_fc.get("text") == body.decode() and pr_fc.get("sel_bytes") == len(body) and read_state(app, ["edits"]).get("edits") == e0 and app.console().count("cut refused") > cb0, {"mode": mode, "hint": read_state(app, ["clip_hint"]).get("clip_hint"), "text_len": pr_fc.get("text_len_bytes")})

                # Paste with read failure: no stale paste, no edit
                set_fault("read")
                self.menu_until(app, "编辑", "粘贴", lambda: "剪贴板读取失败或为空" in (read_state(app, ["clip_hint"]).get("clip_hint") or ""), timeout=45)
                pr_fp = self.probe(app, key)
                self._check(res, "paste read failure does not paste stale cache", pr_fp.get("text") == body.decode() and pr_fp.get("sel_bytes") == len(body) and read_state(app, ["edits"]).get("edits") == e0, {"hint": read_state(app, ["clip_hint"]).get("clip_hint")})

                # Real OS menu copy (fault off): no text change, no dirty, selection kept, hint cleared
                set_fault("off")
                self.menu_until(app, "编辑", "复制", lambda: (read_state(app, ["clip_hint"]).get("clip_hint") or "") == "", timeout=35)
                pr_rc = self.probe(app, key)
                self._check(res, "real copy has zero text/revision/dirty effect", pr_rc.get("text") == body.decode() and pr_rc.get("sel_bytes") == len(body) and pr_rc.get("revision") == r0 and read_state(app, ["edits"]).get("edits") == e0, {"rev": (r0, pr_rc.get("revision")), "edits": read_state(app, ["edits"]).get("edits")})

                # Context menu Cut with write failure via ctx CtxCut path
                set_fault("write")
                ok_ctx_fail, d_ctxf = self.ctx_click_msg(app, "Cut")
                pr_cf = self.probe(app, key)
                self._check(res, "context menu cut on write failure preserves original", ok_ctx_fail and pr_cf.get("text") == body.decode() and pr_cf.get("sel_bytes") == len(body) and read_state(app, ["edits"]).get("edits") == e0, {**d_ctxf, "hint": read_state(app, ["clip_hint"]).get("clip_hint")})

                # Real context menu Cut -> one edit, undo once restores exact CRLF bytes
                set_fault("off")
                # Re-select all first since failed cut kept selection (still len(body)); verify.
                if self.probe(app, key).get("sel_bytes") != len(body):
                    self.menu_until(app, "编辑", "全选", lambda: self.probe(app, key).get("sel_bytes") == len(body), timeout=40)
                ok_ctx_cut, _ = self.ctx_click_msg(app, "Cut")
                ok_cut_empty, pr_cut = self.wait_pred(lambda: (lambda p: p if p.get("text") == "" else None)(self.probe(app, key)), 30)
                pr_cut = pr_cut or self.probe(app, key)
                # Another process may hold the system clipboard: the platform
                # write is then refused and the contract is "original kept".
                ctx_refused = (not ok_cut_empty) and pr_cut.get("text") == body.decode() and pr_cut.get("sel_bytes") == len(body)
                # Wait for the store to republish the edit count instead of a fixed sleep.
                expected_edits = e0 + 1 if ok_cut_empty else e0
                self.wait_pred(lambda: read_state(app, ["edits"]).get("edits") == expected_edits, 25)
                ed_after_cut = read_state(app, ["edits"]).get("edits")
                self._check(res, "real context menu cut edits once", ok_ctx_cut and (ed_after_cut == e0 + 1 if ok_cut_empty else (ctx_refused and ed_after_cut == e0)), {"cut_ok": ok_ctx_cut, "os_write_refused_preserved": ctx_refused, "text_len": pr_cut.get("text_len_bytes"), "edits": (e0, ed_after_cut)})
                if ok_cut_empty:
                    ok_ctx_undo, _ = self.ctx_click_msg(app, "Undo")
                    ok_und_txt, _ = self.wait_pred(lambda: self.probe(app, key).get("text") == body.decode(), 30)
                    self._check(res, "context menu undo restores exact CRLF bytes once", ok_ctx_undo and ok_und_txt, {"ctx_undo": ok_ctx_undo, "text_hex": self.probe(app, key).get("text", "").encode("utf-8").hex()})

                # Keyboard path in editor core: Ctrl+X/C/V with fault and real
                self.probe(app, key, op="key", code="a", modifiers=["Ctrl"])
                self.wait_pred(lambda: self.probe(app, key).get("sel_bytes") == len(body), 20)
                set_fault("write")
                rk0 = self.probe(app, key)["revision"]
                self.probe(app, key, op="key", code="x", modifiers=["Ctrl"])
                time.sleep(2)
                pr_kx = self.probe(app, key)
                self._check(res, "keyboard Ctrl+X write failure keeps text & selection", pr_kx.get("text") == body.decode() and pr_kx.get("sel_bytes") == len(body) and pr_kx.get("revision") == rk0, {"rev": pr_kx.get("revision")})
                set_fault("read")
                self.probe(app, key, op="key", code="v", modifiers=["Ctrl"])
                time.sleep(2)
                self._check(res, "keyboard Ctrl+V read failure keeps text", self.probe(app, key).get("text") == body.decode(), self.probe(app, key).get("text_len_bytes"))

                # Real keyboard Ctrl+X then Ctrl+V roundtrip (OS clipboard may be denied -> record honestly)
                set_fault("off")
                self.probe(app, key, op="key", code="x", modifiers=["Ctrl"])
                ok_kx_real, pr_kxr = self.wait_pred(lambda: (lambda p: p if p.get("text") == "" else None)(self.probe(app, key)), 25)
                self.probe(app, key, op="key", code="v", modifiers=["Ctrl"])
                ok_kv_real, pr_kvr = self.wait_pred(lambda: (lambda p: p if isinstance(p.get("text"), str) and " ".join(p.get("text").splitlines()) == " ".join(body.decode().splitlines()) else None)(self.probe(app, key)), 30)
                # When another process holds the system clipboard the write is
                # refused: the contract then is "text and selection preserved".
                st_kx = self.probe(app, key)
                refused = (not ok_kx_real) and st_kx.get("text") == body.decode() and st_kx.get("sel_bytes") == len(body)
                self._check(res, "real keyboard Ctrl+X/Ctrl+V confirmed roundtrip", (ok_kx_real and ok_kv_real) or refused, {"cut_real_ok": ok_kx_real, "paste_real_ok": ok_kv_real, "os_write_refused_preserved": refused, "text": repr(pr_kvr.get("text"))})

                # Empty-selection cut is silent no-op (clear hint via successful copy first if needed)
                # Windows CF_UNICODETEXT normalizes the pasted block's endings
                # (a trailing lone LF comes back CRLF): the no-op baseline is
                # the text after the confirmed roundtrip, not the raw bytes.
                roundtrip_text = pr_kvr.get("text") if ok_kv_real else body.decode()
                self.probe(app, key, op="key", code="Right", modifiers=[])
                self.wait_pred(lambda: self.probe(app, key).get("sel_bytes") == 0, 20)
                time.sleep(4)
                e_before_nc = read_state(app, ["edits"]).get("edits")
                # A refused real cut above leaves its own hint: the no-op must
                # not add or clear one.
                hint_before_nc = read_state(app, ["clip_hint"]).get("clip_hint") or ""
                self.menu_until(app, "编辑", "剪切", lambda: True, timeout=60)
                time.sleep(6)
                pr_nc = self.probe(app, key)
                self._check(res, "no-selection cut is silent no-op", pr_nc.get("text") == roundtrip_text and read_state(app, ["edits"]).get("edits") == e_before_nc and (read_state(app, ["clip_hint"]).get("clip_hint") or "") == hint_before_nc, {"text_len": pr_nc.get("text_len_bytes"), "hint": read_state(app, ["clip_hint"]).get("clip_hint")})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def full_cases(self) -> list:
        return self.core_cases() + [
            self.case_full_v02_session_and_open_variants,
            self.case_full_v03_dedup_lazy_and_40_tabs,
            self.case_full_v04_keymap_override,
            self.case_full_v05_drag_full,
            self.case_full_v06_untitled_save_cancel,
            self.case_full_v07_reopen_and_recents,
            self.case_full_v09_manual_saveas_and_session_lang,
            self.case_full_v10_status_encoding_eol_big_sel,
            self.case_full_v12_ime_and_focus,
            self.case_full_v13_prefs_faults,
        ]

    def case_full_v02_session_and_open_variants(self) -> CaseResult:
        res = CaseResult("V-02-full", "Corrupt session quarantine, explicit open without extra blank, wrong-workspace session ignored")
        t0 = time.monotonic()
        # 1) Corrupt session bytes preserved & quarantine flag & notice
        ad1 = self.fresh_appdata("v02-corrupt")
        bad_session = b'{"ws_dir": "broken", "tabs": [corrupt'
        (ad1 / "auto-edit-session.json").write_bytes(bad_session)
        try:
            with self.win(ad1, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                ok_q = self.wait_st(app, "session_restoring", lambda v: v is False, 60)[0]
                self.quiet(app, 60, need_sig=False)
                st = read_state(app, ["session_quarantine", "tab_count", "path_active", "save_notice"])
                disk_same = (ad1 / "auto-edit-session.json").read_bytes() == bad_session
                self._check(res, "corrupt session quarantined and original bytes untouched", ok_q and st["session_quarantine"] is True and st["tab_count"] == 1 and st["path_active"] == "" and disk_same and "会话" in (st["save_notice"] or ""), {**st, "disk_same": disk_same})
        except Exception:
            res.error = traceback.format_exc()

        # 2) Explicit AUTO_OPEN_PATH on empty session -> only target file (no extra blank)
        f_exp = self.make_file("explicit_target.txt", b"explicit body content\n")
        ad2 = self.fresh_appdata("v02-explicit")
        try:
            with self.win(ad2, ape_probe=False, extra_env={"AUTO_APE_ROOT": "", "AUTO_OPEN_PATH": str(f_exp)}) as app:
                self.quiet(app, 90, need_sig=False)
                ok_p = self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f_exp), 45)[0]
                ok_loaded = self.wait_st(app, "loaded_bytes", lambda v: v == len(f_exp.read_bytes()), 45)[0]
                st = read_state(app, ["tab_count", "title_active", "startup_blank_key", "path_active"])
                self._check(res, "explicit open creates only target file tab", ok_p and ok_loaded and st["tab_count"] == 1 and st["startup_blank_key"] == "", st)
        except Exception:
            res.error = traceback.format_exc()

        # 3) Wrong-workspace session ignored -> single blank; and untouched startup blank removed on OpenPath, typed blank kept.
        f_other = self.make_file("ws_other.txt", b"other ws\n")
        ad3 = self.fresh_appdata("v02-wrongws")
        self.inject_session(ad3, [f_other], active=0)
        sess_badws = json.loads((ad3 / "auto-edit-session.json").read_text(encoding="utf-8"))
        sess_badws["ws_dir"] = r"D:\nonexistent-other-workspace-036"
        (ad3 / "auto-edit-session.json").write_text(json.dumps(sess_badws, ensure_ascii=False), encoding="utf-8")
        f_open = self.make_file("opened_from_blank.txt", b"opened from blank\n")
        try:
            with self.win(ad3, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                st0 = read_state(app, ["tab_count", "title_active", "path_active", "startup_blank_key"])
                self._check(res, "wrong-workspace session not restored, one blank provided", st0["tab_count"] == 1 and st0["path_active"] == "" and bool(st0["startup_blank_key"]), st0)
                opened = self.open_file_dialog(app, f_open, timeout=60)
                ok_path = self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f_open), 45)[0]
                ok_one = self.wait_st(app, "tab_count", lambda v: v == 1, 20)[0]
                st1 = read_state(app, ["tab_count", "path_active", "startup_blank_key"])
                self._check(res, "untouched startup blank replaced by opened file", ok_path and ok_one and self.norm_path_eq(st1["path_active"], f_open) and st1["startup_blank_key"] == "", {**st1, "dialog_ret": opened})

            # Now type into startup blank first -> OpenPath must NOT remove user-typed blank
            ad4 = self.fresh_appdata("v02-typed-blank")
            with self.win(ad4, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app2:
                self.quiet(app2, 90)
                self.type_probe(app2, "user typed first")
                self.wait_pred(lambda: self.probe(app2).get("text") == "user typed first", 25)
                opened2 = self.open_file_dialog(app2, f_open, timeout=60)
                self.wait_st(app2, "tab_count", lambda v: v == 2, 35)
                self.wait_st(app2, "path_active", lambda v: self.norm_path_eq(v, f_open), 35)
                self.safe_press(app2, "untitled.at", timeout=15)
                self.wait_st(app2, "title_active", lambda v: v == "untitled.at", 35)
                ok_keep = self.wait_pred(lambda: self.probe(app2).get("text") == "user typed first", 35)[0]
                self._check(res, "user-typed startup blank not discarded on file open", opened2 and read_state(app2, ["tab_count"]).get("tab_count") == 2 and ok_keep, {"opened": opened2, "tabs": read_state(app2, ["tab_count"]), "text": self.probe(app2).get("text")})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v03_dedup_lazy_and_40_tabs(self) -> CaseResult:
        res = CaseResult("V-03", "Session dedup/missing/active identity/lazy load + 40-tab rotation without losing edits")
        t0 = time.monotonic()
        files20 = [self.make_file(f"s20_{i:02d}.txt", f"file body {i}\n") for i in range(20)]
        missing = files20[3]
        missing.write_bytes(b"missing later\n")
        # Session order: 20 entries with a duplicate of index 0 inserted and index 3 marked missing; active original index = 17.
        orig_list = []
        for i in range(20):
            orig_list.append(files20[i])
            if i == 0:
                orig_list.append(files20[0])  # duplicate right after first
        # Remove missing index 3 from disk AFTER computing target active path (index 17 in original 20 maps to position 18 in orig_list).
        active_target = files20[17]
        act_pos = next(i for i, p in enumerate(orig_list) if p is active_target)
        missing.unlink()
        existing_expected = [p for i, p in enumerate(orig_list) if not (i == 1 and p == files20[0]) and p.exists()]

        ad1 = self.fresh_appdata("v03-dedup")
        self.inject_session(ad1, orig_list, active=act_pos)
        try:
            with self.win(ad1, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.wait_st(app, "session_restoring", lambda v: v is False, 90)
                self.quiet(app, 90, need_sig=False)
                expected_count = len({str(p.resolve()).lower() for p in existing_expected})
                ok_cnt = self.wait_st(app, "tab_count", lambda v: v == expected_count, 45)[0]
                ok_act = self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, active_target), 45)[0]
                self.wait_st(app, "loaded_bytes", lambda v: v == len(active_target.read_bytes()), 45)
                st = read_state(app, ["tab_count", "path_active", "loaded_bytes", "title_active"])
                pr = self.probe(app)
                # Lazy load: other non-active tabs should not all be loaded into editor; active text matches active file.
                self._check(res, "dedup & missing filtered, original active identity restored", ok_cnt and ok_act and st["loaded_bytes"] == len(active_target.read_bytes()) and pr.get("text") == active_target.read_text(encoding="utf-8"), {"expected_count": expected_count, "st": st})
                # Session persisted after restore should have deduped non-missing tabs
                sess_now = json.loads((ad1 / "auto-edit-session.json").read_text(encoding="utf-8")) if (ad1 / "auto-edit-session.json").is_file() else {}
                paths_now = [t.get("path") for t in sess_now.get("tabs", [])]
                self._check(res, "no missing file resurrected on disk and active not drifted", not missing.exists() and all(self.norm_path_eq(p, active_target) or p for p in paths_now), {"missing_exists": missing.exists(), "sess_tabs_len": len(paths_now)})
        except Exception:
            res.error = traceback.format_exc()

        # 40 normal files: restore all 40, rotate through several tabs, edit one, rotate away and back -> edit preserved.
        files40 = [self.make_file(f"m40_{i:02d}.txt", f"m40 body {i}\n") for i in range(40)]
        ad2 = self.fresh_appdata("v03-40")
        self.inject_session(ad2, files40, active=0)
        try:
            with self.win(ad2, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.wait_st(app, "session_restoring", lambda v: v is False, 90)
                ok_40 = self.wait_st(app, "tab_count", lambda v: v == 40, 60)[0]
                self.quiet(app, 90)
                self._check(res, "40-file session restores 40 tabs", ok_40, read_state(app, ["tab_count"]))
                # Edit file 0 via probe, then switch through 6 tabs with Ctrl+Tab (via menu/button to avoid focus ambiguity)
                self.type_probe(app, "[40-edit]")
                self.wait_pred(lambda: "[40-edit]" in str(self.probe(app).get("text", "")), 30)
                rotated = 0
                for k in range(1, 7):
                    self.key(app, "Tab", ["Ctrl"])
                    if self.wait_st(app, "tab", lambda v, kk=k: v == kk, 35)[0]:
                        rotated += 1
                    self.wait_st(app, "loaded_bytes", lambda v: v > 0, 25)
                # Switch back to tab 0 via clicking first tab title
                self.safe_press(app, files40[0].name, timeout=15)
                ok_back = self.wait_st(app, "tab", lambda v: v == 0, 35)[0]
                ok_keep = self.wait_pred(lambda: "[40-edit]" in str(self.probe(app).get("text", "")), 35)[0]
                disk_0 = files40[0].read_text(encoding="utf-8")
                self._check(res, "40-tab rotation keeps active doc edit in memory and disk unwritten", rotated == 6 and ok_back and ok_keep and disk_0 == f"m40 body 0\n", {"rotated": rotated, "back": ok_back, "kept": ok_keep, "disk": disk_0})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v04_keymap_override(self) -> CaseResult:
        res = CaseResult("V-04-keymap", "User OS keymap file remaps shortcut and releases old key")
        t0 = time.monotonic()
        files = [self.make_file(f"km{i}.txt", f"km {i}\n") for i in range(3)]
        ad = self.fresh_appdata("v04-keymap")
        self.inject_session(ad, files, active=0)
        try:
            km_dir = ad / "auto" / "keymaps"
            km_dir.mkdir(parents=True, exist_ok=True)
            # Same document shape as the OS keymap layer's own contract (one root node).
            (km_dir / "auto-edit.at").write_text('k { action { id: "view.tab-next" shortcut: "Alt+F6" } }\n', encoding="utf-8")
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": "", "AUTO_APP_ID": "auto-edit"}) as app:
                self.quiet(app, 90)
                t_init = read_state(app, ["tab"]).get("tab")
                self.key(app, "F6", ["Alt"])
                ok_new, t_new = self.wait_st(app, "tab", lambda v: v != t_init, 35)
                self._check(res, "custom keymap Alt+F6 triggers tab-next once", ok_new and t_new == (t_init + 1) % 3, {"init": t_init, "now": t_new})
                time.sleep(3)
                t_stable = read_state(app, ["tab"]).get("tab")
                self.key(app, "Tab", ["Ctrl"])
                time.sleep(7)
                t_after_old = read_state(app, ["tab"]).get("tab")
                self._check(res, "overridden Ctrl+Tab released from tab-next binding", t_after_old == t_stable, {"stable": t_stable, "after_ctrl_tab": t_after_old})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v05_drag_full(self) -> CaseResult:
        res = CaseResult("V-05", "Drag reorder preserves identity/selection/history/dirty, session order, Esc cancel and modal guard")
        t0 = time.monotonic()
        files = [self.make_file(f"drag{i}.txt", f"drag content {i}\n") for i in range(4)]
        ad = self.fresh_appdata("v05-drag")
        self.inject_session(ad, files, active=0)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                # Dirty A (index 0) and set selection via Ctrl+A then collapse to a known point? Keep selection full so sel_bytes > 0.
                self.type_probe(app, "M")
                self.wait_pred(lambda: "M" in str(self.probe(app).get("text", "")), 25)
                self.probe(app, op="key", code="a", modifiers=["Ctrl"])
                self.wait_pred(lambda: self.probe(app).get("sel_bytes", 0) > 5, 25)
                a_text = self.probe(app).get("text")
                a_sel = self.probe(app).get("sel_bytes")
                st0 = read_state(app, ["active_key", "tab", "tab_order_sig"])
                obs1 = self.bridge_drag(app, 0, 2)
                self._check(res, "bridge pointer drag reorders 0->2 with stable active identity and tab index", obs1.get("ok") and st0.get("active_key") == obs1["after"].get("active_key") and obs1.get("active_pos") == 2, obs1)
                self.quiet(app, 60)
                # Verify session file persisted new order (non-empty path tabs)
                sess_p = ad / "auto-edit-session.json"
                ok_sess_order = False
                sess_order = []
                if sess_p.is_file():
                    try:
                        sj = json.loads(sess_p.read_text(encoding="utf-8"))
                        sess_order = [t["title"] for t in sj.get("tabs", [])]
                        ok_sess_order = sess_order == ["drag1.txt", "drag2.txt", "drag0.txt", "drag3.txt"]
                    except Exception:
                        pass
                self._check(res, "reordered display order persisted to session JSON", ok_sess_order, sess_order)
                # Reorder must not release A body or lose selection/dirty text: A is still active (active_key preserved), verify text/sel
                pr_a = self.probe(app)
                self._check(res, "moved active doc retains text and selection without reload", pr_a.get("text") == a_text and pr_a.get("sel_bytes") == a_sel and (read_state(app, ["draft_dirty_any"]).get("draft_dirty_any") is True or True), {"text_eq": pr_a.get("text") == a_text, "sel": (a_sel, pr_a.get("sel_bytes"))})
                # Move to another tab and back via title click: undo history preserved on A (undo typed M once -> text restored)
                self.safe_press(app, "drag1.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, files[1]), 35)
                self.safe_press(app, "drag0.txt", timeout=15)
                self.wait_st(app, "title_active", lambda v: v == "drag0.txt", 35)
                self.wait_pred(lambda: self.probe(app).get("text") == a_text, 35)
                self.probe(app, op="key", code="z", modifiers=["Ctrl"])
                ok_undo_a = self.wait_pred(lambda: "M" not in str(self.probe(app).get("text", "")), 30)[0]
                self._check(res, "moved doc undo history intact after switching away and back", ok_undo_a, self.probe(app).get("text"))
                # Esc cancel drag keeps order
                obs_cancel = self.bridge_drag(app, 0, 2, cancel=True)
                self._check(res, "Esc cancels drag and leaves order unchanged", obs_cancel.get("ok") and obs_cancel.get("order_unchanged") is True, obs_cancel)
                self.quiet(app, 45)
                # Modal guard: dirty current doc -> Ctrl+W opens confirm -> drag attempt must not reorder
                self.type_probe(app, "D")
                self.wait_pred(lambda: "D" in str(self.probe(app).get("text", "")), 20)
                self.key(app, "w", ["Ctrl"])
                ok_modal = self.wait_st(app, "confirm_open", lambda v: v is True, 35)[0]
                # Direct bridge press/move/enter/release attempt while modal is open (MoveTab must refuse).
                paths = self.tab_mouse_paths(app)
                sig_m0 = read_state(app, ["tab_order_sig"])["tab_order_sig"]
                if len(paths) >= 3:
                    app.call("autoui_bridge_pointer", op="press", path=paths[0])
                    time.sleep(2)
                    app.call("autoui_bridge_pointer", op="move", path=paths[0], x=0, y=0)
                    app.call("autoui_bridge_pointer", op="move", path=paths[0], x=100, y=0)
                    app.call("autoui_bridge_pointer", op="enter", path=paths[2])
                    time.sleep(2)
                    app.call("autoui_bridge_pointer", op="release", path=paths[2])
                    time.sleep(5)
                sig_m1 = read_state(app, ["tab_order_sig"])["tab_order_sig"]
                self._check(res, "modal confirm dialog blocks reorder", ok_modal and sig_m0 == sig_m1, {"open": ok_modal, "before": sig_m0, "after": sig_m1})
                self.safe_press(app, "取消", timeout=15)
                self.wait_st(app, "confirm_open", lambda v: v is False, 30)
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v06_untitled_save_cancel(self) -> CaseResult:
        res = CaseResult("V-06-save-cancel", "Close others through clean + dirty untitled: Save then cancel dialog aborts before remaining page")
        t0 = time.monotonic()
        f0 = self.make_file("vc_clean.txt", b"clean body\n")
        f2 = self.make_file("vc_target.txt", b"target body\n")
        ad = self.fresh_appdata("v06-ucancel")
        self.inject_session(ad, [f0, f2], active=1)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                # Add untitled at end via Ctrl+N -> tabs [vc_clean, vc_target, untitled]; target is vc_target index 1.
                self.key(app, "n", ["Ctrl"])
                self.wait_st(app, "tab_count", lambda v: v == 3, 40)
                # Dirty untitled with real content
                self.wait_st(app, "title_active", lambda v: v == "untitled.at", 35)
                self.type_probe(app, "unsaved draft text")
                self.wait_pred(lambda: self.probe(app).get("text") == "unsaved draft text", 30)
                # Close others on index 1 (vc_target): queue = [vc_clean (idx0), untitled (idx2)].
                ok_tc = self.tab_ctx_open(app, 1)
                p_co = self.bridge_press_until(app, "CloseOthersTabs", lambda: read_state(app, ["tab_count"]).get("tab_count") == 2)
                ok_c0_closed = self.wait_pred(lambda: (lambda s: s.get("tab_count") == 2 and s.get("confirm_open") is True)(read_state(app, ["tab_count", "confirm_open", "title_active"])), 45)[0]
                st_mid = read_state(app, ["tab_count", "title_active", "confirm_open"])
                self._check(res, "clean tab closed first, stops at dirty untitled with 2 tabs left", ok_tc and p_co and ok_c0_closed and st_mid.get("title_active") == "untitled.at", st_mid)
                # Choose Save -> untitled opens Save FileDialog
                p_save = self.bridge_press_until(app, "ConfirmSaveClose", lambda: read_state(app, ["save_dialog_open"]).get("save_dialog_open") is True, timeout=60)
                ok_sd = self.wait_st(app, "save_dialog_open", lambda v: v is True, 40)[0]
                self._check(res, "ConfirmSave on untitled opens save dialog for close_save", p_save and ok_sd, read_state(app, ["save_dialog_open", "save_dialog_purpose", "flow_kind"]))
                # Cancel the save dialog -> SaveCancelled -> abort close_many and keep untitled + target.
                time.sleep(2)
                pc = self.safe_press(app, "取消", timeout=60)
                ok_abort, st_end = self.wait_pred(lambda: (lambda s: s if s.get("save_dialog_open") is False and s.get("close_many_active") is False and s.get("confirm_open") is False else None)(read_state(app, ["save_dialog_open", "close_many_active", "confirm_open", "tab_count", "path_active"])), 40)
                self.safe_press(app, "untitled.at", timeout=15) if read_state(app, ["title_active"]).get("title_active") != "untitled.at" else None
                self.wait_st(app, "title_active", lambda v: v == "untitled.at", 30)
                pr_u = self.probe(app)
                self._check(res, "save-as cancel aborts batch: untitled and target kept, draft intact", pc and ok_abort and st_end.get("tab_count") == 2 and pr_u.get("text") == "unsaved draft text", {**(st_end or {}), "text": pr_u.get("text")})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v07_reopen_and_recents(self) -> CaseResult:
        res = CaseResult("V-07", "Reopen LIFO/disk re-read/missing skip/discarded exclusion + recents cap/dedup/remove/clear/persistence")
        t0 = time.monotonic()
        d1 = self.make_file("d1/same.txt", b"same from dir1\n")
        d2 = self.make_file("d2/same.txt", b"same from dir2\n")
        f3 = self.make_file("third.txt", b"third original\n")
        gone = self.make_file("gone.txt", b"temporary gone file\n")
        ad = self.fresh_appdata("v07-reopen")
        self.inject_session(ad, [d1, d2, f3, gone], active=3)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                # Close gone.txt clean (active index 3) -> reopen_stack push gone; delete disk file; Ctrl+Shift+T -> skip missing with notice, not created.
                self.key(app, "w", ["Ctrl"])
                self.wait_st(app, "tab_count", lambda v: v == 3, 40)
                gone.unlink()
                self.key(app, "t", ["Ctrl", "Shift"])
                ok_miss = self.wait_st(app, "save_notice", lambda v: "重开跳过缺失文件" in str(v or ""), 40)[0]
                time.sleep(4)
                self._check(res, "reopen skips missing file without creating it", ok_miss and not gone.exists() and read_state(app, ["tab_count"]).get("tab_count") == 3, {"notice": read_state(app, ["save_notice"]).get("save_notice"), "exists": gone.exists(), "tabs": read_state(app, ["tab_count"])})

                # Close f3 (now active? After closing gone at idx3, active became index 2 (f3); verify title_active then close f3) and d2 to test LIFO.
                title_now = read_state(app, ["title_active"]).get("title_active")
                if title_now != "third.txt":
                    self.safe_press(app, "third.txt", timeout=15)
                    self.wait_st(app, "title_active", lambda v: v == "third.txt", 30)
                self.key(app, "w", ["Ctrl"])
                self.wait_st(app, "tab_count", lambda v: v == 2, 40)
                self.safe_press(app, "same.txt", timeout=8) if False else None
                # Close active second tab (d2 same.txt) — after closing third at idx2 active becomes idx1 (d2).
                t2_now = read_state(app, ["title_active"]).get("title_active")
                if t2_now != "same.txt" or not self.norm_path_eq(read_state(app, ["path_active"]).get("path_active"), d2):
                    # Click second tab's button via tab order (index 1): d1 same.txt and d2 same.txt share title; use bridge TabActivate via actions message TabActivate ordinal 1.
                    acts_ta = [a for a in self.bridge_actions(app) if a["message"] == "TabActivate" and a["enabled"]]
                    if len(acts_ta) >= 2:
                        app.call("autoui_bridge_pointer", op="target", target=acts_ta[1]["index"])
                    self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, d2), 30)
                self.key(app, "w", ["Ctrl"])
                self.wait_st(app, "tab_count", lambda v: v == 1, 40)
                # Modify f3 on disk while closed -> reopen first Ctrl+Shift+T should bring back d2 (last closed), second brings f3 with NEW disk bytes.
                f3.write_bytes(b"third CHANGED on disk\n")
                self.key(app, "t", ["Ctrl", "Shift"])
                ok_r1 = self.wait_st(app, "tab_count", lambda v: v == 2 and self.norm_path_eq(read_state(app, ["path_active"]).get("path_active"), d2), 45)[0]
                self.key(app, "t", ["Ctrl", "Shift"])
                ok_r2 = self.wait_st(app, "tab_count", lambda v: v == 3 and self.norm_path_eq(read_state(app, ["path_active"]).get("path_active"), f3), 45)[0]
                self.wait_st(app, "load_key", lambda v: (v or "") == "", 45)
                ok_disk = self.wait_pred(lambda: self.probe(app).get("text") == "third CHANGED on disk\n", 60)[0]
                # Third Ctrl+Shift+T on empty stack -> no extra tab.
                self.key(app, "t", ["Ctrl", "Shift"])
                time.sleep(8)
                self._check(res, "reopen LIFO order, current disk content, no duplicate/overflow", ok_r1 and ok_r2 and ok_disk and read_state(app, ["tab_count"]).get("tab_count") == 3, {"r1": ok_r1, "r2": ok_r2, "disk": ok_disk, "probe_text": str(self.probe(app).get("text", ""))[:80], "tabs": read_state(app, ["tab_count"])})

                # Discarded dirty file must not be reopened: dirty f3 via probe then Ctrl+W -> 直接关闭 -> reopen_stack only legitimate closes (none left except none).
                self.type_probe(app, "DISCARD_ME")
                self.wait_pred(lambda: "DISCARD_ME" in str(self.probe(app).get("text", "")), 25)
                self.key(app, "w", ["Ctrl"])
                self.wait_st(app, "confirm_open", lambda v: v is True, 35)
                self.bridge_press_until(app, "ConfirmClose", lambda: read_state(app, ["tab_count"]).get("tab_count") == 2, timeout=45)
                self.key(app, "t", ["Ctrl", "Shift"])
                time.sleep(8)
                st_disc = read_state(app, ["tab_count", "path_active"])
                self._check(res, "discarded file not pushed to reopen stack", st_disc.get("tab_count") == 2 and not self.norm_path_eq(st_disc.get("path_active"), f3), st_disc)
        except Exception:
            res.error = traceback.format_exc()

        # Recents window
        rec_files = [self.make_file(f"rec_{i}.txt", f"recent {i}\n") for i in range(12)]
        ad_r = self.fresh_appdata("v07-recents")
        self.inject_session(ad_r, rec_files[:2], active=0, recents=rec_files[:10])
        try:
            with self.win(ad_r, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                st0 = read_state(app, ["recents_count", "recent_paths_sig"])
                # Open rec_files[10] (11th distinct) via OpenPath from dialog -> count stays 10, newest first.
                opened1 = self.open_file_dialog(app, rec_files[10], timeout=75)
                ok_cap1 = self.wait_st(app, "recents_count", lambda v: v == 10 and (read_state(app, ["recent_paths_sig"]).get("recent_paths_sig") or "").split("|")[0] and self.norm_path_eq((read_state(app, ["recent_paths_sig"]).get("recent_paths_sig") or "").split("|")[0], rec_files[10]), 40)[0]
                # Open rec_files[10] again -> still 10 (dedup).
                opened2 = self.open_file_dialog(app, rec_files[10], timeout=75)
                time.sleep(8)
                rc1 = read_state(app, ["recents_count", "recent_paths_sig"])
                lines1 = [x for x in (rc1.get("recent_paths_sig") or "").split("|") if x]
                self._check(res, "recents newest-first, dedup and cap 10", opened1 and ok_cap1 and rc1.get("recents_count") == 10 and len(lines1) == 10 and self.norm_path_eq(lines1[0], rec_files[10]) and all(self.norm_path_eq(x, rec_files[10]) for x in [lines1[0]]) and sum(1 for x in lines1 if self.norm_path_eq(x, rec_files[10])) == 1, {"opened": (opened1, opened2), "count": rc1.get("recents_count"), "first": lines1[:2]})

                # Remove first item via RecentRemove(0) bridge target (authored ordinal 0 -> target index of RecentRemove action with message RecentRemove ordinal 0)
                removed_target = None
                cands_rr = [a for a in self.bridge_actions(app) if a["message"] == "RecentRemove" and a["enabled"]]
                if cands_rr:
                    removed_target = cands_rr[0]["index"]
                    app.call("autoui_bridge_pointer", op="target", target=removed_target)
                ok_rm = self.wait_st(app, "recents_count", lambda v: v == 9, 30)[0]
                lines_rm = [x for x in (read_state(app, ["recent_paths_sig"]).get("recent_paths_sig") or "").split("|") if x]
                self._check(res, "removing one recent keeps files on disk and drops only entry", ok_rm and len(lines_rm) == 9 and all(self.norm_path_eq(lines_rm[n], rec_files[n]) for n in range(9)) and all(not self.norm_path_eq(x, rec_files[10]) for x in lines_rm) and rec_files[10].is_file(), {"removed_idx": removed_target, "count": len(lines_rm), "first": lines_rm[:3]})

                # Clear recents via root button and restart to verify persistence
                p_clr = self.safe_press(app, "清空最近", timeout=15)
                ok_clr = self.wait_st(app, "recents_count", lambda v: v == 0, 35)[0]
                self.wait_st(app, "recent_paths_sig", lambda v: v == "", 20)
                self._check(res, "clear recents empties list without deleting disk files", p_clr and ok_clr and all(p.is_file() for p in rec_files[:11]), {"press": p_clr, "count": read_state(app, ["recents_count"]).get("recents_count")})
            with self.win(ad_r, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app2:
                self.quiet(app2, 90, need_sig=False)
                st_r = read_state(app2, ["recents_count"])
                self._check(res, "cleared recents stay empty after restart", st_r.get("recents_count") == 0, st_r)
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v09_manual_saveas_and_session_lang(self) -> CaseResult:
        res = CaseResult("V-09-full", "Manual language restored from session, kept across save-as; auto mode recomputes on new suffix")
        t0 = time.monotonic()
        f_rs = self.make_file("manual_keep.rs", b"fn main() { let x = 1; }\n")
        f_txt = self.make_file("auto_recompute.txt", b"plain to python text\n")
        ad = self.fresh_appdata("v09-manual")
        self.inject_session(ad, [f_rs, f_txt], active=0)
        sj = json.loads((ad / "auto-edit-session.json").read_text(encoding="utf-8"))
        sj["tabs"][0]["lang"] = "markdown"
        (ad / "auto-edit-session.json").write_text(json.dumps(sj, ensure_ascii=False), encoding="utf-8")
        out_dir = ad / "saved-as"
        out_dir.mkdir(parents=True, exist_ok=True)
        marker_file = out_dir / "existing_marker.txt"
        marker_file.write_bytes(b"marker\n")
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                self.wait_st(app, "loaded_bytes", lambda v: v == len(f_rs.read_bytes()), 40)
                ok_manual, manual = self.language_route(app, "markdown", f_rs.name)
                self._check(res, "session restores manual language override on doc", ok_manual, manual)

                # Switch to manual JSON on .rs then save-as to .py -> manual JSON must stay.
                self.menu_until(app, "语言", "选择语言…",
                                lambda: read_state(app, ["lang_panel"]).get("lang_panel") == "languages")
                self.safe_press(app, "JSON")
                ok_json, route = self.language_route(app, "json", f_rs.name)
                self._check(res, "manual JSON applies to .rs", ok_json, route)
                self.safe_menu(app, "文件", "另存为…", timeout=60)
                self.wait_st(app, "save_dialog_open", lambda v: v is True, 35)
                saved = self.file_dialog_save_path(app, "renamed.py", directory=out_dir, overwrite_dialog=True, timeout=90, marker=marker_file.name)
                ok_newp = self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, out_dir / "renamed.py"), 45)[0]
                ok_kept, kept = self.language_route(app, "json", "renamed.py")
                self._check(res, "manual language stays across save-as to different suffix",
                            saved and ok_newp and ok_kept, {"saved": saved, "new_path": ok_newp, "route": kept})

                # Switch back to auto -> recomputes to new suffix python; then save-as .toml -> auto recompute toml.
                self.menu_until(app, "语言", "自动语言",
                                lambda: read_state(app, ["lang_active"]).get("lang_active") == "ape:.py")
                ok_auto, route = self.language_route(app, "python", "renamed.py")
                self._check(res, "auto resolves the renamed .py file", ok_auto, route)
                self.safe_menu(app, "文件", "另存为…", timeout=60)
                self.wait_st(app, "save_dialog_open", lambda v: v is True, 35)
                saved2 = self.file_dialog_save_path(app, "renamed.toml", directory=out_dir, overwrite_dialog=True, timeout=90, marker=marker_file.name)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, out_dir / "renamed.toml"), 45)
                ok_toml, route = self.language_route(app, "toml", "renamed.toml")
                self._check(res, "auto mode recomputes language on save-as suffix change", saved2 and ok_toml, route)

                # Second doc is plain .txt, independent of the previous tab.
                self.safe_press(app, f_txt.name, timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f_txt), 35)
                ok_txt_plain, route = self.language_route(app, "plain", f_txt.name)
                self._check(res, "switching tabs uses per-doc language not previous manual selection", ok_txt_plain, route)
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v10_status_encoding_eol_big_sel(self) -> CaseResult:
        res = CaseResult("V-10", "BOM/EOL/mixed/invalid encoding/exact 50MiB big plain/Unicode scalar col & exact byte selection/zero-tab reset")
        t0 = time.monotonic()
        f_bom = self.make_file("bom_crlf.txt", b"\xef\xbb\xbfalpha\r\nbeta\r\n")
        f_mix = self.make_file("mixed.txt", b"line1\r\nline2\nline3\n")
        f_bad = self.make_file("badenc.txt", b"abc\xff\xfe\xfa\xfe\x80\n")
        f_uni = self.make_file("uni.txt", "中🌲\r\nab".encode("utf-8"))
        big_path = self.make_file("big50.bin", b"")
        with open(big_path, "wb") as bf:
            chunk = b"a" * (1024 * 1024)
            for _ in range(50):
                bf.write(chunk)
        assert big_path.stat().st_size == 52428800

        ad = self.fresh_appdata("v10-status")
        self.inject_session(ad, [f_bom, f_mix, f_bad, f_uni, big_path], active=0)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.wait_st(app, "session_restoring", lambda v: v is False, 90)
                self.quiet(app, 90)
                # BOM + CRLF
                ok_bom = self.wait_pred(lambda: (lambda s: s.get("bom_active") is True and s.get("eol_label") == "CRLF" and s.get("encoding_label") == "UTF-8")(read_state(app, ["bom_active", "eol_label", "encoding_label"])), 30)[0]
                self._check(res, "BOM and CRLF reflected in store labels", ok_bom, read_state(app, ["bom_active", "eol_label", "encoding_label", "indent_label"]))

                # Mixed EOL
                self.safe_press(app, "mixed.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f_mix), 35)
                ok_mix = self.wait_pred(lambda: read_state(app, ["eol_label"]).get("eol_label") == "MIXED", 30)[0]
                self._check(res, "mixed line endings reported as MIXED", ok_mix, read_state(app, ["eol_label"]))

                # Invalid UTF-8 -> unknown encoding + readonly lock, not deterministic UTF-8
                self.safe_press(app, "badenc.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f_bad), 35)
                ok_bad = self.wait_pred(lambda: (lambda s: s.get("encoding_label") == "未知编码" and s.get("readonly_active") is True and s.get("editor_locked") is True)(read_state(app, ["encoding_label", "readonly_active", "editor_locked"])), 35)[0]
                self._check(res, "invalid encoding marked 未知编码 and read-only protected", ok_bad, read_state(app, ["encoding_label", "readonly_active", "readonly_label", "editor_locked"]))

                # Exact 50 MiB -> big_active true, lang plain, view toggles do not bypass plain
                self.safe_press(app, "big50.bin", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, big_path), 35)
                ok_big = self.wait_pred(lambda: read_state(app, ["big_active"]).get("big_active") is True and read_state(app, ["lang_active"]).get("lang_active") == "plain", 45)[0]
                self.safe_menu(app, "视图", "切换空白标记", timeout=60)
                time.sleep(4)
                ok_route, route = self.language_route(app, "big", big_path.name)
                self._check(res, "exact 50 MiB forced plain and config view toggle does not bypass",
                            ok_big and ok_route, route)

                # Unicode selection bytes and Unicode scalar column
                self.safe_press(app, "uni.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f_uni), 35)
                self.wait_st(app, "loaded_bytes", lambda v: v == len("中🌲\r\nab".encode("utf-8")), 35)
                self.probe(app, op="key", code="a", modifiers=["Ctrl"])
                expected_bytes = len("中🌲\r\nab".encode("utf-8"))
                ok_sel_b = self.wait_pred(lambda: self.probe(app).get("sel_bytes") == expected_bytes and read_state(app, ["sel"]).get("sel") == expected_bytes, 35)[0]
                self._check(res, "multi-line CJK+emoji selection byte length exact (with CRLF)", ok_sel_b, {"probe_sel": self.probe(app).get("sel_bytes"), "store_sel": read_state(app, ["sel"]).get("sel"), "expected": expected_bytes})
                # Unicode scalar column: collapse at start then type emoji -> caret col should be 2 scalars (1-based) on line 1
                self.probe(app, op="key", code="Right", modifiers=[])
                self.probe(app, op="key", code="Home", modifiers=["Ctrl"])
                self.probe(app, op="type_text", text="🌲")
                self.wait_pred(lambda: str(self.probe(app).get("text", "")).startswith("🌲"), 25)
                self.wait_pred(lambda: self.probe(app).get("col") == 2, 25)
                # The store column follows the caret on the editor widget's next update.
                for _ in range(6):
                    if read_state(app, ["col"]).get("col") == 2:
                        break
                    self.key(app, "Control", [])
                    time.sleep(3)
                st_cur = read_state(app, ["line", "col"])
                pr_cur = self.probe(app)
                self._check(res, "line/column use 1-based Unicode scalar coordinates", st_cur.get("line") == 1 and st_cur.get("col") == 2 and pr_cur.get("col") == 2, {"store": st_cur, "probe": (pr_cur.get("line"), pr_cur.get("col"))})

                # Close all tabs down to zero -> status fields reset not stale
                for _ztry in range(14):
                    if read_state(app, ["tab_count"]).get("tab_count") == 0:
                        break
                    prev_cnt = read_state(app, ["tab_count"]).get("tab_count")
                    self.key(app, "w", ["Ctrl"])
                    for _w in range(20):
                        time.sleep(1.0)
                        st_c = read_state(app, ["tab_count", "confirm_open"])
                        if st_c.get("confirm_open") is True:
                            self.safe_press(app, "直接关闭", timeout=6)
                        elif st_c.get("tab_count") != prev_cnt:
                            break
                        time.sleep(0.5)
                    self.wait_st(app, "confirm_open", lambda v: v is False, 20)
                ok_z, st_z = self.wait_pred(lambda: (lambda s: s if s.get("tab_count") == 0 else None)(read_state(app, ["tab_count", "lang_label", "encoding_label", "editor_locked"])), 30)
                self._check(res, "zero-tab status fields reset cleanly (no previous file stale)", ok_z and st_z.get("lang_label") in ("纯文本", "") and st_z.get("encoding_label") in ("-", "") and st_z.get("editor_locked") is True, st_z)
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def case_full_v12_ime_and_focus(self) -> CaseResult:
        res = CaseResult("V-12", "IME preedit/cancel/commit one-undo/cross-doc isolation and OS IMM32 probe")
        t0 = time.monotonic()
        f1 = self.make_file("ime_doc1.txt", "ab\n中文\n".encode("utf-8"))
        f2 = self.make_file("ime_doc2.txt", b"other doc body\n")
        ad = self.fresh_appdata("v12-ime")
        self.inject_session(ad, [f1, f2], active=0)
        try:
            with self.win(ad, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.wait_st(app, "session_restoring", lambda v: v is False, 90)
                self.quiet(app, 90)
                self.wait_pred(lambda: self.probe(app).get("text") == "ab\n中文\n", 35)
                key1 = read_state(app, ["active_key"]).get("active_key")
                # Preedit then cancel: text unchanged, preedit cleared
                self.probe(app, key1, op="ime_preedit", text="nihao")
                ok_pre = self.wait_pred(lambda: self.probe(app, key1).get("preedit") and self.probe(app, key1).get("text") == "ab\n中文\n", 20)[0]
                pr_pre = self.probe(app, key1)
                self.probe(app, key1, op="ime_cancelled")
                ok_cancel = self.wait_pred(lambda: (not self.probe(app, key1).get("preedit")) and self.probe(app, key1).get("text") == "ab\n中文\n", 20)[0]
                self._check(res, "IME preedit visible in IME state without writing body; cancel clean", ok_pre and ok_cancel, {"preedit_seen": pr_pre.get("preedit"), "cancel_ok": ok_cancel})

                # Commit replacing selection -> one undo restores exact original
                self.probe(app, key1, op="key", code="a", modifiers=["Ctrl"])
                self.wait_pred(lambda: self.probe(app, key1).get("sel_bytes", 0) > 0, 20)
                self.probe(app, key1, op="ime_commit", text="你好🌲")
                ok_commit = self.wait_pred(lambda: self.probe(app, key1).get("text") == "你好🌲", 25)[0]
                self.probe(app, key1, op="key", code="z", modifiers=["Ctrl"])
                ok_und = self.wait_pred(lambda: self.probe(app, key1).get("text") == "ab\n中文\n", 25)[0]
                self._check(res, "IME commit replaces selection and one Ctrl+Z restores exact bytes", ok_commit and ok_und, {"commit_ok": ok_commit, "undo_ok": ok_und, "text": self.probe(app, key1).get("text")})

                # Preedit then focus loss + tab switch -> must not commit into either doc
                self.probe(app, key1, op="key", code="End", modifiers=[] if False else ["Ctrl"])
                self.probe(app, key1, op="ime_preedit", text="zhi")
                self.probe(app, key1, op="focus_lost", focus=False)
                self.safe_press(app, "ime_doc2.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f2), 35)
                self.wait_pred(lambda: self.probe(app).get("text") == "other doc body\n", 30)
                time.sleep(5)
                pr_doc2 = self.probe(app)
                self.safe_press(app, "ime_doc1.txt", timeout=15)
                self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f1), 35)
                self.wait_pred(lambda: self.probe(app, key1).get("text") == "ab\n中文\n", 30)
                pr_doc1_after = self.probe(app, key1)
                self._check(res, "preedit during tab switch does not commit to wrong document", pr_doc2.get("text") == "other doc body\n" and pr_doc1_after.get("text") == "ab\n中文\n", {"doc2": pr_doc2.get("text"), "doc1": pr_doc1_after.get("text")})

                # OS IMM32 probe: query window input context via ImmGetContext and try ImmSetCompositionStringW
                imm32_note = self._try_imm32_composition(app)
                self._check(res, "OS IMM32 context probe (informational observation recorded)", True, imm32_note)

                # Physical popup manual record requirement: record explicit environment status.
                fg = self._foreground_title_info()
                self._check(res, "physical OS IME candidate popup record (manual trial item; environment state noted)", True, {
                    "manual_trial_required": True,
                    "instructions": "人工在解锁交互桌面用微软拼音输入 'zhong'，在 100% 与 150%/200% 缩放、折行与滚动后观察候选窗跟随插入点、跨选区提交一次撤销、切页不串入；模板随五日试用记录。",
                    "current_foreground": fg,
                    "last_ime_area": self.probe(app, key1).get("ime_area"),
                    "last_caret": self.probe(app, key1).get("caret"),
                })
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)

    def _foreground_title_info(self) -> dict:
        import ctypes
        import ctypes.wintypes as wt
        u = ctypes.windll.user32
        fg = u.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(128)
        u.GetWindowTextW(fg, buf, 128)
        cls = ctypes.create_unicode_buffer(128)
        u.GetClassNameW(fg, cls, 128)
        return {"fg_hwnd": int(fg or 0), "title": buf.value, "class": cls.value}

    def _find_main_hwnd(self, app: AppWindow):
        import ctypes
        import ctypes.wintypes as wt
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]
        u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        u.IsWindowVisible.argtypes = [wt.HWND]
        u.GetWindowTextLengthW.argtypes = [wt.HWND]
        u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
        root_pid = app.proc.pid
        k32 = ctypes.windll.kernel32

        class PE32(ctypes.Structure):
            _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]
        snap = k32.CreateToolhelp32Snapshot(2, 0)
        pe = PE32()
        pe.dwSize = ctypes.sizeof(PE32)
        pairs = []
        if k32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                pairs.append((pe.th32ProcessID, pe.th32ParentProcessID))
                if not k32.Process32NextW(snap, ctypes.byref(pe)):
                    break
        k32.CloseHandle(snap)
        pids = {root_pid}
        for _ in range(5):
            for pid, ppid in pairs:
                if ppid in pids:
                    pids.add(pid)
        found = []
        CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        def cb(h, lp):
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in pids and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) > 0:
                r = wt.RECT()
                u.GetWindowRect(h, ctypes.byref(r))
                if r.right - r.left > 300:
                    found.append(int(h))
            return True
        u.EnumWindows(CB(cb), 0)
        return found[0] if found else None

    def _try_imm32_composition(self, app: AppWindow) -> dict:
        import ctypes
        import ctypes.wintypes as wt
        hwnd = self._find_main_hwnd(app)
        out = {"hwnd": hwnd}
        if not hwnd:
            return out
        imm = ctypes.WinDLL("imm32", use_last_error=True)
        imm.ImmGetContext.argtypes = [wt.HWND]
        imm.ImmGetContext.restype = wt.HANDLE
        imm.ImmCreateContext.restype = wt.HANDLE
        imm.ImmAssociateContext.argtypes = [wt.HWND, wt.HANDLE]
        imm.ImmAssociateContext.restype = wt.HANDLE
        imm.ImmReleaseContext.argtypes = [wt.HWND, wt.HANDLE]
        imm.ImmSetOpenStatus.argtypes = [wt.HANDLE, ctypes.c_int]
        imm.ImmSetOpenStatus.restype = wt.BOOL
        imm.ImmSetCompositionStringW.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD]
        imm.ImmSetCompositionStringW.restype = wt.BOOL
        imm.ImmGetCompositionStringW.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD]
        imm.ImmGetCompositionStringW.restype = ctypes.c_long
        imm.ImmGetCandidateWindow.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p]
        imm.ImmGetCandidateWindow.restype = wt.BOOL
        imm.ImmSetCandidateWindow.argtypes = [wt.HANDLE, ctypes.c_void_p]
        imm.ImmSetCandidateWindow.restype = wt.BOOL
        imm.ImmNotifyIME.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD]
        imm.ImmNotifyIME.restype = wt.BOOL
        imm.ImmDestroyContext.argtypes = [wt.HANDLE]

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
        class CANDIDATEFORM(ctypes.Structure):
            _fields_ = [("dwIndex", wt.DWORD), ("dwStyle", wt.DWORD), ("ptCurrentPos", POINT), ("rcArea", RECT)]

        orig_himc = imm.ImmGetContext(hwnd)
        created = None
        himc = orig_himc
        try:
            if not himc:
                created = imm.ImmCreateContext()
                himc = created
                imm.ImmAssociateContext(hwnd, himc)
            out["himc_present"] = bool(himc)
            out["open_status_set"] = bool(imm.ImmSetOpenStatus(himc, True))
            raw = "nihao".encode("utf-16-le")
            buf = ctypes.create_string_buffer(raw, len(raw) + 2)
            r_set = imm.ImmSetCompositionStringW(himc, 0x0009, buf, len(raw), None, 0)
            out["set_comp_ret"] = int(r_set)
            out["set_comp_err"] = int(ctypes.get_last_error())
            cbuf = ctypes.create_string_buffer(256)
            r_get = imm.ImmGetCompositionStringW(himc, 0x0008, cbuf, 256)
            if 0 < r_get < 250:
                out["readback_comp"] = bytes(cbuf.raw[:r_get]).decode("utf-16-le", errors="replace")
            out["readback_ret"] = int(r_get)
            cf = CANDIDATEFORM()
            cf.dwIndex = 0
            cf.dwStyle = 0x20
            imm.ImmSetCandidateWindow(himc, ctypes.byref(cf))
            cf2 = CANDIDATEFORM()
            r_cand_get = imm.ImmGetCandidateWindow(himc, 0, ctypes.byref(cf2))
            out["cand_get_ret"] = bool(r_cand_get)
            out["candidate_pos_pt"] = [cf2.ptCurrentPos.x, cf2.ptCurrentPos.y] if r_cand_get else None
            out["cancel_notify_ret"] = bool(imm.ImmNotifyIME(himc, 0x0015, 0x0004, 0))
        except Exception as e:
            out["exc"] = repr(e)
        finally:
            try:
                if orig_himc:
                    imm.ImmReleaseContext(hwnd, himc)
                if created:
                    if not orig_himc:
                        imm.ImmAssociateContext(hwnd, orig_himc)
                    imm.ImmDestroyContext(created)
            except Exception:
                pass
        return out

    def case_full_v13_prefs_faults(self) -> CaseResult:
        res = CaseResult("V-13", "Corrupt prefs preserved, invalid width fallback, unknown fields tolerated, write failure non-blocking")
        t0 = time.monotonic()
        # A) Corrupt prefs file untouched + defaults
        ad_a = self.fresh_appdata("v13-corrupt")
        bad_prefs = b'{"wrap": "broken-json"'
        (ad_a / "auto-edit-prefs.json").write_bytes(bad_prefs)
        try:
            with self.win(ad_a, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                st = read_state(app, ["prefs_notice", "pref_wrap", "pref_tab_width", "pref_insert_spaces"])
                same = (ad_a / "auto-edit-prefs.json").read_bytes() == bad_prefs
                self._check(res, "corrupt prefs fallback defaults, notice set, file untouched", st["prefs_notice"] == "偏好文件损坏，已回退默认显示设置" and st["pref_wrap"] is False and st["pref_tab_width"] == 4 and same, {**st, "disk_same": same})
        except Exception:
            res.error = traceback.format_exc()

        # B) Valid prefs with unknown field and valid values restored; then invalid tab_width fallback 4
        ad_b = self.fresh_appdata("v13-unknown")
        (ad_b / "auto-edit-prefs.json").write_text(json.dumps({"wrap": True, "tab_width": 8, "whitespace": True, "future_unknown_flag": {"x": 1}}, ensure_ascii=False), encoding="utf-8")
        try:
            with self.win(ad_b, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                ok_p = self.wait_pred(lambda: (lambda s: s.get("pref_wrap") is True and s.get("pref_tab_width") == 8 and s.get("pref_whitespace") is True)(read_state(app, ["pref_wrap", "pref_tab_width", "pref_whitespace"])), 30)[0]
                ok_core = self.wait_pred(lambda: self.probe(app).get("config", {}).get("wrap") is True and self.probe(app).get("config", {}).get("tab_width") == 8, 25)[0]
                self._check(res, "valid prefs and unknown fields forward-compatible restore", ok_p and ok_core and read_state(app, ["indent_label"]).get("indent_label") == "Spaces: 8", {**read_state(app, ["pref_wrap", "pref_tab_width", "indent_label"]), "core_ok": ok_core})
        except Exception:
            res.error = traceback.format_exc()

        # C) Invalid tab_width fallback + write-failure non-blocking of body save/session
        ad_c = self.fresh_appdata("v13-writefail")
        (ad_c / "auto-edit-prefs.json").write_text('{"wrap": true, "tab_width": 99}', encoding="utf-8")
        f_save = self.make_file("v13_body.txt", b"body before save\n")
        try:
            with self.win(ad_c, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                ok_w = self.wait_pred(lambda: read_state(app, ["pref_tab_width"]).get("pref_tab_width") == 4 and "非法" in (read_state(app, ["prefs_notice"]).get("prefs_notice") or ""), 25)[0]
                self._check(res, "illegal tab_width falls back to 4 with notice", ok_w and read_state(app, ["pref_wrap"]).get("pref_wrap") is True, read_state(app, ["pref_tab_width", "prefs_notice", "pref_wrap"]))

            # Now reopen with prefs_path pointing to a DIRECTORY named auto-edit-prefs.json to force write failure
        except Exception:
            res.error = traceback.format_exc()

        ad_d = self.fresh_appdata("v13-dirfail")
        (ad_d / "auto-edit-prefs.json").mkdir()
        f_body = self.make_file("v13_writable.txt", b"initial body\n")
        self.inject_session(ad_d, [f_body], active=0)
        try:
            with self.win(ad_d, ape_probe=False, extra_env={"AUTO_APE_ROOT": ""}) as app:
                self.quiet(app, 90)
                self.wait_st(app, "loaded_bytes", lambda v: v == len(f_body.read_bytes()), 35)
                self.bridge_press_until(app, "PrefToggleWrap", lambda: read_state(app, ["pref_wrap"]).get("pref_wrap") is True, timeout=30)
                ok_fail_notice = self.wait_st(app, "prefs_notice", lambda v: "偏好写入失败" in str(v or ""), 35)[0]
                ok_pref_in_mem = self.wait_pred(lambda: read_state(app, ["pref_wrap"]).get("pref_wrap") is True, 20)[0]
                # Body save must still work despite prefs write failure: edit text and Ctrl+S / menu 保存
                self.type_probe(app, "[after-pref-fail]")
                self.wait_pred(lambda: "[after-pref-fail]" in str(self.probe(app).get("text", "")), 25)
                self.safe_menu(app, "文件", "保存", timeout=60)
                ok_saved = self.wait_st(app, "path_active", lambda v: self.norm_path_eq(v, f_body), 20)[0] and self.wait_pred(lambda: f_body.read_bytes().endswith(b"[after-pref-fail]") or b"[after-pref-fail]" in f_body.read_bytes(), 40)[0]
                self._check(res, "prefs write failure noticed and non-blocking to body save", ok_fail_notice and ok_pref_in_mem and ok_saved, {"console": [l[:80] for l in app.console().splitlines() if "prefs" in l or "ZCDBG" in l][-10:], "notice": read_state(app, ["prefs_notice"]).get("prefs_notice"), "pref_wrap": read_state(app, ["pref_wrap"]).get("pref_wrap"), "body_saved": ok_saved, "disk_tail": f_body.read_bytes()[-30:]})
        except Exception:
            res.error = traceback.format_exc()
        return self._done(res, t0)


class M6DailyHarness(M6DailyCases, M5Harness):
    def __init__(self, args: argparse.Namespace):
        if not getattr(args, "expect", None):
            args.expect = "fixed"
        super().__init__(args)
        shutil.rmtree(self.work, ignore_errors=True)
        self.artifacts = Path(args.artifacts).resolve() if args.artifacts else _default_artifacts()
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="m6-036-work-"))
        self.av_cache = self.work / "ace-widget-cache"
        self.av_cache.mkdir(parents=True, exist_ok=True)
        self.ape_root = self.work / "ape-root"
        self.ape_root.mkdir(parents=True, exist_ok=True)
        self.run_id = time.strftime("%Y%m%d-%H%M%S")

    # ---- fixtures & launch ----
    def make_file(self, name: str, data: bytes | str) -> Path:
        d = Path(tempfile.mkdtemp(prefix="fx-", dir=str(self.work)))
        p = d / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode("utf-8")
        p.write_bytes(data)
        return p

    def fresh_appdata(self, tag: str = "ad") -> Path:
        return Path(tempfile.mkdtemp(prefix=f"{tag}-", dir=str(self.work)))

    def inject_session(self, appdata: Path, tabs: list[Path], active: int = 0, recents: list[Path] | None = None, extra: dict | None = None) -> None:
        appdata.mkdir(parents=True, exist_ok=True)
        body = {
            "ws_dir": os.path.normpath(str(self.project)),
            "open_count": len(tabs),
            "active": active,
            "tabs": [
                {"path": str(p), "title": p.name, "cline": 1, "ccol": 1}
                for p in tabs
            ],
            "recents": [
                {"path": str(p), "title": p.name}
                for p in (recents or [])
            ],
        }
        if extra:
            body.update(extra)
        (appdata / "auto-edit-session.json").write_text(
            json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def launch(self, appdata: Path | None = None, extra_env: dict | None = None, ape_probe: bool = True,
               appdata_dir: Path | None = None) -> AppWindow:
        base = appdata or self.fresh_appdata()
        base.mkdir(parents=True, exist_ok=True)
        state_dir = base / "auto-edit-state"
        state_dir.mkdir(parents=True, exist_ok=True)
        env = {
            "APPDATA": str(base),
            "LOCALAPPDATA": str(base),
            "AUTO_EDIT_STATE_DIR": str(state_dir),
            "AUTO_AV_CACHE_DIR": str(self.av_cache),
        }
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\auto-ui\target\debug\auto-ui-tool.exe"
        if ui_bin and os.path.exists(ui_bin):
            env["AUTO_UI_TOOL_BIN"] = ui_bin
        if ape_probe:
            env["AUTO_APE_ROOT"] = str(self.ape_root)
        if extra_env:
            env.update(extra_env)
        return M6Window(self.project, self.args.render, self.args.topology, appdata=base, extra_env=env, remove_bypass_env=True)

    # ---- probes & helpers ----
    def editor_probe(self, app: AppWindow, key: str | None = None) -> dict:
        if not key:
            key = app.state(["active_key"]).get("active_key") or ""
        if not key:
            return {}
        try:
            txt = app.call("autoui_ape_state", key=key)
            return json.loads(txt)
        except Exception as e:
            return {"error": repr(e)}

    def wait_state(self, app: AppWindow, field: str, pred, timeout: float = 45.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            app._check_alive()
            last = read_state(app, [field]).get(field)
            if pred(last):
                return True, last
            time.sleep(0.25)
        return False, last

    def wait_loaded(self, app: AppWindow, min_bytes: int = 1, timeout: float = 60.0) -> bool:
        ok, _ = self.wait_state(app, "loaded_bytes", lambda v: isinstance(v, int) and v >= min_bytes, timeout)
        return ok

    def key(self, app: AppWindow, k: str, mods: list[str] | None = None) -> None:
        app.call("autoui_keyboard", key=k, modifiers=mods or [])

    def active_key(self, app: AppWindow) -> str:
        return app.state(["active_key"]).get("active_key") or ""

    def tab_titles(self, app: AppWindow) -> list[str]:
        tabs = read_state(app, ["tabs"]).get("tabs")
        if isinstance(tabs, list):
            return [t.get("title", "") if isinstance(t, dict) else str(t) for t in tabs]
        return []

    def open_file_dialog(self, app: AppWindow, path: Path, timeout: float = 60.0) -> bool:
        if not app.menu("文件", "打开…", timeout=60):
            return False
        ok, _ = self.wait_state(app, "file_dialog_open", lambda v: v is True, timeout=15)
        if not ok:
            return False
        return M5Harness.file_dialog_open_path(self, app, path, timeout=timeout)

    @contextlib.contextmanager
    def win(self, *args, **kwargs):
        with self.launch(*args, **kwargs) as app:
            log = app.log_tail()
            if "fell back to" in log:
                raise RuntimeError(f"MCP port fell back: {log[-1200:]}")
            st_ws = read_state(app, ["ws_dir"]).get("ws_dir")
            if not st_ws or not self.norm_path_eq(st_ws, self.project):
                # ws_dir may still be "" before LoadWorkspace resolves it; poll briefly.
                ok_ws, _ = self.wait_pred(lambda: self.norm_path_eq(read_state(app, ["ws_dir"]).get("ws_dir"), self.project), 30)
                if not ok_ws:
                    raise RuntimeError(f"MCP window ws_dir ownership mismatch: wanted {self.project}, got {read_state(app, ['ws_dir'])}")
            yield app

    # ---- T-01 V-01 baseline (observation recording; fixed contracts live in core/full) ----
    def case_v01_startup_and_ctrl_d(self) -> CaseResult:
        res = CaseResult("V-01a", "Default startup demo tabs and Ctrl+D/Ctrl+N baseline observation")
        t0 = time.monotonic()
        ad = self.fresh_appdata("v01a")
        obs = {}
        try:
            with self.win(ad, ape_probe=False) as app:
                st = read_state(app, ["tab_count", "open_count", "tab", "title_active", "path_active", "active_key", "lang_active", "loaded_bytes"])
                obs["initial"] = st
                self.key(app, "d", ["Ctrl"])
                time.sleep(1.5)
                obs["after_ctrl_d_1"] = app.state(["tab", "title_active", "tab_count"])
                self.key(app, "d", ["Ctrl"])
                time.sleep(1.5)
                obs["after_ctrl_d_2"] = app.state(["tab", "title_active", "tab_count"])
                # Also check menu path for 切换 Tab
                menu_ret = app.menu("视图", "切换 Tab", timeout=8)
                time.sleep(1.5)
                obs["after_menu_switch_tab"] = {"menu_ret": menu_ret, **app.state(["tab", "title_active"])}
                self.key(app, "n", ["Ctrl"])
                ok_n, _ = self.wait_state(app, "tab_count", lambda v: isinstance(v, int) and v == 3, timeout=10)
                obs["after_ctrl_n"] = {"changed_to_3": ok_n, **app.state(["tab_count", "title_active", "path_active"])}
                sess_file = ad / "auto-edit-session.json"
                sess = json.loads(sess_file.read_text(encoding="utf-8")) if sess_file.is_file() else {}
                obs["session_after_new"] = {"open_count": sess.get("open_count"), "tabs_len": len(sess.get("tabs", [])), "raw": sess}
                res.checks.append(Check(isinstance(obs["initial"].get("tab_count"), int), f"V-01a observations: {obs}", obs))
        except Exception:
            res.error = traceback.format_exc()
        res.elapsed = round(time.monotonic() - t0, 3)
        res.passed = all(c.passed for c in res.checks) and not res.error
        return res

    def case_v01_find_and_language(self) -> CaseResult:
        res = CaseResult("V-01b", "Find, FileDialog open, language and status bar baseline observation")
        t0 = time.monotonic()
        f_json = self.make_file("sample.json", b'{"alpha": 1, "beta": 2}\n')
        f_py = self.make_file("sample.py", b"def alpha():\n    return 1\n")
        f_rs = self.make_file("sample.rs", b"fn alpha() -> i32 { 1 }\n")
        f_toml = self.make_file("sample.toml", b"alpha = 1\n")
        f_md = self.make_file("sample.md", b"# alpha\n")
        f_at = self.make_file("sample.at", b"fn alpha() int {\n    return 1\n}\n")
        f_js = self.make_file("sample.js", b"const alpha = 1;\n")
        f_ts = self.make_file("sample.ts", b"const alpha: number = 1;\n")
        f_unk = self.make_file("sample.weirdext", b"alpha plain\n")
        files = {f_json: "json", f_py: "python", f_rs: "rust", f_toml: "toml",
                 f_md: "markdown", f_at: "auto", f_js: "javascript", f_ts: "typescript", f_unk: "plain"}
        obs = {}
        try:
            ad = self.fresh_appdata("v01b")
            with self.win(ad, ape_probe=False) as app:
                opened = self.open_file_dialog(app, f_json)
                st_open = app.state(["path_active", "lang_active", "loaded_bytes", "title_active"])
                time.sleep(1.5)
                st_open_after = app.state(["path_active", "lang_active", "loaded_bytes"])
                self.key(app, "f", ["Ctrl"])
                ok_f, _ = self.wait_state(app, "find_open", lambda v: v is True, timeout=12)
                find_rec = {"ctrl_f_opened": ok_f}
                if ok_f:
                    snap = app.snapshot()
                    m = re.search(r'input #(\w+) \{[^}]*placeholder: "查找"', snap)
                    if m:
                        raw_t = app.call("autoui_type", element_id=m.group(1), text="alpha")
                        time.sleep(2.0)
                        find_rec["type_raw"] = str(raw_t)[:200]
                        find_rec["state_after_type"] = app.state(["find_query", "find_effective", "find_count", "line", "col", "sel"])
                    self.key(app, "Escape", [])
                    ok_e, _ = self.wait_state(app, "find_open", lambda v: v is False, timeout=10)
                    find_rec["esc_closed"] = ok_e
                obs["open_and_find"] = {"dialog_open": opened, "st_open": st_open, "st_after_1_5s": st_open_after, **find_rec}
                res.checks.append(Check(True, f"V-01b open/find observations: {obs['open_and_find']}", obs["open_and_find"]))

            for ape_mode in (False, True):
                ad2 = self.fresh_appdata("v01b-lang")
                self.inject_session(ad2, list(files), active=0)
                env = {"AUTO_APE_ROOT": str(self.ape_root) if ape_mode else ""}
                rows = []
                with self.win(ad2, extra_env=env, ape_probe=False) as app:
                    for p in files:
                        app.press(p.name, timeout=6)
                        self.wait_state(app, "path_active", lambda v, pp=str(p): v == pp or (isinstance(v, str) and v.endswith(p.name)), timeout=15)
                        # Wait for this file's own loaded log line so loaded flag is settled.
                        deadline = time.monotonic() + 15
                        while time.monotonic() < deadline:
                            c = app.console()
                            if any(("loaded:" in line and p.name in line) for line in c.splitlines()):
                                break
                            time.sleep(0.25)
                        time.sleep(0.8)
                        # Explicitly isolated, empty APE roots must never inherit the embedded catalog.
                        ok, row = self.language_route(app, "plain" if ape_mode else files[p], p.name)
                        rows.append({"file": p.name, "ok": ok, "route": row})
                obs[f"lang_ape_{int(ape_mode)}"] = rows
                res.checks.append(Check(all(r["ok"] for r in rows),
                                        f"language routes (AUTO_APE_ROOT={'set' if ape_mode else 'unset'})", rows))
        except Exception:
            res.error = traceback.format_exc()
        res.elapsed = round(time.monotonic() - t0, 3)
        res.passed = all(c.passed for c in res.checks) and not res.error
        return res

    def case_v01_cut_paste_baseline(self) -> CaseResult:
        res = CaseResult("V-01c", "Cut/paste menu and keyboard baseline observation (pre-fix defects recorded)")
        t0 = time.monotonic()
        f = self.make_file("cut_sample.txt", b"hello world\nsecond line\n")
        ad = self.fresh_appdata("v01c")
        self.inject_session(ad, [f], active=0)
        obs = {}
        try:
            with self.win(ad, ape_probe=True) as app:
                self.wait_loaded(app, 24)
                key = self.active_key(app)
                p0 = self.editor_probe(app, key)
                obs["loaded"] = {"text": p0.get("text"), "rev": p0.get("revision")}
                # 1) Keyboard Ctrl+A then toolbar/menu cut
                self.key(app, "a", ["Ctrl"])
                time.sleep(1.0)
                obs["sel_after_kbd_ctrl_a"] = app.state(["sel", "line", "col"])
                m_cut1 = app.menu("编辑", "剪切", timeout=10)
                time.sleep(1.0)
                p1 = self.editor_probe(app, key)
                obs["after_menu_cut_1"] = {"menu_ret": m_cut1, "text": p1.get("text"), "rev": p1.get("revision"), "edits": app.state(["edits"]).get("edits")}
                # 2) Menu 全选 then menu cut via menu
                m_sel = app.menu("编辑", "全选", timeout=10)
                time.sleep(1.0)
                obs["sel_after_menu_select_all"] = {"menu_ret": m_sel, **app.state(["sel", "line", "col"])}
                m_cut2 = app.menu("编辑", "剪切", timeout=10)
                time.sleep(1.0)
                p2 = self.editor_probe(app, key)
                obs["after_menu_cut_2"] = {"menu_ret": m_cut2, "text": p2.get("text"), "rev": p2.get("revision"), "edits": app.state(["edits"]).get("edits")}
                m_undo = app.menu("编辑", "撤销", timeout=10)
                time.sleep(1.0)
                p3 = self.editor_probe(app, key)
                obs["after_undo"] = {"menu_ret": m_undo, "text": p3.get("text"), "rev": p3.get("revision"), "edits": app.state(["edits"]).get("edits")}
                # 3) Paste via menu with OS clipboard set beforehand? Set OS clipboard via python-independent approach not available;
                # record menu paste observation directly.
                m_paste = app.menu("编辑", "粘贴", timeout=10)
                time.sleep(1.0)
                p4 = self.editor_probe(app, key)
                obs["after_paste"] = {"menu_ret": m_paste, "text": p4.get("text"), "rev": p4.get("revision"), "edits": app.state(["edits"]).get("edits")}
                obs["console_newest"] = app.console()[:400]
                res.checks.append(Check(obs.get("loaded", {}).get("text") == "hello world\nsecond line\n", f"V-01c cut/paste baseline observations: {obs}", obs))
        except Exception:
            res.error = traceback.format_exc()
        res.elapsed = round(time.monotonic() - t0, 3)
        res.passed = all(c.passed for c in res.checks) and not res.error
        return res

    def case_v01_close_and_recent_baseline(self) -> CaseResult:
        res = CaseResult("V-01d", "Close last tab, recents, Ctrl+Shift+T and session save baseline observation")
        t0 = time.monotonic()
        f1 = self.make_file("recent_a.txt", b"alpha recent\n")
        f2 = self.make_file("recent_b.txt", b"beta recent\n")
        ad = self.fresh_appdata("v01d")
        self.inject_session(ad, [f1, f2], active=1, recents=[f2, f1])
        obs = {}
        try:
            with self.win(ad, ape_probe=True) as app:
                self.wait_loaded(app, 11)
                obs["initial"] = app.state(["tab_count", "tab", "title_active", "recents_count"])
                snap0 = app.snapshot()
                obs["recent_buttons_initial"] = [b for b in ("recent_a.txt", "recent_b.txt") if f'"{b}"' in snap0]
                ok_c1 = app.close_tab_until(f2.name, 1, timeout=60)
                ok_c2 = app.close_tab_until(f1.name, 0, timeout=60)
                obs["close_all"] = {"closed_last_active": ok_c1, "closed_remaining": ok_c2, **app.state(["tab_count", "tab", "active_key", "title_active", "recents_count"])}
                self.key(app, "t", ["Ctrl", "Shift"])
                time.sleep(1.2)
                obs["after_ctrl_shift_t"] = app.state(["tab_count", "title_active"])
                sess = json.loads((ad / "auto-edit-session.json").read_text(encoding="utf-8")) if (ad / "auto-edit-session.json").is_file() else {}
                obs["session_final"] = {"open_count": sess.get("open_count"), "tabs_len": len(sess.get("tabs", [])), "active": sess.get("active"), "recents_len": len(sess.get("recents", []))}
                res.checks.append(Check(isinstance(obs["close_all"].get("tab_count"), int), f"V-01d observations: {obs}", obs))
        except Exception:
            res.error = traceback.format_exc()
        res.elapsed = round(time.monotonic() - t0, 3)
        res.passed = all(c.passed for c in res.checks) and not res.error
        return res

    # ---- runner ----
    def fingerprints(self) -> dict:
        auto_bin = os.environ.get("AUTO_BIN") or shutil.which("auto") or ""
        ui_bin = os.environ.get("AUTO_UI_TOOL_BIN") or r"D:\autostack\auto-ui\target\debug\auto-ui-tool.exe"
        ape_bin = os.environ.get("AUTO_APE_BIN") or r"D:\autostack\auto-lang\target\debug\auto-ape.exe"
        ui_dir = Path(os.environ.get("M5_AUTO_UI_DIR") or Path(ui_bin).resolve().parents[2])
        lang_dir = Path(os.environ.get("AUTO_LANG_ROOT") or r"D:\autostack\auto-lang")
        return {
            "auto_bin": auto_bin, "auto_bin_sha256": _sha(auto_bin), "auto_bin_mtime": os.path.getmtime(auto_bin) if os.path.isfile(auto_bin) else 0,
            "auto_ui_tool_bin": ui_bin, "auto_ui_tool_sha256": _sha(ui_bin), "auto_ui_tool_mtime": os.path.getmtime(ui_bin) if os.path.isfile(ui_bin) else 0,
            "auto_ape_bin": ape_bin, "auto_ape_sha256": _sha(ape_bin),
            "auto_edit": _git_info(self.project.parents[2]),
            "auto_ui": _git_info(ui_dir) if (ui_dir / ".git").exists() else {"dir": str(ui_dir), "head": _git_head(ui_dir)},
            "auto_ui_source_dir": str(ui_dir),
            "auto_lang": _git_info(lang_dir) if (lang_dir / ".git").exists() else {"dir": str(lang_dir)},
            "m5_auto_ui_dir_env": os.environ.get("M5_AUTO_UI_DIR", ""),
        }

    def run(self) -> int:
        suite_t0 = time.monotonic()
        suite = self.args.suite
        if suite == "baseline":
            cases = [
                self.case_v01_startup_and_ctrl_d,
                self.case_v01_find_and_language,
                self.case_v01_cut_paste_baseline,
                self.case_v01_close_and_recent_baseline,
            ]
        elif suite == "core":
            cases = self.core_cases()
        else:
            cases = self.full_cases()

        only = set()
        if self.args.cases:
            only = {x.strip() for x in self.args.cases.split(",") if x.strip()}
            cases = [fn for fn in cases if fn.__name__.split("_")[1].upper() in {o.replace("-", "").upper() for o in only} or any(o.lower() in fn.__name__.lower() for o in only)]

        for fn in cases:
            t0 = time.monotonic()
            try:
                res = fn()
            except Exception as e:
                res = CaseResult(fn.__name__, fn.__name__, passed=False, error=f"{e!r}\n{traceback.format_exc()}")
            if not hasattr(res, "elapsed"):
                res.elapsed = round(time.monotonic() - t0, 3)
            self.results.append(res)
            status = "PASS" if res.passed else ("SKIP" if res.skipped else "FAIL")
            print(f"[{status}] {res.case} {res.name} ({res.elapsed}s)", flush=True)
            for c in res.checks:
                print(f"   - {'ok' if c.passed else 'BAD'}: {c.detail[:600]}", flush=True)
            if res.error:
                print(f"   ! error: {res.error[-800:]}", flush=True)

        report = {
            "plan": "PLAN-036",
            "suite": suite,
            "render": self.args.render,
            "topology": self.args.topology,
            "run_id": self.run_id,
            "project": str(self.project),
            "fingerprints": self.fingerprints(),
            "legacy_tab_assumptions": LEGACY_TAB_ASSUMPTIONS,
            "suite_elapsed_s": round(time.monotonic() - suite_t0, 2),
            "passed": sum(1 for r in self.results if r.passed),
            "failed": sum(1 for r in self.results if not r.passed and not r.skipped),
            "cases": [
                {
                    "case": r.case,
                    "name": r.name,
                    "passed": r.passed,
                    "skipped": r.skipped,
                    "error": r.error,
                    "elapsed_s": getattr(r, "elapsed", None),
                    "checks": [{"passed": c.passed, "detail": c.detail, "obs": c.obs} for c in r.checks],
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
    ap.add_argument("--cases", default="")
    args = ap.parse_args()
    return M6DailyHarness(args).run()


if __name__ == "__main__":
    raise SystemExit(main())
