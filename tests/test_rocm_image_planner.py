"""Offline fixture-only tests: no engine executable, actual image or host runtime."""
import ast
import copy
import hashlib
import io
from pathlib import Path
import tarfile
import unittest
from unittest.mock import patch

from rwsp.rocm_image_alias import alias_archive, validate_alias_archive
from rwsp.rocm_image_export import parse_filesystem_export
from rwsp.rocm_image_fixture import _fixture_entries, validate_fixture_metadata
from rwsp.rocm_image_plan import metadata_fixture_plan
from rwsp.rocm_image_state import reduce_fixture_events, _UNIT, _CGROUP


def _header(name, kind=b'0', size=0, link='', mode=0o644):
    row = tarfile.TarInfo(name)
    row.type, row.size, row.linkname, row.mode = kind, size, link, mode
    return row.tobuf(format=tarfile.USTAR_FORMAT)


def _member(name, body=b'', kind=b'0', link='', mode=0o644):
    return _header(name, kind, len(body), link, mode) + body + bytes((-len(body)) % 512)


def _archive(*members):
    return b''.join(members) + bytes(1024)


def _pax(**values):
    result = b''
    for key, value in values.items():
        body = (key + '=' + value + '\n').encode()
        count = len(body) + 2
        while len(str(count)) + 1 + len(body) != count:
            count = len(str(count)) + 1 + len(body)
        result += str(count).encode() + b' ' + body
    return result


def _checksum(row):
    row[148:156] = b'        '
    row[148:156] = ('%06o\0 ' % sum(row)).encode()
    return bytes(row)


def _events():
    return [
        {'kind': 'consumed', 'exclusive': True},
        {'kind': 'unit_requested', 'unit': _UNIT, 'preexisting': False},
        {'kind': 'ownership', 'invocation_id': 'a' * 32, 'cgroup': _CGROUP, 'verified': True},
        {'kind': 'clients', 'identities': [{'pid': 42, 'start_time': 900}], 'ownership_verified': True},
        {'kind': 'objects', 'ids': ['b' * 64], 'ownership_verified': True},
        {'kind': 'image', 'config_id': 'c' * 64, 'diff_ids': ['d' * 64], 'verified': True},
        {'kind': 'terminal', 'invocation_id': 'a' * 32, 'object_ids': ['b' * 64],
         'exit_code': 0, 'counters': {'cpu_nsec': None, 'memory_peak': None}},
        {'kind': 'absence', 'invocation_id': 'a' * 32, 'unit_inactive': True,
         'cgroup_empty': True, 'clients_absent': True, 'pause_absent': True,
         'conmon_absent': True, 'helpers_absent': True, 'objects_empty': True, 'independent': True}]


class AliasTests(unittest.TestCase):
    def test_canonical_archive_and_independent_tar_reader(self):
        payload = alias_archive()
        self.assertEqual(len(payload), 10240)
        self.assertEqual(validate_alias_archive(payload)['uid'], 0)
        with tarfile.open(fileobj=io.BytesIO(payload), mode='r:') as source:
            members = source.getmembers()
        self.assertEqual([row.name for row in members], ['opt/rocm', 'home/openclaw/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu'])
        self.assertTrue(all(row.issym() and row.uid == row.gid == 0 for row in members))

    def test_valid_checksum_forbidden_field_mutations(self):
        for start, value in ((0, b'/bad'), (0, b'../x'), (0, b'.wh.x'), (100, b'0000755\0'),
                             (108, b'0000001\0'), (116, b'0000001\0'), (124, b'00000000001\0'),
                             (136, b'00000000001\0'), (156, b'1'), (156, b'5'), (156, b'x'),
                             (157, b'evil'), (257, b'xxxxx\0'), (263, b'01'), (265, b'u'),
                             (297, b'g'), (329, b'0000001\0'), (337, b'0000001\0'),
                             (345, b'prefix'), (500, b'!')):
            with self.subTest(field=start, value=value):
                payload = alias_archive()
                header = bytearray(payload[:512])
                header[start:start + len(value)] = value
                with self.assertRaises(ValueError):
                    validate_alias_archive(_checksum(header) + payload[512:])

    def test_size_checksum_tail_order_and_extra_member(self):
        payload = alias_archive()
        invalid = [payload[:-1], payload + b'\0', bytes(10240), payload[512:1024] + payload[:512] + payload[1024:],
                   payload[:1024] + _header('extra') + payload[1536:], payload[:2000] + b'x' + payload[2001:]]
        for value in invalid:
            with self.subTest(size=len(value)), self.assertRaises(ValueError):
                validate_alias_archive(value)

    def test_plan_stays_inert_fresh_and_unresolved(self):
        plan = metadata_fixture_plan()
        self.assertIs(plan['executable'], False)
        self.assertIs(plan['service_authorized'], False)
        self.assertIs(plan['protocol_freeze_authorized'], False)
        for name in ('base_config_id', 'command_vectors', 'image_id', 'helper_hashes', 'protocol_sha256'):
            self.assertIsNone(plan[name])
        self.assertEqual(plan['fixture']['alias_archive_sha256'], hashlib.sha256(alias_archive()).hexdigest())
        plan['recipe_shape'][0]['instruction'] = 'RUN'
        self.assertEqual(metadata_fixture_plan()['recipe_shape'][0]['instruction'], 'FROM')

    def test_no_live_import_or_runtime_configuration(self):
        for name in ('rocm_image_plan', 'rocm_image_alias', 'rocm_image_export', 'rocm_image_tar',
                     'rocm_image_fixture', 'rocm_image_state'):
            tree = ast.parse((Path(__file__).parents[1] / 'rwsp' / (name + '.py')).read_text())
            imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
            for node in imports:
                text = ast.unparse(node)
                self.assertFalse(any(word in text for word in ('subprocess', 'socket', 'systemd', 'podman', 'os', 'sys')),
                                 text)


class ExportTests(unittest.TestCase):
    def parse(self, *members):
        return parse_filesystem_export(io.BytesIO(_archive(*members)))

    def test_regular_directory_symlink_and_protected_hash(self):
        result = self.parse(_member('etc/', kind=b'5', mode=0o755), _member('etc/passwd', b'account'),
                            _member('unprotected', b'not retained'), _member('bin/sh', kind=b'2', link='/usr/bin/sh'))
        self.assertFalse(result['extracted'])
        rows = result['entries']
        self.assertEqual(rows['etc/passwd']['sha256'], hashlib.sha256(b'account').hexdigest())
        self.assertIsNone(rows['unprotected']['sha256'])
        self.assertEqual(rows['bin/sh']['target'], '/usr/bin/sh')

    def test_pax_path_link_size_uid_and_bounded_xattr(self):
        payload = _pax(path='etc/passwd', size='3', uid='1001', gid='1004', mtime='1.25',
                       **{'SCHILY.xattr.user.note': 'metadata'})
        stream = _archive(_member('PaxHeaders/x', payload, b'x'), _header('ignored', size=1) + b'abc' + bytes(509))
        row = parse_filesystem_export(io.BytesIO(stream))['entries']['etc/passwd']
        self.assertEqual((row['uid'], row['gid'], row['size_bytes']), (1001, 1004, 3))
        self.assertEqual(row['sha256'], hashlib.sha256(b'abc').hexdigest())
        result = self.parse(_member('pax', _pax(linkpath='/exact/target'), b'x'), _member('link', kind=b'2', link='ignored'))
        self.assertEqual(result['entries']['link']['target'], '/exact/target')

    def test_global_gnu_local_precedence(self):
        result = self.parse(_member('g', _pax(uid='9'), b'g'),
                            _member('././@LongLink', b'gnu-name\0', b'L'),
                            _member('pax', _pax(path='etc/group', uid='8'), b'x'), _member('raw', b'data'))
        self.assertEqual(set(result['entries']), {'etc/group'})
        self.assertEqual(result['entries']['etc/group']['uid'], 8)

    def test_gnu_longname_and_longlink(self):
        name = 'a' * 110
        result = self.parse(_member('././@LongLink', name.encode() + b'\0', b'L'),
                            _member('././@LongLink', b'../target\0', b'K'), _member('raw', kind=b'2', link='raw'))
        self.assertEqual(result['entries'][name]['target'], '../target')

    def test_exact_gnu_header_and_bounded_longname_without_extended_metadata(self):
        extension = bytearray(_header('././@LongLink', b'L', size=111))
        extension[257:265] = b'ustar  \0'
        member = bytearray(_header('raw'))
        member[257:265] = b'ustar  \0'
        result = self.parse(_checksum(extension) + b'a' * 110 + b'\0' + bytes(401), _checksum(member))
        self.assertEqual(set(result['entries']), {'a' * 110})
        self.assertIsNone(next(iter(result['entries'].values()))['sha256'])

    def test_gnu_atime_prefix_and_magic_version_ambiguity_refuse(self):
        # These are checksum-correct synthetic bytes, not an extractor semantics test.
        # GNU's offset345 must never be interpreted as USTAR's protected-path prefix.
        for offset, value in ((345, b'etc'), (345, b'00000000001\0'),
                              (357, b'00000000001\0'), (386, b'1'), (511, b'!'),
                              (263, b'00'), (263, b' \x01'), (257, b'ustarX')):
            row = bytearray(_header('passwd'))
            row[257:265] = b'ustar  \0'
            row[offset:offset + len(value)] = value
            reason = 'unsupported GNU extended header metadata' if offset >= 345 else 'unsupported tar magic/version'
            with self.subTest(offset=offset, value=value), self.assertRaisesRegex(ValueError, reason):
                self.parse(_checksum(row))
        row = bytearray(_header('passwd'))
        row[263:265] = b' \0'
        with self.assertRaisesRegex(ValueError, 'unsupported tar magic/version'):
            self.parse(_checksum(row))
        # A canonical USTAR prefix is a distinct, supported representation.
        row = bytearray(_header('passwd'))
        row[345:348] = b'etc'
        self.assertEqual(set(self.parse(_checksum(row))['entries']), {'etc/passwd'})

    def test_nonzero_ustar_padding_refuses_with_valid_checksum(self):
        for offset in range(500, 512):
            row = bytearray(_header('passwd'))
            row[offset] = 1
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, 'nonzero USTAR header padding'):
                self.parse(_checksum(row))

    def test_forward_protected_hardlink(self):
        result = self.parse(_member('etc/passwd', kind=b'1', link='etc/group'), _member('etc/group', b'accounts'))
        self.assertEqual(result['entries']['etc/passwd']['sha256'], hashlib.sha256(b'accounts').hexdigest())

    def test_hardlink_cycles_missing_unhashed_and_metadata_disagreement(self):
        cases = [(_member('a', kind=b'1', link='b'), _member('b', kind=b'1', link='a')),
                 (_member('a', kind=b'1', link='missing'),),
                 (_member('etc/passwd', kind=b'1', link='other'), _member('other', b'no hash')),
                 (_member('a', kind=b'1', link='b', mode=0o400), _member('b', b'x'))]
        for members in cases:
            with self.subTest(case=len(members)), self.assertRaises(ValueError):
                self.parse(*members)

    def test_path_traversal_whiteouts_duplicates_and_symlink_ancestors(self):
        for name in ('/absolute', '../parent', 'a/../b', 'a//b', '.wh.x', 'a/.wh..wh..opq', 'a/./b', 'a\\b', 'a\nb'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.parse(_member(name))
        for members in [(_member('same'), _member('./same')),
                        (_member('a', kind=b'2', link='dir'), _member('a/file'))]:
            with self.assertRaises(ValueError):
                self.parse(*members)

    def test_pax_sparse_unknown_duplicate_and_malformed(self):
        cases = [_pax(**{'GNU.sparse.map': '1,2'}), _pax(unknown='x'), _pax(uid='-1'),
                 _pax(size='999999999999999999999'), _pax(path=''), b'4 a=b\n', b'99 a=b\n',
                 _pax(path='one') + _pax(path='two'), _pax(mtime='nan')]
        for payload in cases:
            with self.subTest(payload=payload[:50]), self.assertRaises(ValueError):
                self.parse(_member('pax', payload, b'x'), _member('raw'))
        with self.assertRaises(ValueError):
            self.parse(_member('sparse', kind=b'S'))

    def test_dangling_stacked_and_redefined_extensions(self):
        cases = [(_member('pax', _pax(path='x'), b'x'),),
                 (_member('pax', _pax(path='x'), b'x'), _member('pax', _pax(uid='1'), b'x'), _member('raw')),
                 (_member('g', _pax(uid='1'), b'g'), _member('g', _pax(uid='2'), b'g'), _member('raw')),
                 (_member('long', b'name\0\0', b'L'), _member('raw'))]
        for members in cases:
            with self.assertRaises(ValueError):
                self.parse(*members)

    def test_truncated_oversized_checksum_compression_and_padding(self):
        good = _archive(_member('x', b'data'))
        bad_header = bytearray(_header('x'))
        bad_header[0] = 5
        cases = [good[:511], good[:515], good[:-512], bytes(bad_header) + bytes(1024), b'\x1f\x8b' + good[2:],
                 _header('x', size=1) + b'x' + b'!' + bytes(510) + bytes(1024), good + b'!',
                 _archive(_header('x', b'1', size=1, link='y'))]
        for payload in cases:
            with self.subTest(size=len(payload)), self.assertRaises(ValueError):
                parse_filesystem_export(io.BytesIO(payload))

    def test_all_parser_caps_are_enforced(self):
        cases = [('rwsp.rocm_image_export._MAX_MEMBERS', 1, _archive(_member('a'), _member('b'))),
                 ('rwsp.rocm_image_export._MAX_EXTENSION', 1, _archive(_member('pax', _pax(uid='1'), b'x'))),
                 ('rwsp.rocm_image_export._MAX_EXTENSIONS_TOTAL', 1, _archive(_member('pax', _pax(uid='1'), b'x'))),
                 ('rwsp.rocm_image_export._MAX_PAX_RECORDS', 1, _archive(_member('pax', _pax(uid='1', gid='1'), b'x'))),
                 ('rwsp.rocm_image_export._MAX_PAX_TOTAL', 0, _archive(_member('pax', _pax(uid='1'), b'x'))),
                 ('rwsp.rocm_image_export._MAX_PAX_RECORD', 5, _archive(_member('pax', _pax(uid='1'), b'x'))),
                 ('rwsp.rocm_image_export._MAX_METADATA', 8, _archive(_member('a'))),
                 ('rwsp.rocm_image_tar._MAX_NAME', 2, _archive(_member('long'))),
                 ('rwsp.rocm_image_tar._MAX_FILE', 1, _archive(_member('x', b'ab'))),
                 ('rwsp.rocm_image_tar._MAX_STREAM', 1536, _archive(_member('x', b'ab')))]
        for target, cap, payload in cases:
            with self.subTest(cap=target), patch(target, cap), self.assertRaises(ValueError):
                parse_filesystem_export(io.BytesIO(payload))

    def test_root_forms_absolute_directory_and_protected_schema_cap(self):
        self.assertIn('.', self.parse(_member('./', kind=b'5'))['entries'])
        with self.assertRaises(ValueError):
            self.parse(_member('/', kind=b'5'))
        with patch('rwsp.rocm_image_export._PROTECTED', frozenset(str(x) for x in range(257))):
            with self.assertRaises(ValueError):
                self.parse(_member('x'))

    def test_declared_size_longname_depth_and_nonlink_target_refuse(self):
        cases = [(_member('long', b'x' * 4097 + b'\0', b'L'), _member('raw')),
                 (_member('pax', _pax(path='/'.join(['a'] * 257)), b'x'), _member('raw')),
                 (_member('x', link='not-a-link'),),
                 (_member('x', kind=b'2'),)]
        for members in cases:
            with self.assertRaises(ValueError):
                self.parse(*members)

    def test_partial_stream_reads_and_no_payload_accumulation(self):
        class Chunked:
            def __init__(self, value):
                self.source = io.BytesIO(value)
                self.max_requested = 0
            def read(self, size):
                self.max_requested = max(self.max_requested, size)
                return self.source.read(min(size, 97))
        stream = Chunked(_archive(_member('large', b'x' * (1024**2 + 13))))
        result = parse_filesystem_export(stream)
        self.assertLessEqual(stream.max_requested, 1024**2)
        self.assertIsNone(result['entries']['large']['sha256'])
        self.assertLess(len(str(result)), 500)


class FixtureTests(unittest.TestCase):
    def test_exact_fixture_delta_preserves_base_metadata(self):
        base = {'opt': {'type': 'directory', 'mode': 0o750, 'uid': 12, 'gid': 13}}
        result = {**_fixture_entries(), **base}
        self.assertTrue(validate_fixture_metadata(base, result)['metadata_preserved'])
        self.assertFalse(validate_fixture_metadata(base, result)['engine_execution_proven'])

    def test_ancestor_collision_and_result_mutations(self):
        for base in [{'opt': {'type': 'symlink', 'mode': 0o777, 'uid': 0, 'gid': 0, 'target': '/bad'}},
                     {'opt/rocm': {'type': 'directory'}}, {'opt/rocm-7.2.4/old': {'type': 'file'}}]:
            with self.assertRaises(ValueError):
                validate_fixture_metadata(base, {**_fixture_entries(), **base})
        for mode in (0o700, 0o755):
            result = _fixture_entries()
            result['opt/rocm-7.2.4']['mode'] = mode
            with self.assertRaises(ValueError):
                validate_fixture_metadata({}, result)
        result = _fixture_entries()
        result['extra'] = {'type': 'directory'}
        with self.assertRaises(ValueError):
            validate_fixture_metadata({}, result)
    def test_metadata_malformed_and_protected_file_mutation(self):
        for entries in ([], {'x': []}, {'x': {'type': 'unsupported'}},
                        {'../x': {'type': 'directory', 'mode': 0o755, 'uid': 0, 'gid': 0}}):
            with self.assertRaises(ValueError):
                validate_fixture_metadata(entries, {})
        base = {'etc': {'type': 'directory', 'mode': 0o755, 'uid': 0, 'gid': 0},
                'etc/passwd': {'type': 'file', 'mode': 0o644, 'uid': 0, 'gid': 0,
                               'size_bytes': 1, 'sha256': hashlib.sha256(b'a').hexdigest()}}
        result = {**_fixture_entries(), **copy.deepcopy(base)}
        result['etc/passwd']['sha256'] = hashlib.sha256(b'b').hexdigest()
        with self.assertRaises(ValueError):
            validate_fixture_metadata(base, result)



class StateTests(unittest.TestCase):
    def test_success_requires_all_evidence_and_keeps_null_counters(self):
        result = reduce_fixture_events(_events())
        self.assertTrue(result['success'])
        self.assertFalse(result['retry_authorized'])
        self.assertFalse(result['mutation_authorized'])
        self.assertEqual(result['counters'], {'cpu_nsec': None, 'memory_peak': None})
        for count in range(8):
            self.assertFalse(reduce_fixture_events(_events()[:count])['success'])

    def test_every_hazard_is_sticky_cleanup_incomplete(self):
        for reason in ('partial_iidfile', 'ambiguous_launch', 'changed_unit_identity', 'changed_object_identity',
                       'late_descendant', 'surviving_pause', 'surviving_conmon', 'unreaped_root_helper', 'unproven_object_ownership'):
            events = _events()
            events.insert(4, {'kind': 'hazard', 'reason': reason})
            result = reduce_fixture_events(events)
            self.assertEqual(result['status'], 'cleanup_incomplete')
            self.assertIn(reason, result['reasons'])

    def test_false_ownership_absence_preexisting_and_changed_identity(self):
        cases = [(0, 'exclusive', False), (1, 'preexisting', True), (2, 'verified', False),
                 (3, 'ownership_verified', False), (4, 'ownership_verified', False), (5, 'verified', False),
                 (6, 'invocation_id', 'e' * 32), (6, 'object_ids', ['f' * 64]), (6, 'exit_code', 1),
                 (7, 'invocation_id', 'e' * 32)]
        cases += [(7, name, False) for name in _events()[7] if name not in ('kind', 'invocation_id')]
        for index, field, value in cases:
            with self.subTest(field=field):
                events = _events()
                events[index][field] = value
                result = reduce_fixture_events(events)
                self.assertFalse(result['success'])
                self.assertFalse(result['mutation_authorized'])

    def test_malformed_contradictory_and_oversized_evidence_refuses(self):
        cases = [[{'kind': 'absence'}], _events() + [_events()[0]], [{}], [{'kind': 'hazard', 'reason': 'unknown'}],
                 _events() * 40]
        for index, field, value in [(0, 'exclusive', 1), (2, 'invocation_id', 'partial'),
                                    (3, 'identities', [{'pid': True, 'start_time': 1}]),
                                    (4, 'ids', ['b' * 64, 'b' * 64]), (5, 'diff_ids', []),
                                    (6, 'counters', {'cpu_nsec': 0, 'memory_peak': -1}), (7, 'independent', 1)]:
            events = _events()
            events[index][field] = value
            cases.append(events)
        for events in cases:
            with self.subTest(case=str(events)[:60]), self.assertRaises(ValueError):
                reduce_fixture_events(events)


if __name__ == '__main__':
    unittest.main()
