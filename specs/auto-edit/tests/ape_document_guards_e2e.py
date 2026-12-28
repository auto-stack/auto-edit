#!/usr/bin/env python3
"""PLAN-039 V-04/V-05 native window probes. Run each case in a fresh profile.

python -B ape_document_guards_e2e.py --binary <prepared auto-edit> --case auto --artifacts <new dir>
The Auto edit/fold and threshold crossing use XTest on an isolated Linux display.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import time

from ape_language_packs_e2e import (
    FIELDS, LSP, cases, check, check_pixels, display_server, launch,
    poll, read_state, screenshot, sha256, verify_frame, write_report,
)
from desktop_mcp import find_button_by_text

APG = 512 * 1024
BIG = 50 * 1024 * 1024
SIZES = {f"{name}{delta:+}": n + delta for name, n in [("512KiB", APG), ("50MiB", BIG)]
         for delta in [-1, 0, 1]}
NAMES = {"auto": "calc.at", "markdown": "guide.md", "html": "hello.html", "manual": "hello.py"}
STATE = FIELDS + ["line", "col", "edits", "lang_panel", "lang_rev", "loaded_bytes", "load_key",
                  "readonly_active", "editor_locked"]


def make_file(path, size):
    # Bounded ASCII lines keep the viewport under the syntax/v2 transport limits
    # on either side of the exact document byte thresholds.
    header = b'# Guard\ndef greet(name):\n    return "Welcome!"\n'
    line = b"# " + b"x" * 253 + b"\n"
    block = line * 4096
    with path.open("wb") as stream:
        stream.write(header)
        blocks, tail = divmod(size - len(header), len(block))
        for _ in range(blocks):
            stream.write(block)
        stream.write(block[:tail])
    check(path.stat().st_size == size, "fixture length")


class Probe:
    def __init__(self, out, path, display, window, proc, report, started, seconds):
        self.out, self.path, self.display = out, path, display
        self.win, self.proc, self.report = window, proc, report
        self.started, self.deadline = started, started + seconds
        self.actions = report["operations"]

    def read(self):
        state = read_state(self.win, STATE)
        self.report["last_state"] = state
        if not state.get("active_key") or state.get("load_key"):
            return
        if os.path.normcase(os.path.normpath(state.get("path_active", ""))) != os.path.normcase(str(self.path)):
            return
        data = json.loads(self.win.call("autoui_editor_state", code_editor_key=state["active_key"]))
        self.report["last_editor"] = data
        if not data.get("document"):
            raise AssertionError("prepare a binary with document paging and fold observation")
        return state, data["paint"], data["document"]

    def wait(self, label, size, source, predicate=lambda s, p, d: True):
        def match():
            result = self.read()
            if not result:
                return
            state, paint, doc = result
            if (doc["bytes"] != size or paint["source"] != source or state["lang_source"] != source
                    or state["lang_active"] != paint["lang"] or not predicate(*result)):
                return
            if source == "plain":
                if paint["lang"] != "plain" or state["lang_plugin_id"] or paint["token_count"]:
                    return
            elif (not paint.get("painted_runs") or not paint.get("token_count")
                  or paint["plugin_id"] != state["lang_plugin_id"]
                  or paint["generation"] != state["lang_generation"]):
                return
            return result

        state, paint, doc = poll(self.proc, self.deadline, match, label)
        check(state["lsp_phase"] == "off" and not state["lsp_pid"], "external service started")
        check(state["big_active"] == (size >= BIG), "50 MiB guard")
        check(doc["paged"] == (size > BIG), "native page storage threshold")
        if source == "syntax_v2":
            check(not paint["incremental"] and not paint["diagnostics"], "unexpected CST output")
            check(paint["start_line"] == 0 and 0 < paint["end_line"] < 256, "unbounded viewport")
        item = dict(state=state, paint=paint, document=doc, seconds=time.monotonic() - self.started)
        self.report["frames"][label] = item
        # The state probe reports a draw before the compositor presents the
        # corresponding pixels. Recheck the original revision after capture.
        attempts = 0
        stop = min(self.deadline, time.monotonic() + 1.5)
        while True:
            attempts += 1
            item["captures"] = attempts
            try:
                self.capture(label, item)
                break
            except AssertionError:
                if self.proc.poll() is not None or time.monotonic() >= stop:
                    raise
                time.sleep(0.055)
        after = self.read()
        check(after and after[0]["active_key"] == state["active_key"]
              and after[2]["bytes"] == doc["bytes"]
              and all(after[1].get(k) == paint.get(k) for k in ("revision", "source", "generation")),
              "document changed across pixel capture")
        return paint

    def capture(self, label, item):
        frame = screenshot(self.display, self.proc)
        frame.save(self.out / (label + ".png"), compress_level=2)
        check_pixels(frame, "", item.setdefault("pixels", {}))
        if self.path.name == "hello.py":
            # A plain frame must fail the same color check even with the original
            # revision and positive syntax metadata available from "loaded".
            if label == "manual-plain":
                try:
                    check_pixels(frame, "hello.py", item["pixels"])
                except AssertionError as exc:
                    check("lost its syntax color" in str(exc), f"wrong negative control: {exc}")
                    item["rejected_as_python"] = str(exc)
                else:
                    raise AssertionError("plain text still paints Python syntax")
            else:
                check_pixels(frame, "hello.py", item["pixels"])
        if label in {"broken", "fixed"}:
            region = frame.crop((266, 81, 282, 86))
            ink = sum(r > g + 50 and r > b + 50 for r, g, b in region.getdata())
            item["pixels"]["underline"] = ink
            check(ink >= 8 if label == "broken" else ink == 0, "syntax underline mismatch")

    def click(self, label):
        button = poll(self.proc, self.deadline,
                      lambda: find_button_by_text(self.win.call("autoui_snapshot"), label), label)
        self.actions.append(["click", label, button])
        self.win.call("autoui_action", element_id=button, action="press", io_timeout=5)

    def input(self, x=None, y=None, key=None, modifier=None):
        from Xlib import X, XK, display
        from Xlib.ext.xtest import fake_input
        d = display.Display(self.display)
        try:
            target = next(w for w in d.screen().root.query_tree().children if w.get_geometry().width > 500)
            d.set_input_focus(target, X.RevertToParent, X.CurrentTime)
            if x is not None:
                self.actions.append(["click", x, y])
                fake_input(d, X.MotionNotify, x=x, y=y)
                d.sync()
                fake_input(d, X.ButtonPress, 1)
                fake_input(d, X.ButtonRelease, 1)
            if key is not None:
                self.actions.append(["key", modifier, key])
                code = d.keysym_to_keycode(XK.string_to_keysym(key))
                if modifier:
                    mod = d.keysym_to_keycode(XK.string_to_keysym(modifier))
                    fake_input(d, X.KeyPress, mod)
                fake_input(d, X.KeyPress, code)
                fake_input(d, X.KeyRelease, code)
                if modifier:
                    fake_input(d, X.KeyRelease, mod)
            d.sync()
        finally:
            d.close()

    def measure(self, case, size):
        source = "plain" if size >= BIG else "syntax_v2" if size > APG else "apg_cst"
        first = self.wait("loaded", size, source)
        check(not first.get("diagnostics"), "valid sample reported errors")
        if case == "manual":
            self.click("选择语言")
            self.click("纯文本")
            self.wait("manual-plain", size, "plain")
            self.click("选择语言")
            self.click("自动识别")
            restored = self.wait("restored", size, source)
            check(first["tokens"] == restored["tokens"], "automatic highlighting not restored")
            check(first["revision"] == restored["revision"], "selection changed text")
        elif case == "auto":
            check(first["fold_count"] == 1, "expected a single Auto function")
            self.input(258, 75)
            self.wait("folded", size, source, lambda s, p, d: d["fold_hidden"] == 2)
            self.input(258, 75)
            self.wait("expanded", size, source, lambda s, p, d: d["fold_hidden"] == 0)
            self.input(269, 75)
            self.input(key="bracketright", modifier="Shift_L")
            broken = self.wait("broken", size + 1, source, lambda s, p, d: p["diagnostics"])
            check(broken["revision"] > first["revision"] and broken["incremental"], "expected a fresh edit")
            problem = broken["diagnostics"][0]
            check(problem["start"] == 0 and problem["end"] == 1 and problem["severity"] == "error",
                  "diagnostic should cover the inserted brace")
            self.input(key="z", modifier="Control_L")
            fixed = self.wait("fixed", size, source, lambda s, p, d: not p["diagnostics"])
            check(fixed["revision"] > broken["revision"] and fixed["incremental"], "repair revision")
            check(first["tokens"] == fixed["tokens"] and fixed["fold_count"] == 1, "repair differs")
        elif size == APG:
            self.input(312, 75)
            self.input(key="x")
            self.wait("exceeded", size + 1, "syntax_v2")
            self.input(key="BackSpace")
            recovered = self.wait("recovered", size, source)
            check(first["tokens"] == recovered["tokens"], "threshold recovery")
        elif size > BIG:
            self.click("选择语言")
            self.click("Auto")
            self.wait("guarded", size, "plain", lambda s, p, d: s["lang_panel"] == "")


def main():
    started = time.monotonic()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", type=Path, required=True)
    cli.add_argument("--case", choices=[*NAMES, *SIZES], required=True)
    cli.add_argument("--artifacts", type=Path, required=True)
    cli.add_argument("--timeout", type=float, default=24)
    args = cli.parse_args()
    args.binary = args.binary.resolve(strict=True)
    args.open = "startup"
    out = args.artifacts.absolute()
    workspace = out / "project"
    out.mkdir(parents=True, exist_ok=False)
    workspace.mkdir()
    report = dict(case=args.case, platform=platform.platform(), binary_sha256=sha256(args.binary),
                  script_sha256=sha256(Path(__file__)),
                  frames={}, operations=[], ok=False)
    sample = workspace / NAMES.get(args.case, "guard.py")
    if args.case in SIZES:
        make_file(sample, SIZES[args.case])
    else:
        expected = next(row for row in cases() if row["file"] == sample.name)
        if args.case == "html":
            expected["text"] = ("<!DOCTYPE html>\n<html>\n<style>body { color: #223344; }</style>\n"
                                "<script>const amount = 42;</script>\n</html>\n")
        sample.write_bytes(expected["text"].encode())
    report.update(bytes=sample.stat().st_size, input_sha256=sha256(sample))
    try:
        with display_server() as disp, launch(args, out, sample, disp, report) as (win, proc):
            probe = Probe(out, sample, disp, win, proc, report, started, args.timeout)
            try:
                if args.case in {"html", "markdown"}:
                    report["pixels"] = {}
                    verify_frame(win, proc, disp, sample, expected, probe.deadline, out, report, False)
                    report["paint_seconds"] = time.monotonic() - started
                    catalog = next((out / "home").rglob("hosts/autoedit/catalog.json"))
                    report["installed"] = sorted(json.loads(catalog.read_bytes())["plugins"])
                    check(report["installed"] == [expected["plugin_id"]], "installed unrelated parsers")
                    if args.case == "html":
                        raw = sample.read_bytes()
                        tokens = {(raw[t["start"]:t["end"]], t["category"]) for t in report["paint"]["tokens"]}
                        for pair in [(b"#223344", "constant"), (b"const", "keyword"), (b"42", "number")]:
                            check(pair in tokens, f"missing HTML injection: {pair}")
                else:
                    probe.measure(args.case, report["bytes"])
            except Exception:
                if proc.poll() is None:
                    screenshot(disp, proc).save(out / "failure.png", compress_level=2)
                raise
        check("error" not in report["processes"], "process monitoring unavailable")
        for child in report["processes"].values():
            check(not LSP.search(" ".join(child.get("argv", []))), "unexpected LSP")
        check(sha256(sample) == report["input_sha256"], "unexpected disk change")
        report["ok"] = True
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    report["seconds"] = time.monotonic() - started
    report["functional"] = report["ok"]
    if report["seconds"] > 10:
        report.update(ok=False, over_budget=True)
        report.setdefault("error", "Exceeded 10s case budget")
    write_report(out, report)
    print(f"{args.case} {report['seconds']:.6f}s {report.get('error','PASS')}")
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
