"""Trusted resident JSON workers with one total deadline and explicit cost failures."""
import math
import os
from pathlib import Path
import resource
import selectors
import signal
import subprocess
import sys
import tempfile
import time

from .targets import canonical_json, strict_json

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 1048576


def process_cpu(pid: int) -> float:
    """Process CPU includes native threads, not descendant processes."""
    fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')


def reject_descendants(pid: int):
    """A trusted worker may use threads but must never create subprocesses."""
    for task in Path(f'/proc/{pid}/task').iterdir():
        try:
            children = (task / 'children').read_text().strip()
        except FileNotFoundError:  # A native thread may finish during inspection.
            continue
        if children:
            raise WorkerFailure('worker created forbidden descendant processes')


class WorkerFailure(RuntimeError):
    def __init__(self, message, *, unknown_quiescence=False, elapsed=0., process_cpu=None,
                 conservative_cpu=None):
        super().__init__(message)
        self.unknown_quiescence = unknown_quiescence
        self.elapsed = self.elapsed_seconds = elapsed
        self.process_cpu = self.process_cpu_seconds = process_cpu
        self.conservative_cpu = self.conservative_cpu_seconds = conservative_cpu


class Resident:
    def __init__(self, python: Path, module='rwsp.search_target', *, heartbeat=print):
        self.create_monotonic = time.monotonic()
        self.first_call = True
        self.closed = False
        self.errors = tempfile.TemporaryFile()
        self.selector = selectors.DefaultSelector()
        self.pending = b''
        self.heartbeat = heartbeat
        env = {**os.environ, 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
               'OMP_NUM_THREADS': '4', 'MKL_NUM_THREADS': '4', 'TOKENIZERS_PARALLELISM': 'false'}
        try:
            self.process = subprocess.Popen([str(python), '-m', module, '--worker'], cwd=ROOT,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
                start_new_session=True, env=env)
            os.set_blocking(self.process.stdin.fileno(), False)
            os.set_blocking(self.process.stdout.fileno(), False)
            self.selector.register(self.process.stdout, selectors.EVENT_READ)
        except Exception as error:
            self.close()
            elapsed = time.monotonic() - self.create_monotonic
            raise WorkerFailure(str(error), elapsed=elapsed,
                                conservative_cpu=(os.cpu_count() or 1) * elapsed) from error

    def call(self, request: dict, *, seconds: float, cpu_seconds: float, endpoint=False) -> tuple:
        if not math.isfinite(seconds) or not math.isfinite(cpu_seconds) or seconds <= 0 or cpu_seconds <= 0 or self.closed:
            raise ValueError('worker not admitted')
        started = self.create_monotonic if self.first_call else time.monotonic()
        before = 0. if self.first_call else None
        self.first_call = False
        try:
            self._deadline(started, seconds)
            current = process_cpu(self.process.pid)
            if before is None:
                before = current
            # Floor rather than silently granting a complete extra CPU second.
            # Admission reserves rounding; subsecond residual budgets stop here.
            soft = math.ceil(before + cpu_seconds - 1.)
            if soft <= current:
                raise WorkerFailure('CPU budget cannot cover limit rounding reserve')
            _, hard = resource.prlimit(self.process.pid, resource.RLIMIT_CPU)
            if hard != resource.RLIM_INFINITY:
                soft = min(soft, hard)
            resource.prlimit(self.process.pid, resource.RLIMIT_CPU, (soft, hard))
            data = canonical_json(request) + b'\n'
            if len(data) > LIMIT:
                raise WorkerFailure('worker request output limit')
            result = self._exchange(data, started, seconds)
            self._deadline(started, seconds)
            cpu = max(0., process_cpu(self.process.pid) - before)
            reject_descendants(self.process.pid)
            if cpu > cpu_seconds:
                raise WorkerFailure('worker CPU budget exceeded')
            if not isinstance(result, dict) or result.get('status') not in ('ok', 'ready', 'budget_exhausted'):
                detail = result.get('error', 'invalid status') if isinstance(result, dict) else 'non-object response'
                raise WorkerFailure(f'worker rejected command: {detail}')
            self._deadline(started, seconds)
            return result, time.monotonic() - started, cpu
        except Exception as error:
            measured = None
            if before is not None:
                try:
                    measured = max(0., process_cpu(self.process.pid) - before)
                except (OSError, ValueError, IndexError):
                    pass
            cleanup_error = None
            try:
                self.close()
            except Exception as failure:
                cleanup_error = failure
            elapsed = time.monotonic() - started
            conservative = max(measured or 0., (os.cpu_count() or 1) * elapsed)
            raise WorkerFailure(str(error), unknown_quiescence=bool(endpoint or cleanup_error or 'descendant' in str(error)),
                                elapsed=elapsed, process_cpu=measured,
                                conservative_cpu=conservative) from error

    @staticmethod
    def _deadline(started, seconds):
        if time.monotonic() - started >= seconds:
            raise WorkerFailure('total worker deadline exceeded')

    def _exchange(self, data: bytes, started: float, seconds: float) -> dict:
        sent, heartbeat = 0, started
        self.selector.register(self.process.stdin, selectors.EVENT_WRITE)
        try:
            while sent < len(data) or b'\n' not in self.pending:
                self._deadline(started, seconds)
                reject_descendants(self.process.pid)
                now = time.monotonic()
                if now - heartbeat >= 20:
                    self.heartbeat('Still working on the current bounded stage.', file=sys.stderr, flush=True)
                    heartbeat = now
                if os.fstat(self.errors.fileno()).st_size > LIMIT:
                    raise WorkerFailure('worker diagnostic output limit')
                for key, events in self.selector.select(min(.1, max(0., seconds - (now - started)))):
                    try:
                        if events & selectors.EVENT_WRITE:
                            sent += os.write(key.fileobj.fileno(), data[sent:])
                            if sent == len(data):
                                self.selector.unregister(self.process.stdin)
                        if events & selectors.EVENT_READ:
                            raw = os.read(key.fileobj.fileno(), 65536)
                            if not raw:
                                raise WorkerFailure('worker exited before result')
                            self.pending += raw
                    except BlockingIOError:
                        continue
                if len(self.pending) > LIMIT:
                    raise WorkerFailure('worker result output limit')
            line, self.pending = self.pending.split(b'\n', 1)
            result = strict_json(line)
            self._deadline(started, seconds)
            return result
        finally:
            try:
                self.selector.unregister(self.process.stdin)
            except KeyError:
                pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        process = getattr(self, 'process', None)
        try:
            if process is not None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=2)
                finally:
                    process.stdin.close()
                    process.stdout.close()
        finally:
            self.selector.close()
            self.errors.close()
