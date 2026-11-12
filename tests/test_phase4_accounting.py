"""Fake metadata and resource clocks only; never execute a frozen training fixture."""
import json
from pathlib import Path
import resource
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rwsp import training_smoke as smoke
from rwsp.container_bundle import run_argv
from rwsp.targets import canonical_json


class FinalAccountingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / 'output'
        self.output.mkdir()
        protocol = self.root / smoke.FOLLOWUP_PROTOCOL
        protocol.parent.mkdir(parents=True)
        protocol.write_bytes(b'alternate protocol fixture')
        self.source = {'commit': 'a' * 40, 'tracked_sha256': 'b' * 64}
        self.zero = SimpleNamespace(ru_utime=0., ru_stime=0., ru_maxrss=0)
        self.worker = self.output / 'worker-result.json'
        self.worker.write_text('{"status":"ok","descendant_cpu_seconds":3.0}')

    def finish(self, *, source_error=None):
        usage = SimpleNamespace(ru_utime=1., ru_stime=0., ru_maxrss=100)
        with patch.object(smoke, 'ROOT', self.root), \
                patch.object(smoke, 'source_identity', return_value=self.source, side_effect=source_error), \
                patch.object(smoke.resource, 'getrusage', return_value=usage), \
                patch.object(smoke.time, 'monotonic', return_value=2.):
            return smoke._finish(self.output, self.source, None, (0., self.zero, self.zero), (None, []), 'accounting')

    def test_final_validation_cost_and_git_children_precede_snapshots(self):
        events, usage = [], [0., 0., 0.]
        real_read, real_hash = smoke.read_regular, smoke._hash_worker_artifacts
        def read(path, cap):
            if Path(path) == self.worker and 'worker-read' not in events:
                events.append('worker-read')
                usage[:] = [usage[0] + 2, usage[1] + 3, usage[2] + 4]
            return real_read(path, cap)
        def hash_artifacts(output):
            events.append('artifact-hash')
            usage[:] = [usage[0] + 5, usage[1] + 7, usage[2] + 11]
            return real_hash(output)
        def identity(**kwargs):
            self.assertEqual(kwargs['selection'], 'accounting')
            events.append('source-check')
            usage[:] = [usage[0] + 11, usage[1] + 13, usage[2] + 17]
            return self.source
        def get_usage(kind):
            events.append('snapshot')
            return SimpleNamespace(ru_utime=usage[0 if kind == resource.RUSAGE_SELF else 1], ru_stime=0., ru_maxrss=100)
        with patch.object(smoke, 'ROOT', self.root), patch.object(smoke, 'read_regular', side_effect=read), \
                patch.object(smoke, '_hash_worker_artifacts', side_effect=hash_artifacts), \
                patch.object(smoke, 'source_identity', side_effect=identity), \
                patch.object(smoke.resource, 'getrusage', side_effect=get_usage), \
                patch.object(smoke.time, 'monotonic', side_effect=lambda: usage[2]):
            ledger = smoke._finish(self.output, self.source, None, (0., self.zero, self.zero), (None, []), 'accounting')
        self.assertEqual(events[:5], ['worker-read', 'artifact-hash', 'source-check', 'snapshot', 'snapshot'])
        self.assertEqual(ledger['charged_cpu_seconds'], 41)
        self.assertEqual(ledger['wall_seconds'], 32)
        self.assertEqual(ledger['status'], 'ok')
        self.assertEqual(ledger['source'], self.source)
        self.assertEqual(ledger['experiment_id'], 'exp-surgeon-accounting-smoke-v1')
        self.assertEqual(ledger['protocol_sha256'], smoke.digest(b'alternate protocol fixture'))
        self.assertIn('hashing the newly written ledger', ledger['accounting_exclusion'])

    def test_caps_checked_after_final_validation(self):
        for cpu, wall in [(1201., 2.), (2., 601.)]:
            with self.subTest(cpu=cpu, wall=wall):
                usage = [0., 0.]
                def identity(**kwargs):
                    usage[:] = [cpu, wall]
                    return self.source
                def get_usage(kind):
                    return SimpleNamespace(ru_utime=usage[0] if kind == resource.RUSAGE_SELF else 0., ru_stime=0., ru_maxrss=100)
                with patch.object(smoke, 'ROOT', self.root), patch.object(smoke, 'source_identity', side_effect=identity), \
                        patch.object(smoke.resource, 'getrusage', side_effect=get_usage), \
                        patch.object(smoke.time, 'monotonic', side_effect=lambda: usage[1]):
                    ledger = smoke._finish(self.output, self.source, None, (0., self.zero, self.zero), (None, []), 'accounting')
                self.assertEqual(ledger['status'], 'error')
                self.assertFalse(ledger['accounting_complete'])
                self.assertIn('resource cap', ledger['failure'])

    def test_invalid_worker_accounting_is_incomplete_with_conservative_charge(self):
        values = [b'[]', b'null', b'true', b'{', b'{"status":"ok"}',
                  b'{"status":"ok","descendant_cpu_seconds":NaN}']
        for cpu in [True, None, '3', -1, float('inf'), 10**400]:
            values.append(json.dumps({'status': 'ok', 'descendant_cpu_seconds': cpu}).encode())
        for value in [None, *values]:
            with self.subTest(value=str(value)[:60]):
                if value is None:
                    self.worker.unlink(missing_ok=True)
                else:
                    self.worker.write_bytes(value)
                ledger = self.finish()
                self.assertEqual(ledger['status'], 'error')
                self.assertFalse(ledger['accounting_complete'])
                self.assertIsNone(ledger['descendant_cpu_seconds'])
                self.assertEqual(ledger['unmeasured_descendant_conservative_charge_seconds'], 600)
                self.assertEqual(ledger['charged_cpu_seconds'], 602)
                self.assertIsNone(ledger['result'])

    def test_source_check_failures_write_error_ledger(self):
        for error in [OSError('unreadable'), ValueError('drift'), subprocess.CalledProcessError(1, ['git'])]:
            with self.subTest(error=type(error).__name__):
                ledger = self.finish(source_error=error)
                self.assertEqual(ledger['status'], 'error')
                self.assertFalse(ledger['accounting_complete'])
                self.assertIn('final integrity validation failed', ledger['failure'])
                self.assertTrue((self.output / 'artifact-manifest.json').exists())


class FollowupIdentityTests(unittest.TestCase):
    def fixture(self, root, selection='accounting'):
        source, output = root / 'source', root / 'output'
        source.mkdir(); output.mkdir()
        image = 'sha256:' + 'f' * 64
        pin = smoke.digest(b'alternate pinned metadata')
        protocol = ('experiment_id="' + smoke._experiment_id(selection) + '"\n'
                    '[data]\nmanifest="pin"\nmanifest_sha256="' + pin + '"\n'
                    '[model]\nmanifest="pin"\nrevision_sha256="' + pin + '"\n'
                    '[runtime]\nlock="pin"\nlock_sha256="' + pin + '"\n'
                    '[followup]\nimage_id="' + image + '"\n').encode()
        files = {str(smoke._protocol_path(selection)): protocol,
                 'rwsp/training_smoke.py': b'# alternate source',
                 'docs/phase4/model-init-manifest.json': b'alternate model',
                 'docs/phase4/synthetic-data-manifest.json': b'alternate data',
                 'environments/phase3-cpu/uv.lock': b'alternate lock', 'pin': b'alternate pinned metadata'}
        pins = {}
        for name, payload in files.items():
            path = source / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(payload)
            pins[name] = smoke.digest(payload)
        identity = {'commit': 'a' * 40, 'files': pins, 'tracked_sha256': smoke.digest(canonical_json(pins))}
        (source / 'sourcebundle.json').write_bytes(canonical_json({'schema_version': 1, **identity}))
        host = {'status': 'ok', 'backend': 'cpu', 'accounting_complete': True, 'remaining_descendants': [],
                'experiment_id': smoke._experiment_id(selection), 'protocol_sha256': smoke.digest(protocol),
                'source': {key: identity[key] for key in ('commit', 'tracked_sha256')}}
        ledger = root / 'host.json'; ledger.write_bytes(canonical_json(host))
        return source, output, image, ledger, host, identity, protocol

    def test_both_container_checks_reject_wrong_host_identity_and_old_ledger(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, output, image, ledger, host, identity, protocol = self.fixture(Path(temporary))
            wrong = [{key: value for key, value in host.items() if key not in ('source', 'protocol_sha256', 'experiment_id')}]
            for key in ['experiment_id', 'protocol_sha256', 'source']:
                wrong.append({**host, key: 'wrong'})
            wrong.append({**host, 'source': {**host['source'], 'tracked_sha256': '0' * 64}})
            wrong.append({**host, 'source': {**host['source'], 'commit': '0' * 40}})
            for invalid in wrong:
                with self.subTest(invalid=invalid):
                    ledger.write_bytes(canonical_json(invalid))
                    with self.assertRaisesRegex(ValueError, 'host protocol/source identity'):
                        run_argv(image, source, output, ledger, 'accounting')
                    with patch.object(smoke, 'ROOT', source), self.assertRaisesRegex(ValueError, 'host protocol/source identity'):
                        smoke._verify_protocol(source / 'sourcebundle.json', ledger, 'accounting', identity)
            ledger.write_bytes(canonical_json(host))
            with patch.object(smoke, 'ROOT', source):
                self.assertEqual(smoke._verify_protocol(source / 'sourcebundle.json', ledger, 'accounting', identity), protocol)
            with self.assertRaisesRegex(ValueError, 'image identity'):
                run_argv('sha256:' + '0' * 64, source, output, ledger, 'accounting')

    def test_exact_old_and_followup_launch_argv(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, output, image, ledger, _, _, _ = self.fixture(Path(temporary))
            expected = ['/opt/podman5/bin/podman', '--runtime', '/opt/podman5/bin/crun',
                        'run', '--rm', '--pull=never', '--network=none', '--read-only',
                        '--cap-drop=ALL', '--security-opt=no-new-privileges',
                        '--userns=keep-id:uid=65534,gid=65534', '--user=65534:65534',
                        '--cpus=1', '--memory=8589934592', '--pids-limit=128', '--ulimit=cpu=1200:1200',
                        '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=67108864',
                        '--env=OMP_NUM_THREADS=1', '--env=MKL_NUM_THREADS=1',
                        '--env=OPENBLAS_NUM_THREADS=1', '--env=NUMEXPR_NUM_THREADS=1',
                        '--env=BLIS_NUM_THREADS=1', '--env=VECLIB_MAXIMUM_THREADS=1',
                        '--env=PYTHONDONTWRITEBYTECODE=1', '--workdir=/workspace',
                        '--mount', f'type=bind,src={source},dst=/workspace,ro=true',
                        '--mount', f'type=bind,src={output},dst=/workspace/runs,rw=true',
                        '--mount', f'type=bind,src={ledger},dst=/inputs/host-ledger.json,ro=true',
                        image, '-m', 'rwsp.training_smoke', 'run', '--output', '/workspace/runs/phase4-container-v1',
                        '--source-manifest', '/workspace/sourcebundle.json', '--host-ledger', '/inputs/host-ledger.json']
            self.assertEqual(run_argv(image, source, output, ledger), expected)
            expected[4:4] = ['--cidfile', str(output / 'container.cid'), '--sysctl=net.ipv4.ping_group_range=65534 65534']
            expected[expected.index('--output') + 1] = '/workspace/runs/phase4-container-accounting-v1'
            expected.append('--followup-accounting')
            self.assertEqual(run_argv(image, source, output, ledger, 'accounting'), expected)
            self.assertFalse(list(output.iterdir()))

    def test_selected_protocol_required_in_source_bundle(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, _, _, _, _, _, _ = self.fixture(Path(temporary))
            self.assertEqual(smoke.source_identity(source, source / 'sourcebundle.json', 'accounting')['commit'], 'a' * 40)
            with self.assertRaisesRegex(ValueError, 'incomplete source bundle'):
                smoke.source_identity(source, source / 'sourcebundle.json')
            (source / smoke.FOLLOWUP_PROTOCOL).write_bytes(b'changed protocol')
            with self.assertRaisesRegex(ValueError, 'file mismatch'):
                smoke.source_identity(source, source / 'sourcebundle.json', 'accounting')

    def test_selector_reaches_git_show_latch_provenance_and_default_cli_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, _, _, _, _, identity, protocol = self.fixture(root)
            with patch.object(smoke, 'ROOT', source), patch.object(smoke.subprocess, 'check_output', return_value=protocol) as git:
                smoke._verify_protocol(None, None, 'accounting', identity)
                self.assertEqual(git.call_args.args[0], ['git', 'show', f'HEAD:{smoke.FOLLOWUP_PROTOCOL}'])
            output = source / 'runs' / 'alternate-accounting-output'
            with patch.object(smoke, 'ROOT', source), patch.object(smoke, 'source_identity', return_value=identity), \
                    patch.object(smoke, '_verify_protocol', return_value=protocol), \
                    patch.object(Path, 'read_text', return_value='MemAvailable: 99999999 kB\n'):
                smoke._preflight(output, None, None, 'accounting')
            provenance = json.loads((output / 'provenance.json').read_text())
            latch = json.loads((source / 'runs/phase4-surgeon-accounting-v1.attempt.json').read_text())
            self.assertEqual(provenance['experiment_id'], 'exp-surgeon-accounting-smoke-v1')
            self.assertEqual(latch['experiment_id'], provenance['experiment_id'])
            self.assertEqual(latch['protocol_sha256'], smoke.digest(protocol))
        for selected, name in [('original', 'phase4-surgeon-smoke-v1'), ('accounting', 'phase4-surgeon-accounting-v1')]:
            argv = ['rwsp.training_smoke', 'run'] + (['--followup-accounting'] if selected == 'accounting' else [])
            with patch.object(smoke.sys, 'argv', argv), patch.object(smoke, 'run', return_value={}) as run, patch('builtins.print'):
                smoke.main()
            self.assertEqual(run.call_args.args, (smoke.ROOT / 'runs' / name, None, None, selected))


if __name__ == '__main__':
    unittest.main()
