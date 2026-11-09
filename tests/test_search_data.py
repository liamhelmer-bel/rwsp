import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rwsp.search_data import BINS, GROUPS_PER_BIN, generate, group_key, load_split, verify
from rwsp.splits import build_manifest, input_digest


class SearchDataTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_reproducible_grouped_bins_labels_and_schema(self):
        first = generate(self.root/"first", seed=71)
        second = generate(self.root/"second", seed=71)
        self.assertEqual(first, second)
        self.assertEqual(verify(self.root/"first"), first)
        seen_groups, seen_inputs = set(), set()
        for split, quota in GROUPS_PER_BIN.items():
            rows = load_split(self.root/"first", split)
            self.assertEqual(len(rows), quota*8)
            self.assertEqual(set(rows[0]), {"id", "input", "answer"})
            groups = first["groups"][split]
            self.assertFalse(seen_groups.intersection(groups))
            seen_groups.update(groups)
            for label in BINS:
                self.assertEqual(sum(info["bin"] == label for info in groups.values()), quota)
            for row in rows:
                digest = input_digest(row["input"])
                self.assertNotIn(digest, seen_inputs)
                seen_inputs.add(digest)
                self.assertEqual(first["normalized_input_sha256"][split][row["id"]], digest)
            self.assertNotIn(group_key(20, 20), groups)
            self.assertNotIn(group_key(98, 98), groups)
        self.assertEqual(first["generator"]["eligible_equality_keys"], 77)
        self.assertEqual(len(first["overlap_counts"]), 3)
        self.assertTrue(any(info["individual_sums"] > 0 for info in first["overlap_counts"].values()))
        self.assertTrue(any(info["addend_expressions"] > 0 for info in first["overlap_counts"].values()))
        with self.assertRaises(FileExistsError):
            generate(self.root/"first")

    def test_excluded_consumed_groups_and_pool_exhaustion(self):
        first = generate(self.root/"first", seed=0)
        consumed = list(first["groups"]["final"])
        second = generate(self.root/"second", seed=0, excluded_groups=consumed)
        for groups in second["groups"].values():
            self.assertFalse(set(groups).intersection(consumed))
        excluded = [group_key(total, total) for total in range(21, 98)]
        with self.assertRaisesRegex(ValueError, "pool exhausted"):
            generate(self.root/"exhausted", excluded_groups=excluded)
        self.assertFalse((self.root/"exhausted").exists())
        with self.assertRaises(ValueError):
            generate(self.root/"invalid", excluded_groups=["anything"])

    def test_final_byte_tampering_and_sidecar_tampering_fail(self):
        generate(self.root/"data")
        path = self.root/"data"/"final.jsonl"
        rows = path.read_text().splitlines()
        changed = json.loads(rows[0])
        changed["answer"] = "bad"
        rows[0] = json.dumps(changed)
        path.write_text("\n".join(rows)+"\n")
        with self.assertRaisesRegex(ValueError, "manifest mismatch"):
            verify(self.root/"data")
        with self.assertRaisesRegex(ValueError, "manifest mismatch"):
            load_split(self.root/"data", "final")
        generate(self.root/"sidecar")
        manifest_path = self.root/"sidecar"/"manifest.json"
        manifest = json.loads(manifest_path.read_text())
        key = next(iter(manifest["groups"]["final"]))
        manifest["groups"]["final"][key]["bin"] = "wrong"
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "sidecar mismatch"):
            verify(self.root/"sidecar")

    def test_wrong_label_cannot_be_laundered_by_rehashing(self):
        manifest = generate(self.root/"data")
        path = self.root/"data"/"reward.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0]["answer"] = "not-the-answer"
        path.write_text("".join(json.dumps(row)+"\n" for row in rows))
        paths = {name: self.root/"data"/f"{name}.jsonl" for name in GROUPS_PER_BIN}
        manifest["split_manifest"] = build_manifest(paths)
        (self.root/"data"/"manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "incorrect generated arithmetic label"):
            verify(self.root/"data")

    def test_source_hash_and_unknown_split_are_rejected(self):
        manifest = generate(self.root/"data")
        manifest["generator"]["source_sha256"] = hashlib.sha256(b"other-source").hexdigest()
        (self.root/"data"/"manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "source changed"):
            verify(self.root/"data")
        with self.assertRaisesRegex(ValueError, "unknown split"):
            load_split(self.root/"data", "test")
        with self.assertRaisesRegex(ValueError, "seed"):
            generate(self.root/"bad", seed=True)

    def test_reward_loader_does_not_open_other_splits(self):
        generate(self.root/"data")
        opened = []
        original = Path.read_bytes
        def record_read(path):
            opened.append(path.name)
            return original(path)
        with patch.object(Path, "read_bytes", record_read):
            self.assertEqual(len(load_split(self.root/"data", "reward")), 32)
        self.assertNotIn("held_out.jsonl", opened)
        self.assertNotIn("final.jsonl", opened)

    def test_alternative_decompositions_cannot_cross_splits(self):
        manifest = generate(self.root/"data")
        groups = manifest["groups"]
        source = next(key for key, info in groups["reward"].items() if info["bin"] == "0")
        target = next(key for key, info in groups["held_out"].items() if info["bin"] == "0")
        total = int(source.split("-")[1])
        existing = {row["input"] for row in load_split(self.root/"data", "reward")}
        alternatives = [f"Compare {a} + {total-a} with {c} + {total-c}."
                        for a in range(10, 50) for c in range(10, 50)
                        if 10 <= total-a <= 49 and 10 <= total-c <= 49]
        alternatives = [text for text in alternatives if text not in existing][:2]
        self.assertEqual(len(alternatives), 2)
        rows = load_split(self.root/"data", "held_out")
        target_ids = groups["held_out"][target]["ids"]
        for row in rows:
            if row["id"] in target_ids:
                row["input"] = alternatives.pop()
        path = self.root/"data"/"held_out.jsonl"
        path.write_text("".join(json.dumps(row)+"\n" for row in rows))
        paths = {name: self.root/"data"/f"{name}.jsonl" for name in GROUPS_PER_BIN}
        manifest["split_manifest"] = build_manifest(paths)
        (self.root/"data"/"manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "semantic group collision"):
            verify(self.root/"data")
