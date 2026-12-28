#!/usr/bin/env python3
"""PLAN-039. Test two prepared signed baselines. Never builds packages or tools.

Pass --parser <auto-parser> --base <first output> --reproduced <second output>.
Both builds use the same external development key and publisher.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

import build_language_packs as packs


def payload(archive, wanted):
    """Inspect only an already verified APE v2 file. No archive paths are extracted."""
    raw = archive.read_bytes()
    if raw[:8] != b'APEPKG\x00\x02':
        raise ValueError("invalid APE archive")
    pos = 12 + int.from_bytes(raw[8:12], 'little')
    for item in json.loads(raw[12:pos])["entries"]:
        end = pos + item["size"]
        if item["path"] == wanted:
            data = raw[pos:end]
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                raise ValueError("corrupt package entry")
            return data
        pos = end
    raise KeyError(wanted)


class Baseline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.stage = Path(temp.name)
        self.index = json.loads((BASE / "manifest.json").read_bytes())
        self.signer = {k: self.index[k] for k in ("publisher", "key_id", "public_key_hex")}

    def test_signed_host(self):
        manifest = packs.verify(BASE, PARSER, APE, self.signer, self.stage / "store")
        self.assertEqual(manifest, self.index)
        rows = manifest["packages"]
        self.assertEqual(len(rows), 23)
        self.assertEqual(sum("SYM1" in row["capabilities"] for row in rows), 15)
        self.assertEqual(sum("INJ1" in row["capabilities"] for row in rows), 3)
        by_name = {row["language"]: row for row in rows}
        self.assertEqual(by_name["typescript"]["aliases"], [
            dict(id="javascript", display="JavaScript", lsp="javascript", suffixes=[".js", ".jsx"])])
        self.assertEqual(by_name["dockerfile"]["filenames"], ["Dockerfile", "Dockerfile.*"])
        self.assertEqual(by_name["autoconfig"]["filenames"], ["pac.at"])
        self.assertEqual(by_name["autoui"]["profile"], "age-package")

    def test_reproducible(self):
        self.assertNotEqual(BASE.resolve(), TWIN.resolve())
        self.assertEqual(sorted(p.name for p in BASE.iterdir()), sorted(p.name for p in TWIN.iterdir()))
        for f in BASE.iterdir():
            other = TWIN / f.name
            self.assertEqual(f.read_bytes(), other.read_bytes(), f.name)
            self.assertNotIn(b"pkcs8_hex", f.read_bytes())

    def test_missing_package(self):
        # Deliberately omit one of the expected languages, keeping the rest unchanged.
        for path in BASE.glob("*.apepkg"):
            if path.stem != "go":
                (self.stage / path.name).write_bytes(path.read_bytes())
        with self.assertRaisesRegex(ValueError, r"wrong package set.*go\.apepkg"):
            packs.verify(self.stage, PARSER, APE, self.signer, self.stage / "unused")

    def test_corrupt_update(self):
        package = BASE / "python.apepkg"
        store = self.stage / "store"
        ape = (APE, "--host", "autoedit")
        packs.run(*ape, "trust-add", store, self.signer["publisher"],
                  self.signer["key_id"], self.signer["public_key_hex"])
        packs.run(*ape, "require-signed", store, "true")
        packs.run(*ape, "install", store, package)
        before = packs.run(*ape, "status", store)
        bad = self.stage / "bad.apepkg"
        data = bytearray(package.read_bytes())
        offset = data.index(payload(package, "grammar.apg"))
        data[offset + 32] ^= 1
        bad.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "(?i)integrity|digest|sha256"):
            packs.run(*ape, "update", store, bad)
        self.assertEqual(before, packs.run(*ape, "status", store))
        self.assertEqual(json.loads(before)["plugins"]["auto.lang.python"]["generation"], 1)

    def test_untrusted_key(self):
        wrong = {**self.signer, "public_key_hex": "00" * 32}
        with self.assertRaisesRegex(ValueError, "(?i)signature|ed25519"):
            packs.verify(BASE, PARSER, APE, wrong, self.stage / "store")

    def check_metadata_rejection(self, change, pattern):
        file = BASE / "python.apepkg"
        report = json.loads(packs.run(PARSER, "inspect-pkg", file, "--json"))
        declaration = json.loads(packs.run(APE, "inspect-pkg", file))["declaration"]
        spec = packs.expected()
        args = ("python", spec["languages"]["python"], spec["version"], self.signer)
        packs.check_package(report, declaration, *args)
        changed = deepcopy(report), deepcopy(declaration)
        change(*changed)
        with self.assertRaisesRegex(ValueError, pattern):
            packs.check_package(*changed, *args)

    def test_host_policy(self):
        self.check_metadata_rejection(lambda r, d: d.update(host="autodown"), "wrong host")

    def test_abi_policy(self):
        self.check_metadata_rejection(lambda r, d: r["editor_parser"].update(parser_abi=999), "unsupported ABI")

    def test_permission_policy(self):
        self.check_metadata_rejection(lambda r, d: d.update(permissions=["process.lsp"]), "permissions")

    def test_degraded_queries(self):
        self.check_metadata_rejection(lambda r, d: r["apg_info"].update(has_symbols=False), "capabilities")

    def test_duplicate_point(self):
        self.check_metadata_rejection(lambda r, d: d["contributes"].append(d["contributes"][0]), "invalid editor")

    def check_auto(self, lang, file, name, capture):
        sample = packs.INPUTS / "samples" / file
        apg = self.stage / f"{lang}.apg"
        apg.write_bytes(payload(BASE / f"{lang}.apepkg", "grammar.apg"))

        def call(command, *args):
            return json.loads(packs.run(PARSER, command, "--apg", apg, sample, "--json", *args))

        plain = call("parse", "--verify-lossless")
        broken = call("parse", "--verify-lossless", "--edit", "0:0=}")
        fixed = call("parse", "--verify-lossless", "--edit", "0:0=}", "--edit", "0:1=")
        for result in [plain, broken, fixed]:
            self.assertTrue(result["lossless_verified"])
        self.assertEqual(plain["error_count"], 0)
        self.assertGreater(broken["error_count"], 0)
        self.assertEqual(fixed["error_count"], 0)
        self.assertEqual(fixed["tree"], plain["tree"])
        self.assertTrue(broken["incremental"]["verified_eq_fresh"])
        self.assertTrue(fixed["incremental"]["verified_eq_fresh"])
        self.assertIn(name, [item["name"] for item in call("outline", "--tree")["items"]])
        self.assertGreater(call("fold")["region_count"], 0)
        raw = sample.read_bytes()
        tokens = [(raw[t["start"]:t["end"]].decode(), t["capture"]) for t in call("highlight")["spans"]]
        self.assertIn((name, capture), tokens)

    def test_auto(self):
        self.check_auto("auto", "calc.at", "increment", "function")

    def test_autoui(self):
        self.check_auto("autoui", "greeting.au", "Greeting", "type")

    def test_autoconfig(self):
        self.check_auto("autoconfig", "pac.at", "name", "property")


class TimedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started = time.monotonic()
        super().startTest(test)

    def stopTest(self, test):
        seconds = time.monotonic() - self.started
        self.stream.writeln(f"{test.id()} {seconds:.6f}s")
        if seconds > 10:
            self.addFailure(test, (AssertionError, AssertionError("over 10 seconds"), None))
        super().stopTest(test)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base", type=Path, required=True)
    cli.add_argument("--reproduced", type=Path, required=True)
    cli.add_argument("--parser", type=Path, required=True)
    cli.add_argument("--ape", type=Path)
    args = cli.parse_args()
    BASE, TWIN = args.base, args.reproduced
    PARSER = args.parser.resolve()
    APE = args.ape or PARSER.with_name(f"auto-ape{packs.EXE}")
    runner = unittest.TextTestRunner(resultclass=TimedResult, verbosity=2)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Baseline)
    raise SystemExit(not runner.run(suite).wasSuccessful())
