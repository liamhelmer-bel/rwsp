"""Controller tests only. No isolation/escape experiment runs in unit discovery."""
from dataclasses import replace
from pathlib import Path
import subprocess
import json
import hashlib
import sys
import tempfile
import unittest
from unittest.mock import patch

from rwsp.sandbox import Runtime, boundary_digest, bubblewrap_command, service_command, run_candidate, _capture, _cleanup, frozen_policy, preflight, _run


def runtime():
    return Runtime(Path('/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu'),
                   Path('/home/openclaw/repos/rwsp-phase1/.venv/lib/python3.11/site-packages'))


class SandboxControllerTests(unittest.TestCase):
    def test_no_host_home_or_output_bind_and_fixed_service_policy(self):
        config = runtime()
        with patch.object(Path, 'is_file', return_value=True), patch.object(Path, 'is_dir', return_value=True):
            command = service_command(config, Path('/explicit/input'), 'rwsp-phase2-sandbox-' + 'a' * 32 + '.service')
        self.assertIn('--property=User=root', command)
        self.assertIn('--property=MemorySwapMax=0', command)
        self.assertLess(command.index('/usr/bin/setpriv'), command.index('/usr/bin/bwrap'))
        self.assertIn('--clear-groups', command)
        self.assertIn('--reuid=975', command)
        self.assertIn('--property=KillMode=control-group', command)
        self.assertIn('--property=TasksMax=32', command)
        bubble = bubblewrap_command(config, Path('/explicit/input'), 'rwsp-phase2-sandbox-' + 'a' * 32 + '.service')
        self.assertIn('--remount-ro', bubble)
        self.assertFalse(any('ProtectKernel' in item for item in command))
        self.assertTrue(any(item.startswith('--property=ExecStopPost=/usr/bin/setpriv --reuid=1001') for item in command))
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
            with patch('rwsp.operational.committed_protocol', return_value=policy), patch('rwsp.provenance.capture', return_value={}), patch('rwsp.sandbox.run_probe', side_effect=OSError('unavailable')):
                result = preflight(Path('/unused'), other)
                self.assertFalse(result['accepted'])
                self.assertEqual(json.loads(other.read_text())['error_type'], 'OSError')


    def test_kill_error_retains_output_cleanup_and_null_stdin(self):
        with patch('rwsp.sandbox._cleanup', return_value={'confirmed': True}), patch('rwsp.sandbox.os.killpg', side_effect=PermissionError('denied')):
            result = _capture([sys.executable, '-c', 'import os;print(os.readlink("/proc/self/fd/0"))'], runtime(), 'fixture')
        self.assertEqual(result['status'], 'error')
        self.assertIn(b'/dev/null', result['stdout'])
        self.assertTrue(result['cleanup']['confirmed'])
        self.assertEqual(result['controller_errors'][0]['error_type'], 'PermissionError')

    def test_dependency_changes_invalidate_boundary_attestation_before_launch(self):
        config = runtime()
        accepted = {'accepted': True, 'status': 'ok', 'boundary_sha256': boundary_digest(config),
                    'cleanup': {'confirmed': True}}
        original_read = Path.read_bytes
        for dependency in ('targets.py', 'replay_patch.py', 'rocm.py', '__init__.py'):
            def altered_read(path):
                data = original_read(path)
                return data + b'\n# changed boundary dependency\n' if path.name == dependency else data
            with self.subTest(dependency=dependency), patch.object(Path, 'read_bytes', altered_read), patch('rwsp.sandbox._run') as launch:
                with self.assertRaises(ValueError):
                    run_candidate(config, {'candidate.py': b'pass'}, accepted)
                launch.assert_not_called()

    def test_rejected_monitor_retains_bounded_error_and_identity_diagnostics(self):
        monitor_hash = hashlib.sha256(Path(__file__).resolve().parents[1].joinpath('rwsp/sandbox_monitor.py').read_bytes()).hexdigest()
        # The launch is mocked; only controller file handling/validation executes.
        for failure in ('monitor', 'identity'):
            def captured(command, config, unit):
                self.unit = unit
                return {'status': 'error', 'observed_limits': {}, 'cleanup': {'confirmed': True},
                        'stdout': b'', 'stderr': b''}
            def evidence_bytes(path, cap):
                self.assertEqual(cap, 32768)
                record = {'status': 'error', 'unit': self.unit, 'source_sha256': monitor_hash,
                          'error_type': 'ValueError', 'error': 'dotted counter diagnostic'}
                if failure == 'identity':
                    record['source_sha256'] = '0' * 64
                return json.dumps(record).encode()
            with self.subTest(failure=failure), patch('rwsp.sandbox._capture', side_effect=captured), patch('rwsp.targets.read_regular', side_effect=evidence_bytes):
                result = _run(runtime(), {'candidate.py': b'pass'})
            self.assertEqual(result['status'], 'error')
            self.assertEqual(result['rejected_service_evidence']['error'], 'dotted counter diagnostic')
            self.assertEqual(result['rejected_service_evidence']['error_type'], 'ValueError')
            self.assertIn('reported error' if failure == 'monitor' else 'identity mismatch', result['evidence_error'])
            self.assertNotIn('service_evidence', result)


class SeccompBoundaryTests(unittest.TestCase):
    def test_setup_ambient_capability_and_fixed_syscall_contract(self):
        from rwsp.sandbox import syscall_policy_digest
        from rwsp.sandbox_monitor import SYSCALL_DENYLIST
        command = service_command(runtime(), Path('/tmp/input'), 'rwsp-phase2-sandbox-' + 'd'*32 + '.service')
        self.assertIn('--property=AmbientCapabilities=CAP_SETUID', command)
        self.assertIn('--property=SystemCallFilter=~' + ' '.join(SYSCALL_DENYLIST), command)
        self.assertIn('--property=SystemCallErrorNumber=EPERM', command)
        self.assertIn('--property=SystemCallArchitectures=native', command)
        self.assertIn('--ambient-caps=-all', command)
        monitor = next(item for item in command if item.startswith('--property=ExecStopPost='))
        self.assertIn('--ambient-caps=-all', monitor)
        self.assertIn('--inh-caps=-all', monitor)
        self.assertIn('--bounding-set=-all', monitor)
        self.assertEqual(frozen_policy(runtime())['seccomp_policy_sha256'], syscall_policy_digest())
        previous = syscall_policy_digest()
        with patch('rwsp.sandbox_monitor.SYSCALL_ERROR', 'EACCES'):
            self.assertNotEqual(previous, syscall_policy_digest())
        with patch('rwsp.sandbox_monitor.SYSCALL_DENYLIST', SYSCALL_DENYLIST + ('mount',)):
            self.assertNotEqual(previous, syscall_policy_digest())

    def test_old_or_inactive_attestation_cannot_reach_candidate_launch(self):
        from rwsp.sandbox import syscall_policy_digest
        accepted = {'accepted': True, 'status': 'ok', 'boundary_sha256': boundary_digest(runtime()),
                    'cleanup': {'confirmed': True}, 'seccomp_required': True, 'seccomp_active': True,
                    'seccomp_policy_sha256': syscall_policy_digest()}
        for key, value in [('seccomp_required', False), ('seccomp_active', False), ('seccomp_policy_sha256', '0'*64)]:
            bad = {**accepted, key: value}
            with patch('rwsp.sandbox._run') as launch, self.assertRaises(ValueError):
                run_candidate(runtime(), {'candidate.py': b'pass'}, bad)
            launch.assert_not_called()
        old = {key: value for key, value in accepted.items() if not key.startswith('seccomp')}
        with patch('rwsp.sandbox._run') as launch, self.assertRaises(ValueError):
            run_candidate(runtime(), {'candidate.py': b'pass'}, old)
        launch.assert_not_called()

    def test_probe_attestation_requires_candidate_and_monitor_seccomp(self):
        from rwsp.sandbox import run_probe
        for candidate, monitor in ((0, True), (1, True), (2, False), (2, True)):
            record = {'status': 'ok', 'stdout': json.dumps({'probe': 'isolated', 'seccomp': candidate}).encode(),
                      'seccomp_monitor_verified': monitor, 'observed_limits': {'memory.max': '2147483648',
                      'memory.swap.max': '0', 'pids.max': '32', 'cpu.max': '100000 100000'},
                      'service_evidence': {'service_result': 'success', 'exit_code': 'exited', 'exit_status': '0'}}
            with patch('rwsp.sandbox.audit_candidate_account', return_value={}), patch('rwsp.sandbox.audit_runtime'), patch('rwsp.sandbox._run', return_value=record):
                result = run_probe(runtime())
            self.assertEqual(result['accepted'], candidate == 2 and monitor)
            self.assertEqual(result['seccomp_active'], candidate == 2 and monitor)

    def test_completed_preflight_replaces_interrupted_sentinel(self):
        from rwsp.sandbox import syscall_policy_digest
        with tempfile.TemporaryDirectory() as directory:
            protocol = Path(directory) / 'protocol'; protocol.write_text('fixed')
            output = Path(directory) / 'result'
            observed = {'status': 'error', 'accepted': False, 'stdout': b'negative', 'stderr': b'failure',
                        'seccomp_active': False, 'seccomp_policy_sha256': syscall_policy_digest()}
            with patch('rwsp.operational.committed_protocol', return_value=frozen_policy(runtime())), patch('rwsp.provenance.capture', return_value={}), patch('rwsp.sandbox.run_probe', return_value=observed):
                record = preflight(protocol, output)
            self.assertNotIn('error', record)
            self.assertEqual(json.loads(output.read_text())['stderr'], 'failure')

    def test_controller_revalidates_monitor_manager_proof_and_keeps_rejection(self):
        from rwsp.sandbox_monitor import SYSCALL_DENYLIST, systemd_policy_command
        monitor_hash = hashlib.sha256(Path(__file__).resolve().parents[1].joinpath('rwsp/sandbox_monitor.py').read_bytes()).hexdigest()
        raw = 'SystemCallFilter=~' + ' '.join(SYSCALL_DENYLIST) + '\nSystemCallArchitectures=native\nSystemCallErrorNumber=1\n'
        for valid in (True, False):
            def captured(command, config, unit):
                self.unit = unit
                return {'status': 'ok', 'observed_limits': {}, 'stdout': b'', 'stderr': b'',
                        'cleanup': {'confirmed': True}}
            def evidence(path, cap):
                manager = {'status': 'ok', 'returncode': 0, 'command': systemd_policy_command(self.unit),
                           'stdout': raw if valid else raw.replace('Number=1', 'Number=0')}
                return json.dumps({'status': 'ok', 'unit': self.unit, 'cgroup': '/system.slice/' + self.unit,
                                   'source_sha256': monitor_hash, 'limits': {},
                                   'seccomp': {'monitor_seccomp': 2, 'monitor_status': 'Seccomp: 2',
                                               'manager': manager}}).encode()
            with patch('rwsp.sandbox._capture', side_effect=captured), patch('rwsp.targets.read_regular', side_effect=evidence):
                result = _run(runtime(), {'candidate.py': b'pass'})
            self.assertEqual(result['seccomp_monitor_verified'], valid)
            if valid:
                self.assertIn('service_evidence', result)
            else:
                self.assertEqual(result['status'], 'error')
                self.assertIn('rejected_service_evidence', result)
