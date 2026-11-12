"""Fixed identity entry. No arguments, path, command or budget overrides."""
import math
import os
import resource
import sys
import time

from . import rocm_image_identity_contract as c
from . import rocm_prepare_provenance as p
from .rocm_prepare_clients import Clients, ClientError
from .rocm_image_identity_admission import _admission, _observe, _Publisher
from .rocm_image_identity_worker import _limits
from .targets import canonical_json, strict_json


def _client_record(record):
    return {key: record[key] for key in ('pid', 'stdout_bytes', 'stderr_bytes', 'waited',
            'wall_seconds', 'returncode', 'cleanup', 'stream_states', 'worker_identity') if key in record}


def _report_valid(report):
    fields = {'status', 'reason', 'rows', 'attempted', 'not_attempted', 'target_opens',
              'target_stats', 'bytes_read', 'sentinel_requests', 'atomic_snapshot', 'atime_may_change'}
    if not isinstance(report, dict) or set(report) != fields:
        return False
    reasons = {'NONE', 'TYPE', 'OWNERSHIP', 'DEADLINE', 'OPEN_CAP', 'STAT_CAP', 'IO',
               'FILE_CHANGED', 'ANCESTOR_CHANGED', 'NAME_CHANGED', 'TRUNCATED', 'ELF',
               'BYTE_CAP', 'SENTINEL_CAP', 'GREW', 'SIZE'}
    if (report['reason'] not in reasons or report['atomic_snapshot'] is not False
            or report['atime_may_change'] is not True):
        return False
    for key, maximum in (('attempted', 2), ('not_attempted', 2), ('target_opens', 6),
                         ('target_stats', 32), ('bytes_read', 256 * 1024**2), ('sentinel_requests', 2)):
        if type(report[key]) is not int or not 0 <= report[key] <= maximum:
            return False
    if report['attempted'] + report['not_attempted'] != 2 or not isinstance(report['rows'], list):
        return False
    complete = report['status'] == 'complete'
    if report['status'] not in ('complete', 'incomplete') or complete != (report['reason'] == 'NONE'):
        return False
    if len(report['rows']) != (2 if complete else 0):
        return False
    return all(_row_valid(row, index) for index, row in enumerate(report['rows']))


def _row_valid(row, index):
    if not isinstance(row, dict) or set(row) != {'index', 'sha256', 'bytes', 'before', 'after', 'ancestors'}:
        return False
    digest = row['sha256']
    if (row['index'] != index or type(row['bytes']) is not int or not 4 <= row['bytes'] <= c.FILE_BYTES
            or not isinstance(digest, str) or len(digest) != 64
            or any(character not in '0123456789abcdef' for character in digest)):
        return False
    ancestors = row['ancestors']
    if not isinstance(ancestors, list) or len(ancestors) != 4 or row['before'] != row['after']:
        return False
    keys = {'mode', 'dev', 'ino', 'uid', 'gid', 'nlink', 'size', 'mtime_ns', 'ctime_ns'}
    return all(isinstance(value, dict) and set(value) == keys
               and all(type(number) is int for number in value.values())
               for value in [row['before'], row['after']] + ancestors)


def _result(code, stdout, stderr, record, known, admission):
    if len(stdout) > c.REPORT_BYTES or len(stderr) > c.STDERR_BYTES:
        raise ValueError('identity per-stream cap')
    if record.get('stream_states') != {'stdout': 'eof', 'stderr': 'eof'}:
        raise ValueError('identity stream held or not closed')
    pid = record['pid']
    if set(known) != {pid} or known[pid]['start'] != record['worker_identity']['start']:
        raise ValueError('identity unexpected descendant history')
    if not record['cleanup']['confirmed_absent']:
        raise ValueError('identity worker absence unproven')
    value = strict_json(stdout)
    if not isinstance(value, dict) or canonical_json(value) != stdout:
        raise ValueError('identity report malformed or trailing')
    expected = {'admission', 'pid', 'start', 'report', 'worker_wall_seconds', 'worker_cpu_seconds'}
    if (set(value) != expected or value['admission'] != admission or value['pid'] != pid
            or value['start'] != record['worker_identity']['start']):
        raise ValueError('identity report provenance differs')
    for key, maximum in (('worker_wall_seconds', 10), ('worker_cpu_seconds', 5)):
        number = value[key]
        if type(number) not in (int, float) or not math.isfinite(number) or not 0 <= number <= maximum:
            raise ValueError('ACCOUNTING')
    report = value['report']
    if not _report_valid(report) or code != (0 if report['status'] == 'complete' else 1):
        raise ValueError('identity report schema or exit differs')
    return value


def main():
    started = getattr(sys, '_rwsp_identity_started', time.monotonic())
    deadline = started + c.MAIN_SECONDS
    outer = deadline + c.CLEANUP_SECONDS
    clients = None
    publisher = None
    final = {'status': 'failed', 'retry': False, 'cleanup': None, 'error_type': None,
             'aggregate_cpu_seconds': None, 'aggregate_cpu_reason': 'scopes may overlap; not summed',
             'worker_cpu_seconds': None, 'worker_wait_usage': None, 'worker_wall_seconds': None,
             'missing_worker_accounting_reason': 'worker report not accepted',
             'attempt': c.ATTEMPT, 'first_failure': None, 'cleanup_failures': []}
    try:
        _limits(False)
        admission = _admission(deadline)
        # Directory creation is exclusive; no failed or interrupted attempt is reused.
        with p.fs.open_absolute(str(c.ROOT / 'runs'), p.fs.Budget(deadline)) as parent:
            os.mkdir(c.EVIDENCE.name, 0o700, dir_fd=parent)
        publisher = _Publisher(deadline)
        publisher.write('consumed', b'one attempt; no retry\n')
        publisher.write('source-admission.json', canonical_json(admission))
        clients = Clients()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('identity admission deadline')
        code, stdout, stderr = clients.run(c.bootstrap(True), deadline, seconds=remaining,
                                          cap=c.REPORT_BYTES, observe=_observe)
        record = clients.records[-1]
        final['cleanup'] = record['cleanup']
        result = _result(code, stdout, stderr, record, clients.known, admission)
        if _admission(deadline, worker=True) != admission:
            raise ValueError('post source admission differs')
        publisher.write('report.json', stdout)
        final.update(status=result['report']['status'], worker_cpu_seconds=result['worker_cpu_seconds'],
                     worker_wait_usage=record['waited'], worker_wall_seconds=result['worker_wall_seconds'],
                     missing_worker_accounting_reason=None, first_failure=(None if result['report']['status'] == 'complete' else result['report']['reason']),
                     stdout_bytes=len(stdout), stderr_bytes=len(stderr),
                     stderr_sha256=p.sha(stderr), client_records=[_client_record(row) for row in clients.records],
                     protocol_sha256=admission['protocol_sha256'], execution_head=admission['execution_head'])
    except BaseException as error:
        final['error_type'] = 'CONTROLLER_FAILURE'
        final['first_failure'] = 'CONTROLLER_FAILURE'
        if isinstance(error, ClientError):
            final['failed_client'] = _client_record(error.record)
    finally:
        if clients is not None:
            # The same fixed reserve covers cleanup and publication, never another10s.
            try:
                final['cleanup'] = clients.cleanup(outer)
            except BaseException as error:
                final['cleanup'] = {'confirmed_absent': False, 'errors': ['CLEANUP_FAILURE'], 'waited': []}
            if not final['cleanup']['confirmed_absent']:
                final['cleanup_failures'].append('ABSENCE_UNPROVEN')
                final['status'] = 'cleanup_incomplete'
            final['client_records'] = [_client_record(row) for row in clients.records]
            try:
                clients.close()
            except BaseException as error:
                final['status'] = 'cleanup_incomplete'
                final['cleanup_failures'].append('CLOSE_FAILURE')
        now = resource.getrusage(resource.RUSAGE_SELF)
        final.update(controller_wall_seconds=time.monotonic() - started,
                     controller_cpu_seconds=now.ru_utime + now.ru_stime,
                     controller_inblock=now.ru_inblock, controller_oublock=now.ru_oublock,
                     controller_accounting_scope='CPU/blocks process start through receipt preparation; final serialization/write excluded',
                     controller_wall_scope='bootstrap after initial stdlib imports through receipt preparation')
        if publisher is not None:
            try:
                publisher.deadline = outer
                publisher.write('controller-final.json', canonical_json(final))
            except BaseException:
                return 1  # consumed partial evidence remains; no false successful receipt
    return 0 if final['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
