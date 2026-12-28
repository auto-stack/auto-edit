"""V-06. Check one visible outline entry for every shipped SYM1 provider."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time

from desktop_mcp import find_button_by_text
from ape_language_packs_e2e import (
    cases, check, display_server, launch, observe, poll, quick_open, read_state,
    screenshot, sha256, write_report,
)

ANCHORS = {
    "hello.py": "greet", "greet.rs": "greet", "calc.at": "increment", "panel.au": "Greeting",
    "sum.c": "sum", "sum.cpp": "math", "welcome.sh": "greet", "sum.ts": "sum",
    "welcome.lua": "greet", "sum.go": "Sum", "Greeting.java": "Greeting", "Dockerfile": "build",
    "guide.md": "# Example", "count.pym": "increment", "config.tsm": "Config",
}


def group(args, index, batch):
    start = time.monotonic()
    folder = args.artifacts / f"window-{index}"
    project = folder / "project"
    project.mkdir(parents=True)
    session = {"sha256": sha256(args.binary)}
    rows = []
    for case in batch:
        (project / case["file"]).write_bytes(case["text"].encode())
    with display_server() as display, launch(args, folder, project / batch[0]["file"], display, session) as (win, proc):
        poll(proc, start + 24, lambda: read_state(win, ["ws_dir"]).get("ws_dir"), "startup")
        session["startup"] = time.monotonic() - start
        for case in batch:
            before = time.monotonic()
            deadline = before + 22
            sample = project / case["file"]
            out = folder / sample.name
            out.mkdir()
            row = dict(file=sample.name, operations=[], functional=False, expected=ANCHORS[sample.name])
            rows.append(row)

            def button(label):
                return find_button_by_text(win.call("autoui_snapshot"), label)

            def click(label):
                ctrl = poll(proc, deadline, lambda: button(label), label)
                win.call("autoui_action", element_id=ctrl, action="press", io_timeout=6)
                row["operations"].append(label)

            def complete():
                data = read_state(win, ["path_active", "lsp_pending", "lsp_outline_source", "lsp_symbol_count",
                                        "lsp_phase", "lsp_pid", "outline_json", "lsp_err"])
                row["state"] = data
                if data.get("path_active") == str(sample) and not data.get("lsp_pending") and (
                        data.get("lsp_outline_source") == "tier_a" and data.get("lsp_symbol_count", 0) > 0):
                    return data

            try:
                quick_open(win, proc, sample, deadline, row)
                observe(win, proc, sample, case, deadline, row)
                if not button("文档符号"):
                    click("语言服务")
                click("文档符号")
                state = poll(proc, deadline, complete, "document symbols")
                poll(proc, deadline, lambda: button(row["expected"]), "visible symbol button")
                snapshot = win.call("autoui_snapshot")
                (out / "snapshot.txt").write_text(snapshot, encoding="utf-8")
                check(state["lsp_phase"] == "off" and not state["lsp_pid"], "unexpected LSP")
                check(state["lsp_outline_source"] == "tier_a", "expected Tier A")
                outline = json.loads(state["outline_json"])
                anchor = next(s for s in outline if s["title"] == row["expected"])
                line = case["text"].splitlines()[anchor["line"]]
                check(line[anchor["column"]:].startswith(row["expected"]), "wrong symbol position")
                check(find_button_by_text(snapshot, row["expected"]), "no visible symbol button")
                row["functional"] = True
            except Exception as exc:
                row["error"] = str(exc)
            finally:
                screenshot(display, proc).save(out / "window.png", compress_level=2)
                row["seconds"] = time.monotonic() - before
                row["ok"] = row["functional"] and row["seconds"] <= 10
                write_report(out, row)
                print(sample.name, round(row["seconds"], 3), row.get("error", row["ok"]), flush=True)
    session["elapsed"] = time.monotonic() - start
    write_report(folder, session)
    return rows


def main():
    start = time.monotonic()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", type=Path, required=True)
    cli.add_argument("--manifest", type=Path, required=True)
    cli.add_argument("--artifacts", type=Path, required=True)
    cli.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    args = cli.parse_args()
    args.open = "quick"
    args.binary = args.binary.resolve(strict=True)
    args.artifacts = args.artifacts.absolute()
    args.artifacts.mkdir(parents=True)
    selected = [c for c in cases() if c["file"] in ANCHORS]
    required = {row["language"] for row in json.loads(args.manifest.read_bytes())["packages"]
                if "SYM1" in row["capabilities"]}
    check({c["lang"] for c in selected} == required and len(selected) == len(required), "SYM1 coverage")
    with ThreadPoolExecutor(args.jobs) as pool:
        runs = [pool.submit(group, args, i, selected[i::args.jobs]) for i in range(args.jobs)]
        rows = [row for run in runs for row in run.result()]
    elapsed = time.monotonic() - start
    print(sum(r["functional"] for r in rows), "functional of", len(rows), "elapsed", elapsed)
    raise SystemExit(0 if all(r["ok"] for r in rows) and elapsed <= 10 else 1)


if __name__ == "__main__":
    main()
