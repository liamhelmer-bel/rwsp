"""Offline invariants for the preregistered synthetic composition task."""
from collections import Counter
import itertools
import tempfile
from pathlib import Path
import unittest

from rwsp.compositional_data import allocation, execute, prepare, render, STATES


class CompositionalDataTests(unittest.TestCase):
    def test_reference_matches_independent_transition_table(self):
        table = {'T': {0: 1, 1: 2, 2: 0}, 'F': {0: 2, 1: 1, 2: 0}}
        for word in itertools.product('TF', repeat=7):
            for start in range(3):
                expected = start
                for operation in word:
                    expected = table[operation][expected]
                self.assertEqual(execute(word, start), expected)
        self.assertNotEqual(execute('TF', 0), execute('FT', 0))

    def test_allocation_disjoint_stratified_and_fixed(self):
        selected, eligible = allocation()
        self.assertEqual(sorted(eligible.values()), [21, 21, 21, 21, 22, 22])
        seen = set()
        for split, count in [('reward', 4), ('held_out', 4), ('final', 8)]:
            words = {word for word, _ in selected[split]}
            self.assertFalse(seen & words)
            seen.update(words)
            self.assertEqual(set(Counter(function for _, function in selected[split]).values()), {count})
        self.assertEqual(len(seen), 96)
        self.assertEqual(selected, allocation()[0])

    def test_group_variants_balance_and_equivalence(self):
        for entries in allocation()[0].values():
            for word, _ in entries:
                golds = []
                prompts = set()
                for start, variant in itertools.product(range(3), range(2)):
                    prompt, gold = render(word, start, variant)
                    options = dict(line.split(': ') for line in prompt.split('Options:\n')[1].split('\n')[:-1])
                    self.assertEqual(options[gold], STATES[execute(word, start)])
                    golds.append(gold)
                    prompts.add(prompt)
                self.assertEqual(Counter(golds), {'A': 2, 'B': 2, 'C': 2})
                self.assertEqual(len(prompts), 6)

    def test_preparation_is_byte_reproducible_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            left, right = Path(directory)/'left', Path(directory)/'right'
            self.assertEqual(prepare(left), prepare(right))
            for split, count in [('reward', 144), ('held_out', 144), ('final', 288)]:
                raw = (left/f'{split}.jsonl').read_bytes()
                self.assertEqual(raw, (right/f'{split}.jsonl').read_bytes())
                self.assertEqual(len(raw.splitlines()), count)
            with self.assertRaises(FileExistsError):
                prepare(left)
