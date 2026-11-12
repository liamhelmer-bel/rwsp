"""Trusted-source AST and synthetic metadata tests; no entry main or host probe."""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from rwsp import rocm_source_intake_admission as admission
from rwsp import rocm_source_intake_contract as c
from rwsp.targets import canonical_json


DIRECTORY = Path(__file__).resolve().parents[1] / 'experiments' / c.ATTEMPT
ENTRIES = ('launch.py', 'unit-gate.py', 'external-postcheck.py')
KEYS = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns',
        'st_uid', 'st_gid', 'st_mode', 'st_nlink')


def metadata(**changes):
    fields = dict(st_mode=stat.S_IFREG | 0o600, st_ino=1, st_dev=2, st_nlink=1,
                  st_uid=1001, st_gid=1004, st_size=3, st_atime=1, st_mtime=2, st_ctime=3)
    extras = dict(st_atime_ns=10**9, st_mtime_ns=2*10**9, st_ctime_ns=3*10**9)
    fields.update({k: v for k, v in changes.items() if k in fields})
    extras.update({k: v for k, v in changes.items() if k in extras})
    return os.stat_result(tuple(fields.values()), extras)


def source_function(name, function):
    tree = ast.parse((DIRECTORY / name).read_text())
    matches = [node for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name == function]
    if len(matches) != 1:
        raise AssertionError('ambiguous trusted function')
    return matches[0]


class EntryReadTests(unittest.TestCase):
    def invoke(self, name, before=None, after=None, data=b'abc', private=True):
        before = metadata() if before is None else before
        after = before if after is None else after
        fake = SimpleNamespace(O_RDONLY=os.O_RDONLY, O_NOFOLLOW=os.O_NOFOLLOW,
            O_NONBLOCK=os.O_NONBLOCK, O_CLOEXEC=os.O_CLOEXEC,
            open=Mock(return_value=7), fstat=Mock(side_effect=[before, after]),
            read=Mock(return_value=data), close=Mock())
        namespace = {'os': fake, 'stat': stat}
        tree = ast.fix_missing_locations(ast.Module(body=[source_function(name, 'read')], type_ignores=[]))
        # Compile only this named trusted function; every filesystem call is fake.
        exec(compile(tree, name, 'exec'), namespace)
        try:
            return namespace['read']('synthetic', 8, private)
        finally:
            fake.open.assert_called_once_with('synthetic', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            fake.close.assert_called_once_with(7)

    def test_atime_changes_are_accepted_and_flags_close_preserved(self):
        for name in ENTRIES:
            for after in (metadata(), metadata(st_atime_ns=10**9+1), metadata(st_atime=9, st_atime_ns=9*10**9)):
                with self.subTest(name=name, atime=after.st_atime_ns):
                    self.assertEqual(self.invoke(name, after=after), b'abc')

    def test_every_stable_field_change_is_rejected(self):
        before = metadata()
        for name in ENTRIES:
            for key in KEYS:
                with self.subTest(name=name, key=key), self.assertRaisesRegex(ValueError, 'changed'):
                    self.invoke(name, before, metadata(**{key: getattr(before, key)+1}))

    def test_nanosecond_changes_rejected_even_when_stat_sequence_equal(self):
        for key in ('st_mtime_ns', 'st_ctime_ns'):
            before = metadata()
            after = metadata(**{key: getattr(before, key)+1})
            self.assertEqual(before, after)
            for name in ENTRIES:
                with self.subTest(name=name, key=key), self.assertRaisesRegex(ValueError, 'changed'):
                    self.invoke(name, before, after)

    def test_short_read_and_oversized_read_rejected_with_unchanged_size(self):
        for name in ENTRIES:
            for data in (b'', b'ab', b'abcd', b'x'*9):
                with self.subTest(name=name, size=len(data)), self.assertRaisesRegex(ValueError, 'changed'):
                    self.invoke(name, data=data)

    def test_type_links_cap_and_private_owner_mode_checks(self):
        cases = ({'st_mode': stat.S_IFDIR | 0o600}, {'st_nlink': 2}, {'st_size': 9},
                 {'st_uid': 0}, {'st_mode': stat.S_IFREG | 0o644})
        for name in ENTRIES:
            for changes in cases:
                with self.subTest(name=name, changes=changes), self.assertRaisesRegex(ValueError, 'entry file'):
                    self.invoke(name, before=metadata(**changes))
            self.assertEqual(self.invoke(name, before=metadata(st_uid=0, st_mode=stat.S_IFREG | 0o644), private=False), b'abc')

    def test_copies_and_guard_identity_keys_have_ast_parity(self):
        bodies = [source_function(name, 'read') for name in ENTRIES]
        self.assertEqual(len({ast.dump(node, include_attributes=False) for node in bodies}), 1)
        for node in bodies + [source_function('guard.py', 'bounded')]:
            keys = [item.value for item in ast.walk(node) if isinstance(item, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == 'keys' for target in item.targets)]
            self.assertEqual([ast.literal_eval(value) for value in keys], [KEYS])


class SuccessorBindingTests(unittest.TestCase):
    def test_active_identity_paths_and_both_user_agents_are_v2(self):
        self.assertEqual(c.ATTEMPT, '20261112-rocm-podman-source-intake-v2')
        self.assertEqual(c.UNIT, 'rwsp-phase4-rocm-podman-source-intake-v2.service')
        self.assertEqual(c.ROOT, Path('/home/openclaw/repos/rwsp-phase4-rocm-podman-source-intake-v2'))
        self.assertEqual(c.PROTOCOL, c.ROOT/'experiments/20261112-rocm-podman-source-intake-v2/protocol.toml')
        self.assertEqual(c.EVIDENCE, c.ROOT/'runs/20261112-rocm-podman-source-intake-v2')
        expected = {'ACCEPTED': 'docs/phase4/rocm-source-intake-v2-accepted-source-manifest.json',
                    'REVIEW': 'docs/phase4/rocm-source-intake-v2-code-review.json',
                    'PROTOCOL_REVIEW': 'docs/phase4/rocm-source-intake-v2-protocol-review.json',
                    'CODE_RAW': 'runs/reviews/rocm-source-intake-v2-code-accepted.jsonl',
                    'PROTOCOL_RAW': 'runs/reviews/rocm-source-intake-v2-protocol-accepted.jsonl',
                    'EXTERNAL': 'runs/rocm-source-intake-v2-external-admission.json',
                    'APPROVAL': 'runs/rocm-source-intake-v2-human-approval.json'}
        for name, path in expected.items():
            self.assertEqual(getattr(c, name), c.ROOT/path)
        self.assertEqual(c.DESIGN.name, 'source-intake-successor-review.json')
        self.assertEqual(c.fixed_protocol()['user_agent'], 'rwsp-source-intake-v2')
        from tests.test_rocm_source_intake import Connection, MemorySink, deadline
        from rwsp import rocm_source_intake_http as http
        connection = Connection(b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n')
        with patch.object(http, '_connect', return_value=connection):
            http.capture(0, MemorySink(), deadline())
        self.assertIn(('User-Agent: '+c.fixed_protocol()['user_agent']+'\r\n').encode(), connection.sent[0])
        guard_paths = {expected[key] for key in ('ACCEPTED', 'REVIEW', 'PROTOCOL_REVIEW', 'PROTOCOL_RAW', 'EXTERNAL', 'APPROVAL')}
        guard_paths.update({'runs/reviews/rocm-source-intake-v2-root-release.json',
                            'runs/rocm-source-intake-v2-invocation.json',
                            'runs/rocm-source-intake-v2-external-postcheck.json',
                            'runs/rocm-source-intake-v2-external-outcome.json'})
        for name in ENTRIES + ('guard.py',):
            text = (DIRECTORY/name).read_text()
            self.assertNotIn('source-intake-v1', text)
            literals = [node.value for node in ast.walk(ast.parse(text))
                        if isinstance(node, ast.Constant) and isinstance(node.value, str)]
            artifact_paths = {value for value in literals if 'rocm-source-intake-' in value}
            self.assertEqual(artifact_paths, guard_paths if name == 'guard.py'
                             else {'runs/reviews/rocm-source-intake-v2-root-release.json'})
        guard = ast.parse((DIRECTORY/'guard.py').read_text())
        paths = {'RELEASE': 'runs/reviews/rocm-source-intake-v2-root-release.json',
                 'REVIEW': expected['PROTOCOL_REVIEW'], 'EXTERNAL': expected['EXTERNAL'],
                 'INVOCATION': 'runs/rocm-source-intake-v2-invocation.json',
                 'POSTCHECK': 'runs/rocm-source-intake-v2-external-postcheck.json',
                 'OUTCOME': 'runs/rocm-source-intake-v2-external-outcome.json'}
        assignments = {node.targets[0].id: node.value for node in guard.body if isinstance(node, ast.Assign)}
        for name, path in paths.items():
            self.assertEqual(ast.dump(assignments[name]), ast.dump(ast.parse('ROOT / '+repr(path), mode='eval').body))


class SourceManifestTests(unittest.TestCase):
    def test_manifest_matches_files_and_guard_hash_and_both_counts(self):
        root = DIRECTORY.parents[1]
        payload = (root/'docs/phase4/rocm-source-intake-v2-accepted-source-manifest.json').read_bytes()
        guard = ast.parse((DIRECTORY/'guard.py').read_text())
        manifest_sha = next(node.value.value for node in guard.body if isinstance(node, ast.Assign)
                            and node.targets[0].id == 'MANIFEST_SHA')
        self.assertEqual(hashlib.sha256(payload).hexdigest(), manifest_sha)
        rows = json.loads(payload)['files']
        self.assertEqual(len(rows), 193)
        self.assertEqual([row['path'] for row in rows], sorted({row['path'] for row in rows}))
        # The guard's pre-import and postcheck literals must both name this inventory.
        counts = [node.value for node in ast.walk(guard) if isinstance(node, ast.Constant) and node.value == 193]
        self.assertEqual(len(counts), 2)
        for row in rows:
            path = root/row['path']
            data = path.read_bytes()
            self.assertEqual(len(data), row['size_bytes'])
            self.assertEqual(hashlib.sha256(data).hexdigest(), row['sha256'])
            self.assertEqual(hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest(), row['git_blob'])
            self.assertEqual('100755' if path.stat().st_mode & 0o111 else '100644', row['mode'])


class DesignReviewTests(unittest.TestCase):
    def test_design_review_semantics_refuse_stale_go(self):
        # Explicitly synthetic records in memory; no approval/release is written.
        records = {'rwsp/synthetic.py': {'size_bytes': 0}}
        raw = b'synthetic-code-review-not-an-actual-review'
        code = {'status': 'GO', 'source_files': records,
                'raw': {'path': str(c.CODE_RAW), 'sha256': hashlib.sha256(raw).hexdigest(), 'size_bytes': len(raw)}}
        design = {'status': 'GO', 'review_kind': 'DESIGN only', 'reviewed_commit': c.DESIGN_COMMIT,
                  'raw_sha256': c.DESIGN_RAW_SHA256, 'final_design': {'sha256': c.DESIGN_DOCUMENT_SHA256}}
        payload = b'synthetic-protocol'
        review = canonical_json({'status': 'GO', 'protocol_sha256': hashlib.sha256(payload).hexdigest(),
                                 'raw_sha256': 'a'*64, 'raw_size_bytes': 1})
        protocol = {'reviews': {'code': {}, 'code_raw': {}, 'design': {}}}
        for field in (None, 'status', 'review_kind', 'reviewed_commit', 'raw_sha256', 'final_design', 'actual_v1'):
            value = copy.deepcopy(design)
            if field == 'actual_v1':
                value = json.loads((DIRECTORY.parents[1]/'docs/phase4/rocm-source-provenance-intake-design-review.json').read_bytes())
            elif field:
                value[field] = {} if field == 'final_design' else 'stale-v1'
            def pin(path, *args):
                return {c.REVIEW: canonical_json(code), c.CODE_RAW: raw, c.DESIGN: canonical_json(value),
                        c.PROTOCOL_RAW: b'x'}[path]
            with self.subTest(field=field), patch.object(admission, '_pin', side_effect=pin), patch.object(admission.p, 'read', return_value=review):
                if field:
                    with self.assertRaisesRegex(ValueError, 'CODE_OR_DESIGN_REVIEW'):
                        admission._reviews(protocol, payload, records, 100)
                else:
                    self.assertEqual(admission._reviews(protocol, payload, records, 100), hashlib.sha256(review).hexdigest())
