"""Alternate metadata fixtures only: no training, SSH, downloads or paid operations."""
import copy
import unittest

from rwsp.run_spec import approval_report, estimate, spec_sha256, template_spec, validate_run_spec


class RunSpecTests(unittest.TestCase):
    def setUp(self):
        self.spec = template_spec('a' * 40, 'b' * 64)
        self.spec['run_id'] = 'alternate-metadata-fixture'
        self.spec['sampling_seed'] = 97

    def test_missing_price_is_null_and_spec_is_not_mutated(self):
        before = copy.deepcopy(self.spec)
        self.assertIsNone(estimate(self.spec)['conditional_compute_usd'])
        self.assertEqual(before, self.spec)
        self.assertEqual(len(spec_sha256(self.spec)), 64)

    def test_strict_spec_rejects_secret_unknown_types_and_backend_substitution(self):
        cases = [('api_token', 'secret'), ('seed', True), ('image_digest', 'image:latest'),
                 ('runtime_backend', 'cuda'), ('code_commit', 'main'), ('network', True)]
        for field, value in cases:
            with self.subTest(field=field), self.assertRaises(ValueError):
                spec = copy.deepcopy(self.spec)
                spec[field] = value
                validate_run_spec(spec)
        for value in (float('nan'), float('inf'), -1, True):
            with self.subTest(price=value), self.assertRaises(ValueError):
                spec = copy.deepcopy(self.spec)
                spec['billing']['usd_per_hour'] = value
                validate_run_spec(spec)

    def test_matching_human_approval_cannot_fabricate_provider_hard_cap(self):
        self.spec['billing'] = {'paid': True, 'provider': 'example', 'resource_id': 'resource-1',
                                'usd_per_hour': 2.5, 'hard_cap_usd': 4.0}
        self.spec['image_digest'] = 'sha256:' + 'c' * 64
        report = approval_report(self.spec, {'spec_sha256': spec_sha256(self.spec), 'human_approved': True})
        self.assertTrue(report['human_approval_matches'])
        self.assertFalse(report['launch_allowed'])
        self.assertIn('implemented independently verified provider termination/expiry', report['missing'])
        self.assertAlmostEqual(report['estimate']['conditional_compute_usd'], 2.5 / 6)
        self.spec['limits']['wall_seconds'] += 1
        stale = approval_report(self.spec, {'spec_sha256': report['spec_sha256'], 'human_approved': True})
        self.assertFalse(stale['human_approval_matches'])


class RuntimeBundleTests(unittest.TestCase):
    def test_offline_runtime_context_and_lock_rejection(self):
        import hashlib
        from pathlib import Path
        import tempfile
        from rwsp.container_bundle import prepare_runtime, verify_runtime
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prefix = root / 'prefix'
            venv = root / 'venv'
            for tree in (prefix, venv):
                (tree / 'bin').mkdir(parents=True)
                (tree / 'bin' / 'python3.11').write_bytes(b'alternate-test-binary')
            public_ca = prefix / 'lib/python3.11/site-packages/pip/_vendor/certifi/cacert.pem'
            public_ca.parent.mkdir(parents=True)
            public_ca.write_bytes(b'alternate public CA fixture')
            import os
            cached = venv / 'bin' / 'python3.11'
            library = venv / 'cached-library.so'
            library.write_bytes(b'alternate hardlinked library fixture')
            os.link(library, root / 'external-library-hardlink')
            os.link(cached, root / 'external-cache-hardlink')
            self.assertEqual(cached.stat().st_nlink, 2)
            lock = root / 'uv.lock'
            lock.write_bytes(b'alternate-runtime-lock')
            digest = hashlib.sha256(lock.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                prepare_runtime(prefix, venv, lock, '0' * 64, root / 'bad')
            manifest = prepare_runtime(prefix, venv, lock, digest, root / 'context')
            self.assertEqual((root / 'context/venv/cached-library.so').stat().st_nlink, 1)
            self.assertEqual((root / 'context/venv/cached-library.so').read_bytes(), library.read_bytes())
            self.assertEqual(manifest['omissions'][0]['path'], 'lib/python3.11/site-packages/pip')
            self.assertFalse((root / 'context/python/lib/python3.11/site-packages/pip').exists())
            self.assertEqual(len(verify_runtime(root / 'context')), 64)
            (root / 'context' / 'python' / 'bin' / 'python3.11').write_bytes(b'tamper')
            with self.assertRaises(ValueError):
                verify_runtime(root / 'context')
            self.assertIsNone(manifest['image_id'])
            self.assertEqual(manifest['container_run_status'], 'unmeasured')
            self.assertIn('sha256:', manifest['base_image'])
            self.assertEqual((root / 'context' / 'venv' / 'bin' / 'python').readlink().as_posix(),
                             '/opt/rwsp-python/bin/python3.11')

    def test_runtime_link_escape_rejected(self):
        import hashlib
        from pathlib import Path
        import tempfile
        from rwsp.container_bundle import prepare_runtime
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prefix = root / 'prefix'
            prefix.mkdir()
            (prefix / 'escape').symlink_to('/etc/passwd')
            lock = root / 'uv.lock'
            lock.write_bytes(b'alternate-lock')
            with self.assertRaises(ValueError):
                prepare_runtime(prefix, prefix, lock, hashlib.sha256(lock.read_bytes()).hexdigest(),
                                root / 'context')
            (prefix / 'escape').unlink()
            (prefix / 'private.key').write_bytes(b'alternate private key fixture')
            with self.assertRaises(ValueError):
                prepare_runtime(prefix, prefix, lock, hashlib.sha256(lock.read_bytes()).hexdigest(),
                                root / 'private-context')


class ContainerPlanTests(unittest.TestCase):
    def test_container_plan_requires_successful_host_and_fixed_security(self):
        import json
        from pathlib import Path
        import tempfile
        from rwsp.container_bundle import run_argv
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, output = root / 'source', root / 'output'
            source.mkdir()
            output.mkdir()
            (source / 'sourcebundle.json').write_text('{}')
            ledger = root / 'ledger.json'
            ledger.write_text(json.dumps({'status': 'error', 'backend': 'cpu', 'accounting_complete': True}))
            with self.assertRaises(ValueError):
                run_argv('sha256:' + 'f' * 64, source, output, ledger)
            ledger.write_text(json.dumps({'status': 'ok', 'backend': 'cpu', 'accounting_complete': True}))
            argv = run_argv('sha256:' + 'f' * 64, source, output, ledger)
            self.assertEqual(argv[:3], ['/opt/podman5/bin/podman', '--runtime', '/opt/podman5/bin/crun'])
            for required in ('--network=none', '--read-only', '--cap-drop=ALL', '--pids-limit=128',
                             '--source-manifest', '--host-ledger', '--user=65534:65534',
                             '--env=OPENBLAS_NUM_THREADS=1'):
                self.assertIn(required, argv)
            with self.assertRaises(ValueError):
                run_argv('floating:tag', source, output, ledger)


class SourceFreezeTests(unittest.TestCase):
    def test_freeze_copies_only_reward_and_pinned_source_without_git(self):
        import hashlib
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        from rwsp.container_bundle import prepare_source
        from rwsp.targets import canonical_json
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'repo'
            (root / 'rwsp').mkdir(parents=True)
            source = b'# alternate source fixture\n'
            (root / 'rwsp' / 'example.py').write_bytes(source)
            reward = b'{"alternate":true}\n'
            (root / 'data/phase4/synthetic-v1').mkdir(parents=True)
            (root / 'data/phase4/synthetic-v1/reward.jsonl').write_bytes(reward)
            (root / 'docs/phase4').mkdir(parents=True)
            metadata = {'splits': {'reward': {'sha256': hashlib.sha256(reward).hexdigest()}}}
            manifest_path = 'docs/phase4/synthetic-data-manifest.json'
            (root / manifest_path).write_bytes(canonical_json(metadata))
            pins = {'rwsp/example.py': hashlib.sha256(source).hexdigest(),
                    manifest_path: hashlib.sha256(canonical_json(metadata)).hexdigest()}
            identity = {'commit': 'a' * 40, 'files': pins,
                        'tracked_sha256': hashlib.sha256(canonical_json(pins)).hexdigest()}
            destination = Path(temporary) / 'source'
            with patch('rwsp.training_smoke.source_identity', return_value=identity):
                prepared = prepare_source(root, destination)
            self.assertEqual(prepared['files'], pins)
            self.assertFalse((destination / '.git').exists())
            self.assertFalse((destination / 'data/phase4/synthetic-v1/held_out.jsonl').exists())
            self.assertTrue((destination / 'runs').is_dir())
            self.assertEqual(list((destination / 'runs').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
