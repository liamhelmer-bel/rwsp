"""Pure reconstruction of the preregistered reward-only reasoning subset."""
from collections import Counter
import itertools
import json

from .compositional_data import allocation, execute, render

OLD = 'Return only the answer letter A, B, or C.'
NEW = 'Work through the state updates briefly in your reasoning. After reasoning, return exactly one line: Answer: A, Answer: B, or Answer: C.'


def subset():
    """Select by construction, never by model outputs; do not read any split files."""
    reward = allocation()[0]['reward']
    indices = list(range(0, 24, 4))
    selected = [reward[index] for index in indices]
    starts = next(vector for vector in itertools.product(range(3), repeat=6)
                  if Counter(vector) == Counter({0: 2, 1: 2, 2: 2})
                  and Counter(execute(word, start) for (word, _), start in zip(selected, vector, strict=True))
                  == Counter({0: 2, 1: 2, 2: 2}))
    rows, groups = [], []
    for index, (word, function), start in zip(indices, selected, starts, strict=True):
        group = f'fsm-reward-{index:03d}'
        ids = []
        for variant in range(2):
            prompt, answer = render(word, start, variant)
            if prompt.count(OLD) != 1:
                raise ValueError('source prompt replacement differs')
            row_id = f'{group}-start-{start}-variant-{variant}'
            ids.append(row_id)
            rows.append({'id': row_id, 'input': prompt.replace(OLD, NEW), 'answer': answer})
        groups.append({'function': ''.join(map(str, function)), 'source_group_id': group,
                       'source_row_ids': ids, 'start': start, 'word': word})
    raw = ''.join(json.dumps(row, sort_keys=True) + '\n' for row in rows).encode()
    return raw, rows, groups
