"""Prepare and run isolated session checks against a native desktop build.

  python -B session_persistence.py prepare --build <directory with link.json> --out <empty scratch path>
  python -B session_persistence.py run --out <prepared scratch path>

The Windows desktop compiler must already have generated a native App,
including its private module files. Test execution never invokes a compiler.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

SOURCE = Path(__file__).with_suffix(".rs")
CASES = ("pulse", "structure", "split", "clean-close", "dirty-close", "failed-write")


def digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def save(path: Path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), "utf8")


def prepare(build: Path, out: Path):
    link = json.loads((build / "link.json").read_bytes())
    assert Path(link[0]).stem == "rustc", "expected trusted local rustc build arguments"
    source = Path(link[-3])
    assert link[-2] == "-o" and source.is_file()
    assert source.resolve().is_relative_to(build.resolve())
    text = source.read_text("utf8")
    assert text.count("fn main()") == 1
    assert "pub session_pending: bool" in text
    text = text.replace('#![windows_subsystem="windows"]', '')
    out.mkdir(parents=True)
    for item in [*source.parent.glob("*.rs"), source.parent / "constants.json"]:
        if item.is_file() and item != source:
            shutil.copy2(item, out / item.name)
    probe = out / "session.rs"
    probe.write_text(text.replace("fn main()", "fn session_window_entry()")
                     + "\n" + SOURCE.read_text("utf8"), "utf8")
    exe = out / "session.exe"
    args = [x for x in link[:-3] if "/SUBSYSTEM:" not in x and "/ENTRY:" not in x]
    args += [str(probe), "-o", str(exe)]
    save(out / "args.json", args)
    start = time.perf_counter()
    proc = subprocess.run(args, cwd=out, capture_output=True,
                          env=dict(os.environ, TEMP=str(out), TMP=str(out), RUST_MIN_STACK=str(128 << 20)))
    elapsed = time.perf_counter() - start
    (out / "compiler.log").write_bytes(proc.stdout + proc.stderr)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode(errors="replace")[-2400:])
    save(out / "receipt.json", dict(source=str(source), source_hash=digest(source),
                                   test_hash=digest(SOURCE), exe=digest(exe), seconds=elapsed))
    print("Prepared", out, elapsed)


def run(out: Path):
    exe = out / "session.exe"
    info = json.loads((out / "receipt.json").read_bytes())
    assert info["exe"] == digest(exe) and info["test_hash"] == digest(SOURCE)
    assert info["source_hash"] == digest(Path(info["source"]))
    log = out / f"run-{time.time_ns()}"
    log.mkdir()
    times = {}
    for case in CASES:
        start = time.perf_counter()
        work = log / case
        work.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("AUTO_", "RUST_", "ICED_"))}
        env.update({k: str(work) for k in "APPDATA LOCALAPPDATA AUTO_PROJECT_DIR AUTO_HOME HOME USERPROFILE TEMP TMP".split()})
        env.update(AUTO_VM_STORAGE_FILE=str(work / "runtime.json"), ICED_BACKEND="tiny-skia",
                   PATH=os.environ["SystemRoot"] + r"\System32;" + os.environ["SystemRoot"])
        actions = [case, "restart"] if case == "clean-close" else [case]
        for action in actions:
            proc = subprocess.run([exe, action], cwd=work, env=env, timeout=4.5, capture_output=True)
            (work / (action + ".log")).write_bytes(proc.stdout + proc.stderr)
            if proc.returncode:
                raise RuntimeError(f"{case}: {proc.stderr.decode(errors='replace')[-1500:]}")
            if action == "clean-close":
                assert (work / "calling-close").exists()
                snapshot = json.loads((work / "auto-edit-session.json").read_bytes())
                assert snapshot["active"] >= 0
                assert Path(snapshot["tabs"][snapshot["active"]]["path"]) == work / "first.txt"
            if action == "dirty-close":
                assert any(p.read_text("utf8") == "draft-only 中文"
                           for p in (work / "auto-edit-state").rglob("*.dat"))
        assert (work / "first.txt").read_bytes() == b"first"
        assert (work / "second.txt").read_bytes() == b"second"
        times[case] = time.perf_counter() - start
        save(log / "times.json", times)
        print(case, times[case], flush=True)
        assert times[case] <= 10


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--build", type=Path)
    options = parser.parse_args()
    if options.action == "prepare":
        if not options.build:
            parser.error("--build is required for prepare")
        prepare(options.build.resolve(), options.out.resolve())
    else:
        run(options.out.resolve())
