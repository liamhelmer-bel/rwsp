"""Synthetic ELF/Go bytes only; never read installed binaries."""
import ast
import base64
import copy
import json
from pathlib import Path
import struct
import unittest
from unittest import mock

from rwsp import rocm_go_buildinfo as p
from rwsp import rocm_go_records as r


def uvarint(number):
    result = bytearray()
    while number > 127:
        result.append((number & 127) | 128)
        number >>= 7
    result.append(number)
    return bytes(result)


def buildinfo(text=b'', tool=b'go1.22.3', flags=2):
    framed = p.PREFIX + text + p.SUFFIX
    return p.MAGIC + bytes((8, flags)) + bytes(16) + uvarint(len(tool)) + tool + uvarint(len(framed)) + framed


def elf(section=None, absent=False):
    section = buildinfo() if section is None else section
    names = b'\0.shstrtab\0.go.buildinfo\0'
    blob = bytearray(512)
    blob[:64] = struct.pack('<16sHHIQQQIHHHHHH', b'\x7fELF\x02\x01\x01' + bytes(9), 2, 62, 1,
                           0, 0, 64, 0, 64, 56, 0, 64, 2 if absent else 3, 1)
    struct.pack_into('<IIQQQQIIQQ', blob, 128, 1, 3, 0, 0, 320, len(names), 0, 0, 1, 0)
    if not absent:
        struct.pack_into('<IIQQQQIIQQ', blob, 192, 11, 1, 0, 0, 512, len(section), 0, 0, 16, 0)
    blob[320:320+len(names)] = names
    if not absent:
        blob.extend(section)
    return blob


def parse(text=b'', **kwargs):
    return p.parse_go_buildinfo(memoryview(elf(buildinfo(text, **kwargs))), 0)


class ParserTests(unittest.TestCase):
    def test_valid_selection_and_private_redaction(self):
        private = b'PRIVATE_SECRET_PATH'
        checksum = b'h1:' + base64.b64encode(bytes(32))
        text = (b'path\t' + private + b'\nmod\tgithub.com/containers/podman/v5\tv5.2.1\t' + checksum +
                b'\ndep\tPRIVATE_SECRET_PATH\tv1.2.3\n' +
                b'build\t-ldflags="-X PRIVATE_SECRET_PATH -s"\n' +
                b'build\t-tags="PRIVATE_SECRET_PATH\tquoted"\n' +
                b'build\tGOOS=linux\nbuild\tGOARCH=amd64\nbuild\tvcs=git\n' +
                b'build\tvcs.revision=' + b'a' * 40 + b'\nbuild\tvcs.modified=true\n')
        result = parse(text)
        self.assertEqual(result['parser_status'], 'metadata_present')
        self.assertTrue(p.valid_row(result, 0))
        self.assertNotIn(private.decode(), json.dumps(result))
        self.assertEqual(result['counts']['unselected_settings'], 2)
        self.assertEqual(result['modules'][0]['version']['value'], 'v5.2.1')
        self.assertTrue(result['modules'][0]['main'])
        self.assertEqual(result['settings']['vcs.modified']['value'], 'true')

    def test_path_does_not_assign_main_role(self):
        result = parse(b'path\tgithub.com/containers/podman/v5\nmod\tPRIVATE\tv1.0.0\n')
        self.assertFalse(result['modules'][0]['present'])

    def test_field_negatives(self):
        result = parse(b'build\tGOOS="linux"\nbuild\t`GOARCH`=amd64\nbuild\tvcs=git\n', tool=b'go1.22 X:private')
        self.assertEqual(result['parser_status'], 'metadata_present')
        for field in (result['toolchain'], result['settings']['GOOS'], result['settings']['GOARCH']):
            self.assertEqual(field, {'value': None, 'reason': 'unsupported_value'})
        self.assertEqual(result['settings']['vcs']['value'], 'git')

    def test_replacement_and_devel(self):
        result = parse(b'mod\tgithub.com/containers/podman/v5\tv5.2.1\n=>\t/private/path\t(devel)\tPRIVATE_SUM\n'
                       b'dep\tgithub.com/containers/storage\t(devel)\n')
        self.assertEqual(result['modules'][0]['version']['reason'], 'replaced')
        self.assertIsNone(result['modules'][0]['checksum']['value'])
        self.assertEqual(result['modules'][1]['version']['reason'], 'devel')
        self.assertNotIn('/private', json.dumps(result))

    def test_strict_record_grammar_discards_partial(self):
        bad = [b'unknown\tx\n', b'path\tx\ty\n', b'mod\tx\n', b'dep\tx\tv1\textra\tbad\n',
               b'=>\tx\ty\tz\n', b'mod\tx\ty\n=>\tx\ty\tz\n=>\tx\ty\tz\n',
               b'mod\tx\ty\nbuild\tvcs=git\n=>\tx\ty\tz\n', b'path\tx\npath\tx\n',
               b'mod\tx\ty\nmod\tz\ty\n', b'build\tvcs=git\nbuild\tvcs=git\n',
               b'dep\tgithub.com/containers/storage\tv1.0.0\ndep\tgithub.com/containers/storage\tv1.0.0\n',
               b'build\tbad\n', b'build\t=x\n']
        for suffix in bad:
            with self.subTest(suffix=suffix):
                row = parse(b'build\tGOOS=linux\n' + suffix)
                self.assertEqual(row['parser_status'], 'unsupported_records')
                self.assertIsNone(row['settings']['GOOS']['value'])

    def test_utf8_lines_and_caps(self):
        for text, status in ((b'bad\xff\n', 'malformed'), (b'path\tx', 'malformed'),
                             (b'path\t\x00\n', 'malformed'), (b'path\tx\r\n', 'unsupported_records'),
                             (b'build\tk=' + b'x' * 4096 + b'\n', 'parser_cap'),
                             (b'build\tk=x\n' * 4097, 'parser_cap')):
            with self.subTest(status=status):
                self.assertEqual(parse(text)['parser_status'], status)
        self.assertEqual(parse(b'build\tk=x\n' * 4096)['parser_status'], 'metadata_present')

    def test_value_grammar_and_canonical_checksum(self):
        for version in ('v1.2.3', 'v1.2.3-rc1', 'v1.2.3rc1', 'v1.2.3-0.20261112000000-abcdef012345', 'v1.2.3+incompatible'):
            self.assertEqual(parse(('mod\tgithub.com/containers/podman/v5\t' + version + '\n').encode())['modules'][0]['version']['value'], version)
        for version in ('v1.2.3-rc.1', '/private', 'v1234567.2.3'):
            self.assertEqual(parse(('mod\tgithub.com/containers/podman/v5\t' + version + '\n').encode())['modules'][0]['version']['reason'], 'unsupported_value')
        valid = 'h1:' + base64.b64encode(bytes(32)).decode()
        self.assertTrue(r._checksum(valid))
        self.assertFalse(r._checksum(valid[:-2] + 'B='))
        self.assertFalse(r._checksum('private'))

    def test_absent_unsupported_malformed_and_framing(self):
        self.assertEqual(p.parse_go_buildinfo(memoryview(elf(absent=True)), 1)['parser_status'], 'section_absent')
        for flags in (0, 1, 3, 255):
            self.assertEqual(parse(flags=flags)['parser_status'], 'unsupported_encoding')
        blob = elf(); blob[4] = 1
        self.assertEqual(p.parse_go_buildinfo(memoryview(blob), 0)['parser_status'], 'unsupported_elf')
        self.assertEqual(p.parse_go_buildinfo(memoryview(b'ELF'), 0)['parser_status'], 'malformed')
        section = bytearray(buildinfo()); section[-1] ^= 1
        self.assertEqual(p.parse_go_buildinfo(memoryview(elf(section)), 0)['parser_status'], 'unsupported_records')

    def test_varints(self):
        for encoded in (b'\x80\x00', b'\x80' * 10, b'\xff' * 9 + b'\x02', b'\x80'):
            with self.assertRaises(p._Negative):
                p._string(memoryview(encoded), 0, 512 * 1024)
        for length in (0, 1, 127, 128, 16384):
            data = b'x' * length
            result, end = p._string(memoryview(uvarint(length) + data), 0, 16384)
            self.assertEqual(result, data)
            self.assertEqual(end, len(uvarint(length)) + length)
        self.assertEqual(parse(tool=b'x' * 129)['parser_status'], 'parser_cap')
        self.assertEqual(p.parse_go_buildinfo(memoryview(elf(buildinfo(b'x' * (512 * 1024)))), 0)['parser_status'], 'parser_cap')

    def test_section_ranges_names_and_counts(self):
        mutations = [(40, '<Q', 2**64-1, 'malformed'), (60, '<H', 4097, 'parser_cap'),
                     (60, '<H', 0, 'unsupported_elf'), (62, '<H', 65535, 'unsupported_elf'),
                     (192 + 4, '<I', 8, 'unsupported_encoding'),
                     (192 + 24, '<Q', 513, 'malformed'),
                     (192 + 32, '<Q', 1024**2 + 1, 'parser_cap'),
                     (192, '<I', 9999, 'malformed'), (128 + 32, '<Q', 256 * 1024 + 1, 'parser_cap')]
        for offset, fmt, value, status in mutations:
            blob = elf(); struct.pack_into(fmt, blob, offset, value)
            self.assertEqual(p.parse_go_buildinfo(memoryview(blob), 0)['parser_status'], status)
        blob = elf(); struct.pack_into('<Q', blob, 192 + 24, 320)
        self.assertEqual(p.parse_go_buildinfo(memoryview(blob), 0)['parser_status'], 'malformed')

    def test_schema_rejects_private_and_invalid(self):
        row = parse(b'build\tGOOS=linux\n')
        for mutation in ('extra', 'value', 'count', 'role'):
            bad = copy.deepcopy(row)
            if mutation == 'extra': bad['private'] = 'secret'
            elif mutation == 'value': bad['settings']['GOOS']['value'] = 'private'
            elif mutation == 'count': bad['counts']['lines'] = True
            else: bad['role'] = True
            self.assertFalse(p.valid_row(bad, 0))

    def test_parser_imports_no_io_and_calls_no_io(self):
        for module in (p, r):
            tree = ast.parse(Path(module.__file__).read_text())
            imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
            self.assertFalse(any(any(word in ast.unparse(node) for word in ('os', 'subprocess', 'socket')) for node in imports))
        with mock.patch('builtins.open', side_effect=AssertionError('I/O')):
            self.assertEqual(parse()['parser_status'], 'metadata_present')
        for role in (-1, 2, True, 'podman'):
            with self.assertRaises(ValueError): p.parse_go_buildinfo(memoryview(elf()), role)


class ParserBoundaryTests(unittest.TestCase):
    def test_section_count_limit_and_long_names(self):
        size = 64 + 4096 * 64
        blob = bytearray(size + 1)
        blob[:64] = struct.pack('<16sHHIQQQIHHHHHH', b'\x7fELF\x02\x01\x01' + bytes(9), 2, 62, 1,
                               0, 0, 64, 0, 64, 56, 0, 64, 4096, 1)
        struct.pack_into('<IIQQQQIIQQ', blob, 128, 0, 3, 0, 0, size, 1, 0, 0, 1, 0)
        self.assertEqual(p.parse_go_buildinfo(memoryview(blob), 0)['parser_status'], 'section_absent')
        for length, status in ((128, 'section_absent'), (129, 'parser_cap')):
            blob = elf(absent=True)
            names = b'\0' + b'x' * length + b'\0'
            blob[320:320 + len(names)] = names
            struct.pack_into('<Q', blob, 128 + 32, len(names))
            self.assertEqual(p.parse_go_buildinfo(memoryview(blob), 0)['parser_status'], status)

    def test_ambiguous_section_and_program_overlap(self):
        blob = elf()
        struct.pack_into('<H', blob, 60, 4)
        struct.pack_into('<IIQQQQIIQQ', blob, 256, 11, 1, 0, 0, 0, 0, 0, 0, 16, 0)
        self.assertEqual(p.parse_go_buildinfo(memoryview(blob), 0)['parser_status'], 'malformed')
        blob = elf()
        struct.pack_into('<Q', blob, 32, 64)
        struct.pack_into('<H', blob, 56, 1)
        self.assertEqual(p.parse_go_buildinfo(memoryview(blob), 0)['parser_status'], 'malformed')

    def test_checksum_and_revision_privacy(self):
        for data in (b'build\tvcs.revision=PRIVATE\n', b'build\tvcs.time=PRIVATE\n',
                     b'mod\tgithub.com/containers/podman/v5\tPRIVATE\tPRIVATE\n',
                     b'build\t"PRIVATE"=PRIVATE\n'):
            row = parse(data)
            self.assertTrue(p.valid_row(row, 0))
            self.assertNotIn('PRIVATE', json.dumps(row))

    def test_empty_optional_checksums_and_local_replacement(self):
        row = parse(b'mod\tgithub.com/containers/podman/v5\t(devel)\t\n'
                    b'dep\tgithub.com/containers/storage\tv1.2.3\t\n')
        self.assertEqual(row['parser_status'], 'metadata_present')
        self.assertEqual(row['modules'][0]['version']['reason'], 'devel')
        self.assertEqual(row['modules'][0]['checksum']['reason'], 'missing')
        self.assertEqual(row['modules'][1]['version']['value'], 'v1.2.3')
        self.assertEqual(row['modules'][1]['checksum']['reason'], 'missing')
        row = parse(b'mod\tgithub.com/containers/podman/v5\tv5.2.1\n=>\t/private\t\t\n')
        self.assertEqual(row['parser_status'], 'metadata_present')
        self.assertTrue(row['modules'][0]['replaced'])
        self.assertEqual(row['modules'][0]['checksum']['reason'], 'replaced')
        self.assertNotIn('/private', json.dumps(row))
        row = parse(b'mod\tgithub.com/containers/podman/v5\t\t\n')
        self.assertEqual(row['modules'][0]['version']['reason'], 'unsupported_value')

    def test_unselected_setting_unicode_separators_not_records(self):
        row = parse('build\tPRIVATE=\v\x85\u2028\u2029PRIVATE\nbuild\tGOOS=linux\n'.encode())
        self.assertEqual(row['parser_status'], 'metadata_present')
        self.assertEqual(row['settings']['GOOS']['value'], 'linux')
        self.assertNotIn('PRIVATE', json.dumps(row))

    def test_line_limit_is_bytes_including_lf(self):
        text = b'build\tk=' + b'x' * (4096 - len(b'build\tk=\n')) + b'\n'
        self.assertEqual(len(text), 4096)
        self.assertEqual(parse(text)['parser_status'], 'metadata_present')
        self.assertEqual(parse(text[:-1] + b'x\n')['parser_status'], 'parser_cap')
