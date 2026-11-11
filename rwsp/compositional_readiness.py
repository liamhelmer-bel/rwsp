"""One frozen reward-only finite-state composition attempt; no adaptive tuning."""
import argparse
from collections import Counter
import json
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tomllib

from . import readiness_lifecycle
from .compositional_data import render, execute
from .provenance import digest
from .retrieval_readiness import validate_audit
from .targets import canonical_json, read_regular, strict_json

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL = Path('experiments/20261110-compositional-readiness-v1/protocol.toml')
REQUIRED = {'kind': 'finite_state_composition_readiness', 'data_seed': 20261110,
    'program_length': 7, 'reward_groups': 24, 'held_out_groups': 24, 'final_groups': 48,
    'variants_per_group': 6, 'conditions': ['composition'], 'condition_counts': [144],
    'candidate_min_correct_rows': 89, 'candidate_max_correct_rows': 129, 'candidate_min_error_groups': 3,
    'model_revision': '2fc06364715b967f1860aea9cf38778875588b17', 'seed': 0,
    'cpu_threads': 4, 'label_ids': [32, 33, 34], 'maximum_prompt_tokens': 512,
    'total_wall_seconds': 300, 'total_cpu_seconds': 1200, 'stage_wall_seconds': 90,
    'stage_cpu_seconds': 360, 'cleanup_wall_reserve': 5, 'cleanup_cpu_reserve': 20,
    'maximum_full_logits_bytes': 536870912, 'maximum_response_bytes': 1048576,
    'maximum_artifact_bytes': 8388608, 'final_metadata_reserve_bytes': 65536,
    'minimum_free_memory_bytes': 8589934592, 'top_tokens': 10, 'prompt_suffix_tokens': 64,
    'chat_add_generation_prompt': True, 'chat_enable_thinking': False,
    'consumed_protocol_directory': '/home/openclaw/repos/rwsp-phase3/runs/phase3-consumed'}


def frozen_sources(path):
    """Verify all executed package sources against HEAD before worker access."""
    paths = sorted((ROOT / 'rwsp').glob('*.py')) + [path,
        ROOT / 'docs/phase3/compositional-data-manifest.json', ROOT / 'docs/phase1/inputs.json',
        ROOT / 'docs/phase2/published-snapshot-spec.json', ROOT / 'environments/phase3-cpu/uv.lock']
    pins = {}
    for item in paths:
        name = str(item.relative_to(ROOT))
        if item.is_symlink() or subprocess.check_output(['git', 'show', 'HEAD:' + name], cwd=ROOT) != item.read_bytes():
            raise ValueError('uncommitted source/protocol: ' + name)
        pins[name] = digest(item)
    return pins


def load_reward(path, manifest, expected_sha):
    """Strictly recompute reward grammar/gold/variants; never open evaluation splits."""
    raw = read_regular(path, 1048576)
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError('reward bytes changed')
    rows = [strict_json(line) for line in raw.splitlines()]
    groups = manifest['groups']['reward']
    expected_ids = [row_id for group in groups for row_id in group['row_ids']]
    if len(rows) != 144 or len(groups) != 24 or [row.get('id') for row in rows] != expected_ids or len(set(expected_ids)) != 144:
        raise ValueError('reward IDs/count/order differ')
    if any(group['id'] != f'fsm-reward-{index:03d}' or len(group['row_ids']) != 6
           for index, group in enumerate(groups)):
        raise ValueError('reward group identity/size differs')
    attributes = {}
    words = set()
    for index, group in enumerate(groups):
        group_rows = rows[index*6:(index+1)*6]
        match = re.search(r'\nProgram: ((?:TURN|FLIP)(?: (?:TURN|FLIP)){6})\n', group_rows[0]['input'])
        if match is None:
            raise ValueError('malformed reward program')
        word = ''.join(operation[0] for operation in match[1].split())
        if word in words:
            raise ValueError('duplicate reward program')
        words.add(word)
        for number, row in enumerate(group_rows):
            start, variant = divmod(number, 2)
            prompt, answer = render(word, start, variant)
            expected_id = f'fsm-reward-{index:03d}-start-{start}-variant-{variant}'
            if set(row) != {'id', 'input', 'answer'} or row['id'] != expected_id or row['input'] != prompt or row['answer'] != answer:
                raise ValueError('reward grammar/gold/variant differs')
            attributes[row['id']] = {'start': start, 'variant': variant, 'group': group['id'],
                'function': ''.join(str(execute(word, source)) for source in range(3))}
    functions = Counter(attributes[group['row_ids'][0]]['function'] for group in groups)
    if functions != Counter({key: 4 for key in ('012', '021', '102', '120', '201', '210')}):
        raise ValueError('reward function balance differs')
    return [{**row, 'prompt': row['input']} for row in rows], groups, attributes


def model_identity(protocol):
    """Verify local asset listing/hashes and available memory, without loading models."""
    inputs = strict_json(read_regular(ROOT / protocol['target_inputs_manifest'], 1048576))
    target = Path(protocol['local_assets_root']) / protocol['target_path']
    listed = [item for item in inputs['files'] if Path(item['path']).parent == Path(protocol['target_path'])]
    if not listed or {item.name for item in target.iterdir() if item.name != '.cache'} != {Path(item['path']).name for item in listed}:
        raise ValueError('target file listing changed')
    for item in listed:
        candidate = target / Path(item['path']).name
        if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size != item['size_bytes'] or digest(candidate) != item['sha256']:
            raise ValueError('target file identity changed')
    free = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                    if line.startswith('MemAvailable:'))) * 1024
    if free < protocol['minimum_free_memory_bytes']:
        raise ValueError('free-memory floor not met')
    spec = strict_json(read_regular(ROOT / 'docs/phase2/published-snapshot-spec.json', 1048576))['target']
    return target, free, spec



def preflight(path):
    """Check committed protocol/source/model/environment and reward only."""
    if path.resolve() != (ROOT / PROTOCOL).resolve():
        raise ValueError('unregistered composition protocol')
    protocol = tomllib.loads(read_regular(path, 65536).decode())
    if any(protocol.get(key) != value for key, value in REQUIRED.items()):
        raise ValueError('composition protocol limits differ')
    pins = frozen_sources(path)
    if Path(sys.prefix).resolve() != Path(protocol['runtime_python']).parent.parent.resolve():
        raise ValueError('use immutable Phase3 CPU environment')
    for name in ('runtime_lock', 'target_inputs_manifest', 'data_manifest'):
        if digest(ROOT / protocol[name]) != protocol[name + '_sha256']:
            raise ValueError(name + ' changed')
    manifest = strict_json(read_regular(ROOT / protocol['data_manifest'], 1048576))
    if manifest['generator_source_sha256'] != pins['rwsp/compositional_data.py'] or manifest['seed'] != 20261110:
        raise ValueError('generator identity changed')
    if manifest['group_counts'] != {'reward': 24, 'held_out': 24, 'final': 48} or manifest['variants_per_group'] != 6:
        raise ValueError('split design changed')
    for split, count in [('reward', 144), ('held_out', 144), ('final', 288)]:
        info = manifest['split_manifest']['splits'][split]
        if info['sha256'] != protocol[split + '_sha256'] or info['count'] != count:
            raise ValueError('split identity metadata differs')
    rows, groups, attributes = load_reward(ROOT / protocol['reward_path'], manifest, protocol['reward_sha256'])
    target, free, spec = model_identity(protocol)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    return {'protocol_path': path, 'latch_directory': Path(protocol['consumed_protocol_directory']),
        'python': Path(protocol['runtime_python']), 'pins': pins, 'rows': rows, 'groups': groups, 'attributes': attributes,
        'provenance': {'code_commit': commit, 'source_sha256': pins, 'model_revision': protocol['model_revision'],
                       'seed': 0, 'device': 'cpu', 'free_memory_bytes_at_start': free, 'cpu_threads': 4},
        'init_job': {'action': 'init', 'runtime_lock': str(ROOT / protocol['runtime_lock']),
            'runtime_lock_sha256': protocol['runtime_lock_sha256'],
            'runtime_venv': str(Path(protocol['runtime_python']).parent.parent), 'device': 'cpu', 'cpu_threads': 4,
            'target_path': str(target), 'expected_base_hashes': {item['name']: item['base_sha256'] for item in spec['tensors']},
            'checkpoint_sha256': spec['checkpoint_sha256']}}


def validate_records(records, prepared):
    rows = prepared['rows']
    if len(records) != 144 or [record['id'] for record in records] != [row['id'] for row in rows]:
        raise ValueError('worker record IDs/count/order differ')
    for record, row in zip(records, rows, strict=True):
        validate_audit(record)
        values = record['logits']
        predicted = 'ABC'[values.index(max(values))]
        tied = values.count(max(values)) > 1
        token_digest = hashlib.sha256(canonical_json(record['prompt_token_ids'])).hexdigest()
        if record['prompt_tokens_sha256'] != token_digest or record['prediction'] != predicted or record['tied'] is not tied:
            raise ValueError('worker prediction/token audit differs')
        if record['gold'] != row['answer'] or record['prompt'] != row['prompt']:
            raise ValueError('worker prompt/gold differs')
        if record['correct'] is not (predicted == row['answer']) or record['exact_correct'] is not record['correct'] or record['semantic_prediction'] != predicted:
            raise ValueError('worker correctness differs')


def summarize(records, prepared):
    attributes = prepared['attributes']
    by_id = {record['id']: record for record in records}
    correct_per_group = [sum(by_id[row_id]['correct'] for row_id in group['row_ids']) for group in prepared['groups']]
    counts = Counter(record['prediction'] for record in records)
    result = {'correct_rows': sum(record['correct'] for record in records), 'total_rows': len(records),
        'group_mean_correctness': sum(correct_per_group)/144, 'correct_rows_per_group': correct_per_group,
        'correct_groups': sum(count == 6 for count in correct_per_group),
        'error_groups': sum(count < 6 for count in correct_per_group), 'total_groups': 24,
        'output_letter_counts': dict(counts), 'nonconstant': len(counts) >= 2,
        'ties': sum(record['tied'] for record in records),
        'A_from_ties': sum(record['tied'] and record['prediction'] == 'A' for record in records),
        'unique_prompts': len({record['prompt'] for record in records})}
    for name, key, values in [('per_start', 'start', range(3)), ('per_option_map', 'variant', range(2)),
                              ('per_function', 'function', ('012', '021', '102', '120', '201', '210'))]:
        result[name] = {str(value): {'correct': sum(record['correct'] for record in records if attributes[record['id']][key] == value),
            'total': sum(attributes[record['id']][key] == value for record in records)} for value in values}
    result['per_gold_label'] = {label: {'correct': sum(record['correct'] for record in records if record['gold'] == label),
        'total': sum(record['gold'] == label for record in records)} for label in 'ABC'}
    for name, key in [('ABC_probability_mass_range', 'label_probability_mass'), ('label_margin_range', 'margin')]:
        result[name] = [min(record[key] for record in records), max(record[key] for record in records)]
    lengths = [len(record['prompt_token_ids']) for record in records]
    result['prompt_token_count_range'] = [min(lengths), max(lengths)]
    return result


def decision(summary):
    reasons = []
    if not summary['nonconstant']:
        reasons.append('constant')
    if summary['correct_rows'] < 89:
        reasons.append('insufficient_structure')
    if summary['correct_rows'] > 129:
        reasons.append('insufficient_error_headroom')
    if summary['error_groups'] < 3:
        reasons.append('too_few_error_groups')
    return {'branch': 'stop_fixed_task' if reasons else 'candidate_for_separate_review', 'stop_reasons': reasons,
        'automatic_comparison_authorized': False, 'scientific_gate_passed': False, 'fixed_task_finished': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol', type=Path, default=ROOT / PROTOCOL)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    report = readiness_lifecycle.run(output, preflight=lambda: preflight(args.protocol.resolve()),
        validate=validate_records, summarize=summarize, decide=decision)
    print(json.dumps(report))
    return 0 if report['status'] == 'complete' and report['accounting_complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
