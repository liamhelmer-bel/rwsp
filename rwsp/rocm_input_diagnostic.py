"""Fixed diagnostic entry. No arguments, path, command or budget overrides."""
import os
import resource
import sys
import time

from . import rocm_input_contract as c
from . import rocm_prepare_provenance as p
from .rocm_prepare_clients import Clients, ClientError
from .rocm_input_provenance import _admission, _observe, _Publisher
from .rocm_input_worker import _limits
from .targets import canonical_json, strict_json


def _result(code, stdout, stderr, record, known, admission):
    if len(stdout) > c.REPORT_BYTES or len(stderr) > c.STDERR_BYTES:
        raise ValueError('diagnostic per-stream cap')
    if record.get('stream_states') != {'stdout': 'eof', 'stderr': 'eof'}:
        raise ValueError('diagnostic stream held or not closed')
    pid = record['pid']
    if set(known) != {pid} or known[pid]['start'] != record['worker_identity']['start']:
        raise ValueError('diagnostic unexpected descendant history')
    if not record['cleanup']['confirmed_absent']:
        raise ValueError('diagnostic worker absence unproven')
    value = strict_json(stdout)
    if not isinstance(value, dict) or canonical_json(value) != stdout:
        raise ValueError('diagnostic report malformed or trailing')
    expected = {'admission', 'pid', 'start', 'report', 'worker_wall_seconds', 'worker_cpu_seconds'}
    if (set(value) != expected or value['admission'] != admission or value['pid'] != pid
            or value['start'] != record['worker_identity']['start']):
        raise ValueError('diagnostic report provenance differs')
    report = value['report']
    if (not isinstance(report, dict) or report.get('status') not in ('complete', 'incomplete')
            or report.get('file_contents_read') is not False or report.get('link_targets_read') is not False
            or report.get('atomic_snapshot') is not False or not isinstance(report.get('rows'), list)
            or len(report['rows']) > c.MAX_ROWS or code != (0 if report['status'] == 'complete' else 1)):
        raise ValueError('diagnostic report schema or exit differs')
    return value


def main():
    started = getattr(sys, '_rwsp_input_started', time.monotonic())
    deadline = started + c.MAIN_SECONDS
    outer = deadline + c.CLEANUP_SECONDS
    clients = None
    publisher = None
    final = {'status': 'failed', 'retry': False, 'cleanup': None, 'error_type': None,
             'aggregate_cpu_seconds': None, 'aggregate_cpu_reason': 'scopes may overlap; not summed',
             'worker_cpu_seconds': None, 'worker_wait_usage': None, 'worker_wall_seconds': None,
             'missing_worker_accounting_reason': 'worker report not accepted',
             'attempt': c.ATTEMPT, 'image_id': None}
    try:
        _limits(False)
        admission = _admission(deadline)
        # Directory creation is exclusive; no failed or interrupted attempt is reused.
        with p.fs.open_absolute(str(c.ROOT / 'runs'), p.fs.Budget(deadline)) as parent:
            os.mkdir(c.EVIDENCE.name, 0o700, dir_fd=parent)
        publisher = _Publisher(outer)
        publisher.write('consumed', b'one attempt; no retry\n')
        publisher.write('source-admission.json', canonical_json(admission))
        clients = Clients()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('diagnostic admission deadline')
        code, stdout, stderr = clients.run(c.bootstrap(True), deadline, seconds=remaining,
                                          cap=c.REPORT_BYTES + c.STDERR_BYTES, observe=_observe)
        record = clients.records[-1]
        final['cleanup'] = record['cleanup']
        result = _result(code, stdout, stderr, record, clients.known, admission)
        publisher.write('report.json', stdout)
        final.update(status=result['report']['status'], worker_cpu_seconds=result['worker_cpu_seconds'],
                     worker_wait_usage=record['waited'], worker_wall_seconds=result['worker_wall_seconds'],
                     missing_worker_accounting_reason=None,
                     stdout_bytes=len(stdout), stderr_bytes=len(stderr),
                     stderr_sha256=p.sha(stderr), client_records=clients.records,
                     protocol_sha256=admission['protocol_sha256'], execution_head=admission['execution_head'])
    except BaseException as error:
        final['error_type'] = type(error).__name__
        if isinstance(error, ClientError):
            final['failed_client'] = error.record
    finally:
        if clients is not None:
            # The same fixed reserve covers cleanup and publication, never another10s.
            try:
                final['cleanup'] = clients.cleanup(outer)
            except BaseException as error:
                final['cleanup'] = {'confirmed_absent': False, 'errors': [type(error).__name__], 'waited': []}
            if not final['cleanup']['confirmed_absent']:
                final['status'] = 'cleanup_incomplete'
            final['client_records'] = clients.records
            try:
                clients.close()
            except BaseException as error:
                final['status'] = 'cleanup_incomplete'
                final['close_error_type'] = type(error).__name__
        now = resource.getrusage(resource.RUSAGE_SELF)
        final.update(controller_wall_seconds=time.monotonic() - started,
                     controller_cpu_seconds=now.ru_utime + now.ru_stime,
                     controller_inblock=now.ru_inblock, controller_oublock=now.ru_oublock,
                     controller_accounting_scope='CPU/blocks process start through receipt preparation; final serialization/write excluded',
                     controller_wall_scope='bootstrap after initial stdlib imports through receipt preparation')
        if publisher is not None:
            try:
                publisher.write('controller-final.json', canonical_json(final))
            except BaseException:
                return 1  # consumed partial evidence remains; no false successful receipt
    return 0 if final['status'] == 'complete' else 1


if __name__ == '__main__':
    raise SystemExit(main())
