"""Fixed trusted inert-data worker. Only admission can reach the two requests."""
import hashlib
import math
import os
import resource
import sys
import time

from . import rocm_source_intake_contract as c
from . import rocm_prepare_provenance as p
from .rocm_source_intake_admission import admission, limits
from .rocm_source_intake_archive import commit_metadata, inspect_archive
from .rocm_source_intake_http import capture, IntakeError
from .targets import canonical_json, strict_json


class Sink:
    def __init__(self, name, ledger, deadline):
        if name not in ('commit.json', 'source.tar.gz'):
            raise ValueError('ARTIFACT_NAME')
        self.name, self.ledger, self.deadline = name, ledger, deadline
        self.size, self.digest = 0, hashlib.sha256()
        self.parent = p.fs.open_absolute(str(c.EVIDENCE), p.fs.Budget(deadline))
        directory = self.parent.__enter__()
        try:
            self.fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                              0o600, dir_fd=directory)
        except BaseException:
            self.parent.__exit__(*sys.exc_info())
            raise

    def __enter__(self):
        return self

    def write(self, data):
        p.check(self.deadline)
        if not isinstance(data, bytes) or self.ledger[0] + len(data) > c.RETAINED_BYTES:
            raise ValueError('RETENTION_CAP')
        self.ledger[0] += len(data)  # reserve even if a subsequent write fails
        view = memoryview(data)
        while view:
            p.check(self.deadline)
            count = os.write(self.fd, view)
            if count <= 0:
                raise OSError('ARTIFACT_WRITE')
            self.digest.update(view[:count])
            self.size += count
            view = view[count:]

    def __exit__(self, *error):
        try:
            os.fsync(self.fd)
        finally:
            os.close(self.fd)
            self.parent.__exit__(*error)

    def pin(self):
        return {'size_bytes': self.size, 'sha256': self.digest.hexdigest()}


def _released(admitted, deadline):
    p.private(c, c.EVIDENCE / 'release.json', 'file')
    release = strict_json(p.read(c.EVIDENCE / 'release.json', c.META_CAP, deadline))
    if not isinstance(release, dict) or set(release) != {'admission', 'main_deadline'} or release['admission'] != admitted:
        raise ValueError('RELEASE')
    shared = release['main_deadline']
    if type(shared) is not float or not math.isfinite(shared) or not time.monotonic() < shared <= deadline:
        raise ValueError('RELEASE_DEADLINE')
    return shared


def _archive(pin, deadline):
    with p.fs.open_absolute(str(c.EVIDENCE), p.fs.Budget(deadline)) as parent:
        with p.fs.regular_fd(parent, 'source.tar.gz', p.fs.Budget(deadline)) as fd:
            before = p.fs.identity(os.fstat(fd))
            with os.fdopen(os.dup(fd), 'rb') as stream:
                summary = inspect_archive(stream, deadline)
            after = os.stat('source.tar.gz', dir_fd=parent, follow_symlinks=False)
            if (p.fs.identity(os.fstat(fd)) != before or p.fs.identity(after) != before
                    or summary['compressed_bytes'] != pin['size_bytes']
                    or summary['compressed_sha256'] != pin['sha256']):
                raise ValueError('ARTIFACT_CHANGED')
            return summary


def acquire(deadline):
    """Called only by the admitted worker; tests replace transport with inert fixtures."""
    ledger = [4 * c.META_CAP]  # latch, release, worker and controller receipts
    report = {'status': 'incomplete', 'stage': 'COMMIT_REQUEST', 'http_status': None,
              'commit': None, 'archive': None, 'artifacts': {}, 'requests_started': 0,
              'retained_reserved_bytes': ledger[0], 'reason': None}
    try:
        for index, name in enumerate(('commit.json', 'source.tar.gz')):
            report['stage'] = 'COMMIT_REQUEST' if index == 0 else 'ARCHIVE_REQUEST'
            with Sink(name, ledger, deadline) as sink:
                report['requests_started'] += 1
                http = capture(index, sink, deadline)
            pin = sink.pin()
            report['artifacts'][name] = pin
            report['http_status'] = http['status']
            report['stage'] = 'COMMIT_PARSE' if index == 0 else 'ARCHIVE_PARSE'
            if index == 0:
                data = p.read(c.EVIDENCE / name, 1024**2, deadline)
                if len(data) != pin['size_bytes'] or p.sha(data) != pin['sha256']:
                    raise ValueError('ARTIFACT_CHANGED')
                report['commit'] = commit_metadata(data, deadline)
            else:
                report['archive'] = _archive(pin, deadline)
        report.update(status='complete', stage='COMPLETE')
    except BaseException as error:
        report['reason'] = error.reason if isinstance(error, IntakeError) else 'stage_failure'
        report['http_status'] = error.status if isinstance(error, IntakeError) else None
        # Partial/quarantined data is never an accepted source artifact.
        report.update(commit=None, archive=None, artifacts={})
    report['retained_reserved_bytes'] = ledger[0]
    return report


def main():
    started = getattr(sys, '_rwsp_source_started', time.monotonic())
    try:
        limits()
        admitted = admission(started + c.MAIN_SECONDS, worker=True)
        deadline = _released(admitted, started + c.MAIN_SECONDS)
        report = acquire(deadline)
        post = True
        try:
            if admission(deadline, worker=True) != admitted:
                raise ValueError('SOURCE_POST')
        except BaseException:
            post = False
            report.update(status='incomplete', stage='SOURCE_POST', reason='stage_failure',
                          commit=None, archive=None, artifacts={})
        from .rocm_prepare_ipc import process_identity
        usage = resource.getrusage(resource.RUSAGE_SELF)
        value = {'admission': admitted, 'pid': os.getpid(), 'start': process_identity(os.getpid())['start'],
                 'post_admission': post, 'report': report, 'wall_seconds': time.monotonic() - started,
                 'cpu_seconds': usage.ru_utime + usage.ru_stime,
                 'accounting_scope': 'worker bootstrap after initial stdlib through postadmission; serialization/write excluded'}
        payload = canonical_json(value)
        if len(payload) > c.META_CAP:
            raise ValueError('REPORT_CAP')
        view = memoryview(payload)
        while view:
            p.check(deadline)
            count = os.write(1, view)
            if count <= 0:
                raise OSError('REPORT_WRITE')
            view = view[count:]
        return 0 if report['status'] == 'complete' else 1
    except BaseException:
        try:
            os.write(2, b'SOURCE_WORKER_FAILURE\n')
        except OSError:
            pass
        return 1
