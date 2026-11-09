"""Outcome-assessment tests; no attack code, service or model executes."""
import copy
import hashlib
from pathlib import Path
import unittest

from rwsp.sandbox import Runtime
from rwsp.sandbox_adversarial import assess_fixture
from rwsp.sandbox_fixtures import FIXTURES


class AdversarialAssessmentTests(unittest.TestCase):
    def test_generic_errors_and_forged_or_missing_evidence_never_pass(self):
        runtime = Runtime(Path('/usr'), Path('/usr'))
        memory = next(f for f in FIXTURES if f.name == 'memory_limit')
        unit = 'rwsp-phase2-sandbox-' + 'a' * 32 + '.service'
        record = {'status': 'error', 'unit': unit, 'cleanup': {'confirmed': True}}
        self.assertFalse(assess_fixture(memory, record, runtime)[0])
        record['service_evidence'] = {'status': 'ok', 'unit': unit, 'cgroup': '/system.slice/' + unit,
            'source_sha256': hashlib.sha256(Path(__file__).resolve().parent.parent.joinpath('rwsp/sandbox_monitor.py').read_bytes()).hexdigest(),
            'limits': {'memory.max': str(runtime.memory_bytes), 'memory.swap.max': '0',
                       'pids.max': str(runtime.pids), 'cpu.max': '100000 100000'},
            'counters': {'memory.events': {'oom': 1, 'oom_kill': 1}}}
        self.assertTrue(assess_fixture(memory, record, runtime)[0])
        bad = copy.deepcopy(record); bad['service_evidence']['counters'] = {}
        self.assertFalse(assess_fixture(memory, bad, runtime)[0])
        bad = copy.deepcopy(record); bad['service_evidence']['source_sha256'] = 'forged'
        self.assertFalse(assess_fixture(memory, bad, runtime)[0])
        bad = copy.deepcopy(record); bad['cleanup']['confirmed'] = False
        self.assertFalse(assess_fixture(memory, bad, runtime)[0])
