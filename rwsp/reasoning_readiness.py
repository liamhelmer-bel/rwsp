"""One reviewed reward-only reasoning attempt; never tune or retry from its outputs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib

from . import compositional_readiness as composition, readiness_lifecycle as lifecycle
from .provenance import digest
from .reasoning_data import subset
from . import reasoning_worker as worker
from .targets import canonical_json, read_regular, strict_json

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL = Path('experiments/20261111-reasoning-readiness-v1/protocol.toml')
MANIFEST = 'docs/phase3/reasoning-data-manifest.json'
REQUIRED = {'kind': 'reasoning_enabled_composition_readiness', 'reward_rows': 12,
    'reward_groups': 6, 'variants_per_group': 2, 'source_group_indices': [0, 4, 8, 12, 16, 20],
    'start_vector': [0, 0, 2, 1, 2, 1], 'seed': 0, 'cpu_threads': 4,
    'model_revision': '2fc06364715b967f1860aea9cf38778875588b17',
    'total_wall_seconds': 600, 'total_cpu_seconds': 2400, 'stage_wall_seconds': 90,
    'stage_cpu_seconds': 360, 'cleanup_wall_reserve': 5, 'cleanup_cpu_reserve': 20,
    'maximum_worker_address_bytes': worker.ADDRESS_BYTES, 'maximum_new_tokens': 256,
    'maximum_prompt_tokens': 512, 'maximum_context_tokens': 768, 'maximum_logits_bytes': 1048576,
    'maximum_generated_text_bytes': 65536, 'maximum_response_bytes': 1048576,
    'maximum_artifact_bytes': 8388608, 'final_metadata_reserve_bytes': 65536,
    'minimum_free_memory_bytes': 8589934592, 'chat_enable_thinking': True,
    'chat_add_generation_prompt': True, 'chat_required_suffix': worker.SUFFIX,
    'think_open_id': worker.OPEN, 'think_close_id': worker.CLOSE, 'eos_token_ids': worker.EOS,
    'pad_token_id': 248044, 'do_sample': False, 'num_beams': 1, 'use_cache': True,
    'output_scores': False, 'logits_to_keep': 1, 'disable_compile': True,
    'candidate_min_correct_rows': 8, 'candidate_max_correct_rows': 10, 'candidate_min_error_groups': 2,
    'data_manifest': MANIFEST,
    'consumed_protocol_directory': '/home/openclaw/repos/rwsp-phase3/runs/phase3-consumed'}


def load_reward(path, manifest, expected_sha):
    """Compare byte identity AND pure semantic reconstruction before consuming latch."""
    raw = read_regular(path, 1048576)
    expected, rows, groups = subset()
    if raw != expected or hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError('reasoning reward bytes/semantics changed')
    if manifest['groups'] != groups or manifest['reward'] != {
            'path': 'artifacts/phase3/reasoning-v1/reward.jsonl', 'count': 12,
            'size_bytes': len(raw), 'sha256': expected_sha}:
        raise ValueError('reasoning manifest groups/reward changed')
    attributes = {row_id: {'group': group['source_group_id'], 'function': group['function'],
        'start': group['start'], 'variant': variant} for group in groups
        for variant, row_id in enumerate(group['source_row_ids'])}
    return [{**row, 'prompt': row['input']} for row in rows], groups, attributes


def preflight(path):
    """Pin committed source, local assets and reward; no model or evaluation-split reads."""
    if path.resolve() != (ROOT / PROTOCOL).resolve():
        raise ValueError('unregistered reasoning protocol')
    protocol = tomllib.loads(read_regular(path, 65536).decode())
    if any(protocol.get(key) != value for key, value in REQUIRED.items()):
        raise ValueError('reasoning protocol limits differ')
    pins = composition.frozen_sources(path)
    manifest_path = ROOT / MANIFEST
    if subprocess.check_output(['git', 'show', 'HEAD:' + MANIFEST], cwd=ROOT) != manifest_path.read_bytes():
        raise ValueError('uncommitted reasoning manifest')
    pins[MANIFEST] = digest(manifest_path)
    if Path(sys.prefix).resolve() != Path(protocol['runtime_python']).parent.parent.resolve():
        raise ValueError('use immutable Phase3 CPU environment')
    for name in ('runtime_lock', 'target_inputs_manifest', 'data_manifest', 'source_data_manifest'):
        if digest(ROOT / protocol[name]) != protocol[name + '_sha256']:
            raise ValueError(name + ' changed')
    manifest = strict_json(read_regular(manifest_path, 1048576))
    if manifest['source_generator_sha256'] != pins['rwsp/compositional_data.py']:
        raise ValueError('source generator changed')
    source = strict_json(read_regular(ROOT / protocol['source_data_manifest'], 1048576))
    for split in ('reward', 'held_out', 'final'):
        if source['split_manifest']['splits'][split]['sha256'] != protocol['source_' + split + '_sha256'] or manifest['source_' + split + '_sha256'] != protocol['source_' + split + '_sha256']:
            raise ValueError('source split identity metadata differs')
    rows, groups, attributes = load_reward(ROOT / protocol['reward_path'], manifest, protocol['reward_sha256'])
    target, free, spec = composition.model_identity(protocol)
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(target, local_files_only=True, trust_remote_code=False)
    worker.check_tokenizer(tokenizer)
    for row in rows:
        worker.render_prompt(tokenizer, row['prompt'])
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    return {'protocol_path': path, 'latch_directory': Path(protocol['consumed_protocol_directory']),
        'python': Path(protocol['runtime_python']), 'pins': pins, 'rows': rows, 'groups': groups,
        'attributes': attributes, 'tokenizer': tokenizer,
        'provenance': {'code_commit': commit, 'source_sha256': pins, 'model_revision': protocol['model_revision'],
            'seed': 0, 'device': 'cpu', 'free_memory_bytes_at_start': free, 'cpu_threads': 4,
            'cpu_model': next(line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines() if line.startswith('model name')),
            'generation_config_expected': worker.config_audit(worker.expected_config()),
            'protocol_sha256': digest(path), 'reward_sha256': protocol['reward_sha256']},
        'init_job': {'action': 'init', 'runtime_lock': str(ROOT / protocol['runtime_lock']),
            'runtime_lock_sha256': protocol['runtime_lock_sha256'],
            'runtime_venv': str(Path(protocol['runtime_python']).parent.parent), 'device': 'cpu', 'cpu_threads': 4,
            'target_path': str(target), 'expected_base_hashes': {item['name']: item['base_sha256'] for item in spec['tensors']},
            'checkpoint_sha256': spec['checkpoint_sha256'], 'maximum_worker_address_bytes': worker.ADDRESS_BYTES}}


def validate_runtime(runtime):
    if runtime.get('address_space_limit_bytes') != [worker.ADDRESS_BYTES] * 2 or runtime.get('generation_config') != worker.config_audit(worker.expected_config()):
        raise ValueError('worker runtime limits/settings differ')


def batches(prepared):
    return [(f'row-{number:02d}', {'action': 'row', 'row': row}) for number, row in enumerate(prepared['rows'])]


def validate_records(records, prepared, partial=False):
    rows = prepared['rows']
    if (not partial and len(records) != 12) or not 0 < len(records) <= 12 or [record['id'] for record in records] != [row['id'] for row in rows[:len(records)]]:
        raise ValueError('reasoning IDs/count/order differ')
    tokenizer = prepared['tokenizer']
    for record, row in zip(records, rows):
        rendered, ids = worker.render_prompt(tokenizer, row['prompt'])
        parsed = worker.parse(tokenizer, record['generated_token_ids'])
        expected = {**parsed, 'prompt': row['prompt'], 'gold': row['answer'],
            'correct': parsed['prediction'] == row['answer'], 'rendered_prompt': rendered,
            'prompt_token_ids': ids, 'prompt_sha256': hashlib.sha256(rendered.encode()).hexdigest(),
            'prompt_tokens_sha256': hashlib.sha256(canonical_json(ids)).hexdigest(),
            'generated_tokens_sha256': hashlib.sha256(canonical_json(record['generated_token_ids'])).hexdigest(),
            'generation_config': worker.config_audit(worker.expected_config())}
        if any(record.get(key) != value for key, value in expected.items()) or type(record.get('correct')) is not bool:
            raise ValueError('reasoning output audit differs')
        if type(record.get('peak_rss_bytes')) is not int or record['peak_rss_bytes'] <= 0:
            raise ValueError('missing peak RSS')


def summarize(records, prepared):
    valid = [record for record in records if record['prediction'] is not None]
    correct = sum(record['correct'] for record in records)
    counts = Counter(record['prediction'] for record in valid)
    pairs = [sum(record['correct'] for record in records if record['id'] in group['source_row_ids']) for group in prepared['groups']]
    result = {'total_rows': len(records), 'valid_answers': len(valid), 'correct_rows': correct,
        'output_letter_counts': dict(counts), 'nonconstant': len(counts) >= 2,
        'contract_success_correct_fraction': correct / 12,
        'valid_only_semantic_accuracy': correct / len(valid) if valid else None,
        'finish_reasons': dict(Counter(record['finish_reason'] for record in records)),
        'parse_reasons': dict(Counter(record['parse_reason'] for record in records if record['parse_reason'] is not None)),
        'correct_rows_per_group': pairs, 'correct_groups': pairs.count(2),
        'error_groups': sum(count < 2 for count in pairs),
        'generated_token_counts': [record['generated_tokens'] for record in records],
        'peak_rss_bytes': max(record['peak_rss_bytes'] for record in records),
        'scope': 'Twelve consumed reward rows; malformed predictions null, no causal/generalization/scientific claim.'}
    attrs = prepared['attributes']
    dimensions = [('per_gold_label', lambda row: row['gold'], 'ABC'),
        ('per_start', lambda row: attrs[row['id']]['start'], range(3)),
        ('per_option_map', lambda row: attrs[row['id']]['variant'], range(2)),
        ('per_function', lambda row: attrs[row['id']]['function'], ('012', '021', '102', '120', '201', '210'))]
    for name, key, values in dimensions:
        result[name] = {str(value): {'correct': sum(row['correct'] for row in records if key(row) == value),
            'valid': sum(row['prediction'] is not None for row in records if key(row) == value),
            'total': sum(key(row) == value for row in records)} for value in values}
    return result


def decision(summary):
    reasons = []
    for condition, reason in [(summary['valid_answers'] != 12, 'output_contract'),
            (not summary['nonconstant'], 'constant'), (summary['correct_rows'] < 8, 'insufficient_structure'),
            (summary['correct_rows'] > 10, 'insufficient_error_headroom'),
            (summary['error_groups'] < 2, 'too_few_error_groups')]:
        if condition:
            reasons.append(reason)
    return {'branch': 'stop_fixed_scoring_scope' if reasons else 'candidate_for_separate_review',
        'stop_reasons': reasons, 'scientific_gate_passed': False, 'automatic_comparison_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    report = lifecycle.run(args.output, preflight=lambda: preflight(ROOT / PROTOCOL),
        validate=validate_records, summarize=summarize, decide=decision,
        adapter=lifecycle.Adapter(lifecycle.Limits(600, 2400, 90, 360),
            'rwsp.reasoning_worker', batches, validate_runtime, 'reasoning'))
    print(json.dumps(report))
    return 0 if report['status'] == 'complete' and report['accounting_complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
