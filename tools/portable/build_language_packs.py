#!/usr/bin/env python3
"""Build the offline AutoEdit APE catalog using prepared AutoParser and APE CLIs.

Specify --publisher and --sign-key together for deterministic signed builds.
Without either, generate a disposable development key outside the output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
STACK = Path(os.environ.get("AUTOSTACK_ROOT") or HERE.parents[2]).resolve()
INPUTS = HERE / "language_packs"
SCHEMA = "autoedit.languages/v1"
AUTO_PROFILES = {
    "auto": ("auto", "auto-file-mode"),
    "autoui": ("age-package", None),
    "autoconfig": ("config-document", "auto-config"),
}
QUERY_FLAGS = {
    "HLQ1": "has_highlights", "FLD1": "has_folds", "OUT1": "has_outline",
    "SYM1": "has_symbols", "INJ1": "has_injections",
}
EXE = ".exe" if os.name == "nt" else ""


def require(condition, why):
    if not condition:
        raise ValueError(why)


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if result.returncode:
        raise ValueError(f"{Path(args[0]).name} {args[1]} failed: {result.stderr.strip()}")
    return result.stdout


def expected():
    data = json.loads((INPUTS / "expected.json").read_text(encoding="utf-8"))
    languages = data["languages"]
    require(len(languages) == 23, "expected 20 upstream languages + 3 Auto profiles")
    unique = set(languages)
    selectors = set()
    for name, spec in languages.items():
        aliases = set()
        for item in spec.get("aliases", []):
            require(item["id"] not in unique, f"{name}: duplicate language alias")
            unique.add(item["id"])
            for ext in item["suffixes"]:
                require(ext in spec["suffixes"] and ext not in aliases, f"{name}: ambiguous alias {ext}")
                aliases.add(ext)
        for key in spec["suffixes"] + spec.get("filenames", []):
            require(key.lower() not in selectors, f"{name}: duplicate file selector {key}")
            selectors.add(key.lower())
    return data


def check_package(report, declaration, language, spec, version, signer):
    """Check decoded APG metadata, then the APE resource and permission boundary."""
    identity = {"id": f"auto.lang.{language}", "version": version,
                "host": "autoedit", "host_api": "1.0.0", "schema": "ape.plugin/v2"}
    for key, value in identity.items():
        require(report[key] == declaration[key] == value, f"{language}: wrong {key}")
    require(report["signed"] and report["publisher"] == signer["publisher"]
            and report["key_id"] == signer["key_id"], f"{language}: wrong signer")
    require(report["language"] == language and report["suffixes"] == spec["suffixes"],
            f"{language}: wrong language or suffixes")
    require(not declaration.get("permissions") and not declaration.get("dependencies"),
            f"{language}: language packs must have no permissions or dependencies")
    points = set()
    for c in declaration["contributes"]:
        point = c["point"]
        require(c["payload"] == "resource" and c["suffixes"] == report["suffixes"]
                and c["language"] == language and point not in points, f"{language}: invalid {point}")
        points.add(point)
    required = {"editor.parser/v1", "editor.syntax/v2", "editor.folding/v1"}
    require(required <= points <= required | {"editor.outline/v1"}, f"{language}: invalid contributions")
    apg = report.get("apg_info")
    parser = report.get("editor_parser")
    require(apg and parser and parser["grammar_binding_ok"], f"{language}: missing/bad parser")
    profile, overlay = AUTO_PROFILES.get(language, (None, None))
    grammar = f"auto-source/{profile}" if profile else language
    if overlay:
        grammar += "+" + overlay
    require(apg["grammar_name"] == grammar, f"{language}: unexpected grammar profile")
    require(parser["container_version"] == (2 if overlay else 1)
            and (parser["scanner_abi"], parser["parser_abi"]) in {(2, 3), (3, 4)}
            and apg["abi"]["runtime_version"] == "ac-syntax-rt/1", f"{language}: unsupported ABI")
    flags = [tag for tag, field in QUERY_FLAGS.items() if apg[field]]
    require(flags == spec["capabilities"] and bool(parser.get("symbols_binding_ok")) == ("SYM1" in flags),
            f"{language}: query capabilities {flags} differ from {spec['capabilities']}")
    return {
        "id": report["id"], "version": report["version"], "language": language,
        "host": report["host"], "host_api": report["host_api"], "digest": report["digest"],
        "suffixes": report["suffixes"], "display": spec["display"], "lsp": spec.get("lsp", language),
        "aliases": spec.get("aliases", []), "filenames": spec.get("filenames", []),
        "profile": profile, "overlay": overlay, "grammar_id": apg["grammar_id"],
        "capabilities": flags, "scanner_abi": parser["scanner_abi"], "parser_abi": parser["parser_abi"],
    }


def verify(directory, parser, ape, signer, store):
    """Install the exact expected set under an isolated, signature-required AutoEdit host."""
    data = expected()
    languages = data["languages"]
    files = {f"{name}.apepkg" for name in languages}
    found = {f.name for f in directory.iterdir() if f.name != "manifest.json"}
    require(found == files, f"wrong package set: {sorted(found ^ files)}")
    host = (ape, "--host", "autoedit")
    run(*host, "trust-add", store, signer["publisher"], signer["key_id"], signer["public_key_hex"])
    run(*host, "require-signed", store, "true")
    result = []
    for name, spec in sorted(languages.items()):
        file = directory / f"{name}.apepkg"
        require(file.is_file() and not file.is_symlink(), f"{file.name}: expected regular file")
        require(file.stat().st_size <= 256 * 1024, f"{file.name}: exceeds APE download limit")
        report = json.loads(run(parser, "inspect-pkg", file, "--json"))
        package = json.loads(run(ape, "inspect-pkg", file))
        row = check_package(report, package["declaration"], name, spec, data["version"], signer)
        raw = file.read_bytes()
        row.update(file=file.name, sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
        run(*host, "install", store, file)
        result.append(row)
    installed = json.loads(run(*host, "status", store))["plugins"]
    require(set(installed) == {row["id"] for row in result}, "incomplete installed catalog")
    for row in result:
        active = installed[row["id"]]
        require(active["authorized"] and active["active"]["digest"] == row["digest"],
                f"{row['id']}: not active after install")
    return {"schema": SCHEMA, **signer, "packages": result}


def assemble(directory, stage, parser, publisher, key):
    source = STACK / "auto-parser" / "grammars"
    grammar = STACK / "auto-lang" / "grammars"
    upstream = set(expected()["languages"]) - AUTO_PROFILES.keys()
    found = {p.parent.name for p in source.glob("*/grammar.at")}
    require(found == upstream, f"unexpected upstream grammar set: {sorted(found ^ upstream)}")
    for lang in upstream:
        require((source / lang / "pack.at").is_file(), f"{lang}: missing pack.at")
    sign = ["--publisher", publisher, "--sign-key", key]
    # Keep the upstream manifest (which includes absolute paths) out of the portable artifact.
    dist = stage / "dist"
    run(parser, "pack-all", source, "-o", dist, *sign, "--json")
    verified = json.loads(run(parser, "verify-dist", dist, "--json"))
    require(verified["verified"] == len(upstream), "incomplete upstream verification")
    directory.mkdir()
    for package in dist.glob("*.apepkg"):
        package.rename(directory / package.name)
    for lang, (profile, overlay) in AUTO_PROFILES.items():
        src = INPUTS / lang
        pack = stage / lang
        pack.mkdir()
        for query in src.glob("*.at"):
            shutil.copyfile(query, pack / query.name)
        shutil.copyfile(grammar / "auto-source.at", pack / "grammar.at")
        options = ["--profile", profile]
        if overlay:
            options.extend(["--overlay", grammar / "overlays" / f"{overlay}.at"])
        run(parser, "pack", pack, *options, "-o", directory / f"{lang}.apepkg", *sign, "--json")


def build(parser, ape, out, publisher=None, sign_key=None):
    for tool in (parser, ape):
        require(tool.is_file(), f"prepare the CLI before building language packs: {tool}")
    require(bool(publisher) == bool(sign_key), "supply --publisher and --sign-key together")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".autoedit-") as temp:
        stage = Path(temp)
        directory = stage / "packs"
        if not sign_key:
            sign_key = stage / "dev-key.json"
            run(ape, "keygen", sign_key)
        pair = json.loads(sign_key.read_text(encoding="utf-8"))
        # A fresh local key must not collide with a previous installation's pinned trust.
        if not publisher:
            key_hash = hashlib.sha256(bytes.fromhex(pair["public_key_hex"])).hexdigest()
            publisher = f"autoedit-local-{key_hash[:16]}"
        signer = {"publisher": publisher, "key_id": pair["key_id"],
                  "public_key_hex": pair["public_key_hex"]}
        assemble(directory, stage, parser, publisher, sign_key)
        manifest = verify(directory, parser, ape, signer, stage / "host")
        index = directory / "manifest.json"
        index.write_bytes((json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8"))
        # Publish only after all 23 packages have been admitted. Do not discard unrelated files.
        if out.exists():
            keep = {p.name for p in directory.iterdir()}
            require(out.is_dir() and not out.is_symlink()
                    and all(p.name in keep and p.is_file() and not p.is_symlink() for p in out.iterdir()),
                    f"refusing to replace unrelated output: {out}")
            out.rename(stage / "previous")
        try:
            directory.rename(out)
        except OSError:
            if (stage / "previous").exists():
                (stage / "previous").rename(out)
            raise
    return manifest


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--parser", type=Path, default=os.environ.get("AUTO_PARSER_BIN")
                     or STACK / "auto-parser" / "target" / "debug" / f"auto-parser{EXE}")
    cli.add_argument("--ape", type=Path, default=os.environ.get("AUTO_APE_BIN"))
    cli.add_argument("--out", type=Path, default=HERE / "build" / "language-packs")
    cli.add_argument("--publisher", default=os.environ.get("AUTO_EDIT_LANGUAGE_PUBLISHER"))
    cli.add_argument("--sign-key", type=Path, default=os.environ.get("AUTO_EDIT_LANGUAGE_SIGN_KEY"))
    args = cli.parse_args()
    ape = args.ape or args.parser.with_name(f"auto-ape{EXE}")
    if not args.ape and not ape.is_file():
        ape = STACK / "auto-lang" / "target" / "debug" / f"auto-ape{EXE}"
    try:
        result = build(args.parser.resolve(), ape.resolve(), args.out.absolute(), args.publisher, args.sign_key)
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        cli.error(str(exc))
    print(f"Verified {len(result['packages'])} AutoEdit packages in {args.out} ({result['publisher']})")


if __name__ == "__main__":
    main()
