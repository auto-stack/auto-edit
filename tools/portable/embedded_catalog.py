"""Validate an AutoEdit binary against the exact offline catalog used at build time."""
from __future__ import annotations

import argparse
import hashlib
import json
import mmap
from pathlib import Path
import re

from build_language_packs import SCHEMA, expected, require


def built_executable(log: Path, name: str, *, hashed=False) -> Path:
    """Use Cargo's artifact, including hashed targets and relocated target directories."""
    matches = set()
    pattern = re.escape(name) + (r"(?:-[0-9a-f]{8})?" if hashed else "")
    with log.open(encoding="utf-8", errors="replace") as output:
        for line in output:
            if not line.startswith("{"):
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("reason") != "compiler-artifact":
                continue
            target = row["target"]
            if ("bin" in target["kind"] and row.get("executable")
                    and re.fullmatch(pattern, target["name"])):
                matches.add(Path(row["executable"]))
    require(len(matches) == 1, f"expected a single {name} binary from Cargo, found {matches} in {log}")
    exe = matches.pop()
    require(exe.is_file(), f"missing Cargo artifact: {exe}")
    return exe


def check_embedding(exe: Path, directory: Path) -> dict:
    """Check the artifact, not just the environment passed to Cargo."""
    manifest = (directory / "manifest.json").read_bytes()
    index = json.loads(manifest)
    require(index["schema"] == SCHEMA, "unknown language catalog schema")
    languages = expected()["languages"]
    packages = index["packages"]
    require(len(packages) == len(languages)
            and {p["language"] for p in packages} == set(languages), "incomplete language catalog")
    with exe.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as binary:
        require(binary.find(manifest) >= 0, f"{exe}: missing or stale language catalog")
        for row in packages:
            filename = f"{row['language']}.apepkg"
            require(row["file"] == filename, f"unexpected language pack path: {row['file']}")
            data = (directory / filename).read_bytes()
            require(len(data) == row["bytes"] and data
                    and hashlib.sha256(data).hexdigest() == row["sha256"], f"{filename}: invalid digest")
            require(binary.find(data) >= 0, f"{exe}: missing or stale {filename}")
    return {"count": len(packages), "publisher": index["publisher"],
            "manifest_sha256": hashlib.sha256(manifest).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(check_embedding(args.exe, args.directory)))
