"""Alternate CPU/mocked contracts only: never a frozen preview or GPU operation."""
import copy
from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import torch
from safetensors.torch import save
from rwsp import surgeon_rocm_runtime as runtime
from rwsp import surgeon_rocm as controller
from rwsp.surgeon_training import TinyPolicy, initialize, VerifierRewardBridge, parameter_hashes
from rwsp.training_smoke import _step, _collect_rollouts, _check_restores, write_json, digest
from rwsp.targets import canonical_json


class RuntimeContracts(unittest.TestCase):
    def test_clean_relay_environment_is_explicit_and_cpu_only(self):
        env = runtime.relay_environment()
        self.assertEqual(env['OMP_NUM_THREADS'], '1')
        self.assertEqual(env['MKL_NUM_THREADS'], '1')
        self.assertEqual(env['OPENBLAS_NUM_THREADS'], '1')
        self.assertFalse(any(key.startswith(('HIP_', 'ROCR_')) for key in env))
        self.assertEqual(env['TMPDIR'], str(runtime.SCRATCH))

    def test_pseudo_reads_accept_size_zero_and_bound_actual_bytes(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'value'
            path.write_bytes(b'1234')
            self.assertEqual(runtime.pseudo_read(path, 4), b'1234')
            with self.assertRaises(ValueError):
                runtime.pseudo_read(path, 3)
            link = Path(name) / 'link'; link.symlink_to(path)
            with self.assertRaises(OSError):
                runtime.pseudo_read(link)

    def test_runtime_file_seal_detects_bit_or_link_drift(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'python'; path.write_bytes(b'alternate-runtime')
            link = Path(name) / 'venv-python'; link.symlink_to(path)
            seal = {'python_links': {str(link): str(path)}, 'files': [runtime._file_pin(path)]}
            runtime.verify_runtime_seal(seal, float('inf'))
            path.write_bytes(b'changed-runtime')
            with self.assertRaisesRegex(ValueError, 'changed'):
                runtime.verify_runtime_seal(seal, float('inf'))

    def test_cgroup_relay_escape_is_failure(self):
        with patch.object(runtime, '_owned_cgroup', return_value=Path('/fake')), patch.object(runtime, 'pseudo_read', return_value=b'42\n'), patch.object(runtime.os, 'getpid', return_value=42):
            runtime.check_expected_processes()
            with patch.object(runtime, 'pseudo_read', return_value=b'42\n43\n'), self.assertRaisesRegex(ValueError, 'remaining'):
                runtime.check_expected_processes()

    def test_native_gru_checks_without_gpu_initialization(self):
        module = MagicMock(); module.parameters.return_value = []
        with patch.object(torch.backends, 'cudnn', MagicMock(enabled=True)), self.assertRaisesRegex(ValueError, 'cudnn'):
            runtime._native_forward(module, ())
        with patch.object(torch.backends, 'cudnn', MagicMock(enabled=False)), self.assertRaisesRegex(ValueError, 'activation'):
            runtime._native_forward(module, (torch.ones(1),))
        MiopenBackward = type('MiopenBackward', (), {'next_functions': ()})
        output = MagicMock(); output.device.type = 'cuda'; output.grad_fn = MiopenBackward()
        with self.assertRaisesRegex(ValueError, 'MIOpen'):
            runtime._native_gru_output(module, (), (output, None))

    def test_cpu_predecessor_and_code_review_gate_reject_drift(self):
        with patch.object(controller, 'read_regular', return_value=b'{}'), self.assertRaises(ValueError):
            controller._cpu_evidence()
        with patch.object(controller, 'read_regular', return_value=canonical_json({'status': 'GO'})), self.assertRaises(ValueError):
            controller._review_gate({'commit': 'a'*40, 'tracked_sha256': 'b'*64})


class AlternateCPUBridge(unittest.TestCase):
    def fake_verifier(self, target, patch, base, inputs, mask, name):
        return {'status': 'ok', 'kind': 'synthetic_linear_anchors', 'payload_sha256': patch.payload_sha256,
                'target_sha256': target.sha256, 'anchor_sha256': digest(save({'inputs': inputs, 'mask': mask})),
                'base_payload_sha256': digest(save(base)), 'unmasked_positions': 2,
                'mean_token_kl_base_candidate': float(patch.tensors()['W'][0, 0]) / 20,
                'changed_tensors': patch.changed_tensors, 'changed_entries': patch.changed_entries,
                'changes': [asdict(change) for change in patch.changes]}

    def test_relay_owns_bytes_and_uses_fixed_cpu_command_even_on_timeout(self):
        bridge = VerifierRewardBridge(self.fake_verifier)
        _, artifact, _ = bridge.evaluate(2, 3.5)
        with tempfile.TemporaryDirectory() as name, patch.object(runtime, 'SCRATCH', Path(name)), patch('rwsp.operational.bounded_worker', return_value={'status': 'timeout'}) as bounded, patch.object(runtime, 'check_expected_processes') as check:
            result = runtime.cpu_relay(bridge.target, artifact, bridge.base, torch.eye(3).reshape(1, 3, 3), torch.tensor([[True, False, True]]), 'W')
            command = bounded.call_args.args[0]
            self.assertEqual(command[:2], ['/usr/bin/env', '-i'])
            self.assertIn(str(runtime.CPU_PYTHON), command)
            self.assertFalse(any(value.startswith(('HIP_', 'ROCR_')) for value in command))
            self.assertEqual(result['status'], 'timeout')
            check.assert_called_once()
            self.assertFalse(list(Path(name).iterdir()))

    def test_relay_job_reconstructs_inputs_and_calls_unchanged_verifier_mock(self):
        bridge = VerifierRewardBridge(self.fake_verifier)
        _, artifact, _ = bridge.evaluate(1, 2.5)
        environment = runtime.relay_environment()
        with tempfile.TemporaryDirectory() as name, patch.object(runtime, 'SCRATCH', Path(name)), patch('rwsp.operational.bounded_worker') as bounded, patch.object(runtime, 'check_expected_processes'), patch.object(runtime.resource, 'setrlimit'), patch('rwsp.verifier.verify_synthetic', side_effect=self.fake_verifier) as verifier, patch.object(runtime, 'relay_environment', return_value=environment):
            def invoke(command, seconds, limit):
                return runtime.relay_job(Path(command[-1]))
            bounded.side_effect = invoke
            result = runtime.cpu_relay(bridge.target, artifact, bridge.base, torch.eye(3).reshape(1, 3, 3), torch.tensor([[True, True, False]]), 'W')
            self.assertEqual(result['status'], 'ok')
            verifier.assert_called_once()

    def test_alternate_sampling_step_and_cpu_snapshot_restore(self):
        model = initialize(TinyPolicy(), offset=9)
        contexts = torch.tensor([[7, 2, 4], [3, 6, 1], [5, 0, 7]])
        _step(model, model(contexts).square().mean())
        bridge = VerifierRewardBridge(self.fake_verifier, launcher_threads=1)
        rows = [{'id': f'alt-{i}', 'context_tokens': context.tolist(), 'anchor_scale': 2.5+i} for i, context in enumerate(contexts[:2])]
        with tempfile.TemporaryDirectory() as name:
            output = Path(name)
            actions, rewards, trajectories, evidence, last, logits, logps = _collect_rollouts(output, copy.deepcopy(model).requires_grad_(False), contexts, rows, bridge, dict.fromkeys(['code','protocol','model','data','target'],'a'*64))
            self.assertTrue(all(action.device.type == 'cpu' for action in actions))
            self.assertTrue(torch.equal(logps, logits.log_softmax(-1)))
            self.assertEqual(len(evidence), 16)
            self.assertEqual(bridge.accounting[0]['launcher_threads'], 1)
            before = parameter_hashes(model)
            _check_restores(output, model, contexts, bridge, last)
            self.assertEqual(before, parameter_hashes(model))


class ControllerAccounting(unittest.TestCase):
    def test_final_validation_is_charged_before_caps_and_ledger_survives(self):
        from rwsp import surgeon_rocm_lifecycle
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); output = root / 'runs/alternate'
            protocol = root / controller.PROTOCOL; protocol.parent.mkdir(parents=True)
            protocol.write_bytes(b'alternate protocol')
            clock = {'wall': 0., 'cpu': 0.}
            source = {'commit': 'a'*40, 'tracked_sha256': 'b'*64}
            def final_check(*args):
                clock['wall'] += 651
                clock['cpu'] += 1201
            fake_service = {'status': 'ok', 'cleanup_confirmed': True, 'terminal_stats': {'cpu_seconds': 1}}
            with patch.object(controller, 'ROOT', root), patch.object(controller, 'OUTPUT', output), patch.object(controller, '_preflight', return_value=(source, {'files': []})), patch.object(controller, 'source_identity', return_value=source), patch.object(controller, 'verify_runtime_seal', side_effect=final_check), patch.object(controller, '_hash_worker_artifacts', return_value={}), patch.object(controller, '_worker_result', return_value={'status': 'ok'}), patch.object(surgeon_rocm_lifecycle, 'service_run', return_value=fake_service), patch.object(controller, '_usage', side_effect=lambda: clock['cpu']), patch.object(controller.time, 'monotonic', side_effect=lambda: clock['wall']):
                result = controller.run(output)
            self.assertFalse(result['accounting_complete'])
            self.assertEqual(result['charged_cpu_seconds'], 1202)
            self.assertEqual(result['wall_seconds'], 651)
            self.assertRegex(result['failure'], 'cap exceeded|outer deadline')
            self.assertTrue((output / 'ledger.json').exists())
            self.assertTrue((output / 'artifact-manifest.json').exists())

    def test_preflight_failure_has_honest_incomplete_ledger(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); output = root / 'runs/alternate'
            protocol = root / controller.PROTOCOL; protocol.parent.mkdir(parents=True)
            protocol.write_bytes(b'alternate protocol')
            with patch.object(controller, 'ROOT', root), patch.object(controller, 'OUTPUT', output), patch.object(controller, '_preflight', side_effect=ValueError('alternate admission failure')):
                result = controller.run(output)
            self.assertFalse(result['accounting_complete'])
            self.assertIsNone(result['unit_cpu_seconds'])
            self.assertEqual(result['unmeasured_unit_conservative_charge_seconds'], 600)
            self.assertIn('admission failure', result['failure'])


class TrustedEnvironment(unittest.TestCase):
    def test_scoped_env_reaches_popen_and_resets_after_exception(self):
        from rwsp import operational
        environment = runtime.relay_environment()
        with patch.object(operational.subprocess, 'Popen') as popen, patch.object(operational, '_monitor_worker', return_value=None), patch.object(operational, '_cleanup_worker', return_value={}), patch.object(operational, '_decode_worker', return_value={'status': 'ok'}):
            popen.return_value.returncode = 0
            with operational.trusted_worker_environment(environment):
                operational.bounded_worker(['fixed-fake-python'], 1, 1024)
            self.assertEqual(popen.call_args.kwargs['env'], environment)
            operational.bounded_worker(['fixed-fake-python'], 1, 1024)
            original = popen.call_args.kwargs['env']
            self.assertEqual(original['OMP_NUM_THREADS'], '4')
            self.assertEqual(original['HOME'], str(operational.ROOT / 'artifacts/phase1/offline-home'))
            self.assertNotIn('TMPDIR', original)
            with self.assertRaises(RuntimeError):
                with operational.trusted_worker_environment(environment):
                    raise RuntimeError('alternate failure')
            self.assertIsNone(operational._WORKER_ENVIRONMENT.get())
        for change in [{'HIP_VISIBLE_DEVICES': '0'}, {'OMP_NUM_THREADS': '4'}, {'HOME': '/unrelated'}]:
            with self.assertRaises(ValueError):
                with operational.trusted_worker_environment({**environment, **change}):
                    self.fail('invalid environment accepted')


class RewardOnlyPreparation(unittest.TestCase):
    def test_existing_preparer_can_omit_both_protected_splits(self):
        from rwsp.training_smoke import prepare, fixture_bytes
        with tempfile.TemporaryDirectory() as name:
            root = Path(name); docs = root / 'docs/phase4'; docs.mkdir(parents=True)
            rows = fixture_bytes('reward', range(4))
            manifest = {'splits': {'reward': {'path': 'data/alternate-reward.jsonl', 'sha256': digest(rows), 'size_bytes': len(rows)}}}
            write_json(docs / 'synthetic-data-manifest.json', manifest)
            prepare(root, reward_only=True)
            self.assertEqual((root / 'data/alternate-reward.jsonl').read_bytes(), rows)
            self.assertEqual([path.name for path in (root / 'data').iterdir()], ['alternate-reward.jsonl'])


class MockedGPUAdmission(unittest.TestCase):
    def test_pinned_versions_single_arch_and_fixed_allocator_fraction(self):
        from contextlib import ExitStack
        from types import SimpleNamespace
        cuda = MagicMock()
        cuda.is_available.return_value = True
        cuda.device_count.return_value = 1
        cuda.get_device_properties.return_value = SimpleNamespace(total_memory=16 * 1024**3, gcnArchName='gfx1151:sramecc-', name='alternate mocked device')
        with tempfile.TemporaryDirectory() as name, ExitStack() as stack:
            stack.enter_context(patch.object(torch, 'cuda', cuda))
            stack.enter_context(patch.object(torch, '__version__', '2.10.0+rocm7.2.4.git3d3aa833'))
            stack.enter_context(patch.object(torch.version, 'hip', '7.2.53211'))
            stack.enter_context(patch('importlib.metadata.version', return_value='2.10.0+rocm7.2.4.lw.git3d3aa833'))
            for method in ('set_num_threads', 'set_num_interop_threads', 'manual_seed'):
                stack.enter_context(patch.object(torch, method))
            stack.enter_context(patch.object(torch.backends, 'cudnn', MagicMock()))
            stack.enter_context(patch.object(torch.backends, 'cuda', MagicMock()))
            runtime.record_gpu_runtime(Path(name))
            cuda.set_per_process_memory_fraction.assert_called_once_with(.5, 0)
            self.assertFalse(torch.backends.cudnn.enabled)
            cuda.device_count.return_value = 2
            with self.assertRaisesRegex(ValueError, 'single'):
                runtime.record_gpu_runtime(Path(name))
            cuda.device_count.return_value = 1
            cuda.get_device_properties.return_value.gcnArchName = 'gfx1100'
            with self.assertRaisesRegex(ValueError, 'architecture'):
                runtime.record_gpu_runtime(Path(name))


class MockedNamespaceAdmission(unittest.TestCase):
    def test_actual_group_cgroup_and_canonical_tmpfs_gates(self):
        from contextlib import ExitStack
        from types import SimpleNamespace
        mount = b'81 22 0:91 / /tmp rw,nosuid,nodev - tmpfs tmpfs rw,size=1048576k\n'
        def pseudo(path, limit=65536):
            return {'memory.max': b'17179869184', 'memory.swap.max': b'0', 'mountinfo': mount}[Path(path).name]
        with ExitStack() as stack:
            stack.enter_context(patch('pwd.getpwnam', return_value=SimpleNamespace(pw_uid=1000)))
            stack.enter_context(patch('grp.getgrnam', return_value=SimpleNamespace(gr_gid=1001)))
            stack.enter_context(patch.object(runtime.os, 'geteuid', return_value=1000))
            stack.enter_context(patch.object(runtime.os, 'getegid', return_value=1001))
            groups = stack.enter_context(patch.object(runtime.os, 'getgroups', return_value=[993, 44]))
            stack.enter_context(patch.object(runtime.os, 'open', return_value=17))
            stack.enter_context(patch.object(runtime.os, 'close'))
            stack.enter_context(patch.object(runtime.os, 'statvfs', return_value=SimpleNamespace(f_blocks=262144, f_frsize=4096)))
            stack.enter_context(patch.object(runtime.os, 'environ', {**runtime.relay_environment(), 'TORCH_HOME': str(runtime.SCRATCH/'torch'), 'MIOPEN_USER_DB_PATH': str(runtime.SCRATCH/'miopen'), 'MIOPEN_CUSTOM_CACHE_DIR': str(runtime.SCRATCH/'miopen-cache')}))
            stack.enter_context(patch.object(runtime, '_owned_cgroup', return_value=Path('/alternate-owned-group')))
            stack.enter_context(patch.object(runtime, 'pseudo_read', side_effect=pseudo))
            stack.enter_context(patch.object(Path, 'mkdir'))
            stack.enter_context(patch.object(runtime, 'check_expected_processes'))
            self.assertEqual(runtime.inside_preflight()['tmpfs_size_bytes'], 1073741824)
            mount = mount.replace(b'1048576k', b'1g')
            with self.assertRaisesRegex(ValueError, 'canonical'):
                runtime.inside_preflight()
            groups.return_value = [44]
            with self.assertRaisesRegex(ValueError, 'groups'):
                runtime.inside_preflight()


class RuntimeSealInventory(unittest.TestCase):
    def test_queried_libraries_and_both_metadata_identities_are_sealed(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root/'docs/phase4').mkdir(parents=True)
            (root/'docs/phase4/rocm-runtime-observation.json').write_text('{"files":[]}')
            interpreters = []
            required = set()
            for backend in ('cpu', 'rocm'):
                prefix = root/backend; python = prefix/'bin/python'
                python.parent.mkdir(parents=True); python.write_bytes(b'alternate interpreter')
                packages = prefix/'lib/python3.11/site-packages'
                metadata = packages/'torch-alternate.dist-info'
                metadata.mkdir(parents=True)
                (metadata/'RECORD').touch(); (metadata/'METADATA').touch()
                interpreters.append(python)
                libraries = packages/'torch/lib'; libraries.mkdir(parents=True)
                for library in ('libtorch_cpu.so', 'libtorch_python.so', 'additional.so'):
                    (libraries/library).write_bytes(b'alternate shared library')
                    required.add(str(libraries/library))
                extension = packages/'torch/_C.cpython-alternate.so'
                extension.write_bytes(b'alternate extension'); required.add(str(extension))
                required.update({str(packages/'torch/version.py'), str(metadata/'METADATA')})
            def pin(path):
                return {'path': str(path), 'size_bytes': 0, 'sha256': 'a'*64}
            with patch.object(runtime, 'ROOT', root), patch.object(runtime, 'CPU_PYTHON', interpreters[0]), patch.object(runtime, 'ROCM_PYTHON', interpreters[1]), patch.object(runtime, '_resolved_libraries', return_value={root/'resolved-dependency.so'}) as resolve, patch.object(runtime, '_file_pin', side_effect=pin):
                result = runtime.seal_runtime(float('inf'))
            self.assertTrue(required | {str(root/'resolved-dependency.so')} <= {entry['path'] for entry in result['files']})
            resolved_roots = {str(call.args[0]) for call in resolve.call_args_list}
            self.assertTrue({path for path in required if path.endswith('.so')} <= resolved_roots)
