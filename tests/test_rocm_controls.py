"""GPU service/protocol safety without device initialization or service operations."""
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from rwsp import rocm


def result(code=0,stdout=''):
    return SimpleNamespace(returncode=code,stdout=stdout)


class RocmControls(unittest.TestCase):
    def protocol(self):
        return {**rocm.FIXED,'unit':'rwsp-phase1-rocm-smoke.service'}

    def test_launch_exception_and_failed_start_cleanup(self):
        for outcome in [RuntimeError('launch failed'),{'status':'error','returncode':1,'error':'start failed'}]:
            with self.subTest(outcome=outcome),patch('rwsp.rocm.systemctl',side_effect=[result(stdout='not-found'),result(5),result(3,'inactive')]) as control,patch('rwsp.operational.bounded_worker') as worker:
                if isinstance(outcome,Exception): worker.side_effect=outcome
                else: worker.return_value=outcome
                record=rocm.service_worker(self.protocol(),Path('/tmp/job'),10)
            self.assertEqual(record['status'],'error')
            self.assertTrue(record['service_cleanup']['confirmed_inactive'])
            self.assertEqual(control.call_args_list[1].args,('stop','rwsp-phase1-rocm-smoke.service'))

    def test_existing_unit_is_never_launched_or_stopped(self):
        with patch('rwsp.rocm.systemctl',return_value=result(stdout='loaded')) as control,patch('rwsp.operational.bounded_worker') as worker:
            with self.assertRaisesRegex(ValueError,'already exists'):
                rocm.service_worker(self.protocol(),Path('/tmp/job'),10)
        self.assertEqual(control.call_count,1);worker.assert_not_called()

    def test_stop_timeout_uses_exact_unit_kill_and_checks_state(self):
        with patch('rwsp.rocm.systemctl',side_effect=[result(stdout='not-found'),subprocess.TimeoutExpired('stop',30),result(),result(3,'inactive')]) as control,patch('rwsp.operational.bounded_worker',return_value={'status':'timeout'}):
            record=rocm.service_worker(self.protocol(),Path('/tmp/job'),10)
        self.assertTrue(record['service_cleanup']['confirmed_inactive'])
        self.assertEqual(control.call_args_list[2].args[-1],'rwsp-phase1-rocm-smoke.service')
        self.assertIn('--signal=SIGKILL',control.call_args_list[2].args)

    def test_command_has_real_caps_and_clean_environment(self):
        command=rocm.service_command(self.protocol(),Path('/tmp/job'))
        for setting in ['--property=User=openclaw','--property=SupplementaryGroups=render video',
                        '--property=TimeoutStopSec=20','--property=MemoryMax=17179869184','--property=MemorySwapMax=0','--property=RuntimeMaxSec=600']:
            self.assertIn(setting,command)
        self.assertEqual(command[command.index('/usr/bin/env')+1],'-i')
        self.assertIn(str(rocm.ENV/'.venv/bin/python'),command)
        with self.assertRaises(ValueError): rocm.service_command({'unit':'qwen38-rocmfpx.service'},Path('/tmp/job'))

    def test_parent_preflight_failure_still_persists_raw_and_summary(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);protocol=root/'protocol';protocol.write_text('frozen candidate')
            output=root/'output'
            with patch('rwsp.rocm.prepare',side_effect=ValueError('failed before launch')),patch('rwsp.rocm.service_worker') as worker:
                summary=rocm.run(protocol,output)
            worker.assert_not_called()
            self.assertFalse(summary['complete'])
            self.assertEqual(json.loads((output/'raw.json').read_text())['error'],'failed before launch')
            self.assertFalse(json.loads((output/'summary.json').read_text())['complete'])

    def test_child_retains_gate_observation_on_failure(self):
        def fail(protocol,deadline,report):
            report.update(last_gate='model_load',bf16_matmul_finite=True)
            raise RuntimeError('model transfer failed')
        with patch('resource.setrlimit'),patch('rwsp.provenance.verify_child'),patch('rwsp.provenance.capture',return_value={}),patch('rwsp.rocm.device_probe',side_effect=fail):
            record=rocm.child({'protocol':dict(rocm.FIXED),'source_sha256':{},'deadline_monotonic':1})
        self.assertEqual(record['status'],'error')
        self.assertTrue(record['bf16_matmul_finite'])
        self.assertEqual(record['last_gate'],'model_load')

    def test_throughput_prerequisite_rejects_changed_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);protocol={**rocm.FIXED,'stage':'throughput','thinking':True,'max_new_tokens':2048,
                'min_new_tokens':2048,'unit':'rwsp-phase1-rocm-throughput.service','inputs_manifest':'manifest',
                'prerequisite_protocol':'smoke','prerequisite_protocol_sha256':'frozen','prerequisite_summary':'summary'}
            (root/'summary').write_text(json.dumps({'complete':True,'protocol_sha256':'frozen',
                'parent_provenance':{'source_sha256':{'code.py':'old'}}}))
            with patch('rwsp.rocm.ROOT',root),patch('rwsp.operational.committed_protocol',return_value=protocol),patch('rwsp.provenance.capture',return_value={'source_sha256':{'code.py':'changed'}}),patch('rwsp.provenance.digest',return_value='frozen'),patch('rwsp.operational.verify_files'),patch('rwsp.provenance.verify_target_directory'):
                with self.assertRaisesRegex(ValueError,'changed'): rocm.prepare(root/'protocol')

    def test_privileged_relay_permission_failure_still_stops_service_without_unbounded_wait(self):
        process=SimpleNamespace(pid=123,returncode=None,poll=lambda:None,
            wait=lambda timeout: (_ for _ in ()).throw(subprocess.TimeoutExpired('relay',timeout)))
        with patch('rwsp.rocm.systemctl',side_effect=[result(stdout='not-found'),result(),result(3,'inactive')]) as control,patch('rwsp.operational.subprocess.Popen',return_value=process),patch('rwsp.operational.kill_process_group',side_effect=PermissionError):
            record=rocm.service_worker(self.protocol(),Path('/tmp/job'),0)
        self.assertEqual(record['status'],'timeout')
        self.assertTrue(record['relay_reap_unconfirmed'])
        self.assertTrue(record['process_group_kill_denied'])
        self.assertTrue(record['service_cleanup']['confirmed_inactive'])
        self.assertEqual(control.call_args_list[1].args,('stop','rwsp-phase1-rocm-smoke.service'))

    def test_gpu_child_cap_is_separate_from_relay_output_limit(self):
        with patch('resource.setrlimit') as limit,patch('rwsp.provenance.verify_child'),patch('rwsp.provenance.capture',return_value={}),patch('rwsp.rocm.device_probe',return_value={'status':'ok'}):
            rocm.child({'protocol':dict(rocm.FIXED),'source_sha256':{},'deadline_monotonic':1})
        import resource
        limit.assert_called_once_with(resource.RLIMIT_FSIZE,(268435456,268435456))
        self.assertEqual(rocm.FIXED['max_output_bytes'],1048576)

    def test_normal_completion_stops_service_before_process_group_cleanup(self):
        import sys
        from rwsp.operational import kill_process_group
        events=[]
        def control(action,*args):
            if action=='show': return result(stdout='not-found')
            if action=='stop': events.append('stop');return result()
            return result(3,'inactive')
        def kill(process):
            events.append('killpg')
            return kill_process_group(process)
        script = "import json;print(json.dumps(dict(status='ok')))"
        with patch('rwsp.rocm.systemctl',side_effect=control),patch('rwsp.rocm.service_command',return_value=[sys.executable,'-c',script]),patch('rwsp.operational.kill_process_group',side_effect=kill):
            record=rocm.service_worker(self.protocol(),Path('/tmp/job'),2)
        self.assertEqual(record['status'],'ok')
        self.assertTrue(record['service_cleanup']['confirmed_inactive'])
        self.assertEqual(events,['stop','killpg'])

    def test_unexpected_cleanup_exception_returns_structured_failure(self):
        def worker(*args,cleanup):
            cleanup()
            return {'status':'ok'}
        for outcomes in ([result(stdout='not-found'),RuntimeError('unexpected stop')],
                         [result(stdout='not-found'),result(),RuntimeError('unexpected check')]):
            with self.subTest(outcomes=outcomes),patch('rwsp.rocm.systemctl',side_effect=outcomes),patch('rwsp.operational.bounded_worker',side_effect=worker):
                record=rocm.service_worker(self.protocol(),Path('/tmp/job'),2)
            self.assertEqual(record['status'],'error')
            self.assertFalse(record['service_cleanup']['confirmed_inactive'])
            self.assertEqual(record['service_cleanup']['cleanup_error_type'],'RuntimeError')
            self.assertIn('unexpected',record['service_cleanup']['cleanup_error'])
