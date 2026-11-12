"""Fixed source-only controller. Code acceptance is never network authorization."""
import math
import os
import resource
import re
import sys
import time

from . import rocm_source_intake_contract as c
from . import rocm_prepare_provenance as p
from .rocm_source_intake_admission import admission, limits
from .rocm_go_metadata_capture import _Clients as Clients
from .rocm_go_metadata_admission import _observe
from .rocm_image_identity import _client_record
from .targets import canonical_json, strict_json


def _accepted_report(report):
    commit, archive, artifacts = report['commit'], report['archive'], report['artifacts']
    if (not isinstance(commit, dict) or set(commit) != {'commit_sha', 'tree_sha', 'git_tree_verified', 'binary_provenance_verified'}
            or commit['commit_sha'] != c.REVISION or not isinstance(commit['tree_sha'], str)
            or not re.fullmatch('[0-9a-f]{40}', commit['tree_sha'])
            or commit['git_tree_verified'] is not False or commit['binary_provenance_verified'] is not False):
        raise ValueError('COMMIT_REPORT')
    fields = {'entries', 'files', 'directories', 'links', 'logical_bytes', 'decoded_bytes',
              'compressed_bytes', 'compressed_sha256', 'leading_pax_comment', 'git_tree_verified'}
    if not isinstance(archive, dict) or set(archive) != fields or archive['git_tree_verified'] is not False:
        raise ValueError('ARCHIVE_REPORT')
    for name, maximum in (('entries', c.ENTRIES), ('files', c.ENTRIES), ('directories', c.ENTRIES),
                          ('links', c.ENTRIES), ('logical_bytes', c.LOGICAL_BYTES),
                          ('decoded_bytes', c.DECODED_BYTES), ('compressed_bytes', 128 * 1024**2)):
        if type(archive[name]) is not int or not 0 <= archive[name] <= maximum:
            raise ValueError('ARCHIVE_COUNTER')
    if (archive['entries'] != archive['files'] + archive['directories'] + archive['links']
            or archive['directories'] < 1 or type(archive['leading_pax_comment']) is not bool
            or archive['entries'] + int(archive['leading_pax_comment']) > c.ENTRIES):
        raise ValueError('ARCHIVE_COUNTS')
    for name, maximum in (('commit.json', 1024**2), ('source.tar.gz', 128 * 1024**2)):
        pin = artifacts[name]
        if (not isinstance(pin, dict) or set(pin) != {'size_bytes', 'sha256'}
                or type(pin['size_bytes']) is not int or not 0 < pin['size_bytes'] <= maximum
                or not isinstance(pin['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', pin['sha256'])):
            raise ValueError('ARTIFACT_PIN')
    if (archive['compressed_bytes'] != artifacts['source.tar.gz']['size_bytes']
            or archive['compressed_sha256'] != artifacts['source.tar.gz']['sha256']
            or report['http_status'] != 200):
        raise ValueError('ARCHIVE_IDENTITY')


def _result(code, stdout, stderr, record, known, admitted):
    if (len(stdout) > c.META_CAP or stderr or record.get('stream_states') != {'stdout': 'eof', 'stderr': 'eof'}
            or not record['cleanup']['confirmed_absent'] or set(known) != {record['pid']}):
        raise ValueError('WORKER_CAPTURE_OR_CLEANUP')
    value = strict_json(stdout)
    expected = {'admission', 'pid', 'start', 'post_admission', 'report', 'wall_seconds', 'cpu_seconds', 'accounting_scope'}
    if (not isinstance(value, dict) or set(value) != expected or canonical_json(value) != stdout
            or value['admission'] != admitted or value['pid'] != record['pid']
            or value['start'] != record['worker_identity']['start']
            or known[record['pid']]['start'] != value['start']):
        raise ValueError('WORKER_PROVENANCE')
    for field in ('cpu_seconds', 'wall_seconds'):
        if type(value[field]) is not float or not math.isfinite(value[field]) or value[field] < 0:
            raise ValueError('ACCOUNTING')
    report = value['report']
    fields = {'status', 'stage', 'http_status', 'commit', 'archive', 'artifacts',
              'requests_started', 'retained_reserved_bytes', 'reason'}
    if (not isinstance(report, dict) or set(report) != fields or type(value['post_admission']) is not bool
            or type(report['requests_started']) is not int or not 0 <= report['requests_started'] <= 2
            or not isinstance(report['artifacts'], dict) or type(report['retained_reserved_bytes']) is not int
            or not 0 <= report['retained_reserved_bytes'] <= c.RETAINED_BYTES):
        raise ValueError('REPORT_SCHEMA')
    complete = report['status'] == 'complete'
    if (report['status'] not in ('complete', 'incomplete') or code != (0 if complete else 1)
            or report['stage'] not in ('COMMIT_REQUEST', 'COMMIT_PARSE', 'ARCHIVE_REQUEST', 'ARCHIVE_PARSE', 'SOURCE_POST', 'COMPLETE')
            or complete != (report['stage'] == 'COMPLETE' and report['reason'] is None)
            or complete and (not value['post_admission'] or report['requests_started'] != 2
                             or set(report['artifacts']) != {'commit.json', 'source.tar.gz'})
            or not complete and (report['commit'] is not None or report['archive'] is not None or report['artifacts'])):
        raise ValueError('REPORT_STATUS')
    if value['accounting_scope'] != 'worker bootstrap after initial stdlib through postadmission; serialization/write excluded':
        raise ValueError('ACCOUNTING_SCOPE')
    if complete:
        _accepted_report(report)
    elif (report['reason'] not in ('stage_failure', 'http_read', 'http_truncated', 'http_line_cap',
                                  'http_line', 'http_status', 'http_non_200', 'http_header_cap',
                                  'http_header', 'http_header_duplicate_or_cap', 'body_cap',
                                  'http_encoding', 'http_framing', 'http_chunk', 'http_trailer',
                                  'http_length', 'http_trailing', 'dns', 'request_index')
          or report['http_status'] is not None and (type(report['http_status']) is not int or not 100 <= report['http_status'] <= 599)):
        raise ValueError('FAILURE_ENUM')
    return value


def main():
    started = getattr(sys, '_rwsp_source_started', time.monotonic())
    deadline, outer = started + c.MAIN_SECONDS, started + c.MAIN_SECONDS + c.CLEANUP_SECONDS
    clients, consumed = None, False
    final = {'status': 'incomplete', 'stage': 'ADMISSION', 'worker': None, 'cleanup': None,
             'first_failure': None, 'subsequent_failures': [], 'aggregate_cpu_seconds': None,
             'aggregate_cpu_reason': 'overlapping process/wait scopes are never summed', 'retry': False}
    try:
        limits()
        admitted = admission(deadline)
        if os.statvfs(c.ROOT).f_bavail * os.statvfs(c.ROOT).f_frsize < 2 * 1024**3:
            raise ValueError('FREE_DISK')
        with p.fs.open_absolute(str(c.ROOT / 'runs'), p.fs.Budget(deadline)) as parent:
            os.mkdir(c.EVIDENCE.name, 0o700, dir_fd=parent)
        consumed = True
        p.exclusive(c, c.EVIDENCE / 'consumed', b'one attempt; no retry\n', deadline)
        p.exclusive(c, c.EVIDENCE / 'release.json', canonical_json({'admission': admitted, 'main_deadline': deadline}), deadline)
        clients = Clients()
        final['stage'] = 'WORKER'
        code, stdout, stderr = clients.run(c.bootstrap(True), outer, seconds=outer - time.monotonic(),
                                          cap=2 * c.META_CAP, observe=_observe)
        record = clients.records[-1]
        final['cleanup'] = record['cleanup']
        result = _result(code, stdout, stderr, record, clients.known, admitted)
        final['worker'] = result
        final['stage'] = 'SOURCE_POST'
        if admission(deadline, post=True) != admitted:
            raise ValueError('SOURCE_POST')
        p.exclusive(c, c.EVIDENCE / 'worker-report.json', stdout, deadline)
        final.update(status=result['report']['status'], stage='COMPLETE' if result['report']['status'] == 'complete' else 'WORKER_INCOMPLETE')
    except BaseException:
        final['first_failure'] = final['stage']
    finally:
        if clients is not None:
            try:
                final['cleanup'] = clients.cleanup(outer)
                final['clients'] = [_client_record(row) for row in clients.records]
                if not final['cleanup']['confirmed_absent']:
                    final['status'] = 'incomplete'
                    final['subsequent_failures'].append('CLEANUP')
            except BaseException:
                final['status'] = 'incomplete'
                final['subsequent_failures'].append('CLEANUP')
            try:
                clients.close()
            except BaseException:
                final['status'] = 'incomplete'
                final['subsequent_failures'].append('CLOSE')
        usage = resource.getrusage(resource.RUSAGE_SELF)
        final.update(wall_seconds=time.monotonic() - started, cpu_seconds=usage.ru_utime + usage.ru_stime,
                     accounting_scope='controller bootstrap after initial stdlib through final receipt preparation; serialization/write excluded')
        if consumed:
            try:
                p.write(c, 'controller-final.json', final, outer)
            except BaseException:
                return 1
    return 0 if final['status'] == 'complete' else 1
