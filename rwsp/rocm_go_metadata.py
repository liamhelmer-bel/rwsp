"""Fixed identity entry. No arguments, path, command or budget overrides."""
import math
import os
import resource
import sys
import time

from . import rocm_go_metadata_contract as c
from . import rocm_prepare_provenance as p
from .rocm_prepare_clients import ClientError
from .rocm_go_metadata_capture import _Clients as Clients
from .rocm_image_identity import (_client_record, _numeric_metadata, _observation_valid, _observations_valid, _worker_accounting, _remember_result, _cleanup_clients)
from .rocm_go_metadata_admission import _admission, _observe, _Publisher
from .rocm_go_metadata_worker import _limits
from .targets import canonical_json, strict_json


def _report_valid(report):
    fields = {'status', 'reason', 'rows', 'attempted', 'not_attempted', 'target_opens',
              'target_stats', 'bytes_read', 'sentinel_requests', 'atomic_snapshot', 'atime_may_change',
              'observations', 'cleanup_failures'}
    if not isinstance(report, dict) or set(report) != fields:
        return False
    reasons = {'NONE', 'TYPE', 'OWNERSHIP', 'DEADLINE', 'OPEN_CAP', 'STAT_CAP', 'IO',
               'FILE_CHANGED', 'ANCESTOR_CHANGED', 'NAME_CHANGED', 'TRUNCATED', 'ELF',
               'BYTE_CAP', 'SENTINEL_CAP', 'GREW', 'SIZE', 'HASH', 'CLEANUP', 'SOURCE_POST_ADMISSION'}
    if (report['reason'] not in reasons or report['atomic_snapshot'] is not False
            or report['atime_may_change'] is not True):
        return False
    for key, maximum in (('attempted', 2), ('not_attempted', 2), ('target_opens', 6),
                         ('target_stats', 32), ('bytes_read', c.TOTAL_BYTES), ('sentinel_requests', 2)):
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


def _row_valid(row, index):
    from .rocm_go_buildinfo import valid_row
    return valid_row(row, index)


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


def main():
    started = getattr(sys, '_rwsp_go_metadata_started', time.monotonic())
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
                                          cap=2 * c.CAPTURE_BYTES, observe=_observe)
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
                     stderr_disposition='discarded; no private content or digest published', client_records=[_client_record(row) for row in clients.records],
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
