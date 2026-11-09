"""One frozen, reward-only retrieval readiness attempt; no adaptive tuning."""
import argparse
import json
import math
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time
import tomllib

from . import reward_diagnostic as diagnostic
from .provenance import digest
from .retrieval_reward import load_reward
from .search_worker import Resident, WorkerFailure
from .targets import canonical_json, read_regular, strict_json
from .task_readiness import summarize as readiness_summary

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL = Path('experiments/20261109-retrieval-readiness-v1/protocol.toml')
save = diagnostic.save


def frozen_sources(path):
    """Pin committed executable modules and only this study's metadata."""
    paths = sorted((ROOT / 'rwsp').glob('*.py')) + [path,
        ROOT / 'docs/phase1/inputs.json', ROOT / 'docs/phase3/retrieval-data-manifest.json',
        ROOT / 'docs/phase2/published-snapshot-spec.json', ROOT / 'environments/phase3-cpu/uv.lock']
    pins = {}
    for item in paths:
        name = str(item.relative_to(ROOT))
        if subprocess.check_output(['git', 'show', 'HEAD:' + name], cwd=ROOT) != item.read_bytes():
            raise ValueError('uncommitted executable/protocol: ' + name)
        pins[name] = digest(item)
    return pins


def preflight(path):
    if path.resolve() != (ROOT / PROTOCOL).resolve():
        raise ValueError('unregistered retrieval protocol')
    protocol = tomllib.loads(read_regular(path, 65536).decode())
    required = {'conditions': ['retrieval'], 'condition_counts': [72], 'reward_groups': 36,
        'held_out_groups': 36, 'final_groups': 72, 'data_seed': 20261109,
        'model_revision': '2fc06364715b967f1860aea9cf38778875588b17',
        'seed': 0, 'cpu_threads': 4, 'label_ids': [32, 33, 34],
        'total_wall_seconds': 300, 'total_cpu_seconds': 1200, 'stage_wall_seconds': 90,
        'stage_cpu_seconds': 360, 'cleanup_wall_reserve': 5, 'cleanup_cpu_reserve': 20,
        'maximum_prompt_tokens': 512, 'top_tokens': 10, 'prompt_suffix_tokens': 64,
        'minimum_free_memory_bytes': 8589934592, 'maximum_full_logits_bytes': 536870912,
        'maximum_response_bytes': 1048576, 'maximum_artifact_bytes': 8388608,
        'final_metadata_reserve_bytes': 65536, 'chat_add_generation_prompt': True,
        'chat_enable_thinking': False, 'candidate_min_correct_groups': 13,
        'candidate_max_correct_groups': 27,
        'consumed_protocol_directory': '/home/openclaw/repos/rwsp-phase3/runs/phase3-consumed'}
    if any(protocol[key] != value for key, value in required.items()):
        raise ValueError('retrieval protocol limits differ from implementation')
    pins = frozen_sources(path)
    if digest(ROOT / protocol['runtime_lock']) != protocol['runtime_lock_sha256']:
        raise ValueError('CPU lock changed')
    if Path(sys.prefix).resolve() != Path(protocol['runtime_python']).parent.parent.resolve():
        raise ValueError('use immutable Phase3 CPU environment')
    for name in ('target_inputs_manifest', 'data_manifest'):
        if digest(ROOT / protocol[name]) != protocol[name + '_sha256']:
            raise ValueError(name + ' changed')
    manifest = strict_json(read_regular(ROOT / protocol['data_manifest'], 1048576))
    if manifest['generator_source_sha256'] != pins['rwsp/retrieval_data.py'] or manifest['seed'] != 20261109:
        raise ValueError('generator identity changed')
    if manifest['group_counts'] != {'reward': 36, 'held_out': 36, 'final': 72} or manifest['variants_per_group'] != 2:
        raise ValueError('split design changed')
    for name in ('reward', 'held_out', 'final'):
        if manifest['split_manifest']['splits'][name]['sha256'] != protocol[name + '_sha256']:
            raise ValueError('split identity metadata differs')
    # These metadata checks never open held-out/final files. Only reward is loaded.
    rows, groups, attributes = load_reward(ROOT / protocol['reward_path'], manifest, protocol['reward_sha256'])
    assets = Path(protocol['local_assets_root'])
    inputs = strict_json(read_regular(ROOT / protocol['target_inputs_manifest'], 1048576))
    target = assets / protocol['target_path']
    listed = [item for item in inputs['files'] if Path(item['path']).parent == Path(protocol['target_path'])]
    if not listed or {item.name for item in target.iterdir() if item.name != '.cache'} != {Path(item['path']).name for item in listed}:
        raise ValueError('target file listing changed')
    for item in listed:
        candidate = target / Path(item['path']).name
        if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size != item['size_bytes'] or digest(candidate) != item['sha256']:
            raise ValueError('target file identity changed')
    spec = strict_json(read_regular(ROOT / 'docs/phase2/published-snapshot-spec.json', 1048576))['target']
    free = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                    if line.startswith('MemAvailable:'))) * 1024
    if free < protocol['minimum_free_memory_bytes']:
        raise ValueError('free-memory floor not met')
    return protocol, pins, {'retrieval': rows}, groups, attributes, spec, free


def validate_audit(record):
    """Cross-check the pinned scorer's evidence before admitting a verdict."""
    encodings = record.get('label_encodings')
    if not isinstance(encodings, dict) or any(encodings.get(label) != [token] or type(encodings[label][0]) is not int
            for label, token in zip('ABC', (32, 33, 34), strict=True)):
        raise ValueError('worker label encodings differ')
    tokens = record.get('prompt_token_ids')
    if not isinstance(tokens, list) or not 1 <= len(tokens) <= 512 or any(
            type(token) is not int or token < 0 for token in tokens):
        raise ValueError('worker prompt token audit differs')
    def finite(value):
        return type(value) in (int, float) and math.isfinite(value)
    logits = record.get('logits')
    if not isinstance(logits, list) or len(logits) != 3 or not all(map(finite, logits)):
        raise ValueError('worker label logits audit differs')
    top = record.get('top_tokens')
    if not isinstance(top, list) or len(top) != 10 or any(
            not isinstance(entry, dict) or type(entry.get('id')) is not int or entry['id'] < 0 or
            not isinstance(entry.get('text'), str) or not finite(entry.get('logit')) or
            not finite(entry.get('probability')) for entry in top):
        raise ValueError('worker top-token audit differs')


def validate_records(records, rows):
    if len(records) != 72 or [record['id'] for record in records] != [row['id'] for row in rows]:
        raise ValueError('worker record IDs/count/order differ')
    for record, row in zip(records, rows, strict=True):
        validate_audit(record)
        predicted = record['prediction']
        if predicted not in 'ABC' or len(predicted) != 1 or record['gold'] != row['answer'] or record['prompt'] != row['input']:
            raise ValueError('worker prompt/gold/prediction differs')
        expected = predicted == row['answer']
        if record['correct'] is not expected or record['exact_correct'] is not expected or record['semantic_prediction'] != predicted:
            raise ValueError('worker correctness differs')


def summarize(records, groups, attributes):
    result = readiness_summary(records, groups)
    def subset(predicate):
        selected = [record for record in records if predicate(attributes[record['id']])]
        return {'correct': sum(record['correct'] for record in selected), 'total': len(selected)}
    result['per_query_position'] = {str(position): subset(lambda meta: meta['query_position'] == position) for position in range(4)}
    result['queried_value_multiplicity'] = {name: subset(lambda meta: meta['queried_value_duplicated'] == duplicated)
        for name, duplicated in [('unique', False), ('duplicated', True)]}
    return result


def decision(summary):
    reasons = []
    if not summary['nonconstant']:
        reasons.append('constant')
    if summary['correct_groups'] < 13:
        reasons.append('floor')
    if summary['correct_groups'] > 27:
        reasons.append('ceiling')
    return {'branch': 'stop_fixed_task' if reasons else 'candidate_for_separate_review',
        'stop_reasons': reasons, 'automatic_comparison_authorized': False,
        'scientific_gate_passed': False, 'fixed_task_finished': True}


def run(path, output, resident_factory=Resident):
    started, controller_started = time.monotonic(), time.process_time()
    output = output if output.is_absolute() else ROOT / output
    if any(p.is_symlink() for p in [output, *output.parents]):
        raise ValueError('output has symlink ancestor')
    output.mkdir(parents=True, exist_ok=False)
    save(output / 'attempt.json', {'protocol': str(path), 'pid': os.getpid(),
        'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
    worker = None; pins = None; costs = []; summaries = {}; worker_cpu = 0.; unknown = False
    preflight_child_cpu = 0.
    report = {'status': 'incomplete', 'scientific_pass': False, 'final_consumed': False, 'conditions': summaries}
    previous_handler = signal.getsignal(signal.SIGALRM)

    def timeout(_signum, _frame):
        raise TimeoutError('controller preflight wall cap')

    try:
        signal.signal(signal.SIGALRM, timeout); signal.setitimer(signal.ITIMER_REAL, 90)
        children_before = resource.getrusage(resource.RUSAGE_CHILDREN)
        try:
            protocol, pins, batches, groups, attributes, spec, free = preflight(path)
            code_commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        finally:
            # Stop sampling before Resident exists: its CPU is charged by Resident.call.
            children_after = resource.getrusage(resource.RUSAGE_CHILDREN)
            preflight_child_cpu = max(0., children_after.ru_utime+children_after.ru_stime-
                                       children_before.ru_utime-children_before.ru_stime)
            signal.setitimer(signal.ITIMER_REAL, 0)
            preflight_wall = time.monotonic()-started; preflight_cpu = time.process_time()-controller_started
            costs.append({'stage': 'preflight', 'elapsed_seconds': preflight_wall,
                          'controller_cpu_seconds': preflight_cpu, 'child_cpu_seconds': preflight_child_cpu})
        if preflight_wall > 90 or preflight_cpu+preflight_child_cpu > 360:
            raise ValueError('preflight stage budget exceeded')
        save(output / 'provenance.json', {'code_commit': code_commit, 'source_sha256': pins,
            'model_revision': protocol['model_revision'], 'seed': 0, 'device': 'cpu',
            'free_memory_bytes_at_start': free, 'cpu_threads': 4})
        diagnostic.consume(path, Path(protocol['consumed_protocol_directory']), output)
        worker = resident_factory(Path(protocol['runtime_python']), module='rwsp.task_readiness_worker')

        def call(stage, job):
            nonlocal worker_cpu
            wall = min(90, 300-(time.monotonic()-started)-5)
            cpu = min(360, 1200-worker_cpu-preflight_child_cpu-(time.process_time()-controller_started)-20)
            if wall <= 0 or cpu < 2:
                raise ValueError('overall budget cannot admit stage')
            try:
                result, elapsed, spent = worker.call(job, seconds=wall, cpu_seconds=cpu)
            except WorkerFailure as error:
                costs.append({'stage': stage, 'failed': True, 'elapsed_seconds': error.elapsed,
                    'worker_cpu_seconds': error.process_cpu, 'conservative_cpu_seconds': error.conservative_cpu,
                    'unknown_quiescence': error.unknown_quiescence})
                raise
            worker_cpu += spent
            costs.append({'stage': stage, 'elapsed_seconds': elapsed, 'worker_cpu_seconds': spent})
            response_bytes = len(canonical_json(result)) + 1
            costs[-1]['response_bytes'] = response_bytes
            if response_bytes > protocol['maximum_response_bytes']:
                raise ValueError('worker response byte cap exceeded')
            save(output / (stage+'.json'), result)
            if sum(p.stat().st_size for p in output.iterdir()) > 8388608-65536:
                raise ValueError('artifact byte cap exceeded')
            return result

        init = call('cpu_load', {'action': 'init', 'runtime_lock': str(ROOT / protocol['runtime_lock']),
            'runtime_lock_sha256': protocol['runtime_lock_sha256'],
            'runtime_venv': str(Path(protocol['runtime_python']).parent.parent), 'device': 'cpu', 'cpu_threads': 4,
            'target_path': str(Path(protocol['local_assets_root']) / protocol['target_path']),
            'expected_base_hashes': {x['name']: x['base_sha256'] for x in spec['tensors']},
            'checkpoint_sha256': spec['checkpoint_sha256']})
        if init['runtime'].get('torch_threads') != 4:
            raise ValueError('worker CPU thread count differs')
        report['runtime'] = init['runtime']
        save(output / 'runtime.json', init['runtime'])
        for condition in protocol['conditions']:
            result = call(condition, {'action': 'condition', 'rows': batches[condition]})
            if [r['id'] for r in result['records']] != [r['id'] for r in batches[condition]]:
                raise ValueError('worker row IDs/count/order differ')
            validate_records(result['records'], batches[condition])
            summaries[condition] = summarize(result['records'], groups, attributes)
        report.update(status='complete', readiness=decision(summaries['retrieval']))
    except BaseException as error:
        report.update(status='failed', error_type=type(error).__name__, error=str(error)[:2000])
        if isinstance(error, WorkerFailure):
            unknown = error.unknown_quiescence
            if not any(c.get('failed') for c in costs):
                costs.append({'stage': 'worker_start', 'failed': True, 'elapsed_seconds': error.elapsed,
                              'worker_cpu_seconds': error.process_cpu, 'conservative_cpu_seconds': error.conservative_cpu})
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            report['interrupted'] = True
            unknown = True
            costs.append({'stage': 'interrupt', 'failed': True,
                          'conservative_cpu_seconds': (time.monotonic()-started)*(os.cpu_count() or 1)})
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0); signal.signal(signal.SIGALRM, previous_handler)
        cleanup_started = time.monotonic()
        try:
            if worker is not None:
                worker.close()
            if pins is not None:
                diagnostic.verify_sources(pins)
        except BaseException as error:
            unknown = True; report.update(status='failed', cleanup_error=str(error)[:2000])
        cleanup_wall = time.monotonic()-cleanup_started
        controller_cpu = time.process_time()-controller_started
        cleanup_cpu = cleanup_wall*(os.cpu_count() or 1)
        failed_cpu = sum(c.get('conservative_cpu_seconds') or 0 for c in costs if c.get('failed'))
        total_cpu = worker_cpu+controller_cpu+preflight_child_cpu+cleanup_cpu+failed_cpu
        wall = time.monotonic()-started
        if wall > 300 or total_cpu > 1200 or cleanup_wall > 5:
            report.update(status='failed', resource_budget_exceeded=True)
        report.update(total_wall_seconds=wall, controller_cpu_seconds=controller_cpu,
            successful_worker_cpu_seconds=worker_cpu, cleanup_wall_seconds=cleanup_wall,
            cleanup_cpu_bound=cleanup_cpu, failed_conservative_cpu_seconds=failed_cpu,
            charged_cpu_seconds=total_cpu, gpu_reservation_seconds=0.,
            preflight_child_cpu_seconds=preflight_child_cpu,
            accounting_scope='Preflight children measured before Resident; worker CPU measured separately. Final metadata serialization/writes and CLI printing after final sample are unmeasured.',
            accounting_complete=not unknown, unknown_quiescence=unknown)
        if report['status'] != 'complete':
            report.pop('readiness', None)
        costs.append({'stage': 'cleanup', 'elapsed_seconds': cleanup_wall, 'conservative_cpu_seconds': cleanup_cpu})
        if sum(p.stat().st_size for p in output.iterdir())+len(canonical_json(costs))+len(canonical_json(report))+2 > 8388608:
            report.update(status='failed', artifact_budget_exceeded=True); report.pop('readiness', None)
        save(output / 'costs.json', costs); save(output / 'report.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol', type=Path, default=ROOT / PROTOCOL)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    report = run(args.protocol.resolve(), args.output)
    print(json.dumps(report))
    return 0 if report['status'] == 'complete' and report['accounting_complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
