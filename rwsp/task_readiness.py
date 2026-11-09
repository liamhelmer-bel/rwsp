"""One finite task-readiness attempt; no training or adaptive prompt selection."""
import argparse
from collections import Counter
import json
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
from .search_worker import Resident, WorkerFailure
from .targets import canonical_json, read_regular
from .task_readiness_worker import condition_rows

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL = Path('experiments/20261109-task-readiness-v1/protocol.toml')
save = diagnostic.save


def preflight(path):
    if path.resolve() != (ROOT / PROTOCOL).resolve():
        raise ValueError('unregistered readiness protocol')
    protocol = tomllib.loads(read_regular(path, 65536).decode())
    old_path = ROOT / diagnostic.PROTOCOL
    old, old_pins, rows, groups, _, spec, free = diagnostic.preflight(old_path)
    required = {'conditions': ['copy', 'numeric', 'fewshot'], 'condition_counts': [12, 32, 32],
        'total_wall_seconds': 300, 'total_cpu_seconds': 1200, 'stage_wall_seconds': 90,
        'stage_cpu_seconds': 360, 'cleanup_wall_reserve': 5, 'cleanup_cpu_reserve': 20,
        'maximum_prompt_tokens': 512, 'top_tokens': 10, 'prompt_suffix_tokens': 64,
        'copy_min_correct': 10, 'copy_min_correct_per_label': 3,
        'candidate_min_correct_groups': 5, 'candidate_max_correct_groups': 12}
    if any(protocol[k] != v for k, v in required.items()):
        raise ValueError('readiness limits differ from implementation')
    for key in ('runtime_python', 'runtime_lock', 'runtime_lock_sha256', 'local_assets_root',
                'target_path', 'target_inputs_manifest', 'target_inputs_manifest_sha256',
                'reward_path', 'reward_sha256', 'data_manifest', 'data_manifest_sha256',
                'model_revision', 'seed', 'cpu_threads', 'label_ids', 'minimum_free_memory_bytes',
                'maximum_full_logits_bytes', 'maximum_response_bytes', 'maximum_artifact_bytes'):
        if protocol[key] != old[key]:
            raise ValueError('readiness identity differs: ' + key)
    pins = {**old_pins, **diagnostic.frozen_sources(path)}
    # Demonstrations must be disjoint from existing reward groups, using no other split.
    demo_keys = {'sum-%03d-%03d' % tuple(sorted(pair)) for pair in protocol['demo_sum_pairs']}
    if demo_keys != set(protocol['demo_group_keys']) or demo_keys & set(groups):
        raise ValueError('demonstration group overlap/mismatch')
    batches = {c: condition_rows(protocol, rows, c) for c in protocol['conditions']}
    if [len(batches[c]) for c in protocol['conditions']] != [12, 32, 32]:
        raise ValueError('condition row counts differ')
    return protocol, pins, batches, groups, spec, free


def summarize(records, groups=None):
    # Existing summary needs nonempty groups, so copy gets singleton groups.
    group_map = groups or {r['id']: {'ids': [r['id']]} for r in records}
    result = diagnostic.summarize(records, group_map)
    if groups is None:
        result.pop('correct_groups'); result.pop('groups')
    prompts = Counter(r['prompt_sha256'] for r in records)
    result.update(exact_correct=sum(r['exact_correct'] for r in records),
        per_label={a: {'correct': sum(r['correct'] for r in records if r['gold'] == a),
                       'total': sum(r['gold'] == a for r in records)} for a in 'ABC'},
        unique_prompts=len(prompts), duplicate_prompt_multiplicities={k: v for k, v in prompts.items() if v > 1},
        duplicate_prompt_row_ids={key: [r['id'] for r in records if r['prompt_sha256'] == key]
                                  for key, count in prompts.items() if count > 1},
        nonconstant=len({r['prediction'] for r in records}) >= 2)
    return result


def decision(summaries):
    copy = summaries['copy']
    copy_ready = copy['correct_examples'] >= 10 and all(copy['per_label'][a]['correct'] >= 3 for a in 'ABC')
    conditions = {c: ('constant' if not summaries[c]['nonconstant'] else
        'below_band' if summaries[c]['correct_groups'] < 5 else
        'too_easy' if summaries[c]['correct_groups'] > 12 else 'in_band') for c in ('numeric', 'fewshot')}
    candidates = [c for c in conditions if conditions[c] == 'in_band' and copy_ready]
    branch = 'stop_constant_family' if all(v == 'constant' for v in conditions.values()) else (
        'candidate_for_separate_review' if candidates else 'stop_not_ready')
    return {'branch': branch, 'copy_ready': copy_ready, 'conditions': conditions, 'candidates': candidates,
            'family_trials_finished': True, 'automatic_comparison_authorized': False}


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
            protocol, pins, batches, groups, spec, free = preflight(path)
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
        diagnostic.consume(path, Path(protocol['local_assets_root']) / 'runs/phase3-consumed', output)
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
        report['runtime'] = init['runtime']
        save(output / 'runtime.json', init['runtime'])
        for condition in protocol['conditions']:
            result = call(condition, {'action': 'condition', 'rows': batches[condition]})
            if [r['id'] for r in result['records']] != [r['id'] for r in batches[condition]]:
                raise ValueError('worker row IDs/count/order differ')
            summaries[condition] = summarize(result['records'], None if condition == 'copy' else groups)
        report.update(status='complete', readiness=decision(summaries))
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
