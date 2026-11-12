"""One frozen, host-only HIP surgeon attempt; no GPU imports in the controller."""
import argparse
import json
import math
import os
from pathlib import Path
import resource
import signal
import sys
import time
from datetime import datetime, timezone

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = 'rwsp'
from .targets import canonical_json, read_regular, strict_json
from .training_smoke import ROOT, digest, write_json, source_identity, prepare, _hash_worker_artifacts
from .surgeon_rocm_runtime import inside_preflight, seal_runtime, verify_runtime_seal, check_expected_processes

PROTOCOL = Path('experiments/20261112-surgeon-rocm-smoke-v3/protocol.toml')
OUTPUT = ROOT / 'runs/phase4-surgeon-rocm-v3'
CPU_LEDGER = Path('/home/openclaw/repos/rwsp-phase4-containerfix/runs/phase4-surgeon-accounting-v1/ledger.json')
CPU_LEDGER_SHA = '7b21b60e8b2392c14264f5418b9ec8b2c5a9f75fd179def2e1f858b79306a815'
CPU_SOURCE = {'commit': '456755c549ccb0c260e0b6685af7f87c5c3f9f28',
              'tracked_sha256': '2d0f105bc8ac81470360a05d078144234cb9fe838a0db8bc5ee19c9ff160f3e7'}


def _cpu_evidence():
    payload = read_regular(CPU_LEDGER, 1048576)
    ledger = strict_json(payload)
    if digest(payload) != CPU_LEDGER_SHA or ledger.get('source') != CPU_SOURCE:
        raise ValueError('accepted CPU predecessor identity mismatch')
    result = ledger.get('result', {})
    if ledger.get('status') != 'ok' or ledger.get('accounting_complete') is not True or result.get('verifier_calls') != 16:
        raise ValueError('accepted corrected CPU predecessor not successful/complete')
    return {'ledger_sha256': CPU_LEDGER_SHA, 'source': CPU_SOURCE}


def _review_gate(source):
    gate = strict_json(read_regular(ROOT / 'runs/reviews/phase4-rocm-v3-code-approval.json', 65536))
    if set(gate) != {'status', 'commit', 'tracked_sha256', 'review_raw_sha256', 'design_head'}:
        raise ValueError('invalid code review approval contract')
    if gate['status'] != 'GO' or any(gate[key] != source[key] for key in ('commit', 'tracked_sha256')):
        raise ValueError('actual code review approval missing for current source')
    if gate['design_head'] != '9b0e758b3d343d28116ca32d20351fca41e5dc2a':
        raise ValueError('design approval identity mismatch')
    from .targets import require_hash
    require_hash(gate['review_raw_sha256'])
    raw = read_regular(ROOT / 'runs/reviews/phase4-rocm-v3-code-review.jsonl', 64 * 1024**2)
    if digest(raw) != gate['review_raw_sha256']:
        raise ValueError('actual code review raw evidence hash mismatch')
    return gate


def _preflight(output, deadline):
    from .doctor import resource_snapshot
    from .operational import committed_protocol
    protocol = committed_protocol(ROOT / PROTOCOL)
    source = source_identity()
    approval, cpu = _review_gate(source), _cpu_evidence()
    snapshot = resource_snapshot(ROOT)
    if snapshot['memory'] is None or snapshot['memory']['available_bytes'] < 32 * 1024**3:
        raise ValueError('insufficient available host RAM; service unchanged')
    if snapshot['disk'] is None or snapshot['disk']['free_bytes'] < 40 * 1024**3:
        raise ValueError('insufficient free disk')
    observation = read_regular(ROOT / protocol['runtime']['observation_manifest'], 65536)
    if digest(observation) != protocol['runtime']['observation_manifest_sha256']:
        raise ValueError('runtime observation manifest mismatch')
    for section, filename, field in [('data', 'docs/phase4/synthetic-data-manifest.json', 'manifest_sha256'),
                                     ('model', 'docs/phase4/model-init-manifest.json', 'revision_sha256')]:
        if digest(read_regular(ROOT / filename, 65536)) != protocol[section][field]:
            raise ValueError('fixture manifest mismatch')
    prepare(reward_only=True)
    runtime = seal_runtime(deadline - 95)
    write_json(output / 'runtime-seal.json', runtime)
    provenance = {'schema_version': 1, 'started_utc': datetime.now(timezone.utc).isoformat(), 'source': source,
                  'protocol_sha256': digest(read_regular(ROOT / PROTOCOL, 65536)), 'experiment_id': protocol['experiment_id'],
                  'cpu_predecessor': cpu, 'code_review': approval, 'resources_before': snapshot,
                  'runtime_seal_sha256': digest(canonical_json(runtime) + b'\n'), 'network': False, 'tools': False}
    write_json(output / 'provenance.json', provenance)
    # Runtime manifest and all execution-dependent pins exist before service launch.
    job = {'output': str(output), 'source': source, 'protocol_sha256': provenance['protocol_sha256'],
           'runtime_seal_sha256': provenance['runtime_seal_sha256'],
           'deadline_monotonic': min(time.monotonic() + 550, deadline - 95)}
    if job['deadline_monotonic'] <= time.monotonic():
        raise TimeoutError('preflight exhausted admission time')
    write_json(output / 'job.json', job)
    return source, runtime


def _usage():
    self_usage, children = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return self_usage.ru_utime + self_usage.ru_stime + children.ru_utime + children.ru_stime


def _worker_result(output):
    result = strict_json(read_regular(output / 'worker-result.json', 1048576))
    if result.get('status') != 'ok' or result.get('verifier_calls') != 16 or result.get('gpu_device_placement_verified') is not True:
        raise ValueError('GPU worker result failed or incomplete')
    for field in ('model_restore_exact', 'patch_restore_exact', 'base_restore_exact'):
        if result.get(field) is not True:
            raise ValueError('GPU restore evidence missing')
    for field in ('gpu_initialization_to_final_sync_wall_seconds', 'descendant_cpu_seconds', 'allocator_peak_allocated_bytes', 'allocator_peak_reserved_bytes'):
        value = result.get(field)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError('GPU worker accounting missing/invalid')
    return result


def _final_validation(source, runtime, output, deadline):
    """Interrupt trusted synchronous integrity work within the final outer reserve."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('outer deadline before final validation')
    previous = signal.getsignal(signal.SIGALRM)
    previous_timer = signal.getitimer(signal.ITIMER_REAL)
    if previous_timer != (0.0, 0.0):
        raise ValueError('final validation requires an unoccupied deadline timer')
    signal.signal(signal.SIGALRM, _deadline)
    signal.setitimer(signal.ITIMER_REAL, remaining)
    try:
        if source is not None and source_identity() != source:
            raise ValueError('source changed during GPU attempt')
        if runtime is not None:
            verify_runtime_seal(runtime, deadline)
        artifacts = _hash_worker_artifacts(output)
        if time.monotonic() >= deadline:
            raise TimeoutError('outer deadline during final validation')
        return artifacts
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        signal.setitimer(signal.ITIMER_REAL, *previous_timer)


def run(output=OUTPUT):
    if output != OUTPUT or any(path.is_symlink() for path in (ROOT / 'runs', output)) or output.exists():
        raise ValueError('fixed fresh ROCm output required')
    started, cpu_started = time.monotonic(), _usage()
    deadline = started + 650
    output.parent.mkdir(exist_ok=True)
    with (output.parent / (output.name + '.attempt.json')).open('xb') as stream:
        stream.write(canonical_json({'experiment_id': 'exp-surgeon-rocm-smoke-v3',
                                     'protocol_sha256': digest(read_regular(ROOT / PROTOCOL, 65536))}))
    output.mkdir(mode=0o700)
    source = runtime = worker = None
    service, artifacts, failure = {}, {}, None
    try:
        source, runtime = _preflight(output, deadline)
        from .surgeon_rocm_lifecycle import service_run
        service_started = time.monotonic()
        service = service_run(output / 'job.json', output, deadline)
        service['reservation_wall_seconds_upper_bound'] = time.monotonic() - service_started
        write_json(output / 'service.json', service)
        if service.get('status') != 'ok' or service.get('cleanup_confirmed') is not True:
            raise ValueError('GPU unit execution/accounting/cleanup failed')
        worker = _worker_result(output)
    except Exception as error:
        failure = f'{type(error).__name__}: {error}'[:2000]
    # Final validation remains accounted and has an absolute outer-deadline watchdog.
    final_valid = False
    try:
        artifacts = _final_validation(source, runtime, output, deadline)
        final_valid = True
    except Exception as error:
        failure = failure or f'final validation: {type(error).__name__}: {error}'[:2000]
    unit_cpu = (service.get('terminal_stats') or {}).get('cpu_seconds')
    outer_cpu = _usage() - cpu_started
    measured_unit = type(unit_cpu) in (int, float) and math.isfinite(unit_cpu) and unit_cpu >= 0
    charged = outer_cpu + (unit_cpu if measured_unit else 600)
    wall = time.monotonic() - started
    memory = (service.get('terminal_stats') or {}).get('memory_peak_bytes')
    measured_memory = type(memory) is int and 0 <= memory < 2**64 - 1
    complete = (final_valid and measured_unit and measured_memory
                and service.get('resource_accounting_complete') is True
                and service.get('cleanup_confirmed') is True)
    if wall > 650 or charged > 1200:
        failure, complete = failure or 'outer resource cap exceeded', False
    ledger = {'schema_version': 1, 'experiment_id': 'exp-surgeon-rocm-smoke-v3', 'backend': 'rocm_host',
              'status': 'ok' if complete and not failure and worker is not None else 'error', 'failure': failure, 'accounting_complete': complete,
              'wall_seconds': wall, 'charged_cpu_seconds': charged, 'outer_self_reaped_client_cpu_seconds': outer_cpu,
              'unit_cpu_seconds': unit_cpu if measured_unit else None,
              'unit_memory_peak_bytes': memory if measured_memory else None,
              'unknown_cpu_charge_note': None if measured_unit else '600 seconds is a conservative charging convention, not a proven upper bound; accounting incomplete.',
              'unmeasured_unit_conservative_charge_seconds': None if measured_unit else 600,
              'source': source, 'service': service, 'result': worker, 'scientific_pass': False,
              'scope': 'Host ROCm tiny engineering only; container/CUDA/rental unmeasured.',
              'accounting_exclusion': 'Final ledger/manifest construction and serialization, hashing new ledger and CLI formatting after snapshots.'}
    write_json(output / 'ledger.json', ledger)
    payload = read_regular(output / 'ledger.json', 1048576)
    artifacts['ledger.json'] = {'size_bytes': len(payload), 'sha256': digest(payload)}
    write_json(output / 'artifact-manifest.json', {'schema_version': 1, 'files': artifacts})
    return ledger


def _deadline(signum, frame):
    raise TimeoutError('ROCm operational deadline exhausted')


def worker(job_path):
    job = strict_json(read_regular(job_path, 1048576))
    if set(job) != {'output', 'source', 'protocol_sha256', 'runtime_seal_sha256', 'deadline_monotonic'}:
        raise ValueError('invalid fixed GPU job')
    output = Path(job['output'])
    if output != OUTPUT or job_path != output / 'job.json':
        raise ValueError('unowned GPU job/output')
    remaining = job['deadline_monotonic'] - time.monotonic()
    if not 0 < remaining <= 550:
        raise ValueError('invalid GPU worker deadline')
    signal.signal(signal.SIGALRM, _deadline)
    signal.setitimer(signal.ITIMER_REAL, remaining)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (128 * 1024**2, 128 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (580, 580))
    namespace = inside_preflight()
    if source_identity() != job['source'] or digest(read_regular(ROOT / PROTOCOL, 65536)) != job['protocol_sha256']:
        raise ValueError('GPU job source/protocol mismatch')
    seal_payload = read_regular(output / 'runtime-seal.json', 1048576)
    if digest(seal_payload) != job['runtime_seal_sha256']:
        raise ValueError('GPU runtime seal identity mismatch')
    # Admission hash seal was measured by controller; worker verifies it before imports too.
    verify_runtime_seal(strict_json(seal_payload), job['deadline_monotonic'])
    write_json(output / 'namespace.json', namespace)
    reservation = time.monotonic()
    from .training_smoke import train_worker
    result = train_worker(output, rocm=True)
    import torch
    torch.cuda.synchronize()
    check_expected_processes()
    descendants = resource.getrusage(resource.RUSAGE_CHILDREN)
    result.update(gpu_initialization_to_final_sync_wall_seconds=time.monotonic() - reservation,
                  allocator_peak_allocated_bytes=torch.cuda.max_memory_allocated(0),
                  allocator_peak_reserved_bytes=torch.cuda.max_memory_reserved(0),
                  peak_worker_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                  descendant_cpu_seconds=descendants.ru_utime + descendants.ru_stime,
                  gpu_device_placement_verified=True)
    if result['allocator_peak_reserved_bytes'] > 8 * 1024**3:
        raise ValueError('GPU caching allocator cap exceeded')
    write_json(output / 'worker-result.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', nargs='?', choices=['run'], default='run')
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--worker', type=Path)
    args = parser.parse_args()
    if args.worker is not None:
        try:
            worker(args.worker)
        except Exception as error:
            # Own fixed destination only; malformed jobs never choose the failure path.
            if OUTPUT.is_dir():
                write_json(OUTPUT / 'worker-failure.json', {'status': 'error', 'error': str(error)[:2000], 'type': type(error).__name__})
            raise
        return 0
    result = run(args.output)
    print(json.dumps(result, allow_nan=False))
    return 0 if result['status'] == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
