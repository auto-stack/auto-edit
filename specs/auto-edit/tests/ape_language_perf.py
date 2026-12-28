#!/usr/bin/env python3
"""PLAN-039 V-10. Linux XTest measurements on one unpacked native process.

Use --case empty|plain|python|c|rust with --binary and a new --artifacts path.
Default workload follows PLAN-037's per-run counts. Each result is a single
run. A monitor read of the matching rendered revision is an upper bound on
paint latency, not a display-compositor timestamp or a paired regression test.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import platform
from threading import Event, Thread
import time

import psutil
from Xlib import X, XK, display
from Xlib.ext.xtest import fake_input

from ape_language_packs_e2e import (
    FIELDS, LSP, cases, check, display_server, launch, read_state, screenshot, sha256, write_report,
)

FILES = {"plain": "README", "python": "hello.py", "c": "sum.c", "rust": "greet.rs"}
STATE = FIELDS + ["tab_count", "loaded_bytes", "load_key", "line", "col", "edits", "editor_locked"]
clock = time.monotonic


def prepare(path, case):
    template = next(item for item in cases() if item["file"] == path.name)
    comment = {"python": "# ", "c": "// ", "rust": "// "}.get(case, "  ")
    content = (comment + "edit here\n" + template["text"]).encode()
    # Numbered lines make changes observable even between otherwise identical viewports.
    content += b"".join((comment + f"row {n:04d} " + "a" * 65 + "\n").encode() for n in range(1500))
    check(len(content) >= 100 * 1024, "undersized document")
    path.write_bytes(content)
    return content, template


def summary(values):
    data = sorted(values)
    if not data:
        return {"count": 0}
    stats = {"count": len(data), "p50_ms": data[math.ceil(len(data) * 0.5) - 1], "max_ms": max(data)}
    if len(data) >= 20:
        stats["p95_ms"] = data[math.ceil(len(data) * 0.95) - 1]
    return stats


@contextmanager
def monitor(proc, report, start):
    stop = Event()
    root = psutil.Process(proc.pid)
    samples = report["memory"] = []

    def record():
        while not stop.is_set():
            try:
                members = [root, *root.children(recursive=True)]
                by_pid = {}
                for process in members:
                    try:
                        info = process.memory_full_info()
                        by_pid[process.pid] = {"rss": info.rss, "uss": info.uss}
                    except psutil.NoSuchProcess:
                        pass
                samples.append(dict(at=clock() - start, by_pid=by_pid,
                                    rss=sum(p["rss"] for p in by_pid.values()),
                                    uss=sum(p["uss"] for p in by_pid.values())))
            except psutil.NoSuchProcess:
                break
            except psutil.AccessDenied:
                report["monitor_error"] = "process memory unavailable"
                break
            stop.wait(0.10)

    sampler = Thread(target=record)
    sampler.start()
    try:
        yield root
    finally:
        stop.set()
        sampler.join()
        report["peak_rss_mib"] = max((v["rss"] for v in samples), default=0) / 1048576
        report["peak_private_mib"] = max((v["uss"] for v in samples), default=0) / 1048576


class WindowProbe:
    def __init__(self, out, disp, win, proc, report, start):
        self.out, self.disp, self.win, self.proc = out, disp, win, proc
        self.info, self.start = report, start
        self.x = display.Display(disp)

    def until(self, task, label, seconds=6):
        deadline = clock() + seconds
        last = None
        while clock() < deadline:
            check(self.proc.poll() is None, f"exited waiting for {label}")
            try:
                value = task()
                if value:
                    return value
            except (OSError, RuntimeError, ValueError) as exc:
                last = str(exc)
            time.sleep(0.005)
        raise AssertionError(f"timeout: {label}, last error {last}")

    def state(self):
        return read_state(self.win, STATE)

    def editor(self):
        return json.loads(self.win.call("autoui_editor_state", code_editor_key=self.key, io_timeout=2))

    def shot(self, name):
        screenshot(self.disp, self.proc).save(self.out / f"{name}.png", compress_level=1)

    def keypress(self, key, ctrl=False):
        code = self.x.keysym_to_keycode(XK.string_to_keysym(key))
        control = self.x.keysym_to_keycode(XK.string_to_keysym("Control_L"))
        if ctrl:
            fake_input(self.x, X.KeyPress, control)
        fake_input(self.x, X.KeyPress, code)
        fake_input(self.x, X.KeyRelease, code)
        if ctrl:
            fake_input(self.x, X.KeyRelease, control)
        self.x.flush()

    def ready(self, path, expected, length):
        def visible():
            for child in self.x.screen().root.query_tree().children:
                if child.get_geometry().width >= 600 and child.get_attributes().map_state == X.IsViewable:
                    return child
        self.client = self.until(visible, "native client", 30)
        self.info["window_s"] = clock() - self.start
        self.x.set_input_focus(self.client, X.RevertToParent, X.CurrentTime)
        self.x.sync()
        self.source = "plain" if expected is None or expected["lang"] == "plain" else "apg_cst"

        def loaded():
            state = self.state()
            if not state.get("active_key") or state.get("load_key") or state["editor_locked"]:
                return
            self.info.setdefault("workspace_s", clock() - self.start)
            if expected and (state.get("path_active") != str(path) or state["loaded_bytes"] != length):
                return
            if state.get("lang_source") != self.source:
                return
            self.key = state["active_key"]
            data = self.editor()
            paint = data["paint"]
            if data["document"]["bytes"] != length or paint["source"] != self.source:
                return
            if expected and (paint["lang"] != expected["tag"] or paint.get("plugin_id") != expected["plugin_id"]):
                return
            if self.source == "apg_cst" and not paint.get("painted_runs"):
                return
            self.info["ready_state"] = state
            self.info["ready_paint"] = paint
            return data

        data = self.until(loaded, "active document", 30)
        self.info["bound_s"] = clock() - self.start

        def painted():
            frame = screenshot(self.disp, self.proc)
            # X maps the client before the first Iced frame appears.
            if frame.crop((0, 0, 250, 31)).getextrema()[0][1] < 100:
                return
            if expected and frame.crop((278, 66, 465, 106)).getextrema()[1][1] < 100:
                return
            return frame
        frame = self.until(painted, "visible menubar and editor")
        self.info["ready_s"] = clock() - self.start
        self.info["ready_rss_mib"] = psutil.Process(self.proc.pid).memory_info().rss / 1048576
        frame.save(self.out / "ready.png", compress_level=1)
        return data["paint"]["revision"]

    def edit(self, revision, length, count):
        # Keep the entire insertion inside a valid comment on line 1.
        fake_input(self.x, X.MotionNotify, x=315, y=75)
        self.x.sync()
        fake_input(self.x, X.ButtonPress, 1)
        fake_input(self.x, X.ButtonRelease, 1)
        self.x.sync()
        sent = ("xyzw" * (count // 4 + 1))[:count]
        self.info["sent"] = sent
        samples = self.info["edits"] = []
        self.info["latency_metric"] = "XTest to matching rendered APG revision" if self.source == "apg_cst" else "XTest to plain commit"
        for i, key in enumerate(sent, 1):
            sample = {"index": i, "char": key}
            samples.append(sample)
            begin = clock()
            self.keypress(key)

            def edited():
                data = self.editor()
                paint = data["paint"]
                if paint["revision"] <= revision or data["document"]["bytes"] != length + i:
                    return
                sample.setdefault("commit_seen_ms", (clock() - begin) * 1000)
                if paint["source"] == self.source and (self.source == "plain" or paint.get("painted_runs")):
                    return paint
            paint = self.until(edited, f"keypress {i}")
            sample.update(observed_ms=(clock() - begin) * 1000, revision=paint["revision"],
                          incremental=paint.get("incremental"))
            check(paint["revision"] == revision + 1, f"skipped revision after {i}")
            revision = paint["revision"]
        self.info["input"] = summary([s["observed_ms"] for s in samples])
        self.info["commit_seen"] = summary([s["commit_seen_ms"] for s in samples])
        if length:
            self.shot("edited")
        else:
            def visible_first_key():
                image = screenshot(self.disp, self.proc)
                # Ignore the caret and verify ink on the first empty line.
                if image.crop((270, 69, 276, 82)).getextrema()[1][1] > 120:
                    return image
            frame = self.until(visible_first_key, "first character visible")
            self.info["first_key_visible_ms"] = (clock() - begin) * 1000
            frame.save(self.out / "edited.png", compress_level=1)
        return sent

    def scroll(self, seconds):
        fake_input(self.x, X.MotionNotify, x=520, y=300)
        self.x.sync()
        for direction, button in [("down", 5), ("up", 4)]:
            start = clock()
            frames = []
            result = self.info[direction] = {"frames": frames}
            while clock() - start < seconds:
                fake_input(self.x, X.ButtonPress, button)
                fake_input(self.x, X.ButtonRelease, button)
                self.x.flush()
                time.sleep(0.045)
                paint = self.editor()["paint"]
                image = self.client.get_image(225, 65, 365, 170, X.ZPixmap, 0xffffffff)
                frames.append(dict(at=clock() - start, first=paint.get("start_line"), last=paint.get("end_line"),
                                   hash=hashlib.sha256(image.data).hexdigest()))
            result["elapsed_s"] = clock() - start
            result["distinct_images"] = len({f["hash"] for f in frames})
            changes = [b["at"] for a, b in zip(frames, frames[1:]) if a["hash"] != b["hash"]]
            result["changed_observation_gaps"] = summary([(b-a) * 1000 for a, b in zip(changes, changes[1:])])
            check(result["distinct_images"] > 2, "static scroll")
            self.shot(direction)
            if self.source == "apg_cst":
                ranges = [f["first"] for f in frames if f["first"] is not None]
                check(ranges and ((ranges[-1] > ranges[0]) if button == 5 else (ranges[-1] < ranges[0])),
                      "viewport did not move in the requested direction")

    def save_close(self, path, before, sent):
        start = clock()
        self.keypress("s", ctrl=True)
        self.until(lambda: path.stat().st_size == len(before) + len(sent), "saved file")
        actual = path.read_bytes()
        offset = actual.find(sent.encode())
        check(offset >= 0 and actual[:offset] + actual[offset + len(sent):] == before, "unexpected saved bytes")
        self.info.update(save_s=clock() - start, insertion_offset=offset, saved_sha256=sha256(path))
        self.shot("saved")
        start = clock()
        self.keypress("w", ctrl=True)

        def tab_closed():
            state = self.state()
            if state.get("tab_count") == 0 and state.get("active_key") == "":
                return state

        self.info["after_close_state"] = self.until(tab_closed, "closed tab")
        self.info["close_s"] = clock() - start

        def released():
            try:
                retained = self.editor()
                self.info["after_close"] = retained
            except RuntimeError as exc:
                self.info.setdefault("closed_key_checks", []).append(
                    {"at_s": clock() - start, "key": self.key, "reply": str(exc)})
                return str(exc) in {"Error: CodeEditor key not found", "Error: CodeEditor closed"}
            return False

        self.shot("closed")
        try:
            self.info["editor_released"] = bool(self.until(released, "released editor key", 2))
        except AssertionError:
            self.info["editor_released"] = False
        if self.info["editor_released"]:
            self.info["first_unavailable_s"] = clock() - start
            # Exercise a second observation after the closing view has had
            # time to redraw. A single lookup can race its last mounted frame.
            time.sleep(0.25)
            self.info["editor_released"] = bool(tab_closed() and released())
        retained = self.info.get("after_close", {})
        paint = retained.get("paint", {})
        # The old Iced view may register a new empty core before unmounting.
        # Distinguish the released document from the lifetime of its view key.
        self.info["body_released"] = self.info["editor_released"] or (
            retained.get("document", {}).get("bytes") == 0 and paint.get("revision") == 0
            and paint.get("token_count") == 0)
        self.info["parser_released"] = self.info["editor_released"] or (
            paint.get("source") == "plain" and not paint.get("plugin_id"))
        self.info["reclaim_s"] = clock() - start
        self.info["closed_rss_mib"] = psutil.Process(self.proc.pid).memory_info().rss / 1048576


def main():
    started = clock()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", type=Path, required=True)
    cli.add_argument("--case", choices=["empty", *FILES], required=True)
    cli.add_argument("--artifacts", type=Path, required=True)
    cli.add_argument("--samples", type=int, default=200)
    cli.add_argument("--seconds", type=float, default=5)
    args = cli.parse_args()
    check(args.samples >= 20 and args.seconds >= 1, "need >=20 inputs and >=1s of scrolling")
    args.open = "workspace" if args.case == "empty" else "startup"
    args.binary = args.binary.resolve(strict=True)
    out = args.artifacts.absolute()
    out.mkdir(parents=True)
    workspace = out / "project"
    workspace.mkdir()
    sample = workspace / FILES.get(args.case, "untitled")
    payload, expected = (b"", None) if args.case == "empty" else prepare(sample, args.case)
    report = dict(case=args.case, bytes=len(payload), binary_sha256=sha256(args.binary),
                  script_sha256=sha256(Path(__file__)), platform=platform.platform(),
                  samples=args.samples, scroll_seconds=args.seconds, ok=False,
                  iced_backend=os.environ.get("ICED_BACKEND", "default"))
    try:
        with display_server() as disp:
            launch_time = clock()
            with launch(args, out, sample, disp, report) as (win, proc), monitor(proc, report, launch_time) as root:
                t = WindowProbe(out, disp, win, proc, report, launch_time)
                try:
                    revision = t.ready(sample, expected, len(payload))
                    if expected:
                        sent = t.edit(revision, len(payload), args.samples)
                        t.scroll(args.seconds)
                        t.save_close(sample, payload, sent)
                    else:
                        t.edit(revision, 0, 1)
                        t.keypress("z", ctrl=True)
                        t.until(lambda: t.editor()["document"]["bytes"] == 0, "undo first character")
                except Exception:
                    t.shot("failure")
                    raise
                finally:
                    t.x.close()
            report["process_exited"] = not root.is_running()
            check(report["process_exited"], "desktop survived cleanup")
        check(report["memory"] and "monitor_error" not in report, "no process memory samples")
        check("error" not in report["processes"], "process enumeration unavailable")
        for child in report["processes"].values():
            check(not LSP.search(" ".join(child.get("argv", []))), "unexpected LSP")
        if expected:
            check(report["body_released"], "closed document remains accessible")
            check(report["parser_released"], "closed editor still has an active or pending parser")
            check(report["editor_released"], "closed editor is still registered")
        report["ok"] = True
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    if "pid" in report:
        report["process_exited"] = not psutil.pid_exists(report["pid"])
    report["seconds"] = clock() - started
    report["over_budget"] = report["seconds"] > 10
    write_report(out, report)
    print(json.dumps({k: v for k, v in report.items() if k in (
        "case", "ready_s", "input", "peak_rss_mib", "peak_private_mib", "reclaim_s",
        "body_released", "editor_released", "parser_released", "process_exited",
        "seconds", "over_budget", "ok", "error")}))
    raise SystemExit(0 if report["ok"] and not report["over_budget"] else 1)


if __name__ == "__main__":
    main()
