"""Private v4 static failure channel. Never retain exception messages or raw text."""
import json
import os
import stat
import time

from .rocm_prepare_environment import failure_category
from .targets import strict_json

_STAGES = frozenset(('unknown', 'bootstrap', 'source_admission', 'clients_init', 'service_init',
    'source_clean', 'disk_floor', 'interpreter', 'service_absence', 'latch', 'logs_init',
    'socket_setup', 'admission_identity', 'child_launch', 'release_accept', 'monitor',
    'terminal_counters', 'api_receipts', 'source_postadmission', 'source_postclean',
    'final_receipt', 'client_close'))
_CATEGORIES = frozenset(('unknown', 'TimeoutError', 'PermissionError', 'FileNotFoundError',
    'FileExistsError', 'OSError', 'ValueError', 'MemoryError', 'KeyboardInterrupt', 'RuntimeError'))
_PREFIX = b'RWSP_EARLY_V4 '
_CAP = 512


class _Reported(RuntimeError):
    """Local control flow tells the fixed stub that emission was already attempted."""


class _Early:
    def __init__(self):
        self.enabled = True
        self.stage = 'unknown'
        self.failure = None

    def capture(self, error):
        if self.failure is None:
            self.failure = (self.stage, failure_category(error))

    def finish(self, clients, server, logs, deadline):
        self.stage = 'client_close'
        for stream in (server, logs):
            if stream is not None:
                try:
                    stream.close()
                except BaseException as error:
                    self.capture(error)
        if clients is not None and hasattr(clients, 'libc') and hasattr(clients, 'previous'):
            try:
                clients.close()
            except BaseException as error:
                self.capture(error)
        if self.failure is not None:
            self.emit(deadline)
            raise _Reported('preparation failed') from None

    def emit(self, deadline):
        # At most one caller attempt; no retries, new allowance or filesystem fallback.
        try:
            if type(deadline) is not float or time.monotonic() >= deadline:
                return
            stage, category = self.failure or ('unknown', 'unknown')
            if stage not in _STAGES or category not in _CATEGORIES:
                stage = category = 'unknown'
            data = _PREFIX + json.dumps({'schema': 1, 'stage': stage, 'category': category},
                separators=(',', ':'), ensure_ascii=True).encode('ascii') + b'\n'
            if len(data) > _CAP or not stat.S_ISFIFO(os.fstat(2).st_mode):
                return
            # Dedicated process: leave the owned pipe nonblocking through process exit.
            os.set_blocking(2, False)
            if time.monotonic() < deadline:
                os.write(2, data)
        except BaseException:
            pass


def _fallback():
    """An executable stub may emit unknown; failures before it runs remain missing."""
    import sys
    started = getattr(sys, '_rwsp_prepare_started', None)
    if type(started) is float and 0 <= time.monotonic() - started < 610.0:
        _Early().emit(started + 610.0)


def decode(stdout, stderr, returncode):
    """Only after owned client exit/cleanup. Return sanitized enums, never raw bytes."""
    result = {'state': 'unknown', 'stage': None, 'category': None, 'parse_status': 'capture_failed',
              'stdout_bytes': None, 'stderr_bytes': None, 'controller_returncode': None}
    if type(returncode) is int:
        result['controller_returncode'] = returncode
    if type(stdout) is not bytes or type(stderr) is not bytes:
        return result
    if len(stdout) + len(stderr) > _CAP:
        result['parse_status'] = 'over_cap'
        return result
    result.update(stdout_bytes=len(stdout), stderr_bytes=len(stderr))
    if stdout:
        result['parse_status'] = 'stdout_nonempty'
        return result
    if not stderr:
        result['parse_status'] = 'absent'
        return result
    try:
        if (not stderr.startswith(_PREFIX) or not stderr.endswith(b'\n')
                or stderr.count(b'\n') != 1):
            raise ValueError('record framing')
        encoded = stderr[len(_PREFIX):-1]
        record = strict_json(encoded.decode('ascii'))
        if (type(record) is not dict or set(record) != {'schema', 'stage', 'category'}
                or type(record['schema']) is not int or record['schema'] != 1
                or type(record['stage']) is not str or record['stage'] not in _STAGES
                or type(record['category']) is not str or record['category'] not in _CATEGORIES
                or encoded != json.dumps(record, separators=(',', ':'), ensure_ascii=True).encode('ascii')):
            raise ValueError('record schema or noncanonical whitespace')
        # A failure channel can never establish successful execution or cleanup.
        if type(returncode) is not int or returncode == 0:
            result['parse_status'] = 'exit_mismatch'
            return result
        if 'unknown' in (record['stage'], record['category']):
            result['parse_status'] = 'valid_unknown'
            return result
        result.update(state='available', stage=record['stage'], category=record['category'], parse_status='valid')
    except BaseException:
        result['parse_status'] = 'invalid'
    return result
