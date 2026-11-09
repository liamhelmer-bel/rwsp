"""Offline checks for the preregistered synthetic retrieval task."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from rwsp.retrieval_data import GROUP_COUNTS, prepare


class RetrievalDataTests(unittest.TestCase):
    def test_balance_semantics_and_disjointness(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = prepare(root / "one")
            replica = prepare(root / "two")
            self.assertEqual(manifest, replica)
            seen_keys = set()
            for split, count in GROUP_COUNTS.items():
                rows = [json.loads(line) for line in (root / "one" / f"{split}.jsonl").read_text().splitlines()]
                by_id = {row["id"]: row for row in rows}
                self.assertEqual(len(by_id), 2 * count)
                cells = Counter()
                positions = [Counter(), Counter()]
                for index, group in enumerate(manifest["groups"][split]):
                    gold = "ABC"[index % 3]
                    duplicate = "ABC"[(index // 3) % 3]
                    position = (index // 9) % 4
                    parsed = []
                    for variant, row_id in enumerate(group["row_ids"]):
                        row = by_id[row_id]
                        lines = row["input"].splitlines()
                        records = [line.split(": ") for line in lines[2:6]]
                        query = lines[6].removeprefix("Query: ")
                        mapping = dict(records)
                        self.assertEqual(mapping[query], row["answer"])
                        self.assertEqual(row["answer"], gold)
                        self.assertEqual(Counter(mapping.values()), Counter("ABC" + duplicate))
                        positions[variant][list(mapping).index(query)] += 1
                        parsed.append((mapping, query, records))
                    self.assertEqual(parsed[0][:2], parsed[1][:2])
                    self.assertEqual(parsed[0][2], list(reversed(parsed[1][2])))
                    keys = set(parsed[0][0])
                    self.assertFalse(keys & seen_keys)
                    seen_keys.update(keys)
                    cells[gold, duplicate, position] += 1
                self.assertEqual(len(cells), 36)
                self.assertEqual(set(cells.values()), {count // 36})
                self.assertEqual(positions, [Counter({i: count // 4 for i in range(4)})] * 2)
            self.assertEqual(len(seen_keys), 4 * sum(GROUP_COUNTS.values()))

    def test_refuses_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileExistsError):
                prepare(Path(directory))
