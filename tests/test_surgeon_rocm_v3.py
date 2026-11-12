"""Operational v3 regressions: fake jobs and clients, no GPU or frozen workload."""
import json
from pathlib import Path
import resource
import signal
import tempfile
import unittest
from unittest.mock import patch

from rwsp import surgeon_rocm as controller
from rwsp import surgeon_rocm_runtime as runtime
from rwsp import surgeon_rocm_lifecycle as lifecycle


class FixedV3Contracts(unittest.TestCase):
    def test_new_paths_and_actual_raw_review_gate_reject_v2(self):
        source = {'commit': 'a' * 40, 'tracked_sha256': 'b' * 64}
        raw = b'alternate actual review bytes'
        gate = dict(source, status='GO', review_raw_sha256=controller.digest(raw),
                    design_head='9b0e758b3d343d28116ca32d20351fca41e5dc2a')
        self.assertEqual(runtime.UNIT, 'rwsp-phase4-surgeon-rocm-v3.service')
        self.assertEqual(runtime.SCRATCH, Path('/tmp/rwsp-phase4-surgeon-rocm-v3'))
        from rwsp.operational import trusted_worker_environment
        old_environment = {key: value.replace('-v3', '-v2') for key, value in runtime.relay_environment().items()}
        with self.assertRaisesRegex(ValueError, 'outside fixed private scratch'):
            with trusted_worker_environment(old_environment):
                self.fail('v2 namespace accepted')
        with tempfile.TemporaryDirectory() as name, patch.object(controller, 'ROOT', Path(name)):
            reviews = Path(name) / 'runs/reviews'
            reviews.mkdir(parents=True)
            (reviews / 'phase4-rocm-code-approval.json').write_text(json.dumps(gate))
            (reviews / 'phase4-rocm-code-review.jsonl').write_bytes(raw)
            with self.assertRaises(FileNotFoundError):
                controller._review_gate(source)
            approval = reviews / 'phase4-rocm-v3-code-approval.json'
            approval.write_text(json.dumps(gate))
            accepted_raw = reviews / 'phase4-rocm-v3-code-review.jsonl'
            accepted_raw.write_bytes(raw)
            self.assertEqual(controller._review_gate(source), gate)
            gate['design_head'] = '117752a73991bbf28dd095b514c7a56b1370b177'
            approval.write_text(json.dumps(gate))
            with self.assertRaisesRegex(ValueError, 'design approval'):
                controller._review_gate(source)
            gate['design_head'] = '9b0e758b3d343d28116ca32d20351fca41e5dc2a'
            approval.write_text(json.dumps(gate))
            accepted_raw.write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'raw evidence hash'):
                controller._review_gate(source)

    def test_worker_sets_global_file_limit_before_import_admission(self):
        events = []
        job = {'output': str(controller.OUTPUT), 'source': {}, 'protocol_sha256': 'a' * 64,
               'runtime_seal_sha256': 'b' * 64, 'deadline_monotonic': 200}
        def admission():
            events.append('admission')
            raise ValueError('fake pre-import stop')
        with patch.object(controller, 'read_regular', return_value=json.dumps(job).encode()), \
                patch.object(controller.time, 'monotonic', return_value=100), \
                patch.object(controller.signal, 'signal'), patch.object(controller.signal, 'setitimer'), \
                patch.object(controller.resource, 'setrlimit', side_effect=lambda *args: events.append(args)), \
                patch.object(controller, 'inside_preflight', side_effect=admission), \
                patch('rwsp.training_smoke.train_worker') as train:
            with self.assertRaisesRegex(ValueError, 'pre-import stop'):
                controller.worker(controller.OUTPUT / 'job.json')
            train.assert_not_called()
        self.assertIn((resource.RLIMIT_FSIZE, (134217728, 134217728)), events[:-1])
        self.assertEqual(events[-1], 'admission')
        job['output'] = str(controller.OUTPUT).replace('-v3', '-v2')
        with patch.object(controller, 'read_regular', return_value=json.dumps(job).encode()), \
                self.assertRaisesRegex(ValueError, 'unowned'):
            controller.worker(Path(job['output']) / 'job.json')


class IndependentResourceAccounting(unittest.TestCase):
    def fake_attempt(self, service):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            output = root / 'runs/alternate-v3'
            protocol = root / controller.PROTOCOL
            protocol.parent.mkdir(parents=True)
            protocol.write_bytes(b'alternate protocol')
            with patch.object(controller, 'ROOT', root), patch.object(controller, 'OUTPUT', output), \
                    patch.object(controller, '_preflight', return_value=({}, {})), \
                    patch.object(controller, '_final_validation', return_value={}), \
                    patch.object(controller, '_usage', side_effect=[0, 10]), \
                    patch.object(lifecycle, 'service_run', return_value=service):
                return controller.run(output)

    def test_failed_worker_keeps_complete_resource_record_and_measured_cpu(self):
        service = {'status': 'error', 'cleanup_confirmed': True, 'resource_accounting_complete': True,
                   'terminal_stats': {'cpu_seconds': 2, 'memory_peak_bytes': 123, 'tasks_current': None}}
        result = self.fake_attempt(service)
        self.assertEqual(result['status'], 'error')
        self.assertTrue(result['accounting_complete'])
        self.assertEqual(result['unit_cpu_seconds'], 2)
        self.assertEqual(result['charged_cpu_seconds'], 12)
        self.assertEqual(result['unit_memory_peak_bytes'], 123)
        self.assertIsNone(result['unmeasured_unit_conservative_charge_seconds'])

    def test_missing_memory_never_discards_valid_cpu(self):
        service = {'status': 'error', 'cleanup_confirmed': True, 'resource_accounting_complete': False,
                   'terminal_stats': {'cpu_seconds': 3, 'memory_peak_bytes': None}}
        result = self.fake_attempt(service)
        self.assertFalse(result['accounting_complete'])
        self.assertEqual(result['charged_cpu_seconds'], 13)
        self.assertEqual(result['unit_cpu_seconds'], 3)

    def test_unknown_cpu_charge_is_incomplete_convention_not_upper_bound(self):
        result = self.fake_attempt({'status': 'error', 'cleanup_confirmed': True})
        self.assertFalse(result['accounting_complete'])
        self.assertIsNone(result['unit_cpu_seconds'])
        self.assertEqual(result['charged_cpu_seconds'], 610)
        self.assertIn('not a proven upper bound', result['unknown_cpu_charge_note'])

    def test_final_validation_watchdog_restores_handler_on_timeout(self):
        previous = signal.getsignal(signal.SIGALRM)
        with patch.object(controller, 'source_identity', return_value={}), \
                patch.object(controller, 'verify_runtime_seal', side_effect=TimeoutError('fake deadline')), \
                patch.object(controller.time, 'monotonic', return_value=100), \
                patch.object(controller.signal, 'setitimer') as timer:
            with self.assertRaises(TimeoutError):
                controller._final_validation({}, {}, Path('/alternate'), 125)
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(timer.call_args_list[0].args, (signal.ITIMER_REAL, 25))
        self.assertEqual(timer.call_args_list[-1].args, (signal.ITIMER_REAL, 0.0, 0.0))
        with patch.object(controller.time, 'monotonic', return_value=125), \
                patch.object(controller, 'source_identity') as source, \
                self.assertRaisesRegex(TimeoutError, 'before final'):
            controller._final_validation({}, {}, Path('/alternate'), 125)
        source.assert_not_called()


    def test_final_integrity_watchdog_actually_interrupts_a_blocked_check(self):
        import time
        previous = signal.getsignal(signal.SIGALRM)
        with patch.object(controller, 'source_identity', side_effect=lambda: signal.pause()):
            with self.assertRaisesRegex(TimeoutError, 'operational deadline'):
                controller._final_validation({}, None, Path('/alternate'), time.monotonic() + .02)
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0., 0.))
