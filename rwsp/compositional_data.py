"""Trusted offline preregistration of a fixed finite-state composition task."""
import argparse
from collections import Counter, defaultdict
import hashlib
import itertools
import json
from pathlib import Path
import subprocess

from .splits import SPLITS, build_manifest

SEED = 20261110
STATES = ('amber', 'jade', 'violet')
GROUP_COUNTS = dict(zip(SPLITS, (24, 24, 48), strict=True))


def execute(word, start):
    """Reference semantics: TURN is a cycle; FLIP exchanges the outer states."""
    state = start
    for operation in word:
        if operation not in 'TF':
            raise ValueError('unknown operation')
        state = (state + 1) % 3 if operation == 'T' else 2 - state
    return state


def allocation():
    """Hash-order words within all six extensional-function strata, without models."""
    strata = defaultdict(list)
    for letters in itertools.product('TF', repeat=7):
        word = ''.join(letters)
        strata[tuple(execute(word, start) for start in range(3))].append(word)
    result = {split: [] for split in SPLITS}
    for function, words in sorted(strata.items()):
        ordered = sorted(words, key=lambda word: hashlib.sha256(f'{SEED}:{word}'.encode()).digest())
        for split, lower, upper in [('reward', 0, 4), ('held_out', 4, 8), ('final', 8, 16)]:
            result[split].extend((word, function) for word in ordered[lower:upper])
    return result, {''.join(map(str, function)): len(words) for function, words in sorted(strata.items())}


def render(word, start, variant):
    """Two equivalent rule-table orders and option permutations for every start."""
    labels = ('A', 'B', 'C') if variant == 0 else ('C', 'B', 'A')
    rules = [f'{name}: {STATES[source]} -> {STATES[execute(code, source)]}'
             for code, name in [('T', 'TURN'), ('F', 'FLIP')] for source in range(3)]
    if variant:
        rules.reverse()
    options = sorted((label, state) for label, state in zip(labels, STATES, strict=True))
    prompt = ('Follow the state-transition rules. Apply each operation in order from left to right. '
              'Return only the answer letter A, B, or C.\nRules:\n' + '\n'.join(rules)
              + '\nStart: ' + STATES[start] + '\nProgram: '
              + ' '.join('TURN' if code == 'T' else 'FLIP' for code in word)
              + '\nOptions:\n' + '\n'.join(f'{label}: {state}' for label, state in options)
              + '\nAnswer:')
    return prompt, labels[execute(word, start)]


def heuristic_audit(words):
    """Construction-only group scores; count oracle is an upper bound, not a target run."""
    transforms = {'ignore_all': lambda word: '', 'first_only': lambda word: word[:1],
                  'last_only': lambda word: word[-1:], 'prefix_three': lambda word: word[:3],
                  'suffix_three': lambda word: word[-3:],
                  'ignore_turn': lambda word: word.replace('T', ''),
                  'ignore_flip': lambda word: word.replace('F', ''),
                  'sorted_operations': lambda word: ''.join(sorted(word))}
    def score(transform):
        correct = [[execute(transform(word), start) == execute(word, start)
                    for start in range(3)] for word in words]
        return {'correct_groups': sum(all(group) for group in correct),
                'correct_rows': 2 * sum(sum(group) for group in correct)}
    scores = {name: score(transform) for name, transform in transforms.items()}
    counts = defaultdict(Counter)
    for word in words:
        counts[word.count('T')][tuple(execute(word, start) for start in range(3))] += 1
    by_start = defaultdict(Counter)
    for word in words:
        for start in range(3):
            by_start[word.count('T'), start][execute(word, start)] += 1
    scores['best_count_only_oracle'] = {
        'correct_groups': sum(max(counter.values()) for counter in counts.values()),
        'correct_rows': 2 * sum(max(counter.values()) for counter in by_start.values())}
    subsequences = [score(lambda word, mask=mask: ''.join(operation for index, operation
                    in enumerate(word) if mask >> index & 1)) for mask in range(127)]
    scores['best_fixed_proper_subsequence_oracle'] = {
        key: max(item[key] for item in subsequences) for key in ('correct_groups', 'correct_rows')}
    scores['constant_answer_letter'] = {'correct_groups': 0, 'correct_rows': 2 * len(words)}
    return scores


def prepare(output):
    """Write all splits once; preparation may hash them, runtime must open reward only."""
    output.mkdir(parents=True, exist_ok=False)
    selected, eligible = allocation()
    groups = {}
    for split in SPLITS:
        rows = []
        groups[split] = []
        for index, (word, _function) in enumerate(selected[split]):
            group = f'fsm-{split}-{index:03d}'
            ids = []
            for start, variant in itertools.product(range(3), range(2)):
                prompt, gold = render(word, start, variant)
                row_id = f'{group}-start-{start}-variant-{variant}'
                rows.append({'id': row_id, 'input': prompt, 'answer': gold})
                ids.append(row_id)
            groups[split].append({'id': group, 'row_ids': ids})
        (output / f'{split}.jsonl').write_text(''.join(json.dumps(row, sort_keys=True)+'\n' for row in rows))
    return {'schema_version': 1, 'generator': 'rwsp.compositional_data.prepare', 'seed': SEED,
            'generator_source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'code_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'],
                cwd=Path(__file__).resolve().parent.parent, text=True).strip(),
            'group_counts': GROUP_COUNTS, 'variants_per_group': 6, 'program_length': 7,
            'eligible_words': 128, 'eligible_function_counts': eligible,
            'selected_function_counts': {split: dict(Counter(''.join(map(str, function))
                for _word, function in selected[split])) for split in SPLITS},
            'disjoint_program_words': 96, 'unused_program_words': 32,
            'semantic_scope': 'Program words disjoint; all six extensional functions intentionally shared.',
            'reward_construction_heuristics': heuristic_audit([word for word, _ in selected['reward']]),
            'groups': groups, 'split_manifest': build_manifest({split: output/f'{split}.jsonl' for split in SPLITS}),
            'preparation_scope': 'Trusted synthetic preparation hashes all splits; runtime/reviews open reward rows only.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    manifest = prepare(args.output)
    with args.manifest.open('x') as handle:
        json.dump(manifest, handle, sort_keys=True, indent=2)
        handle.write('\n')


if __name__ == '__main__':
    main()
