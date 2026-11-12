"""Adversarial transport planning and bounded artifact integrity tests; no network."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from rwsp.remote import build_plan, create_bundle, execute_remote, verify_artifacts, verify_bundle
from rwsp.run_spec import template_spec
from rwsp.targets import canonical_json


def artifacts(root, payloads):
    files = {}
    for name, payload in payloads.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        files[name] = {'size_bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()}
    manifest = {'schema_version': 1, 'files': files}
    (root / 'artifact-manifest.json').write_bytes(canonical_json(manifest))
    return manifest


class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def bundle(self):
        source = self.root / 'source'
        source.mkdir()
        (source / 'rwsp').mkdir()
        (source / 'rwsp/__init__.py').write_bytes(b'')
        dest = self.root / 'bundle'
        return dest, create_bundle(source, dest, ['rwsp/__init__.py'])

    def test_bundle_exact_snapshot(self):
        path, manifest = self.bundle()
        self.assertEqual(verify_bundle(path, manifest)['status'], 'ok')
        (path / 'extra').mkdir()
        with self.assertRaises(ValueError):
            verify_bundle(path, manifest)

    def test_bundle_secret_traversal_and_hardlink_rejected(self):
        for name in ('../secret', '.env', 'data/phase4/synthetic-v1/final.jsonl', 'rwsp/../pyproject.toml'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                create_bundle(self.root, self.root / 'out', [name])
        source = self.root / 'source'
        source.mkdir()
        (source / 'pyproject.toml').write_text('test')
        (source / 'duplicate').hardlink_to(source / 'pyproject.toml')
        with self.assertRaises(ValueError):
            create_bundle(source, self.root / 'out', ['pyproject.toml'])

    def test_plan_quotes_fixed_commands_and_never_authorizes_execution(self):
        _, manifest = self.bundle()
        spec = template_spec('a' * 40, 'b' * 64)
        plan = build_plan(spec, 'gpu.example', '/srv/rwsp/operator', manifest)
        self.assertFalse(plan['launch_allowed'])
        self.assertIn('/opt/rwsp-control/bin/python', plan['verify_argv'][-1])
        self.assertNotIn('/bundle/rwsp/remote.py', plan['verify_argv'][-1])
        self.assertEqual(plan['operation_order'][:3], ['prepare', 'transfer', 'verify'])
        for host in ('-oProxyCommand=evil', 'host;touch x', 'user@host', 'host\nother'):
            with self.subTest(host=host), self.assertRaises(ValueError):
                build_plan(spec, host, '/srv/rwsp/operator', manifest)
        for options in ({}, {'human_approved': True, 'billing_bound_verified': True}, {'approval': {'spec_sha256': 'a' * 64}}):
            with self.assertRaises(PermissionError):
                execute_remote(**options)

    def test_artifact_identity_extras_links_and_invalid_sizes(self):
        manifest = artifacts(self.root, {'ledger.json': b'{}'})
        self.assertEqual(verify_artifacts(self.root)['total_bytes'], 2)
        (self.root / 'ledger.json').write_bytes(b'[]')
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)
        (self.root / 'ledger.json').write_bytes(b'{}')
        (self.root / 'extra').hardlink_to(self.root / 'ledger.json')
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)
        (self.root / 'extra').unlink()
        (self.root / 'extra').symlink_to('/etc/passwd')
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)
        (self.root / 'extra').unlink()
        manifest['files']['ledger.json']['size_bytes'] = True
        (self.root / 'artifact-manifest.json').write_bytes(canonical_json(manifest))
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)

    def test_artifact_symlink_ancestor_and_hardlink_rejected(self):
        directory = self.root / 'output'
        directory.mkdir()
        artifacts(directory, {'ledger.json': b'{}'})
        alias = self.root / 'alias'
        alias.symlink_to(directory, target_is_directory=True)
        with self.assertRaises(ValueError):
            verify_artifacts(alias)
        (self.root / 'duplicate').hardlink_to(directory / 'ledger.json')
        with self.assertRaises(ValueError):
            verify_artifacts(directory)

    def test_artifact_secret_names_and_byte_budget(self):
        manifest = artifacts(self.root, {'credentials.json': b'{}'})
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)
        manifest['files'] = {'ledger.json': {'size_bytes': 16777217, 'sha256': 'a' * 64}}
        (self.root / 'artifact-manifest.json').write_bytes(canonical_json(manifest))
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)

    def test_duplicate_json_and_traversal_manifest_rejected(self):
        path = self.root / 'artifact-manifest.json'
        path.write_bytes(b'{"schema_version":1,"schema_version":1,"files":{}}')
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)
        path.write_bytes(canonical_json({'schema_version': 1, 'files': {
            '../ledger.json': {'size_bytes': 0, 'sha256': hashlib.sha256(b'').hexdigest()}}}))
        with self.assertRaises(ValueError):
            verify_artifacts(self.root)
