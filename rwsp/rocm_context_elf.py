"""Bounded static ELF64 inspection; no loader, subprocess or GPU imports."""
import os
import re
import struct

_MAX_TABLE = 8 * 1024 * 1024
_MAX_ITEMS = 65536
_MAX_VERSIONS = 4096


def _read(fd, offset, size, length, check):
    check()
    if offset < 0 or size < 0 or size > _MAX_TABLE or offset + size > length:
        raise ValueError('ELF range outside bounded file')
    value = os.pread(fd, size, offset)
    if len(value) != size:
        raise ValueError('short ELF read')
    return value


def _cstring(table, offset):
    if offset < 0 or offset >= len(table):
        raise ValueError('ELF string offset out of bounds')
    end = table.find(b'\0', offset)
    if end < 0 or end - offset > 4096:
        raise ValueError('unterminated or oversized ELF string')
    return table[offset:end].decode('utf-8', errors='strict')


def _segments(fd, header, length, check):
    offset, entry_size, count = header[5], header[9], header[10]
    if count > _MAX_ITEMS or (count and entry_size != 56):
        raise ValueError('unsupported ELF program table')
    raw = _read(fd, offset, entry_size * count, length, check)
    return [struct.unpack_from('<IIQQQQQQ', raw, i * entry_size) for i in range(count)]


def _address(segments, address, size):
    matches = [s[2] + address - s[3] for s in segments
               if s[0] == 1 and s[3] <= address and address + size <= s[3] + s[5]]
    if len(matches) != 1:
        raise ValueError('ambiguous or unmapped ELF virtual address')
    return matches[0]


def _dynamic(fd, segments, length, check):
    tables = [s for s in segments if s[0] == 2]
    if len(tables) > 1:
        raise ValueError('multiple ELF dynamic tables')
    if not tables:
        return {}
    segment = tables[0]
    if segment[5] % 16 or segment[5] // 16 > _MAX_ITEMS:
        raise ValueError('misaligned ELF dynamic table')
    raw = _read(fd, segment[2], segment[5], length, check)
    result = {}
    for offset in range(0, len(raw), 16):
        tag, value = struct.unpack_from('<qQ', raw, offset)
        if tag == 0:
            return result
        result.setdefault(tag, []).append(value)
    raise ValueError('ELF dynamic table lacks terminator')


def _single(dynamic, tag, default=None):
    values = dynamic.get(tag, [])
    if len(values) > 1:
        raise ValueError('duplicate singleton ELF dynamic tag')
    return values[0] if values else default


def _versions(fd, dynamic, segments, strings, length, check):
    address = _single(dynamic, 0x6ffffffe)
    count = _single(dynamic, 0x6fffffff, 0)
    if count > _MAX_VERSIONS or bool(address) != bool(count):
        raise ValueError('invalid ELF version requirements')
    names, seen = set(), set()
    for index in range(count):
        if address in seen:
            raise ValueError('ELF version cycle')
        seen.add(address)
        pos = _address(segments, address, 16)
        version, aux_count, library, aux, next_entry = struct.unpack('<HHIII', _read(fd, pos, 16, length, check))
        if version != 1 or aux_count > _MAX_VERSIONS:
            raise ValueError('unsupported ELF version entry')
        _cstring(strings, library)
        aux_address, aux_seen = address + aux, set()
        for j in range(aux_count):
            if aux_address in aux_seen or len(names) >= _MAX_VERSIONS:
                raise ValueError('ELF version auxiliary cycle or budget')
            aux_seen.add(aux_address)
            pos = _address(segments, aux_address, 16)
            _, _, _, name, following = struct.unpack('<IHHII', _read(fd, pos, 16, length, check))
            names.add(_cstring(strings, name))
            if (j + 1 < aux_count) != bool(following):
                raise ValueError('inconsistent ELF auxiliary chain')
            aux_address += following
        if (index + 1 < count) != bool(next_entry):
            raise ValueError('inconsistent ELF version chain')
        address += next_entry
    return names


def _highest(names, prefix):
    versions = [n for n in names if re.fullmatch(re.escape(prefix) + r'\d+(?:\.\d+)*', n)]
    return max(versions, key=lambda n: tuple(map(int, n[len(prefix):].split('.'))), default=None)


def inspect_elf(fd, check):
    """Return static requirements for every ELF; malformed/unsupported input refuses."""
    length = os.fstat(fd).st_size
    magic = os.pread(fd, 4, 0)
    check()
    if magic != b'\x7fELF':
        return None
    header = struct.unpack('<16sHHIQQQIHHHHHH', _read(fd, 0, 64, length, check))
    ident = header[0]
    if ident[4:7] != b'\x02\x01\x01' or header[2] not in (62, 224) or header[3] != 1 or header[8] != 64:
        raise ValueError('unsupported ELF class, endian, machine or header')
    if header[1] not in (1, 2, 3):
        raise ValueError('unsupported ELF type')
    segments = _segments(fd, header, length, check)
    dynamic = _dynamic(fd, segments, length, check)
    result = {'machine': header[2], 'needed': [], 'soname': None, 'rpath': [], 'runpath': [],
              'glibc_required': None, 'glibcxx_required': None, 'other_versions': [], 'interpreter': None}
    interpreters = [s for s in segments if s[0] == 3]
    if len(interpreters) > 1:
        raise ValueError('multiple ELF interpreters')
    if interpreters:
        s = interpreters[0]
        result['interpreter'] = _cstring(_read(fd, s[2], s[5], length, check), 0)
    if not dynamic:
        return result
    size, address = _single(dynamic, 10, 0), _single(dynamic, 5)
    if not size or address is None:
        raise ValueError('ELF dynamic string table missing')
    strings = _read(fd, _address(segments, address, size), size, length, check)
    result['needed'] = [_cstring(strings, value) for value in dynamic.get(1, [])]
    if len(result['needed']) != len(set(result['needed'])):
        raise ValueError('duplicate ELF dependency')
    for tag, key in ((14, 'soname'), (15, 'rpath'), (29, 'runpath')):
        value = _single(dynamic, tag)
        if value is not None:
            text = _cstring(strings, value)
            result[key] = text if tag == 14 else text.split(':')
    versions = _versions(fd, dynamic, segments, strings, length, check)
    result['glibc_required'] = _highest(versions, 'GLIBC_')
    result['glibcxx_required'] = _highest(versions, 'GLIBCXX_')
    result['other_versions'] = sorted(n for n in versions if not re.fullmatch(r'(?:GLIBC|GLIBCXX)_\d+(?:\.\d+)*', n))
    return result
