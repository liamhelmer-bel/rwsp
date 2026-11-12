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
              'target_stats', 'bytes_read', 'sentinel_requests', 'atomic_snapshot', 'atime_may_change',
              'observations', 'cleanup_failures'}
    if not isinstance(report, dict) or set(report) != fields:
        return False
    reasons = {'NONE', 'TYPE', 'OWNERSHIP', 'DEADLINE', 'OPEN_CAP', 'STAT_CAP', 'IO',
               'FILE_CHANGED', 'ANCESTOR_CHANGED', 'NAME_CHANGED', 'TRUNCATED', 'ELF',
               'BYTE_CAP', 'SENTINEL_CAP', 'GREW', 'SIZE', 'CLEANUP', 'SOURCE_POST_ADMISSION'}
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
    return _observations_valid(report, reasons) and all(
        _row_valid(row, index) for index, row in enumerate(report['rows']))


def _observations_valid(report, reasons):
    failures = report['cleanup_failures']
    if (not isinstance(failures, list) or len(failures) > 6
            or any(reason not in ('TARGET_CLOSE', 'ANCESTOR_CLOSE') for reason in failures)):
        return False
    observations = report['observations']
    if not isinstance(observations, list) or len(observations) != 2:
        return False
    if not all(_observation_valid(row, index, reasons) for index, row in enumerate(observations)):
        return False
    return True


def _numeric_metadata(value):
    keys = {'mode', 'dev', 'ino', 'uid', 'gid', 'nlink', 'size', 'mtime_ns', 'ctime_ns'}
    return isinstance(value, dict) and set(value) == keys and all(type(number) is int for number in value.values())


def _observation_valid(row, index, reasons):
    keys = {'index', 'state', 'reason', 'before', 'after', 'ancestors', 'ancestor_after', 'names'}
    if not isinstance(row, dict) or set(row) != keys or type(row['index']) is not int or row['index'] != index:
        return False
    if row['state'] not in ('not_attempted', 'attempted', 'complete', 'incomplete') or row['reason'] not in reasons:
        return False
    if any(row[key] is not None and not _numeric_metadata(row[key]) for key in ('before', 'after')):
        return False
    for key in ('ancestors', 'ancestor_after', 'names'):
        values = row[key]
        if not isinstance(values, list) or len(values) > 4 or not all(_numeric_metadata(value) for value in values):
            return False
    return True


def _row_valid(row, index):
    if not isinstance(row, dict) or set(row) != {'index', 'sha256', 'bytes', 'before', 'after', 'ancestors'}:
        return False
    digest = row['sha256']
    if (type(row['index']) is not int or row['index'] != index or type(row['bytes']) is not int or not 4 <= row['bytes'] <= c.FILE_BYTES
            or not isinstance(digest, str) or len(digest) != 64
            or any(character not in '0123456789abcdef' for character in digest)):
        return False
    ancestors = row['ancestors']
    if not isinstance(ancestors, list) or len(ancestors) != 4 or row['before'] != row['after']:
        return False
    return all(_numeric_metadata(value) for value in [row['before'], row['after']] + ancestors)


def _worker_accounting(value):
    if (type(value['post_admission']) is not bool or value['worker_accounting_scope'] !=
            'bootstrap after initial stdlib imports through postadmission; output serialization/write excluded'):
        raise ValueError('WORKER_SCOPE')
    for key, maximum in (('worker_wall_seconds', 10), ('worker_cpu_seconds', 5)):
        number = value[key]
        if type(number) not in (int, float) or not math.isfinite(number) or not 0 <= number <= maximum:
            raise ValueError('ACCOUNTING')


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
    expected = {'admission', 'pid', 'start', 'report', 'worker_wall_seconds', 'worker_cpu_seconds', 'post_admission', 'worker_accounting_scope'}
    if (set(value) != expected or value['admission'] != admission or value['pid'] != pid
            or value['start'] != record['worker_identity']['start']):
        raise ValueError('identity report provenance differs')
    _worker_accounting(value)
    report = value['report']
    if not _report_valid(report) or code != (0 if report['status'] == 'complete' else 1):
        raise ValueError('identity report schema or exit differs')
    if not value['post_admission'] and (report['status'] == 'complete' or report['rows']):
        raise ValueError('WORKER_SOURCE_POST_ADMISSION')
    return value


def _remember_result(final, result, record):
    final.update(worker_cpu_seconds=result['worker_cpu_seconds'],
                 worker_wall_seconds=result['worker_wall_seconds'], worker_wait_usage=record['waited'],
                 worker_accounting_scope=result['worker_accounting_scope'],
                 missing_worker_accounting_reason=None)
    report = result['report']
    if report['reason'] != 'NONE':
        final['first_failure'] = report['reason']
    if not result['post_admission'] and report['reason'] != 'SOURCE_POST_ADMISSION':
        final['subsequent_failures'].append('WORKER_SOURCE_POST_ADMISSION')
    final.update(target_observations=report['observations'],
                 target_counts={key: report[key] for key in ('attempted', 'not_attempted', 'target_opens', 'target_stats', 'bytes_read', 'sentinel_requests')},
                 target_cleanup_failures=report['cleanup_failures'], missing_target_observations_reason=None)


def _cleanup_clients(clients, final, outer):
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
             'attempt': c.ATTEMPT, 'first_failure': None, 'subsequent_failures': [], 'cleanup_failures': [],
             'target_observations': None, 'target_counts': None,
             'missing_target_observations_reason': 'WORKER_REPORT_UNAVAILABLE'}
    stage = 'ADMISSION'
    try:
        _limits(False)
        admission = _admission(deadline)
        # Directory creation is exclusive; no failed or interrupted attempt is reused.
        with p.fs.open_absolute(str(c.ROOT / 'runs'), p.fs.Budget(deadline)) as parent:
            os.mkdir(c.EVIDENCE.name, 0o700, dir_fd=parent)
        publisher = _Publisher(deadline)
        publisher.write('consumed', b'one attempt; no retry\n')
        publisher.write('source-admission.json', canonical_json(
            {'source_admission': admission, 'main_deadline': deadline}))
        stage = 'WORKER'
        clients = Clients()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('identity admission deadline')
        code, stdout, stderr = clients.run(c.bootstrap(True), deadline, seconds=remaining,
                                          cap=c.REPORT_BYTES, observe=_observe)
        record = clients.records[-1]
        final['cleanup'] = record['cleanup']
        stage = 'WORKER_REPORT'
        result = _result(code, stdout, stderr, record, clients.known, admission)
        _remember_result(final, result, record)
        stage = 'TARGET_OBSERVATIONS_PUBLICATION'
        publisher.write('target-observations.json', canonical_json(
            {'observations': final['target_observations'], 'counts': final['target_counts'],
             'first_failure': final['first_failure'],
             'target_cleanup_failures': final['target_cleanup_failures'],
             'source_post_verified': False}))
        stage = 'SOURCE_POST_ADMISSION'
        if _admission(deadline, worker=True) != admission:
            raise ValueError('post source admission differs')
        stage = 'REPORT_PUBLICATION'
        publisher.write('report.json', stdout)
        final.update(status=result['report']['status'], worker_cpu_seconds=result['worker_cpu_seconds'],
                     worker_wait_usage=record['waited'], worker_wall_seconds=result['worker_wall_seconds'],
                     missing_worker_accounting_reason=None,
                     stdout_bytes=len(stdout), stderr_bytes=len(stderr),
                     stderr_sha256=p.sha(stderr), client_records=[_client_record(row) for row in clients.records],
                     protocol_sha256=admission['protocol_sha256'], execution_head=admission['execution_head'])
    except BaseException as error:
        reason = 'CONTROLLER_' + stage + '_FAILURE'
        final['error_type'] = reason
        if final['first_failure'] is None:
            final['first_failure'] = reason
        else:
            final['subsequent_failures'].append(reason)
        if isinstance(error, ClientError):
            final['failed_client'] = _client_record(error.record)
    finally:
        if clients is not None:
            _cleanup_clients(clients, final, outer)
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
