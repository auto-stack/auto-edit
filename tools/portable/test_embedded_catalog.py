"""Read-only tests for prepared AutoEdit candidates. Never invoke a build."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest

from embedded_catalog import built_executable, check_embedding


class PortableCatalog(unittest.TestCase):
    def setUp(self):
        if not os.environ.get("AUTOEDIT_TEST_BINARY") or not os.environ.get("AUTOEDIT_LANGUAGE_DIST"):
            self.fail("prepare the desktop and set AUTOEDIT_TEST_BINARY and AUTOEDIT_LANGUAGE_DIST")
        self.binary = Path(os.environ["AUTOEDIT_TEST_BINARY"])
        self.dist = Path(os.environ["AUTOEDIT_LANGUAGE_DIST"])
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.tmp = Path(work.name)

    def test_exact_binary_contains_catalog_and_all_language_packs(self):
        self.assertEqual(check_embedding(self.binary, self.dist)["count"], 23)

    def test_binary_without_manifest_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing or stale language catalog"):
            check_embedding(self.dist / "python.apepkg", self.dist)

    def test_mismatched_language_pack_is_rejected(self):
        dist = self.tmp / "catalog"
        shutil.copytree(self.dist, dist)
        python = dist / "python.apepkg"
        data = bytearray(python.read_bytes())
        data[-1] ^= 1
        python.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "python.apepkg: invalid digest"):
            check_embedding(self.binary, dist)

    def test_cargo_artifact_uses_executable_path_and_rejects_ambiguous_targets(self):
        log = self.tmp / "cargo.log"

        def artifact(name, path):
            return json.dumps(dict(reason="compiler-artifact", target=dict(kind=["bin"], name=name),
                                   executable=str(path))) + "\n"

        log.write_text("warning: generated workspace\n" + artifact("auto-edit-back", self.tmp)
                       + artifact("auto-edit-123abcd0", self.binary), encoding="utf-8")
        self.assertEqual(built_executable(log, "auto-edit", hashed=True), self.binary)
        with log.open("a", encoding="utf-8") as f:
            f.write(artifact("auto-edit", self.tmp / "other"))
        with self.assertRaisesRegex(ValueError, "single auto-edit binary"):
            built_executable(log, "auto-edit", hashed=True)


class TimedResult(unittest.TextTestResult):
    def startTest(self, test):
        self.started = time.monotonic_ns()
        super().startTest(test)

    def stopTest(self, test):
        self.stream.writeln(f"{test.id()} {(time.monotonic_ns() - self.started)/1e9:.9f}s")
        super().stopTest(test)


if __name__ == "__main__":
    unittest.main(testRunner=unittest.TextTestRunner(resultclass=TimedResult))
