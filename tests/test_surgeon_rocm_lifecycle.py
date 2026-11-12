"""No services, GPU imports, relays, containers or frozen training are executed."""
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from rwsp import surgeon_rocm_lifecycle as lifecycle


class LifecycleTests(unittest.TestCase):
    def terminal(self, job, **changes):
        raw = {'Id': lifecycle.UNIT, 'Description': 'rwsp-rocm-v2:' + str(job),
               'LoadState': 'loaded', 'ActiveState': 'active', 'SubState': 'exited',
               'ControlGroup': lifecycle.CGROUP, 'Result': 'success',
               'CPUUsageNSec': '2500000000', 'MemoryPeak': '123456', 'TasksCurrent': '0'}
        raw.update(changes)
        return raw

    def fake_run(self, changes=None, timeout=False, preexisting=False, cleanup_missing=False, stop_fails=False, reset_fails=False, cleanup_transition=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'runs/phase4-surgeon-rocm-v2'
            output.mkdir(parents=True)
            job = output / 'job.json'
            now = time.monotonic()
            job.write_text(json.dumps({'output': str(output), 'source': {}, 'protocol_sha256': 'p',
                'runtime_seal_sha256': 'r', 'deadline_monotonic': now + 100}))
            terminal = self.terminal(job, **(changes or {}))
            events = []
            calls = [0]

            def show(deadline):
                calls[0] += 1
                if calls[0] == 1:
                    return terminal if preexisting else {'LoadState': 'not-found'}
                if ('stopped' in events or 'reset-done' in events) and not cleanup_missing:
                    return {'LoadState': 'not-found'}
                if timeout:
                    return dict(terminal, SubState='running', ActiveState='active')
                if cleanup_transition and calls[0] >= 3:
                    return dict(terminal, **cleanup_transition)
                return terminal

            def ctl(arguments, deadline, seconds=5):
                if arguments[0] == 'stop':
                    events.append('stop')
                    if stop_fails:
                        return 1, '', ''
                    events.append('stopped')
                elif arguments[0] == 'reset-failed':
                    events.append('reset-failed')
                    if reset_fails:
                        return 1, '', ''
                    events.append('reset-done')
                else:
                    events.append(arguments[0])
                return 0, '', ''

            parser = lifecycle.terminal_stats

            def parse(raw):
                self.assertNotIn('stop', events)
                events.append('terminal-stats')
                return parser(raw)

            def absence():
                events.append('absence')
                return {'proof': 'fake-empty'}

            clock = [now]

            def monotonic():
                if timeout:
                    clock[0] += 40
                return clock[0]

            with patch.object(lifecycle, 'ROOT', root), patch.object(lifecycle, '_show', side_effect=show), \
                 patch.object(lifecycle, '_client', return_value=(0, '', '')) as launch, \
                 patch.object(lifecycle, '_ctl', side_effect=ctl), \
                 patch.object(lifecycle, 'terminal_stats', side_effect=parse), \
                 patch.object(lifecycle, 'task_absence', side_effect=absence), \
                 patch.object(lifecycle.time, 'sleep'), patch.object(lifecycle.time, 'monotonic', side_effect=monotonic):
                result = lifecycle.service_run(job, output, now + 300)
            return result, events, launch.call_count

    def test_exited_statistics_precede_cleanup(self):
        result, events, launched = self.fake_run()
        self.assertEqual(result['status'], 'ok', result)
        self.assertTrue(result['cleanup_confirmed'])
        self.assertEqual(result['terminal_stats']['cpu_usage_nsec'], 2500000000)
        self.assertEqual(result['terminal_stats']['cpu_seconds'], 2.5)
        self.assertEqual(result['terminal_stats']['memory_peak_bytes'], 123456)
        self.assertIsNone(result['terminal_stats']['io_read_bytes'])
        self.assertLess(events.index('terminal-stats'), events.index('stop'))
        self.assertLess(events.index('absence'), events.index('stop'))
        self.assertEqual(launched, 1)
        self.assertGreaterEqual(result['reaped_client_cpu_seconds'], 0)

    def test_timeout_result_in_exited_and_failed_still_has_terminal_stats(self):
        for state, operation in (('exited', 'stop'), ('failed', 'reset-failed')):
            with self.subTest(state=state):
                result, events, _ = self.fake_run({'SubState': state, 'Result': 'timeout'})
                self.assertEqual(result['status'], 'error')
                self.assertIsNotNone(result['terminal_stats'])
                self.assertTrue(result['cleanup_confirmed'])
                self.assertLess(events.index('terminal-stats'), events.index(operation))

    def test_timeout_race_after_exited_refreshes_statistics_before_reset(self):
        result, events, _ = self.fake_run(cleanup_transition={
            'SubState': 'failed', 'Result': 'timeout', 'CPUUsageNSec': '3000000000'})
        self.assertEqual(result['status'], 'error')
        self.assertTrue(result['cleanup_confirmed'])
        self.assertEqual(result['terminal_stats']['cpu_seconds'], 3.0)
        self.assertIn('reset-failed', events)
        self.assertNotIn('stop', events)

    def test_stop_and_reset_failures_fail_cleanup(self):
        result, events, _ = self.fake_run(stop_fails=True)
        self.assertEqual(result['status'], 'error')
        self.assertFalse(result['cleanup_confirmed'])
        self.assertIn('kill', events)
        result, events, _ = self.fake_run({'SubState': 'failed', 'Result': 'exit-code'}, reset_fails=True)
        self.assertEqual(result['status'], 'error')
        self.assertFalse(result['cleanup_confirmed'])
        self.assertIn('reset-failed', events)

    def test_failed_worker_still_captures_terminal_stats_before_stop(self):
        result, events, _ = self.fake_run({'SubState': 'failed', 'Result': 'exit-code'})
        self.assertEqual(result['status'], 'error')
        self.assertIsNotNone(result['terminal_stats'])
        self.assertTrue(result['cleanup_confirmed'])
        self.assertLess(events.index('terminal-stats'), events.index('reset-failed'))
        self.assertNotIn('stop', events)

    def test_unset_stats_and_live_tasks_are_incomplete_even_after_cleanup(self):
        for changes in ({'CPUUsageNSec': '[not set]'}, {'CPUUsageNSec': 'nan'},
                        {'MemoryPeak': '18446744073709551615'}, {'TasksCurrent': '1'},
                        {'MemoryPeak': ''}, {'CPUUsageNSec': '-1'}):
            with self.subTest(changes=changes):
                result, _, _ = self.fake_run(changes)
                self.assertEqual(result['status'], 'error')
                self.assertIsNone(result['terminal_stats'])
                self.assertTrue(result['cleanup_confirmed'])

    def test_timeout_never_fabricates_terminal_usage(self):
        result, events, _ = self.fake_run(timeout=True)
        self.assertEqual(result['status'], 'error')
        self.assertIsNone(result['terminal_stats'])
        self.assertIn('stop', events)
        self.assertTrue(result['cleanup_confirmed'])

    def test_preexisting_unit_is_never_launched_or_stopped(self):
        result, events, launched = self.fake_run(preexisting=True)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(launched, 0)
        self.assertEqual(events, [])

    def test_wrong_unit_or_group_is_never_stopped(self):
        for changes in ({'Id': 'unrelated.service'}, {'ControlGroup': '/other'}, {'Description': 'unrelated'}):
            with self.subTest(changes=changes):
                result, events, _ = self.fake_run(changes)
                self.assertEqual(result['status'], 'error')
                self.assertFalse(result['cleanup_confirmed'])
                self.assertNotIn('stop', events)

    def test_cleanup_not_found_is_required(self):
        result, _, _ = self.fake_run(cleanup_missing=True)
        self.assertEqual(result['status'], 'error')
        self.assertFalse(result['cleanup_confirmed'])
        self.assertIsNotNone(result['terminal_stats'])

    def test_fixed_launch_argv(self):
        command = lifecycle.service_command(Path('/fixed/job.json'))
        self.assertEqual(command[:4], ['/usr/bin/sudo', '-n', '/usr/bin/systemd-run', '--quiet'])
        for forbidden in ('--wait', '--pipe', '--collect'):
            self.assertNotIn(forbidden, command)
        self.assertIn('--unit=' + lifecycle.UNIT, command)
        self.assertIn('--property=RemainAfterExit=yes', command)
        self.assertIn('--property=TemporaryFileSystem=/tmp:rw,size=1073741824,mode=1777', command)
        self.assertIn('HIP_VISIBLE_DEVICES=0', command)
        self.assertIn('ROCR_VISIBLE_DEVICES=0', command)
        self.assertIn('OPENBLAS_NUM_THREADS=1', command)
        self.assertEqual(command[-5:], [str(lifecycle.ROCM_PYTHON), '-I', str(lifecycle.ROOT / 'rwsp/surgeon_rocm.py'), '--worker', '/fixed/job.json'])

    def test_existing_and_removed_cgroup_proofs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cgroup = root / 'cg'
            proc = root / 'proc'
            proc.mkdir()
            target = cgroup / lifecycle.CGROUP.lstrip('/')
            target.mkdir(parents=True)
            (target / 'cgroup.procs').write_text('')
            with patch.object(lifecycle, 'CGROOT', cgroup), patch.object(lifecycle, 'PROC', proc):
                self.assertEqual(lifecycle.task_absence()['proof'], 'existing-empty-cgroup.procs')
                (target / 'cgroup.procs').write_text('12\n')
                with self.assertRaises(ValueError):
                    lifecycle.task_absence()
                (target / 'cgroup.procs').unlink()
                target.rmdir()
                pid = proc / '12'
                pid.mkdir()
                (pid / 'cgroup').write_text('0::/unrelated\n')
                proof = lifecycle.task_absence()
                self.assertEqual(proof['pids_scanned'], 1)
                (pid / 'cgroup').write_text('0::' + lifecycle.CGROUP + '/descendant\n')
                with self.assertRaises(ValueError):
                    lifecycle.task_absence()

    def test_pseudo_reader_bounds_and_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'value'
            path.write_text('12345')
            self.assertEqual(lifecycle.read_pseudo(path, 5), '12345')
            actual = os.stat(path)
            with patch.object(lifecycle.os, 'fstat', return_value=SimpleNamespace(st_mode=actual.st_mode, st_size=0)):
                self.assertEqual(lifecycle.read_pseudo(path, 5), '12345')
            with self.assertRaises(ValueError):
                lifecycle.read_pseudo(path, 4)
            link = Path(directory) / 'link'
            link.symlink_to(path)
            with self.assertRaises(OSError):
                lifecycle.read_pseudo(link)

    def test_client_timeout_kills_and_reaps_own_group(self):
        child = MagicMock(pid=12345)
        child.poll.return_value = None
        with patch.object(lifecycle.subprocess, 'Popen', return_value=child), \
             patch.object(lifecycle.time, 'monotonic', side_effect=[0, 0, 2]), \
             patch.object(lifecycle.os, 'killpg') as kill:
            with self.assertRaises(TimeoutError):
                lifecycle._client(['fake-only'], 10, 1)
        kill.assert_called_once_with(12345, lifecycle.signal.SIGKILL)
        child.wait.assert_called_once_with(timeout=2)

    def test_client_stream_overflow_kills_and_reaps(self):
        child = MagicMock(pid=12345)
        child.poll.return_value = None

        def create(command, stdout, stderr, **kwargs):
            stdout.write(b'x' * (lifecycle.MAX_IPC + 1))
            stdout.flush()
            return child

        with patch.object(lifecycle.subprocess, 'Popen', side_effect=create), \
             patch.object(lifecycle.time, 'monotonic', return_value=0), \
             patch.object(lifecycle.os, 'killpg') as kill:
            with self.assertRaises(ValueError):
                lifecycle._client(['fake-only'], 10, 1)
        kill.assert_called_once_with(12345, lifecycle.signal.SIGKILL)
        child.wait.assert_called_once_with(timeout=2)

    def test_artifact_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            path = output / 'oversize'
            with path.open('wb') as stream:
                stream.truncate(16777217)
            with self.assertRaises(ValueError):
                lifecycle._artifact_bound(output)
            path.unlink()
            (output / 'link').symlink_to('/unrelated')
            with self.assertRaises(ValueError):
                lifecycle._artifact_bound(output)


if __name__ == '__main__':
    unittest.main()
