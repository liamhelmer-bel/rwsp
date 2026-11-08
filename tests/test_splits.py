import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from rwsp.splits import SPLITS, build_manifest, input_digest, verify_manifest


class SplitManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.paths = {name: self.root / f"{name}.jsonl" for name in SPLITS}
        for name in SPLITS:
            self.write(name, name, f"Question for {name}")

    def write(self, split, sample_id, text):
        self.paths[split].write_text(json.dumps({"id": sample_id, "input": text, "answer": "42"}) + "\n", encoding="utf-8")

    def test_freeze_verify_and_answer_tampering(self):
        manifest = build_manifest(self.paths)
        verify_manifest(manifest, self.paths)
        self.assertEqual(manifest, build_manifest(dict(reversed(list(self.paths.items())))))
        self.assertNotIn("Question", json.dumps(manifest))
        path = self.paths["final"]
        path.write_text(path.read_text().replace('"42"', '"43"'))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            verify_manifest(manifest, self.paths)

    def test_duplicate_content_or_id(self):
        for sample_id, question in (("different-id", "Question for reward\r\n"), ("reward", "Different question")):
            with self.subTest(sample_id=sample_id):
                self.write("final", sample_id, question)
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    build_manifest(self.paths)

    def test_duplicate_within_split(self):
        path = self.paths["reward"]
        path.write_bytes(path.read_bytes() * 2)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_manifest(self.paths)

    def test_normalization(self):
        self.assertEqual(input_digest(" café\r\nx "), input_digest("cafe\u0301\nx"))
        self.assertNotEqual(input_digest("a\n  b"), input_digest("a\nb"))

    def test_missing_empty_malformed_or_nonstring_fields(self):
        for text in ("", "\n", "[]\n", '{"id":"x"}\n', '{"id":"x","input":"p","answer":null}\n', "bad json\n"):
            with self.subTest(text=text):
                self.paths["reward"].write_text(text)
                with self.assertRaises(ValueError):
                    build_manifest(self.paths)
        with self.assertRaises(ValueError):
            build_manifest({"reward": self.paths["reward"]})

    def test_cli_refuses_overwrite_and_detects_tampering(self):
        manifest = self.root / "manifest.json"
        args = ["--manifest", str(manifest)]
        for name, path in self.paths.items():
            args.extend(["--" + name.replace("_", "-"), str(path)])
        command = [sys.executable, "-m", "rwsp"]
        result = subprocess.run(command + ["freeze-splits"] + args, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        frozen = manifest.read_bytes()
        result = subprocess.run(command + ["freeze-splits"] + args, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(frozen, manifest.read_bytes())
        result = subprocess.run(command + ["verify-splits"] + args, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.write("final", "final", "Changed question")
        result = subprocess.run(command + ["verify-splits"] + args, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
