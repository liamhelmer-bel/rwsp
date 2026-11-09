"""Controller tests only. No isolation/escape experiment runs in unit discovery."""
from dataclasses import replace
from pathlib import Path
import subprocess
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

from rwsp.sandbox import Runtime, boundary_digest, bubblewrap_command, service_command, run_candidate, _capture, _cleanup, frozen_policy, preflight


def runtime():
    return Runtime(Path(sys.base_prefix).resolve(), Path(sys.prefix, 'lib/python3.11/site-packages').resolve())


class SandboxControllerTests(unittest.TestCase):
    def test_no_host_home_or_output_bind_and_fixed_service_policy(self):
        config = runtime()
        with patch.object(Path, 'is_file', return_value=True), patch.object(Path, 'is_dir', return_value=True):
            command = service_command(config, Path('/explicit/input'), 'rwsp-phase2-sandbox-' + 'a' * 32 + '.service')
        self.assertIn('--property=User=root', command)
        self.assertIn('--property=MemorySwapMax=0', command)
        self.assertLess(command.index('/usr/bin/setpriv'), command.index('/usr/bin/bwrap'))
        self.assertIn('--clear-groups', command)
        self.assertIn('--reuid=1001', command)
        self.assertIn('--property=KillMode=control-group', command)
        self.assertIn('--property=TasksMax=32', command)
        bubble = bubblewrap_command(config, Path('/explicit/input'))
        self.assertNotIn('--bind', bubble)
        self.assertIn('--unshare-all', bubble)
        self.assertIn('--clearenv', bubble)
        self.assertIn('--disable-userns', bubble)
        self.assertNotIn(str(Path.home()), bubble)
        self.assertNotIn('/output', bubble)
        with self.assertRaises(ValueError):
            service_command(config, Path('/input'), 'rwsp-phase2-sandbox-a.service;evil')

    def test_attestation_fails_closed_before_launch(self):
        config = runtime()
        for attestation in ({}, {'accepted': True}, {'accepted': True, 'status': 'ok',
                            'boundary_sha256': 'wrong', 'cleanup': {'confirmed': True}}):
            with patch('rwsp.sandbox._run') as launch:
                with self.assertRaises(ValueError):
                    run_candidate(config, {'candidate.py': b'pass'}, attestation)
                launch.assert_not_called()
        self.assertNotEqual(boundary_digest(config), boundary_digest(replace(config, wall_seconds=16)))

    def test_cleanup_requires_empty_cgroup(self):
        responses = [subprocess.CompletedProcess([], 0, '', ''), subprocess.CompletedProcess([], 3, 'inactive\n', '')]
        with patch('rwsp.sandbox._systemctl', side_effect=responses):
            self.assertFalse(_cleanup('unit', None)['confirmed'])
        with patch('rwsp.sandbox._systemctl', side_effect=responses):
            result = _cleanup('unit', '/system.slice/rwsp-phase2-sandbox-nonexistent.service')
            self.assertTrue(result['confirmed'])

    def test_bounded_pipe_capture_and_cleanup_failure(self):
        # Fixed benign pipe producer checks controller output control, not isolation.
        config = replace(runtime(), output_bytes=1000)
        with patch('rwsp.sandbox._cleanup', return_value={'confirmed': True}):
            result = _capture([sys.executable, '-c', 'print("x" * 2000)'], config, 'fixture')
            self.assertEqual(result['status'], 'output_limit')
            self.assertEqual(len(result['stdout']) + len(result['stderr']), 1000)
        with patch('rwsp.sandbox._cleanup', return_value={'confirmed': False}):
            result = _capture([sys.executable, '-c', 'print("ok")'], config, 'fixture')
            self.assertEqual(result['status'], 'error')


    def test_policy_mismatch_and_unexpected_failure_consume_attempt(self):
        config = Runtime(Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu'),
                         Path('/home/openclaw/repos/rwsp-phase1/.venv/lib/python3.11/site-packages'))
        policy = frozen_policy(config)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'result.json'
            with patch('rwsp.operational.committed_protocol', return_value={**policy, 'swap_bytes': 1}), patch('rwsp.sandbox.run_probe') as probe:
                result = preflight(Path('/unused'), output)
                self.assertFalse(result['accepted'])
                probe.assert_not_called()
                self.assertEqual(json.loads(output.read_text())['error_type'], 'ValueError')
                with self.assertRaises(FileExistsError):
                    preflight(Path('/unused'), output)
            other = Path(directory) / 'unexpected.json'
            with patch('rwsp.operational.committed_protocol', return_value=policy), patch('rwsp.sandbox.run_probe', side_effect=OSError('unavailable')):
                result = preflight(Path('/unused'), other)
                self.assertFalse(result['accepted'])
                self.assertEqual(json.loads(other.read_text())['error_type'], 'OSError')
