"""Append-only full-resource accounting and conservative operation admission."""
from dataclasses import dataclass
import math
import os
import time
from pathlib import Path

from .targets import canonical_json


class BudgetExhausted(RuntimeError):
    pass


@dataclass(frozen=True)
class Caps:
    wall_seconds: float = 300
    cpu_seconds: float = 1200
    gpu_seconds: float = 90


class Ledger:
    def __init__(self, path: Path, host_cpus: int, caps: Caps = Caps(), clock=time.monotonic):
        if type(host_cpus) is not int or host_cpus < 1:
            raise ValueError('invalid pinned CPU count')
        self.path, self.host_cpus, self.caps, self.clock = path, host_cpus, caps, clock
        self.started, self.controller_cpu = clock(), time.process_time()
        self.cpu = self.gpu = 0.0
        self.unknown = False
        self.events = []
        self.totals = None
        self.stream = path.open('xb')

    def remaining(self) -> dict:
        if self.totals is not None:
            return dict(self.totals['remaining'])
        return {'wall_seconds': max(0., self.caps.wall_seconds - (self.clock() - self.started)),
                'cpu_seconds': max(0., self.caps.cpu_seconds - self.cpu - (time.process_time() - self.controller_cpu)),
                'gpu_seconds': max(0., self.caps.gpu_seconds - self.gpu)}

    def admit(self, *, gpu=False, endpoint=False, stage_cap=90., reserve_wall=2., reserve_cpu=8.) -> float:
        if self.unknown:
            raise BudgetExhausted('previous cost or quiescence unknown')
        remaining = self.remaining()
        seconds = min(stage_cap, remaining['wall_seconds'] - reserve_wall)
        if gpu:
            seconds = min(seconds, remaining['gpu_seconds'] - reserve_wall)
        if endpoint:
            seconds = min(seconds, (remaining['cpu_seconds'] - reserve_cpu) / self.host_cpus)
        elif remaining['cpu_seconds'] <= reserve_cpu:
            seconds = 0
        if seconds <= 0:
            raise BudgetExhausted('operation cannot fit remaining resource caps and cleanup reserve')
        return seconds

    def charge(self, stage: str, elapsed: float, cpu: float, *, gpu=False, endpoint=False,
               status='ok', usage=None, quiescent=True, **details) -> dict:
        if not all(type(n) in (int, float) and math.isfinite(n) and n >= 0 for n in (elapsed, cpu)):
            raise ValueError('invalid resource measurement')
        charged_cpu = cpu + (self.host_cpus * elapsed if endpoint else 0)
        self.cpu += charged_cpu
        self.gpu += elapsed if gpu else 0
        self.unknown |= not quiescent
        event = {'stage': stage, 'elapsed_seconds': elapsed, 'process_cpu_seconds': cpu,
                 'charged_cpu_seconds': charged_cpu, 'gpu_reservation_seconds': elapsed if gpu else 0,
                 'cpu_upper_bound': endpoint, 'host_logical_cpus': self.host_cpus,
                 'status': status, 'usage': usage, 'quiescent': quiescent, **details}
        event['cap_reached'] = any(value <= 0 for value in self.remaining().values())
        self.events.append(event)
        self.stream.write(canonical_json(event) + b'\n')
        self.stream.flush()
        os.fsync(self.stream.fileno())
        return event

    def close(self):
        if self.totals is not None:
            return
        remaining = self.remaining()
        self.totals = {'remaining': remaining, 'elapsed_seconds': self.clock()-self.started,
                       'charged_cpu_seconds': self.cpu + time.process_time()-self.controller_cpu,
                       'gpu_reservation_seconds': self.gpu, 'unknown': self.unknown}
        self.stream.write(canonical_json({'stage':'closed', **self.totals}) + b'\n')
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.stream.close()

    def valid(self) -> bool:
        totals = self.totals
        if totals is None:
            raise ValueError('ledger must be closed before accounting validation')
        return (not totals['unknown'] and totals['elapsed_seconds'] <= self.caps.wall_seconds
                and totals['charged_cpu_seconds'] <= self.caps.cpu_seconds
                and totals['gpu_reservation_seconds'] <= self.caps.gpu_seconds)
