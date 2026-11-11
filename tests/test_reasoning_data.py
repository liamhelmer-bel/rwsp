"""Construction-only independent oracle for the frozen twelve reward rows."""
from collections import Counter, defaultdict
import hashlib
import itertools
import json
from pathlib import Path
import unittest

from rwsp.reasoning_data import subset


class ReasoningDataTests(unittest.TestCase):
    def test_independent_selection_semantics_and_exact_bytes(self):
        def oracle(word, start):
            state = start
            for operation in word:
                state = [1, 2, 0][state] if operation == 'T' else [2, 1, 0][state]
            return state
        strata = defaultdict(list)
        for letters in itertools.product('TF', repeat=7):
            word = ''.join(letters)
            strata[tuple(oracle(word, start) for start in range(3))].append(word)
        selected = [min(words, key=lambda word: hashlib.sha256(('20261110:' + word).encode()).digest())
                    for _, words in sorted(strata.items())]
        starts = next(vector for vector in itertools.product(range(3), repeat=6)
                      if sorted(vector) == [0, 0, 1, 1, 2, 2]
                      and sorted(oracle(word, start) for word, start in zip(selected, vector)) == [0, 0, 1, 1, 2, 2])
        raw, rows, groups = subset()
        self.assertEqual([g['word'] for g in groups], selected)
        self.assertEqual(starts, (0, 0, 2, 1, 2, 1))
        self.assertEqual([g['start'] for g in groups], list(starts))
        self.assertEqual(len(raw), 6468)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), '943bc1dc5db033013b57539b4170d454bad29c02c303045bf979f797028b5f38')
        self.assertEqual(Counter(row['answer'] for row in rows), dict(A=4, B=4, C=4))
        for number, row in enumerate(rows):
            group, variant = groups[number // 2], number % 2
            self.assertEqual(row['answer'], ('ABC' if variant == 0 else 'CBA')[oracle(group['word'], group['start'])])
            self.assertEqual(row['id'], group['source_row_ids'][variant])
            self.assertIn('\nB: jade\n', row['input'])
        manifest = json.loads((Path(__file__).resolve().parents[1] / 'docs/phase3/reasoning-data-manifest.json').read_text())
        self.assertEqual(groups, manifest['groups'])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), manifest['reward']['sha256'])
