"""Bounded command clients with subreaper and multi-session descendant accounting.

Dedicated controller process only. Root sudo descendants that cannot be killed
by the account make cleanup ambiguous; no arbitrary privileged PID kill exists.
"""
import ctypes
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time

from .rocm_prepare_environment import ENV
from .rocm_prepare_environment import failure_category
from . import rocm_prepare_provenance as p
from . import rocm_prepare_ipc as ipc


class ClientError(RuntimeError):
    def __init__(self, message, record):
        super().__init__(message)
        self.record = record


def _stream_state(states, name, terminal):
    if states is not None and states[name] != 'eof':
        states[name] = terminal


def children(deadline):
    """Bounded ancestry scan; subreaper preserves ownership across setsid/reparenting."""
    result = {}
    with os.scandir('/proc') as entries:
        count = 0
        for entry in entries:
            p.check(deadline)
            if not entry.name.isascii() or not entry.name.isdecimal():
                continue
            count += 1
            if count > 4096:
                raise ValueError('client PID scan cap')
            try:
                item = ipc.process_identity(int(entry.name))
            except FileNotFoundError:
                continue
            result[item['pid']] = item
    selected = {os.getpid()}
    for _ in range(64):
        added = {pid for pid, item in result.items() if item['ppid'] in selected} - selected
        if not added:
            return {pid: result[pid] for pid in selected if pid != os.getpid()}
        selected.update(added)
    raise ValueError('client ancestry depth cap')


class Clients:
    def __init__(self, drain=lambda: None):
        libc = ctypes.CDLL(None, use_errno=True)
        previous = ctypes.c_int()
        if libc.prctl(37, ctypes.byref(previous), 0, 0, 0) or libc.prctl(36, 1, 0, 0, 0):
            raise OSError(ctypes.get_errno(), 'subreaper unavailable')
        self.previous = previous.value
        self.libc = libc
        self.drain = drain
        self.records = []
        self.ambiguous = False
        self.known = {}
        if children(time.monotonic() + 1):
            self.close()
            raise ValueError('dedicated controller already has children')

    def close(self):
        self.libc.prctl(36, self.previous, 0, 0, 0)

    def _capture(self, deadline):
        found = children(deadline)
        for pid, item in found.items():
            old = self.known.get(pid)
            if old and old['start'] != item['start']:
                raise ValueError('owned client PID reused before absence proof')
            self.known[pid] = item
        return found

    def _reap(self):
        statuses = []
        while True:
            try:
                pid, status, usage = os.wait4(-1, os.WNOHANG)
            except ChildProcessError:
                break
            if not pid:
                break
            statuses.append({'pid': pid, 'status': status, 'cpu_seconds': usage.ru_utime + usage.ru_stime})
        return statuses

    def cleanup(self, deadline):
        """Never block waiting for EOF or a root descendant; identity before each kill."""
        record = {'confirmed_absent': False, 'errors': [], 'waited': []}
        try:
            found = self._capture(min(deadline, time.monotonic() + .2))
            for pid, item in found.items():
                p.check(deadline)
                try:
                    current = ipc.process_identity(pid)
                    if current['start'] != item['start']:
                        raise ValueError('client start identity changed')
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except (PermissionError, ValueError) as error:
                    record['errors'].append(failure_category(error))
            while time.monotonic() < deadline:
                record['waited'].extend(self._reap())
                found = self._capture(min(deadline, time.monotonic() + .2))
                if not found:
                    record['confirmed_absent'] = not record['errors']
                    break
                time.sleep(min(.01, max(0, deadline - time.monotonic())))
        except (OSError, ValueError, TimeoutError) as error:
            record['errors'].append(failure_category(error))
        self.ambiguous |= not record['confirmed_absent']
        return record

    def _read(self, key, streams, cap, tail=False, states=None):
        while True:
            try:
                data = os.read(key.fileobj.fileno(), 8192)
            except BlockingIOError:
                _stream_state(states, key.data, 'would_block')
                return True
            except OSError:
                _stream_state(states, key.data, 'error')
                raise
            if not data:
                _stream_state(states, key.data, 'eof')
                return False
            streams[key.data].extend(data)
            if sum(map(len, streams.values())) > cap:
                _stream_state(states, key.data, 'cap')
                raise ValueError('client stream cap')
            if not tail:
                return True

    def _observe(self, observe, process, record, found, deadline, phase):
        if observe is not None:
            p.check(deadline)
            observe({'phase': phase, 'pid': process.pid,
                     'identity': dict(record['worker_identity']),
                     'descendants': {pid: dict(item) for pid, item in found.items()},
                     'deadline': deadline})
            p.check(deadline)

    def _drive(self, process, selector, streams, deadline, cap, record, observe=None):
        states = record.get('stream_states')
        while True:
            p.check(deadline)
            self.drain()
            found = self._capture(min(deadline, time.monotonic() + .2))
            self._observe(observe, process, record, found, deadline, 'poll')
            for key, _ in selector.select(.01):
                if not self._read(key, streams, cap, states=states):
                    selector.unregister(key.fileobj)
            # WNOWAIT reserves root identity until all descendants are observed.
            status = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if status is None:
                continue
            found = self._capture(min(deadline, time.monotonic() + .2))
            for key in list(selector.get_map().values()):
                self._read(key, streams, cap, tail=True, states=states)
            self._observe(observe, process, record, found, deadline, 'pre_reap')
            pid, raw, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(raw)
            record['waited'].append({'pid': pid, 'status': raw, 'cpu_seconds': usage.ru_utime + usage.ru_stime})
            return

    def run(self, command, deadline, seconds=3, cap=65536, *, observe=None):
        if self.ambiguous:
            raise ClientError('prior client ambiguity', {})
        expires = min(deadline, time.monotonic() + seconds)
        # A small bounded termination budget is included, not added to command limit.
        work_end = expires - min(.25, seconds / 4)
        p.check(work_end)
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, start_new_session=True, env=ENV)
        record = {'command': command, 'pid': process.pid, 'stdout_bytes': 0, 'stderr_bytes': 0, 'waited': []}
        streams = {'stdout': bytearray(), 'stderr': bytearray()}
        selector = selectors.DefaultSelector()
        for name in streams:
            stream = getattr(process, name)
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)
        reason = None
        started = time.monotonic()
        try:
            if observe is not None:
                record['stream_states'] = {'stdout': 'error', 'stderr': 'error'}
                record['worker_identity'] = ipc.process_identity(process.pid)
                found = self._capture(min(work_end, time.monotonic() + .2))
                self._observe(observe, process, record, found, work_end, 'spawn')
            self._drive(process, selector, streams, work_end, cap, record, observe)
        except BaseException as error:
            reason = failure_category(error)
        finally:
            selector.close()
            process.stdout.close()
            process.stderr.close()
            cleanup = self.cleanup(expires)
            record.update(cleanup=cleanup, wall_seconds=time.monotonic() - started,
                          returncode=process.returncode, stdout_bytes=len(streams['stdout']), stderr_bytes=len(streams['stderr']))
            self.records.append(record)
            if process.returncode is None:
                waited = [row for row in cleanup['waited'] if row['pid'] == process.pid]
                if waited:
                    process.returncode = os.waitstatus_to_exitcode(waited[-1]['status'])
            record['returncode'] = process.returncode
        if reason or not cleanup['confirmed_absent']:
            raise ClientError(reason or 'client descendant cleanup incomplete', record)
        return process.returncode, bytes(streams['stdout']), bytes(streams['stderr'])
