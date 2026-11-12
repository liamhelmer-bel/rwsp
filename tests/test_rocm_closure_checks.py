"""Synthetic throw-site coverage: no installed runtime, loader or host ELF reads."""
from contextlib import nullcontext
import os
import stat
import struct
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from rwsp import rocm_closure_diagnostic as diagnostic
from rwsp import rocm_context_elf as elf
from rwsp import rocm_context_fs as fs
from rwsp import rocm_context_resolve as resolve


def _stat(mode=stat.S_IFREG | 0o600, uid=None):
    return SimpleNamespace(st_mode=mode, st_uid=os.geteuid() if uid is None else uid,
                           st_dev=1, st_ino=2, st_size=64, st_mtime_ns=3,
                           st_ctime_ns=4, st_nlink=1)


def _header(kind=3, machine=62, ident=None):
    ident = b'\x7fELF\x02\x01\x01' + b'\0' * 9 if ident is None else ident
    return struct.pack('<16sHHIQQQIHHHHHH', ident, kind, machine, 1, 0, 64, 0, 0, 64, 56, 0, 0, 0, 0)


def _segment(kind=1, size=1024, offset=0, address=0):
    return (kind, 0, offset, address, 0, size, size, 0)


class ClosureChecksTests(unittest.TestCase):
    def setUp(self):
        self.budget = fs.Budget(float('inf'))

    def failure(self, code, call, message=None, error_type=ValueError, category=None):
        """Check the original failure plus identity at the instrumentation boundary."""
        observed = []
        original_tag = diagnostic.tag

        def capture(error, reason):
            observed.append(error)
            returned = original_tag(error, reason)
            self.assertIs(returned, error)
            return returned

        with diagnostic.scope(), patch.object(diagnostic, 'tag', side_effect=capture):
            with self.assertRaises(error_type) as caught:
                call()
            error = caught.exception
            self.assertIs(type(error), error_type)
            if message is not None:
                self.assertEqual(error.args, (message,))
                self.assertEqual(str(error), message)
            self.assertTrue(any(error is item for item in observed))
            self.assertEqual(diagnostic.take(error, 'closure', category or error_type.__name__), code)
            self.assertIsNone(diagnostic.take(error, 'closure', category or error_type.__name__))
        return error

    def test_relative_checks(self):
        for path in (None, '', 'x' * 513, '/a', 'a//b', 'a/../b', 'a\\b', 'a\0b'):
            with self.subTest(path=repr(path)):
                self.failure('path_shape', lambda: fs.relative(path), 'invalid runtime relative path')
        for path in ('.env', 'a/id_rsa', 'a/id_ed25519', '.containerignore', 'a.key', 'a.pem'):
            with self.subTest(path=path):
                self.failure('path_name_policy', lambda: fs.relative(path),
                             'unexpected secret-like or ignored runtime input')
        self.failure('path_encoding', lambda: fs.relative('\ud800'),
                     error_type=UnicodeEncodeError, category='ValueError')
        self.assertEqual(fs.relative('lib/libsafe.so'), 'lib/libsafe.so')

    def test_directory_and_file_policy(self):
        for st in (_stat(), _stat(stat.S_IFDIR | 0o777), _stat(stat.S_IFDIR | 0o700, -1)):
            self.failure('directory_policy', lambda: fs._directory(st),
                         'unsafe runtime directory ownership or mode')
        fs._directory(_stat(stat.S_IFDIR | 0o700))
        self.failure('directory_canonical', lambda: self._enter(fs.open_absolute('/a/../b')),
                     'noncanonical absolute directory')
        for st in (_stat(stat.S_IFDIR | 0o700), _stat(uid=-1)):
            with patch.object(fs, 'parent_fd', return_value=nullcontext((9, 'x'))), \
                 patch.object(fs.os, 'stat', return_value=st), \
                 patch.object(fs.os, 'open', return_value=10), \
                 patch.object(fs.os, 'fstat', return_value=st), patch.object(fs.os, 'close') as close:
                self.failure('file_policy', lambda: self._enter(fs.regular_fd(8, 'x')),
                             'unsafe runtime file')
                close.assert_called_once_with(10)

    @staticmethod
    def _enter(manager):
        with manager:
            pass

    def test_inventory_budget_and_deadline(self):
        for size, entries, total in ((fs._MAX_FILE + 1, 0, 0), (0, fs._MAX_ENTRIES, 0),
                                     (1, 0, fs._MAX_TOTAL)):
            budget = fs.Budget(float('inf'))
            budget.entries, budget.total = entries, total
            self.failure('inventory_budget', lambda: budget.entry('safe.so', size),
                         'runtime inventory budget exceeded')
        with patch.object(fs.time, 'monotonic', return_value=10):
            self.failure('deadline', fs.Budget(10).check, 'runtime preparation deadline', TimeoutError)
            fs.Budget(11).check()
        self.budget.entry('safe.so', 1)

    def test_inventory_links(self):
        self.failure('link_missing', lambda: fs.resolve_link('/selected', 'x', {}),
                     'runtime link target missing from inventory')
        self.failure('link_traversal', lambda: fs.resolve_link('/selected', 'x/y', {'x': {'kind': 'file'}}),
                     'runtime link traverses non-directory')
        self.failure('link_cycle', lambda: fs.resolve_link('/selected', 'x', {'x': {'kind': 'link', 'target': 'x'}}),
                     'runtime symlink cycle')
        self.assertEqual(fs.resolve_link('/selected', 'x', {'x': {'kind': 'link', 'target': 'y'},
                         'y': {'kind': 'file'}}), '/selected/y')

    def test_selected_cycle_and_recovered_missing(self):
        self.failure('selected_link_cycle', lambda: resolve._selected_target('/selected/x', {}, {'/selected/x'}),
                     'runtime symlink cycle')
        self.failure('selected_link_cycle', lambda: resolve._selected_target('/selected/x', {}, set(range(128))),
                     'runtime symlink cycle')
        with diagnostic.scope():
            self.assertIsNone(resolve._selected('/selected/x', {'/selected': {'entries': {}}}))
            unrelated = ValueError('unrelated later error')
            self.assertIsNone(diagnostic.take(unrelated, 'closure', 'ValueError'))
        self.assertIsNone(resolve._selected('/other/x', {}))

    def test_system_boundary(self):
        self.failure('system_link_boundary', lambda: resolve._system('/unlisted/x', self.budget),
                     'external library escapes literal system directories or cycles')
        link = _stat(stat.S_IFLNK | 0o700)
        with patch.object(fs, 'open_absolute', side_effect=lambda *args: nullcontext(9)), \
             patch.object(resolve.os, 'stat', return_value=link), \
             patch.object(resolve.os, 'readlink', return_value='x'):
            self.failure('system_link_boundary', lambda: resolve._system('/usr/lib64/x', self.budget),
                         'external library escapes literal system directories or cycles')

    def test_system_kind_alias_and_positive(self):
        with patch.object(fs, 'open_absolute', side_effect=lambda *args: nullcontext(9)), \
             patch.object(resolve.os, 'stat', return_value=_stat(stat.S_IFDIR | 0o700)):
            self.failure('system_entry_kind', lambda: resolve._system('/usr/lib64/x', self.budget),
                         'external dependency is not a regular file or alias')
        for target, code, message, kind, category in (
                ('x' * 513, 'system_alias_length', 'external library alias too long', ValueError, 'ValueError'),
                ('\ud800', 'system_alias_encoding', None, UnicodeEncodeError, 'ValueError')):
            with patch.object(fs, 'open_absolute', side_effect=lambda *args: nullcontext(9)), \
                 patch.object(resolve.os, 'stat', return_value=_stat(stat.S_IFLNK | 0o700)), \
                 patch.object(resolve.os, 'readlink', return_value=target):
                self.failure(code, lambda: resolve._system('/usr/lib64/x', self.budget), message, kind, category)
        with patch.object(fs, 'open_absolute', return_value=nullcontext(9)), \
             patch.object(resolve.os, 'stat', return_value=_stat()):
            self.assertEqual(resolve._system('/usr/lib64/x', self.budget)['name'], 'x')

    def test_system_io_identity_recovery_and_timeout(self):
        for kind in (PermissionError, FileExistsError, OSError):
            original = kind('synthetic syscall failure')
            with patch.object(fs, 'open_absolute', side_effect=original):
                caught = self.failure('system_io', lambda: resolve._system('/usr/lib64/x', self.budget),
                                      'synthetic syscall failure', kind)
                self.assertIs(caught, original)
        missing = FileNotFoundError('synthetic missing')
        with diagnostic.scope(), patch.object(fs, 'open_absolute', side_effect=missing):
            self.assertIsNone(resolve._system('/usr/lib64/x', self.budget))
            self.assertIsNone(diagnostic.take(ValueError('later unrelated'), 'closure', 'ValueError'))
        timeout = TimeoutError('unrelated timeout')
        with diagnostic.scope(), patch.object(fs, 'open_absolute', side_effect=timeout):
            with self.assertRaises(TimeoutError) as caught:
                resolve._system('/usr/lib64/x', self.budget)
            self.assertIs(caught.exception, timeout)
            self.assertIsNone(diagnostic.take(timeout, 'closure', 'TimeoutError'))

    def test_input_identity_and_io(self):
        expected = fs.identity(_stat())
        for identities, code, message in (([[]], 'elf_identity_before', 'ELF input changed before inspection'),
                ([expected, []], 'elf_identity_after', 'ELF input changed during inspection')):
            with patch.object(fs, 'open_absolute', return_value=nullcontext(8)), \
                 patch.object(fs, 'regular_fd', return_value=nullcontext(9)), \
                 patch.object(resolve.os, 'fstat', return_value=_stat()), \
                 patch.object(fs, 'identity', side_effect=identities), patch.object(resolve, 'inspect_elf', return_value=None):
                self.failure(code, lambda: resolve._inspect('/selected', 'x', expected, self.budget), message)
        for kind in (PermissionError, FileNotFoundError, FileExistsError, OSError):
            original = kind('synthetic input failure')
            with patch.object(fs, 'open_absolute', side_effect=original):
                caught = self.failure('input_io', lambda: resolve._inspect('/selected', 'x', expected, self.budget),
                                      'synthetic input failure', kind)
                self.assertIs(caught, original)
        timeout = TimeoutError('unrelated input timeout')
        with diagnostic.scope(), patch.object(fs, 'open_absolute', side_effect=timeout):
            with self.assertRaises(TimeoutError) as caught:
                resolve._inspect('/selected', 'x', expected, self.budget)
            self.assertIs(caught.exception, timeout)
            self.assertIsNone(diagnostic.take(timeout, 'closure', 'TimeoutError'))
        with patch.object(fs, 'open_absolute', return_value=nullcontext(8)), \
             patch.object(fs, 'regular_fd', return_value=nullcontext(9)), \
             patch.object(resolve.os, 'fstat', return_value=_stat()), patch.object(resolve, 'inspect_elf', return_value=None):
            self.assertIsNone(resolve._inspect('/selected', 'x', expected, self.budget))

    def test_selected_core_and_private_names(self):
        self.failure('selected_core_entry', lambda: resolve._Resolution(
            {'/selected': {'entries': {'libc.so.6': {'kind': 'file'}}}}, self.budget),
            'selected tree contains excluded core library or alias')
        state = resolve._Resolution({}, self.budget)
        self.failure('selected_core_file', lambda: state.record('/selected', 'libc.so.6', []),
                     'selected tree contains excluded core library')
        with patch.object(resolve, '_inspect', return_value={'soname': 'libc.so.6'}):
            self.failure('selected_core_soname', lambda: state.record('/selected', 'safe.so', []),
                         'selected ELF has excluded core SONAME')
        for name in ('a/b', 'libc.so.6'):
            self.failure('private_name_conflict', lambda: state._name(name, '/selected/safe.so'),
                         'private library name collision or core replacement')
        state._name('safe.so', '/selected/safe.so')
        state._name('safe.so', '/selected/safe.so')
        self.failure('private_name_conflict', lambda: state._name('safe.so', '/selected/other.so'),
                     'private library name collision or core replacement')
        state.external['/system/x'] = {}
        self.failure('external_not_elf', state.result, 'external dependency is not ELF')

    def test_unresolved_remains_data(self):
        result = resolve._dependency('a/b', '/selected', {}, {}, self.budget)
        self.assertEqual(result['status'], 'unresolved')
        self.assertEqual(resolve.closure({}, self.budget)['unresolved'], [])

    def test_read_and_strings(self):
        for offset, size, length in ((-1, 1, 4), (0, -1, 4), (0, elf._MAX_TABLE + 1, elf._MAX_TABLE + 1), (3, 2, 4)):
            self.failure('elf_range', lambda: elf._read(9, offset, size, length, lambda: None),
                         'ELF range outside bounded file')
        with patch.object(elf.os, 'pread', return_value=b'x'):
            self.failure('elf_short_read', lambda: elf._read(9, 0, 2, 2, lambda: None), 'short ELF read')
            self.assertEqual(elf._read(9, 0, 1, 1, lambda: None), b'x')
        for offset in (-1, 2):
            self.failure('elf_string_offset', lambda: elf._cstring(b'x\0', offset), 'ELF string offset out of bounds')
        for table in (b'x', b'x' * 4097 + b'\0'):
            self.failure('elf_string_termination', lambda: elf._cstring(table, 0), 'unterminated or oversized ELF string')
        self.failure('elf_string_encoding', lambda: elf._cstring(b'\xff\0', 0),
                     error_type=UnicodeDecodeError, category='ValueError')
        self.assertEqual(elf._cstring(b'safe\0', 0), 'safe')

    def test_segment_address_and_dynamic_checks(self):
        for size, count in ((55, 1), (56, elf._MAX_ITEMS + 1)):
            header = [0] * 11
            header[9:11] = [size, count]
            self.failure('elf_program_table', lambda: elf._segments(9, header, 0, lambda: None),
                         'unsupported ELF program table')
        self.failure('elf_address_mapping', lambda: elf._address([], 0, 1), 'ambiguous or unmapped ELF virtual address')
        self.failure('elf_address_mapping', lambda: elf._address([_segment(), _segment()], 0, 1),
                     'ambiguous or unmapped ELF virtual address')
        self.assertEqual(elf._address([_segment()], 2, 1), 2)
        self.failure('elf_dynamic_tables', lambda: elf._dynamic(9, [_segment(2), _segment(2)], 0, lambda: None),
                     'multiple ELF dynamic tables')
        for size in (1, 16 * (elf._MAX_ITEMS + 1)):
            self.failure('elf_dynamic_alignment', lambda: elf._dynamic(9, [_segment(2, size)], size, lambda: None),
                         'misaligned ELF dynamic table')
        with patch.object(elf, '_read', return_value=struct.pack('<qQ', 1, 4)):
            self.failure('elf_dynamic_termination', lambda: elf._dynamic(9, [_segment(2, 16)], 16, lambda: None),
                         'ELF dynamic table lacks terminator')
        with patch.object(elf, '_read', return_value=struct.pack('<qQ', 0, 0)):
            self.assertEqual(elf._dynamic(9, [_segment(2, 16)], 16, lambda: None), {})
        self.assertEqual(elf._dynamic(9, [], 0, lambda: None), {})
        self.failure('elf_duplicate_tag', lambda: elf._single({5: [1, 2]}, 5), 'duplicate singleton ELF dynamic tag')
        self.assertEqual(elf._single({5: [1]}, 5), 1)

    def test_version_checks(self):
        for dynamic in ({0x6fffffff: [1]}, {0x6ffffffe: [1]}, {0x6fffffff: [elf._MAX_VERSIONS + 1]}):
            self.failure('elf_version_requirements', lambda: elf._versions(9, dynamic, [], b'\0', 1024, lambda: None),
                         'invalid ELF version requirements')
        cases = (
            ('elf_version_entry', 'unsupported ELF version entry', 1, [struct.pack('<HHIII', 2, 0, 0, 0, 0)]),
            ('elf_aux_chain', 'inconsistent ELF auxiliary chain', 1,
             [struct.pack('<HHIII', 1, 1, 0, 16, 0), struct.pack('<IHHII', 0, 0, 0, 0, 16)]),
            ('elf_version_chain', 'inconsistent ELF version chain', 1, [struct.pack('<HHIII', 1, 0, 0, 0, 16)]),
        )
        for code, message, count, records in cases:
            with patch.object(elf, '_read', side_effect=records):
                self.failure(code, lambda: elf._versions(9, {0x6ffffffe: [16], 0x6fffffff: [count]},
                             [_segment()], b'lib\0', 1024, lambda: None), message)
        # Aggregate name budget is reachable with ordinary unsigned version records.
        records = [struct.pack('<HHIII', 1, 2, 0, 16, 64),
                   struct.pack('<IHHII', 0, 0, 0, 0, 16), struct.pack('<IHHII', 0, 0, 0, 2, 0),
                   struct.pack('<HHIII', 1, 1, 0, 16, 0)]
        with patch.object(elf, '_MAX_VERSIONS', 2), patch.object(elf, '_read', side_effect=records):
            self.failure('elf_aux_cycle_budget', lambda: elf._versions(9, {0x6ffffffe: [16], 0x6fffffff: [2]},
                         [_segment()], b'a\0b\0', 1024, lambda: None), 'ELF version auxiliary cycle or budget')
        self.assertEqual(elf._versions(9, {}, [], b'', 0, lambda: None), set())

    def test_version_cycle_guard_with_synthetic_offset_state(self):
        # Unsigned on-disk offsets cannot loop under unbounded Python addition.
        # This synthetic numeric state exercises the actual defensive guard only.
        class StationaryAddress(int):
            def __add__(self, other):
                return self
        address = StationaryAddress(16)
        with patch.object(elf, '_read', return_value=struct.pack('<HHIII', 1, 0, 0, 0, 16)):
            self.failure('elf_version_cycle', lambda: elf._versions(9,
                         {0x6ffffffe: [address], 0x6fffffff: [2]}, [_segment()], b'lib\0', 1024, lambda: None),
                         'ELF version cycle')

    def test_struct_decode_boundaries(self):
        header = [0] * 11
        header[9:11] = [56, 1]
        calls = [lambda: elf._segments(9, header, 56, lambda: None),
                 lambda: elf._dynamic(9, [_segment(2, 16)], 16, lambda: None),
                 lambda: elf._versions(9, {0x6ffffffe: [16], 0x6fffffff: [1]},
                                       [_segment()], b'lib\0', 1024, lambda: None)]
        for call in calls:
            with patch.object(elf, '_read', return_value=b'x'):
                self.failure('elf_struct_decode', call, error_type=struct.error, category='RuntimeError')
        with patch.object(elf, '_read', side_effect=[struct.pack('<HHIII', 1, 1, 0, 16, 0), b'x']):
            self.failure('elf_struct_decode', calls[-1], error_type=struct.error, category='RuntimeError')
        with tempfile.TemporaryFile() as stream:
            stream.write(_header())
            stream.flush()
            with patch.object(elf, '_read', return_value=b'x'):
                self.failure('elf_struct_decode', lambda: elf.inspect_elf(stream.fileno(), lambda: None),
                             error_type=struct.error, category='RuntimeError')

    def test_inspect_header_and_post_header_checks(self):
        cases = [('elf_header', _header(machine=1), 'unsupported ELF class, endian, machine or header'),
                 ('elf_type', _header(kind=4), 'unsupported ELF type')]
        for code, data, message in cases:
            with tempfile.TemporaryFile() as stream:
                stream.write(data)
                stream.flush()
                self.failure(code, lambda: elf.inspect_elf(stream.fileno(), lambda: None), message)
        with tempfile.TemporaryFile() as stream:
            stream.write(_header())
            stream.flush()
            with patch.object(elf, '_segments', return_value=[_segment(3), _segment(3)]), \
                 patch.object(elf, '_dynamic', return_value={}):
                self.failure('elf_interpreters', lambda: elf.inspect_elf(stream.fileno(), lambda: None),
                             'multiple ELF interpreters')
            with patch.object(elf, '_dynamic', return_value={1: [0]}):
                self.failure('elf_missing_strings', lambda: elf.inspect_elf(stream.fileno(), lambda: None),
                             'ELF dynamic string table missing')
            original_read = elf._read
            def strings_read(fd, offset, size, length, check):
                return b'lib\0' if size == 4 else original_read(fd, offset, size, length, check)
            with patch.object(elf, '_segments', return_value=[_segment()]), \
                 patch.object(elf, '_dynamic', return_value={10: [4], 5: [0], 1: [0, 0]}), \
                 patch.object(elf, '_read', side_effect=strings_read):
                self.failure('elf_duplicate_dependency', lambda: elf.inspect_elf(stream.fileno(), lambda: None),
                             'duplicate ELF dependency')
            self.assertEqual(elf.inspect_elf(stream.fileno(), lambda: None)['needed'], [])
        with tempfile.TemporaryFile() as stream:
            stream.write(b'plain text')
            stream.flush()
            self.assertIsNone(elf.inspect_elf(stream.fileno(), lambda: None))

    def test_specific_tag_survives_broader_catch_and_wrong_stage(self):
        with patch.object(fs, 'open_absolute', side_effect=lambda *args: nullcontext(8)), \
             patch.object(fs, 'regular_fd', side_effect=lambda *args: nullcontext(9)), \
             patch.object(resolve.os, 'fstat', return_value=_stat()), \
             patch.object(resolve, 'inspect_elf', side_effect=lambda *args: self.budget.check()), \
             patch.object(fs.time, 'monotonic', return_value=float('inf')):
            self.failure('deadline', lambda: resolve._inspect('/selected', 'x', fs.identity(_stat()), self.budget),
                         'runtime preparation deadline', TimeoutError)
        with diagnostic.scope():
            with self.assertRaises(ValueError) as caught:
                fs.relative('../bad')
            self.assertIsNone(diagnostic.take(caught.exception, 'inventory', 'ValueError'))
        with diagnostic.scope():
            try:
                fs.relative('../bad')
            except ValueError as error:
                diagnostic.tag(error, 'input_io')
                self.assertEqual(diagnostic.take(error, 'closure', 'ValueError'), 'path_shape')


if __name__ == '__main__':
    unittest.main()
