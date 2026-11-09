"""One frozen reward-only local diagnostic attempt; no adaptive selection."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import tomllib

from .provenance import digest
from .search_target import read_reward
from .search_worker import Resident, WorkerFailure
from .targets import canonical_json, read_regular, strict_json
from .reward_diagnostic_worker import ANCHORS, CYCLIC, MAPS

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL = Path('experiments/20261109-reward-label-diagnostic-v1/protocol.toml')


def frozen_sources(protocol_path):
    paths = sorted((ROOT / 'rwsp').glob('*.py')) + [protocol_path,
        ROOT / 'docs/phase1/inputs.json', ROOT / 'docs/phase3/data-manifest.json',
        ROOT / 'docs/phase2/published-snapshot-spec.json', ROOT / 'environments/phase3-cpu/uv.lock']
    pins = {}
    for path in paths:
        name = str(path.relative_to(ROOT))
        committed = subprocess.check_output(['git', 'show', 'HEAD:' + name], cwd=ROOT)
        if committed != path.read_bytes():
            raise ValueError('uncommitted executable/protocol: ' + name)
        pins[name] = digest(path)
    return pins


def verify_sources(pins):
    for name, expected in pins.items():
        if digest(ROOT / name) != expected:
            raise ValueError('source changed during study: ' + name)


def preflight(protocol_path):
    protocol = tomllib.loads(read_regular(protocol_path, 65536).decode())
    if protocol_path.resolve() != (ROOT / PROTOCOL).resolve():
        raise ValueError('unregistered protocol path')
    if protocol['conditions'] != list(MAPS) or protocol['cyclic_template'] != CYCLIC:
        raise ValueError('fixed conditions differ')
    if protocol['cyclic_letter_to_original'] != dict(zip('ABC', 'CAB')) or protocol['generation_anchor_ids'] != ANCHORS:
        raise ValueError('fixed map/anchors differ')
    required = {'model_revision': '2fc06364715b967f1860aea9cf38778875588b17',
                'seed': 0, 'cpu_threads': 4, 'reference_absolute_tolerance': .02,
                'total_wall_seconds': 600, 'total_cpu_seconds': 2400,
                'stage_wall_seconds': 90, 'stage_cpu_seconds': 360,
                'generation_max_new_tokens': 8, 'prefill': 'Answer: ', 'previous_stage': 'reward_probe'}
    if any(protocol[k] != v for k, v in required.items()):
        raise ValueError('protocol differs from registered implementation')
    sources = frozen_sources(protocol_path)
    assets = Path(protocol['local_assets_root'])
    lock = ROOT / protocol['runtime_lock']
    if digest(lock) != protocol['runtime_lock_sha256']:
        raise ValueError('CPU lock changed')
    if Path(sys.prefix).resolve() != Path(protocol['runtime_python']).parent.parent.resolve():
        raise ValueError('use immutable Phase3 CPU environment')
    for name, sha in [('target_inputs_manifest', 'target_inputs_manifest_sha256'),
                      ('data_manifest', 'data_manifest_sha256')]:
        if digest(ROOT / protocol[name]) != protocol[sha]:
            raise ValueError(name + ' changed')
    inputs = strict_json(read_regular(ROOT / protocol['target_inputs_manifest'], 1048576))
    target = assets / protocol['target_path']
    listed = [x for x in inputs['files'] if Path(x['path']).parent == Path(protocol['target_path'])]
    if not listed or {x.name for x in target.iterdir() if x.name != '.cache'} != {Path(x['path']).name for x in listed}:
        raise ValueError('target file listing changed')
    for item in listed:
        path = target / Path(item['path']).name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != item['size_bytes'] or digest(path) != item['sha256']:
            raise ValueError('target file identity changed')
    reward = assets / protocol['reward_path']
    if digest(reward) != protocol['reward_sha256']:
        raise ValueError('reward changed')
    rows = read_reward(reward)
    if len(rows) != 32 or len({r['id'] for r in rows}) != 32:
        raise ValueError('reward count/IDs differ')
    if [min(r['id'] for r in rows if r['answer'] == a) for a in 'ABC'] != ANCHORS:
        raise ValueError('generation anchors changed')
    groups = strict_json(read_regular(ROOT / protocol['data_manifest'], 1048576))['groups']['reward']
    if len(groups) != 16 or {i for g in groups.values() for i in g['ids']} != {r['id'] for r in rows}:
        raise ValueError('reward group membership differs')
    old_path = assets / protocol['previous_raw']
    if digest(old_path) != protocol['previous_raw_sha256']:
        raise ValueError('previous evidence changed')
    old_provenance = assets / protocol['previous_provenance']
    if digest(old_provenance) != protocol['previous_provenance_sha256']:
        raise ValueError('previous provenance changed')
    provenance = strict_json(read_regular(old_provenance, 1048576))
    for name in ('rwsp/search_target.py', 'rwsp/search_worker.py'):
        if provenance['source_sha256'][name] != sources[name]:
            raise ValueError('production implementation differs from retained run')
    stages = [strict_json(s) for s in read_regular(old_path, 1048576).splitlines()]
    matching = [s['result'] for s in stages if s['stage'] == protocol['previous_stage']]
    if len(matching) != 1 or matching[0]['status'] != 'ok':
        raise ValueError('missing exact previous base reward stage')
    previous = {r['id']: r for r in matching[0]['records']}
    if set(previous) != {r['id'] for r in rows}:
        raise ValueError('retained reward IDs differ')
    spec = strict_json(read_regular(ROOT / 'docs/phase2/published-snapshot-spec.json', 1048576))['target']
    free = int(next(s.split()[1] for s in Path('/proc/meminfo').read_text().splitlines() if s.startswith('MemAvailable:'))) * 1024
    if free < 8 * 2**30:
        raise ValueError('free-memory floor not met')
    return protocol, sources, rows, groups, previous, spec, free


def summarize(records, groups):
    by_id = {r['id']: r for r in records}
    return {'correct_examples': sum(r['correct'] for r in records), 'examples': len(records),
            'correct_groups': sum(all(by_id[i]['correct'] for i in g['ids']) for g in groups.values()),
            'groups': len(groups), 'output_letters': dict(Counter(r['prediction'] for r in records)),
            'semantic_labels': dict(Counter(r['semantic_prediction'] for r in records)),
            'ties': sum(r['tied'] for r in records),
            'label_probability_mass_range': [min(r['label_probability_mass'] for r in records), max(r['label_probability_mass'] for r in records)],
            'margin_range': [min(r['margin'] for r in records), max(r['margin'] for r in records)]}


def save(path, value):
    raw = canonical_json(value) + b'\n'
    with path.open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())


def consume(protocol_path, directory, output):
    """Match the existing Phase3 durable digest latch across output directories."""
    if any(p.is_symlink() for p in [directory, *directory.parents]):
        raise ValueError('consumption registry has symlink ancestor')
    directory.mkdir(parents=True, exist_ok=True)
    save(directory / (digest(protocol_path) + '.json'),
         {'protocol_sha256': digest(protocol_path), 'output': str(output)})
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def run(protocol_path, output, resident_factory=Resident):
    started, controller_started = time.monotonic(), time.process_time()
    if not output.is_absolute():
        output = ROOT / output
    if any(p.is_symlink() for p in [output, *output.parents]):
        raise ValueError('output has symlink ancestor')
    output.mkdir(parents=True, exist_ok=False)
    save(output / 'attempt.json', {'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                 'protocol': str(protocol_path), 'pid': os.getpid()})
    worker = None; costs = []; summaries = {}; generated = []; worker_cpu = 0.; unknown = False
    report = {'status': 'incomplete', 'scientific_pass': False, 'final_consumed': False,
              'conditions': summaries, 'generations': generated}
    pins = None
    try:
        protocol, pins, rows, groups, previous, spec, free = preflight(protocol_path)
        save(output / 'provenance.json', {'code_commit': subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip(),
             'source_sha256': pins, 'model_revision': protocol['model_revision'], 'seed': 0,
             'free_memory_bytes_at_start': free, 'cpu_threads': 4, 'device': 'cpu'})
        consume(protocol_path, Path(protocol['local_assets_root']) / 'runs/phase3-consumed', output)
        worker = resident_factory(Path(protocol['runtime_python']), module='rwsp.reward_diagnostic_worker')

        def call(stage, job, generation=False):
            nonlocal worker_cpu
            wall = min(30 if generation else 90, 600 - (time.monotonic() - started) - 5)
            cpu = min(120 if generation else 360, 2400 - worker_cpu - (time.process_time() - controller_started) - 20)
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
            save(output / (stage + '.json'), result)
            if sum(p.stat().st_size for p in output.iterdir() if p.is_file()) > 8388608 - 65536:
                raise ValueError('artifact byte cap exceeded')
            return result

        init = call('cpu_load', {'action': 'init', 'runtime_lock': str(ROOT / protocol['runtime_lock']),
            'runtime_lock_sha256': protocol['runtime_lock_sha256'],
            'runtime_venv': str(Path(protocol['runtime_python']).parent.parent), 'device': 'cpu', 'cpu_threads': 4,
            'target_path': str(Path(protocol['local_assets_root']) / protocol['target_path']),
            'expected_base_hashes': {x['name']: x['base_sha256'] for x in spec['tensors']},
            'checkpoint_sha256': spec['checkpoint_sha256']})
        report['runtime'] = init['runtime']
        for condition in protocol['conditions']:
            result = call(condition, {'action': 'condition', 'condition': condition, 'rows': rows, 'previous': previous})
            if not result['passed']:
                report['diagnostic_failure'] = result.get('error', 'parity failed')
                raise ValueError('diagnostic failed; variants stopped')
            summaries[condition] = summarize(result['records'], groups)
        by_id = {r['id']: r for r in rows}
        for condition in ('original', 'prefill'):
            for index, identifier in enumerate(ANCHORS):
                generated.append(call(f'generate-{condition}-{index}', {'action': 'generate', 'condition': condition,
                                                                      'row': by_id[identifier]}, generation=True))
        report['status'] = 'complete'
    except BaseException as error:
        report.update(status='failed', error_type=type(error).__name__, error=str(error)[:2000])
        if isinstance(error, WorkerFailure):
            unknown = error.unknown_quiescence
            if not any(c.get('failed') for c in costs):
                costs.append({'stage': 'worker_start', 'failed': True,
                              'elapsed_seconds': error.elapsed, 'worker_cpu_seconds': error.process_cpu,
                              'conservative_cpu_seconds': error.conservative_cpu})
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            report['interrupted'] = True
            # Interrupted in-flight work has no returned per-stage CPU measurement.
            # Charge a conservative whole-study physical CPU bound and flag unknown.
            unknown = True
            costs.append({'stage': 'interrupt', 'failed': True,
                          'conservative_cpu_seconds': (time.monotonic() - started) * (os.cpu_count() or 1)})
    finally:
        cleanup_started = time.monotonic()
        try:
            if worker is not None:
                worker.close()
        except BaseException as error:
            unknown = True; report['cleanup_error'] = str(error)[:2000]; report['status'] = 'failed'
        cleanup_elapsed = time.monotonic() - cleanup_started
        if pins is not None:
            try:
                verify_sources(pins)
            except Exception as error:
                report.update(status='failed', source_error=str(error))
        controller_cpu = time.process_time() - controller_started
        # Successful stage process CPU and controller CPU are disjoint; cleanup is conservatively charged.
        cleanup_cpu_bound = cleanup_elapsed * (os.cpu_count() or 1)
        failed_charges = sum(c.get('conservative_cpu_seconds') or 0 for c in costs if c.get('failed'))
        total_cpu = worker_cpu + controller_cpu + cleanup_cpu_bound + failed_charges
        elapsed = time.monotonic() - started
        if elapsed > 600 or total_cpu > 2400 or cleanup_elapsed > 5:
            report.update(status='failed', resource_budget_exceeded=True)
        report.update(total_wall_seconds=elapsed, controller_cpu_seconds=controller_cpu,
                      successful_worker_cpu_seconds=worker_cpu, cleanup_wall_seconds=cleanup_elapsed,
                      cleanup_cpu_bound=cleanup_cpu_bound, failed_conservative_cpu_seconds=failed_charges,
                      charged_cpu_seconds=total_cpu, gpu_reservation_seconds=0., accounting_complete=not unknown,
                      unknown_quiescence=unknown)
        final_bytes = len(canonical_json(costs)) + len(canonical_json(report)) + 2
        if final_bytes + sum(p.stat().st_size for p in output.iterdir() if p.is_file()) > 8388608:
            report.update(status='failed', artifact_budget_exceeded=True)
        save(output / 'costs.json', costs)
        save(output / 'report.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol', type=Path, default=ROOT / PROTOCOL)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = run(args.protocol.resolve(), args.output)
    print(json.dumps(result))
    return 0 if result['status'] == 'complete' and result['accounting_complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
