"""Canonical two-symlink ustar bytes; this module never extracts an archive."""
_ALIASES = (('opt/rocm', 'rocm-7.2.4'),
            ('home/openclaw/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu',
             'cpython-3.11.15-linux-x86_64-gnu'))


def _alias_header(name, target):
    row = bytearray(512)
    row[:len(name)] = name.encode('ascii')
    row[100:108] = b'0000777\0'
    row[108:124] = b'0000000\0' * 2
    row[124:148] = b'00000000000\0' * 2
    row[148:156] = b'        '
    row[156:157] = b'2'
    row[157:157 + len(target)] = target.encode('ascii')
    row[257:265] = b'ustar\00000'
    row[329:345] = b'0000000\0' * 2
    row[148:156] = ('%06o\0 ' % sum(row)).encode('ascii')
    return bytes(row)


def alias_archive():
    """Construct the exact 10,240-byte proposed successor fixture."""
    return b''.join(_alias_header(name, target) for name, target in _ALIASES) + bytes(9216)


def validate_alias_archive(payload):
    """Independently validate every header field, checksum and zero tail."""
    if type(payload) is not bytes or len(payload) != 10240:
        raise ValueError('alias archive must be exactly 10240 uncompressed bytes')
    for index, (name, target) in enumerate(_ALIASES):
        row = payload[index * 512:(index + 1) * 512]
        checksum = sum(row[:148]) + 8 * 32 + sum(row[156:])
        if row[148:156] != ('%06o\0 ' % checksum).encode('ascii'):
            raise ValueError('alias checksum is not canonical')
        fields = ((0, 100, name.encode()), (100, 108, b'0000777\0'),
                  (108, 116, b'0000000\0'), (116, 124, b'0000000\0'),
                  (124, 136, b'00000000000\0'), (136, 148, b'00000000000\0'),
                  (156, 157, b'2'), (157, 257, target.encode()),
                  (257, 263, b'ustar\0'), (263, 265, b'00'),
                  (265, 297, b''), (297, 329, b''), (329, 337, b'0000000\0'),
                  (337, 345, b'0000000\0'), (345, 500, b''), (500, 512, b''))
        for start, end, value in fields:
            if row[start:end] != value.ljust(end - start, b'\0'):
                raise ValueError('forbidden or noncanonical alias header field')
    if any(payload[1024:]):
        raise ValueError('alias end blocks and record padding must be zero')
    return {'size_bytes': len(payload), 'symlinks': dict(_ALIASES), 'uid': 0, 'gid': 0}
