"""Bounded readiness lifecycle for new trusted task adapters; no model-specific scoring."""
from dataclasses import dataclass
import os
from pathlib import Path
import resource
import signal
import time

from . import reward_diagnostic as diagnostic
from .search_worker import Resident, WorkerFailure
from .targets import canonical_json


@dataclass(frozen=True)
class Limits:
    """Legacy defaults; a new reviewed adapter may only supply its frozen bounds."""
    total_wall: int = 300
    total_cpu: int = 1200
    stage_wall: int = 90
    stage_cpu: int = 360


@dataclass(frozen=True)
class Adapter:
    """Trusted finite batch plan; default configuration preserves legacy jobs."""
    limits: Limits = Limits()
    worker_module: str = 'rwsp.task_readiness_worker'
    batches: object = None
    runtime_validator: object = None
    condition_name: str = 'composition'


class Attempt:
    """Own one worker, source pins and accounting through success and failure."""
    def __init__(self, output, resident_factory, limits=Limits()):
        self.limits = limits
        self.output = output
        self.factory = resident_factory
        self.started, self.controller_started = time.monotonic(), time.process_time()
        self.worker = None
        self.pins = None
        self.costs = []
        self.worker_cpu = self.preflight_cpu = 0.
        self.unknown = False
        self.report = {'status': 'incomplete', 'scientific_pass': False, 'final_consumed': False}

    def call(self, stage, job):
        """Admit against remaining total budget; Resident enforces pending deadlines."""
        started, controller = time.monotonic(), time.process_time()
        wall = min(self.limits.stage_wall, self.limits.total_wall - (time.monotonic() - self.started) - 5)
        cpu = min(self.limits.stage_cpu, self.limits.total_cpu - self.worker_cpu - self.preflight_cpu
                  - (time.process_time() - self.controller_started) - 20)
        if wall <= 0 or cpu < 2:
            raise ValueError('overall budget cannot admit stage')
        result, elapsed, spent = self.worker.call(job, seconds=wall, cpu_seconds=cpu)
        self.worker_cpu += spent
        self.costs.append({'stage': stage, 'elapsed_seconds': elapsed, 'worker_cpu_seconds': spent})
        raw = canonical_json(result)
        self.costs[-1]['response_bytes'] = len(raw) + 1
        if len(raw) + 1 > 1048576:
            raise ValueError('worker response byte cap exceeded')
        diagnostic.save(self.output / (stage + '.json'), result)
        if sum(item.stat().st_size for item in self.output.iterdir()) > 8388608 - 65536:
            raise ValueError('artifact byte cap exceeded')
        self.costs[-1]['controller_cpu_seconds'] = time.process_time() - controller
        self.costs[-1]['elapsed_seconds'] = time.monotonic() - started
        if self.costs[-1]['elapsed_seconds'] > wall or spent + self.costs[-1]['controller_cpu_seconds'] > cpu:
            raise ValueError('stage budget exceeded including controller serialization')
        return result

    def prepare(self, preflight):
        """Pure identity/data work precedes latch and worker, including failed-child costs."""
        started = time.monotonic()
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        signal.setitimer(signal.ITIMER_REAL, min(self.limits.stage_wall, self.limits.total_wall - (started - self.started) - 5))
        try:
            prepared = preflight()
            self.pins = prepared['pins']
            return prepared
        finally:
            after = resource.getrusage(resource.RUSAGE_CHILDREN)
            self.preflight_cpu = max(0., after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime)
            elapsed = time.monotonic() - started
            self.costs.append({'stage': 'preflight', 'elapsed_seconds': elapsed,
                               'child_cpu_seconds': self.preflight_cpu})
            if elapsed > self.limits.stage_wall or self.preflight_cpu + time.process_time() - self.controller_started > self.limits.stage_cpu:
                raise ValueError('preflight stage budget exceeded')
            signal.setitimer(signal.ITIMER_REAL, max(.001, self.limits.total_wall - (time.monotonic() - self.started) - 5))

    def fail(self, error):
        self.report.update(status='failed', error_type=type(error).__name__, error=str(error)[:2000])
        if isinstance(error, WorkerFailure):
            self.unknown |= error.unknown_quiescence
            # Resident's failure bound includes that call's work and kill/reap.
            self.costs.append({'stage': 'worker_failure', 'failed': True, 'elapsed_seconds': error.elapsed,
                'worker_cpu_seconds': error.process_cpu,
                'conservative_cpu_seconds': error.conservative_cpu,
                'unknown_quiescence': error.unknown_quiescence})
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            self.report['interrupted'] = True
            self.unknown = True
            self.costs.append({'stage': 'interrupt', 'failed': True,
                'conservative_cpu_seconds': (time.monotonic() - self.started) * (os.cpu_count() or 1)})

    def finish(self):
        """Reap and verify sources before admitting a verdict; unknown cleanup fails closed."""
        started = time.monotonic()
        signal.setitimer(signal.ITIMER_REAL, 5)
        try:
            if self.worker is not None:
                self.worker.close()
            if self.pins is not None:
                diagnostic.verify_sources(self.pins)
        except BaseException as error:
            self.unknown = True
            self.report.update(status='failed', cleanup_error=str(error)[:2000])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        cleanup_wall = time.monotonic() - started
        cleanup_cpu = cleanup_wall * (os.cpu_count() or 1)
        controller_cpu = time.process_time() - self.controller_started
        failed_cpu = sum(item.get('conservative_cpu_seconds') or 0 for item in self.costs if item.get('failed'))
        total_cpu = self.worker_cpu + self.preflight_cpu + controller_cpu + cleanup_cpu + failed_cpu
        wall = time.monotonic() - self.started
        if wall > self.limits.total_wall or total_cpu > self.limits.total_cpu or cleanup_wall > 5:
            self.report.update(status='failed', resource_budget_exceeded=True)
        self.report.update(total_wall_seconds=wall, controller_cpu_seconds=controller_cpu,
            successful_worker_cpu_seconds=self.worker_cpu, preflight_child_cpu_seconds=self.preflight_cpu,
            cleanup_wall_seconds=cleanup_wall, cleanup_cpu_bound=cleanup_cpu,
            failed_conservative_cpu_seconds=failed_cpu, charged_cpu_seconds=total_cpu,
            gpu_reservation_seconds=0., accounting_complete=not self.unknown,
            unknown_quiescence=self.unknown,
            accounting_scope='Runtime/preflight/target preparation, controller, worker and conservative cleanup. '
            'Engineering/review hours excluded. Final metadata writes and CLI after last sample unmeasured.')
        self.costs.append({'stage': 'cleanup', 'elapsed_seconds': cleanup_wall,
                           'conservative_cpu_seconds': cleanup_cpu})
        if self.report['status'] != 'complete' or self.unknown:
            self.report.pop('readiness', None)
        size = sum(item.stat().st_size for item in self.output.iterdir())
        if size + len(canonical_json(self.report)) + len(canonical_json(self.costs)) + 2 > 8388608:
            self.report.update(status='failed', artifact_budget_exceeded=True)
            self.report.pop('readiness', None)
        diagnostic.save(self.output / 'costs.json', self.costs)
        diagnostic.save(self.output / 'report.json', self.report)


def run(output, *, preflight, validate, summarize, decide, resident_factory=Resident, adapter=Adapter()):
    """Task callbacks supply only trusted preparation, validation and finite decisions."""
    limits = adapter.limits
    output = Path(output)
    if any(item.is_symlink() for item in [output, *output.parents]):
        raise ValueError('output has symlink ancestor')
    output.mkdir(parents=True, exist_ok=False)
    attempt = Attempt(output, resident_factory, limits)
    diagnostic.save(output / 'attempt.json', {'pid': os.getpid(),
        'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
    previous = signal.getsignal(signal.SIGALRM)

    def timeout(_signum, _frame):
        raise TimeoutError('readiness wall deadline exceeded')

    signal.signal(signal.SIGALRM, timeout)
    try:
        prepared = attempt.prepare(preflight)
        diagnostic.save(output / 'provenance.json', prepared['provenance'])
        diagnostic.consume(prepared['protocol_path'], prepared['latch_directory'], output)
        attempt.worker = resident_factory(prepared['python'], module=adapter.worker_module)
        init = attempt.call('cpu_load', prepared['init_job'])
        if init['runtime'].get('torch_threads') != 4:
            raise ValueError('worker CPU thread count differs')
        if adapter.runtime_validator is not None:
            adapter.runtime_validator(init['runtime'])
        attempt.report['runtime'] = init['runtime']
        diagnostic.save(output / 'runtime.json', init['runtime'])
        records = []
        jobs = adapter.batches(prepared) if adapter.batches is not None else [
            ('composition', {'action': 'condition', 'rows': prepared['rows']})]
        for stage, job in jobs:
            stage_started, cpu_started = time.monotonic(), time.process_time()
            batch = attempt.call(stage, job)['records']
            # Validate and persist each completed batch before admitting the next.
            records.extend(batch)
            if adapter.batches is not None:
                validate(records, prepared, partial=True)
            cost = attempt.costs[-1]
            cost['elapsed_seconds'] = time.monotonic() - stage_started
            cost['controller_cpu_seconds'] = time.process_time() - cpu_started
            if cost['elapsed_seconds'] > limits.stage_wall or cost['worker_cpu_seconds'] + cost['controller_cpu_seconds'] > limits.stage_cpu:
                raise ValueError('reward stage budget exceeded including validation')
        validate(records, prepared)
        summary = summarize(records, prepared)
        cost['elapsed_seconds'] = time.monotonic() - stage_started
        cost['controller_cpu_seconds'] = time.process_time() - cpu_started
        if cost['elapsed_seconds'] > limits.stage_wall or cost['worker_cpu_seconds'] + cost['controller_cpu_seconds'] > limits.stage_cpu:
            raise ValueError('reward stage budget exceeded including validation')
        attempt.report.update(status='complete', conditions={adapter.condition_name: summary}, readiness=decide(summary))
    except BaseException as error:
        attempt.fail(error)
    finally:
        try:
            attempt.finish()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
    return attempt.report
