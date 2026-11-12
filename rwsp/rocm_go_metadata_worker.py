"""Fixed trusted worker hashes bounded binary bytes; never forks or resolves links."""
import math
import os
import resource
import sys
import time

from . import rocm_go_metadata_contract as c
from .rocm_go_metadata_target import _Target
from .rocm_go_metadata_admission import _admission, _self_credentials
from .targets import canonical_json, strict_json
from . import rocm_prepare_provenance as p


def _limits(worker):
    cpu = 5 if worker else 15
    for kind, value in ((resource.RLIMIT_AS, c.AS_BYTES), (resource.RLIMIT_CPU, cpu),
                        (resource.RLIMIT_FSIZE, 1024**2), (resource.RLIMIT_CORE, 0),
                        (resource.RLIMIT_NOFILE, 32)):
        if resource.getrlimit(kind) != (value, value):
            raise PermissionError('identity bootstrap hard limits differ')
    if os.umask(0o077) != 0o077:
        raise PermissionError('identity bootstrap umask differs')


def _encode_report(value):
    if any(len(canonical_json(row)) > 16384 for row in value['report']['rows']):
        raise ValueError('ROW_CAP')
    data = canonical_json(value)
    if len(data) > c.REPORT_BYTES:
        raise ValueError('REPORT_CAP')
    return data


def _released_deadline(admission, deadline):
    p.private(c, c.EVIDENCE / 'source-admission.json', 'file')
    release = strict_json(p.read(c.EVIDENCE / 'source-admission.json', 256 * 1024, deadline))
    if set(release) != {'source_admission', 'main_deadline'} or release['source_admission'] != admission:
        raise ValueError('RELEASE')
    shared = release['main_deadline']
    if type(shared) is not float or not math.isfinite(shared) or not time.monotonic() < shared <= deadline:
        raise ValueError('RELEASE_DEADLINE')
    return shared


def main():
    started = getattr(sys, '_rwsp_go_metadata_started', time.monotonic())
    try:
        _limits(True)
        admission = _admission(started + c.MAIN_SECONDS, worker=True)
        deadline = _released_deadline(admission, started + c.MAIN_SECONDS)
        identity = _self_credentials(deadline)
        report = _Target(deadline).run()
        post_admission = True
        try:
            if _admission(deadline, worker=True) != admission:
                raise ValueError('POST_ADMISSION')
        except BaseException:
            post_admission = False
            if report['reason'] == 'NONE':
                report['reason'] = 'SOURCE_POST_ADMISSION'
            report.update(status='incomplete', rows=[])
        usage = resource.getrusage(resource.RUSAGE_SELF)
        value = {'admission': admission, 'pid': os.getpid(), 'start': identity['start'],
                 'report': report, 'post_admission': post_admission,
                 'worker_wall_seconds': time.monotonic() - started,
                 'worker_cpu_seconds': usage.ru_utime + usage.ru_stime,
                 'worker_accounting_scope': 'bootstrap after initial stdlib imports through postadmission; output serialization/write excluded'}
        data = _encode_report(value)
        view = memoryview(data)
        while view:
            if time.monotonic() >= deadline:
                raise TimeoutError('OUTPUT_DEADLINE')
            count = os.write(1, view)
            if count <= 0:
                raise OSError('OUTPUT_WRITE')
            view = view[count:]
        return 0 if report['status'] == 'complete' else 1
    except BaseException:
        # If output is impossible or the controller kills us, the consumed latch
        # persists. No target reason is fabricated when no report was received.
        try:
            os.write(2, b'WORKER_FAILURE\n')
        except OSError:
            return 1
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
