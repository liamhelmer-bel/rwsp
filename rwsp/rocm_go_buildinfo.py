"""Pure bounded build-info parser. Embedded claims are never authenticated provenance."""
import struct

from . import rocm_go_records as records

MAGIC = b'\xff Go buildinf:'
PREFIX = bytes.fromhex('3077af0c9274080241e1c107e6d618e6')
SUFFIX = bytes.fromhex('f932433186182072008242104116d8f2')
STATUSES = ('metadata_present', 'section_absent', 'unsupported_elf',
            'unsupported_encoding', 'unsupported_records', 'malformed', 'parser_cap')


class _Negative(Exception):
    pass


def _range(snapshot, offset, size):
    if offset < 0 or size < 0 or offset > len(snapshot) or size > len(snapshot) - offset:
        raise _Negative('malformed')
    return snapshot[offset:offset + size]


def _overlap(a, b):
    return a[0] < b[1] and b[0] < a[1]


def _section(snapshot, counts):
    if len(snapshot) < 64:
        raise _Negative('malformed')
    header = struct.unpack_from('<16sHHIQQQIHHHHHH', snapshot)
    ident, _, machine, version, _, phoff, shoff, _, ehsize, phsize, phnum, shsize, shnum, names = header
    if ident[:7] != b'\x7fELF\x02\x01\x01' or machine != 62 or version != 1 or ehsize != 64:
        raise _Negative('unsupported_elf')
    if shnum == 0:
        raise _Negative('section_absent' if shoff == 0 and names == 0 else 'unsupported_elf')
    if shsize != 64 or names == 0xffff or phnum == 0xffff:
        raise _Negative('unsupported_elf')
    if shnum > 4096:
        raise _Negative('parser_cap')
    if not 0 < names < shnum or shoff < 64:
        raise _Negative('malformed')
    _range(snapshot, shoff, shnum * 64)
    reserved = [(0, 64), (shoff, shoff + shnum * 64)]
    if phnum:
        if phsize != 56 or phoff < 64:
            raise _Negative('unsupported_elf')
        _range(snapshot, phoff, phnum * phsize)
        program = (phoff, phoff + phnum * phsize)
        if _overlap(program, reserved[1]):
            raise _Negative('malformed')
        reserved.append(program)
    sections = [struct.unpack_from('<IIQQQQIIQQ', snapshot, shoff + index * 64) for index in range(shnum)]
    if any(sections[0]):
        raise _Negative('unsupported_elf')
    counts['sections'] = shnum
    name_section = sections[names]
    if name_section[1] != 3:
        raise _Negative('malformed')
    if name_section[5] > 256 * 1024:
        raise _Negative('parser_cap')
    strings = _range(snapshot, name_section[4], name_section[5])
    if not strings or strings[0] != 0:
        raise _Negative('malformed')
    found = []
    occupied = list(reserved)
    for section in sections[1:]:
        name, kind, _, _, offset, size, _, _, _, _ = section
        if name >= len(strings):
            raise _Negative('malformed')
        end = name
        while end < len(strings) and strings[end] and end - name <= 128:
            end += 1
        if end - name > 128:
            raise _Negative('parser_cap')
        if end == len(strings):
            raise _Negative('malformed')
        selected = strings[name:end] == b'.go.buildinfo'
        if selected and size > 1024**2:
            raise _Negative('parser_cap')
        if kind != 8 and size:
            _range(snapshot, offset, size)
            span = (offset, offset + size)
            if any(_overlap(span, previous) for previous in occupied):
                raise _Negative('malformed')
            occupied.append(span)
        if selected:
            if kind == 8:
                raise _Negative('unsupported_encoding')
            if size > 1024**2:
                raise _Negative('parser_cap')
            if offset % 16:
                raise _Negative('malformed')
            found.append(_range(snapshot, offset, size))
    if len(found) > 1:
        raise _Negative('malformed')
    if not found:
        raise _Negative('section_absent')
    return found[0]


def _string(section, offset, cap):
    value = 0
    for index in range(10):
        if offset + index >= len(section):
            raise _Negative('malformed')
        byte = section[offset + index]
        if index == 9 and byte > 1:
            raise _Negative('malformed')
        value |= (byte & 127) << (7 * index)
        if byte < 128:
            if index and byte == 0:
                raise _Negative('malformed')
            if value > cap:
                raise _Negative('parser_cap')
            start = offset + index + 1
            return _range(section, start, value), start + value
    raise _Negative('malformed')


def parse_go_buildinfo(snapshot: memoryview, role: int):
    """No filesystem, callbacks or raw text output. Role is a closed target enum."""
    if type(snapshot) is not memoryview or snapshot.ndim != 1 or snapshot.format != 'B':
        raise TypeError('SNAPSHOT_TYPE')
    if type(role) is not int or role not in (0, 1):
        raise ValueError('ROLE')
    row = records.empty_row(role)
    try:
        section = _section(snapshot, row['counts'])
        if len(section) < 32 or section[:14] != MAGIC:
            raise _Negative('malformed')
        if section[14] != 8 or section[15] != 2:
            raise _Negative('unsupported_encoding')
        toolchain, end = _string(section, 32, 128)
        module, _ = _string(section, end, 512 * 1024)
        if len(module) < 32 or module[:16] != PREFIX or module[-16:] != SUFFIX:
            raise _Negative('unsupported_records')
        records.parse_records(bytes(module[16:-16]), bytes(toolchain), row)
        row['parser_status'] = 'metadata_present'
    except _Negative as error:
        row = records.negative_row(row, error.args[0])
    except records._RecordsNegative as error:
        row = records.negative_row(row, error.args[0])
    return row


def valid_row(row, role):
    """Closed recursive output schema including values; reject additional private keys."""
    return records.valid_row(row, role, STATUSES)
