"""Fixed trusted metadata worker; never forks, reads payloads or resolves symlinks."""
import os
import resource
import sys
import time

from . import rocm_input_contract as c
from .rocm_input_inventory import _Inventory
from .rocm_input_provenance import _admission, _self_credentials
from .targets import canonical_json


def _limits(worker):
    cpu = 60 if worker else 80
    for kind, value in ((resource.RLIMIT_AS, c.AS_BYTES), (resource.RLIMIT_CPU, cpu),
                        (resource.RLIMIT_FSIZE, 16 * 1024**2), (resource.RLIMIT_CORE, 0)):
        if resource.getrlimit(kind) != (value, value):
            raise PermissionError('diagnostic bootstrap hard limits differ')
    if os.umask(0o077) != 0o077:
        raise PermissionError('diagnostic bootstrap umask differs')


def _encode_report(value):
    data = canonical_json(value)
    if len(data) > c.REPORT_BYTES:
        report = value['report']
        report.update(status='incomplete', stop='envelope_cap',
                      omitted_rows=report.get('omitted_rows', 0) + len(report['rows']), rows=[])
        report['coverage_gaps'] += 1
        data = canonical_json(value)
        if len(data) > c.REPORT_BYTES:
            raise ValueError('diagnostic summary exceeds fixed cap')
    return data


def main():
    started = getattr(sys, '_rwsp_input_started', time.monotonic())
    try:
        _limits(True)
        admission = _admission(started + c.MAIN_SECONDS, worker=True)
        identity = _self_credentials(started + c.MAIN_SECONDS)
        report = _Inventory(started + c.MAIN_SECONDS).run(c.ROOTS)
        value = {'admission': admission, 'pid': os.getpid(), 'start': identity['start'],
                 'report': report, 'worker_wall_seconds': time.monotonic() - started,
                 'worker_cpu_seconds': resource.getrusage(resource.RUSAGE_SELF).ru_utime
                 + resource.getrusage(resource.RUSAGE_SELF).ru_stime}
        data = _encode_report(value)
        view = memoryview(data)
        while view:
            if time.monotonic() >= started + c.MAIN_SECONDS:
                raise TimeoutError('diagnostic worker output deadline')
            view = view[os.write(1, view):]
        return 0 if report['status'] == 'complete' else 1
    except BaseException as error:
        # Exception messages and tracebacks may contain private discovered names.
        os.write(2, ('diagnostic worker failed: ' + type(error).__name__ + '\n').encode())
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
