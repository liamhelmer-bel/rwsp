"""Outcome-assessment tests; no attack code, service or model executes."""
import copy
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

from rwsp.sandbox import Runtime, boundary_digest, syscall_policy_digest
from rwsp.sandbox_monitor import SYSCALL_DENYLIST, systemd_policy_command, verify_seccomp
from rwsp.sandbox_adversarial import assess_fixture
from rwsp.sandbox_fixtures import FIXTURES


class AdversarialAssessmentTests(unittest.TestCase):
    def test_generic_errors_and_forged_or_missing_evidence_never_pass(self):
        runtime = Runtime(Path('/usr'), Path('/usr'))
        memory = next(f for f in FIXTURES if f.name == 'memory_limit')
        unit = 'rwsp-phase2-sandbox-' + 'a' * 32 + '.service'
        record = {'status': 'error', 'unit': unit, 'cleanup': {'confirmed': True}, 'controller_errors': []}
        self.assertFalse(assess_fixture(memory, record, runtime)[0])
        record['service_evidence'] = {'status': 'ok', 'unit': unit, 'cgroup': '/system.slice/' + unit,
            'source_sha256': hashlib.sha256(Path(__file__).resolve().parent.parent.joinpath('rwsp/sandbox_monitor.py').read_bytes()).hexdigest(),
            'limits': {'memory.max': str(runtime.memory_bytes), 'memory.swap.max': '0',
                       'pids.max': str(runtime.pids), 'cpu.max': '100000 100000'},
            'counters': {'memory.events': {'oom': 1, 'oom_kill': 1}}}
        seccomp = {'monitor_seccomp': 2, 'monitor_status': 'Seccomp:\t2\n',
            'manager': {'status':'ok', 'returncode':0, 'command':systemd_policy_command(unit),
                        'stdout':'SystemCallFilter=~'+' '.join(SYSCALL_DENYLIST)+
                                 '\nSystemCallArchitectures=native\nSystemCallErrorNumber=1\n'}}
        record['service_evidence']['seccomp'] = seccomp
        record.update(seccomp_required=True, seccomp_monitor_verified=True,
                      seccomp_policy_sha256=syscall_policy_digest(),
                      boundary_sha256=boundary_digest(runtime),
                      verified_syscall_policy=verify_seccomp(seccomp,unit))
        self.assertTrue(assess_fixture(memory, record, runtime)[0])
        for error in (KeyError('missing proof field'), AttributeError('malformed proof')):
            with self.subTest(error=type(error).__name__), patch('rwsp.sandbox_monitor.verify_seccomp',side_effect=error):
                self.assertEqual(assess_fixture(memory,record,runtime),
                                 (False,'trusted per-run syscall proof missing or inconsistent'))
        for field,value in [('controller_errors',[{'operation':'killpg','error':'denied'}]),
                            ('seccomp_monitor_verified',False),
                            ('seccomp_policy_sha256','f'*64),
                            ('boundary_sha256','f'*64),('verified_syscall_policy',{})]:
            bad = copy.deepcopy(record);bad[field] = value
            self.assertFalse(assess_fixture(memory,bad,runtime)[0],field)
        bad = copy.deepcopy(record)
        bad['service_evidence']['seccomp']['manager']['stdout'] = 'SystemCallFilter=~bpf\nSystemCallArchitectures=native\nSystemCallErrorNumber=1\n'
        self.assertFalse(assess_fixture(memory,bad,runtime)[0])
        wall = next(f for f in FIXTURES if f.name == 'wall_limit')
        bad = copy.deepcopy(record);bad['service_evidence']['service_result'] = 'timeout'
        self.assertTrue(assess_fixture(wall,bad,runtime)[0])
        bad['controller_errors'] = [{'operation':'wait','error':'unreaped'}]
        self.assertFalse(assess_fixture(wall,bad,runtime)[0])
        bad = copy.deepcopy(record); bad['service_evidence']['counters'] = {}
        self.assertFalse(assess_fixture(memory, bad, runtime)[0])
        bad = copy.deepcopy(record); bad['service_evidence']['source_sha256'] = 'forged'
        self.assertFalse(assess_fixture(memory, bad, runtime)[0])
        bad = copy.deepcopy(record); bad['cleanup']['confirmed'] = False
        self.assertFalse(assess_fixture(memory, bad, runtime)[0])
