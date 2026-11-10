"""Offline invariants for the preregistered synthetic composition task."""
from collections import Counter
import itertools
import tempfile
from pathlib import Path
import unittest

from rwsp.compositional_data import allocation, execute, prepare, render, STATES, heuristic_audit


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

    def test_regeneration_matches_committed_manifest_without_frozen_split_reads(self):
        import json
        root = Path(__file__).resolve().parent.parent
        committed = json.loads((root/'docs/phase3/compositional-data-manifest.json').read_text())
        with tempfile.TemporaryDirectory() as directory:
            regenerated = prepare(Path(directory)/'new-data')
        self.assertEqual({key: value for key, value in regenerated.items() if key != 'code_commit'},
                         {key: value for key, value in committed.items() if key != 'code_commit'})

    def test_heuristic_audit_against_independent_table_and_all_position_subsets(self):
        from collections import defaultdict
        table = {'T': (1, 2, 0), 'F': (2, 1, 0)}
        def run(word, start):
            for operation in word:
                start = table[operation][start]
            return start
        words = [word for word, _ in allocation()[0]['reward']]
        operations = {'ignore_all': lambda word: '', 'first_only': lambda word: word[0],
            'last_only': lambda word: word[-1], 'prefix_three': lambda word: word[:3],
            'suffix_three': lambda word: word[-3:], 'ignore_turn': lambda word: word.replace('T', ''),
            'ignore_flip': lambda word: word.replace('F', ''), 'sorted_operations': lambda word: ''.join(sorted(word))}
        def score(transform):
            correct = [[run(transform(word), start) == run(word, start) for start in range(3)] for word in words]
            return {'correct_rows': 2*sum(sum(row) for row in correct), 'correct_groups': sum(all(row) for row in correct)}
        expected = {name: score(transform) for name, transform in operations.items()}
        masks = [score(lambda word, positions=positions: ''.join(word[index] for index in positions))
                 for length in range(7) for positions in itertools.combinations(range(7), length)]
        expected['best_fixed_proper_subsequence_oracle'] = {key: max(item[key] for item in masks) for key in ('correct_groups', 'correct_rows')}
        by_count, by_count_start = defaultdict(Counter), defaultdict(Counter)
        for word in words:
            by_count[word.count('T')][tuple(run(word, start) for start in range(3))] += 1
            for start in range(3):
                by_count_start[word.count('T'), start][run(word, start)] += 1
        expected['best_count_only_oracle'] = {'correct_rows': 2*sum(max(cell.values()) for cell in by_count_start.values()),
            'correct_groups': sum(max(cell.values()) for cell in by_count.values())}
        expected['constant_answer_letter'] = {'correct_rows': 48, 'correct_groups': 0}
        self.assertEqual(heuristic_audit(words), expected)
