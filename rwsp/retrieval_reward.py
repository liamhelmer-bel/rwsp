"""Reward-only parsing and invariant checks for fixed retrieval readiness."""
from collections import Counter
import hashlib
import re

from .retrieval_data import INSTRUCTION, SEED
from .targets import read_regular, strict_json

KEY = r'key_[0-9a-f]{12}'
PROMPT = re.compile(re.escape(INSTRUCTION) + r'\nRecords:\n' +
                    r'\n'.join([f'({KEY}): ([ABC])'] * 4) +
                    f'\nQuery: ({KEY})\nValue:')


def load_reward(path, manifest, expected_sha):
    """Open exactly one reward file; never locate or open selection/final files."""
    raw = read_regular(path, 1048576)
    info = manifest['split_manifest']['splits']['reward']
    if hashlib.sha256(raw).hexdigest() != expected_sha or info != {
            'sha256': expected_sha, 'size_bytes': len(raw), 'count': 72}:
        raise ValueError('reward byte identity/count differs')
    rows = [strict_json(line) for line in raw.splitlines()]
    if len(rows) != 72 or any(not isinstance(row, dict) or
            set(row) != {'id', 'input', 'answer'} or
            any(not isinstance(value, str) for value in row.values()) for row in rows):
        raise ValueError('reward schema/count differs')
    memberships = manifest['groups']['reward']
    if len(memberships) != 36:
        raise ValueError('reward group count differs')
    groups, attributes, cells, seen_keys = {}, {}, Counter(), set()
    for index, group in enumerate(memberships):
        group_id = f'retrieval-reward-{index:03d}'
        ids = [f'{group_id}-order-{variant}' for variant in range(2)]
        if group != {'id': group_id, 'row_ids': ids}:
            raise ValueError('reward group membership differs')
        pair = rows[2*index:2*index+2]
        if [row['id'] for row in pair] != ids:
            raise ValueError('reward row IDs/order differ')
        parsed = []
        for row in pair:
            match = PROMPT.fullmatch(row['input'])
            if match is None:
                raise ValueError('retrieval grammar differs')
            captures = match.groups()
            records = list(zip(captures[:8:2], captures[1:8:2], strict=True))
            mapping = dict(records)
            query = captures[8]
            if len(mapping) != 4 or query not in mapping or row['answer'] != mapping[query]:
                raise ValueError('retrieval query/gold differs')
            values = Counter(mapping.values())
            if sorted(values.values()) != [1, 1, 2] or set(values) != set('ABC'):
                raise ValueError('retrieval value multiset differs')
            position = list(mapping).index(query)
            attributes[row['id']] = {'query_position': position,
                'queried_value_duplicated': values[row['answer']] == 2}
            parsed.append((records, query, row['answer'], values))
        records, query, gold, values = parsed[0]
        if parsed[1] != (list(reversed(records)), query, gold, values):
            raise ValueError('retrieval reverse pair differs')
        keys = [key for key, _ in records]
        expected_keys = ['key_' + hashlib.sha256(
            f'{SEED}:reward:{index}:{slot}'.encode()).hexdigest()[:12] for slot in range(4)]
        if keys != expected_keys or seen_keys.intersection(keys):
            raise ValueError('retrieval key namespace differs')
        seen_keys.update(keys)
        duplicate = next(letter for letter, count in values.items() if count == 2)
        position = keys.index(query)
        if (gold, duplicate, position) != ('ABC'[index % 3], 'ABC'[(index // 3) % 3], (index // 9) % 4):
            raise ValueError('retrieval cell/order differs')
        cells[gold, duplicate, position] += 1
        groups[group_id] = {'ids': ids}
    if len(cells) != 36 or set(cells.values()) != {1}:
        raise ValueError('retrieval factorial balance differs')
    # Preserve the frozen input literally; no transformations or demonstrations.
    return [{**row, 'prompt': row['input']} for row in rows], groups, attributes
