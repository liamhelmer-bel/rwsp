"""Fixed trusted metadata worker; never forks, reads payloads or resolves symlinks."""
import os
import resource
import sys
import time

from . import rocm_image_identity_contract as c
from .rocm_image_identity_target import _Target
from .rocm_image_identity_admission import _admission, _self_credentials
from .targets import canonical_json


def _limits(worker):
    cpu = 5 if worker else 15
    for kind, value in ((resource.RLIMIT_AS, c.AS_BYTES), (resource.RLIMIT_CPU, cpu),
                        (resource.RLIMIT_FSIZE, 1024**2), (resource.RLIMIT_CORE, 0)):
        if resource.getrlimit(kind) != (value, value):
            raise PermissionError('identity bootstrap hard limits differ')
    if os.umask(0o077) != 0o077:
        raise PermissionError('identity bootstrap umask differs')


def _encode_report(value):
    data = canonical_json(value)
    if len(data) > c.REPORT_BYTES:
        raise ValueError('REPORT_CAP')
    return data


def main():
    started = getattr(sys, '_rwsp_identity_started', time.monotonic())
    try:
        _limits(True)
        admission = _admission(started + c.MAIN_SECONDS, worker=True)
        identity = _self_credentials(started + c.MAIN_SECONDS)
        report = _Target(started + c.MAIN_SECONDS).run()
        value = {'admission': admission, 'pid': os.getpid(), 'start': identity['start'],
                 'report': report, 'worker_wall_seconds': time.monotonic() - started,
                 'worker_cpu_seconds': resource.getrusage(resource.RUSAGE_SELF).ru_utime
                 + resource.getrusage(resource.RUSAGE_SELF).ru_stime}
        if _admission(started + c.MAIN_SECONDS, worker=True) != admission:
            raise ValueError('POST_ADMISSION')
        data = _encode_report(value)
        view = memoryview(data)
        while view:
            if time.monotonic() >= started + c.MAIN_SECONDS:
                raise TimeoutError('identity worker output deadline')
            view = view[os.write(1, view):]
        return 0 if report['status'] == 'complete' else 1
    except BaseException as error:
        # Exception messages and tracebacks may contain private discovered names.
        os.write(2, b'WORKER_FAILURE\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
