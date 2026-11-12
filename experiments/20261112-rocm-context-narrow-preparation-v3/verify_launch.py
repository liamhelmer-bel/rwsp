"""Synthetic guard regression checks; never launch a controller or manager client."""
import importlib.util
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path('/home/openclaw/repos/rwsp-phase4-rocm-context-diagnostic-v3')
DRIVER = ROOT / 'experiments/20261112-rocm-context-narrow-preparation-v3/launch.py'
spec = importlib.util.spec_from_file_location('narrow_guard', DRIVER)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
sys.path.append(str(ROOT))


class GuardTests(unittest.TestCase):
    def test_actual_source_check_and_expired_read_before_open(self):
        guard.source_before_imports(time.monotonic() + 10)
        with patch.object(guard.os, 'open', side_effect=AssertionError('must not open')):
            with self.assertRaises(TimeoutError):
                guard.bounded(DRIVER, 65536, time.monotonic() - 1)

    def test_optimize_refuses_before_source(self):
        flags = SimpleNamespace(optimize=1, isolated=1, no_site=1, dont_write_bytecode=1)
        with patch.object(guard.sys, 'flags', flags), patch.object(guard, 'source_before_imports') as source:
            with self.assertRaises(PermissionError):
                guard.main()
            source.assert_not_called()

    def test_cleanup_and_close_exceptions_preserve_first_failure_and_receipt(self):
        from rwsp import rocm_prepare_clients as clients_module
        from rwsp import rocm_prepare_service as service_module
        from rwsp import rocm_prepare_provenance as provenance
        from rwsp import rocm_prepare_binding
        from rwsp import rocm_prepare_environment
        class FakeClients:
            records = []
            ambiguous = True
            def cleanup(self, deadline):
                raise RuntimeError('private-synthetic-sentinel')
            def close(self):
                raise OSError('private-synthetic-sentinel')
        class FakeService:
            def __init__(self, *args):
                pass
            def show(self, deadline):
                raise ValueError('private-synthetic-sentinel')
        captured = []
        flags = SimpleNamespace(optimize=0, isolated=1, no_site=1, dont_write_bytecode=1)
        with patch.object(guard.sys, 'flags', flags), patch.object(guard.sys, 'executable', guard.INTERPRETER), \
             patch.object(guard.os.path, 'lexists', return_value=False), \
             patch.object(guard, 'source_before_imports') as source, \
             patch.object(guard, 'external_inputs', return_value={'execution_head':'synthetic'}), \
             patch.object(guard, 'prelaunch', side_effect=ValueError('private-synthetic-sentinel')), \
             patch.object(clients_module, 'Clients', FakeClients), \
             patch.object(service_module, 'Service', FakeService), \
             patch.object(provenance, 'read', side_effect=FileNotFoundError()), \
             patch.object(provenance, 'admission', side_effect=ValueError('private-synthetic-sentinel')), \
             patch.object(guard, 'exclusive', side_effect=captured.append):
            self.assertEqual(guard.main(), 1)
        record = captured[0]
        self.assertEqual(record['first_failure'], 'ValueError')
        self.assertFalse(record['external_cleanup']['confirmed_absent'])
        self.assertIn('external_close_error', record)
        self.assertFalse(record['post_admission_matches'])
        self.assertEqual(source.call_count, 2)
        self.assertNotIn('private-synthetic-sentinel', repr(record))
        self.assertLess(record['external_cleanup_wall_seconds'], 10)
        self.assertLess(record['post_admission_wall_seconds'], 30)


if __name__ == '__main__':
    unittest.main()
