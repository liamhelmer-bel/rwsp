"""Bounded tar primitives shared by the final-filesystem parser only."""
import re

_CHUNK = 1024 * 1024
_MAX_STREAM = 64 * 1024**3
_MAX_NAME = 4096
_MAX_FILE = 64 * 1024**3


class ExportReader:
    def __init__(self, stream):
        self.stream = stream
        self.total = 0

    def take(self, count):
        if not 0 <= count <= _CHUNK or self.total + count > _MAX_STREAM:
            raise ValueError('export stream byte budget exceeded')
        parts = bytearray()
        while len(parts) < count:
            block = self.stream.read(count - len(parts))
            if type(block) is not bytes or not block or len(block) > count - len(parts):
                raise ValueError('truncated or invalid export stream read')
            self.total += len(block)
            parts.extend(block)
        return bytes(parts)

    def body(self, size, digest=None):
        if not 0 <= size <= _MAX_FILE or self.total + size > _MAX_STREAM:
            raise ValueError('export member size exceeds byte budget')
        remaining = size
        while remaining:
            block = self.take(min(_CHUNK, remaining))
            if digest is not None:
                digest.update(block)
            remaining -= len(block)
        if any(self.take((-size) % 512)):
            raise ValueError('nonzero export data padding')

    def end(self):
        if any(self.take(512)):
            raise ValueError('tar requires two zero end blocks')
        # Do not request more than the cap plus one sentinel byte at EOF.
        while True:
            block = self.stream.read(min(_CHUNK, _MAX_STREAM - self.total + 1))
            if type(block) is not bytes or len(block) > min(_CHUNK, _MAX_STREAM - self.total + 1):
                raise ValueError('invalid export tail read')
            self.total += len(block)
            if self.total > _MAX_STREAM or any(block):
                raise ValueError('nonzero or oversized export tail')
            if not block:
                break
        if self.total % 512:
            raise ValueError('tar stream is not block-aligned')


def tar_text(raw):
    value, separator, tail = raw.partition(b'\0')
    if separator and any(tail):
        raise ValueError('nonzero tar string padding')
    try:
        return value.decode('utf-8', 'strict')
    except UnicodeError as error:
        raise ValueError('non-UTF8 tar field') from error


def tar_number(raw):
    if not re.fullmatch(b' *[0-7]+[\0 ]*', raw):
        raise ValueError('unsupported or malformed tar numeric encoding')
    return int(raw.strip(b'\0 '), 8)


def export_path(value, directory=False):
    if value.startswith('/') or len(value.encode('utf-8')) > _MAX_NAME or '\\' in value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError('unsafe export path size or encoding')
    # Standard tar's single leading ./ and trailing directory slash are explicit forms.
    if value.startswith('./'):
        value = value[2:]
    if directory and value.endswith('/'):
        value = value[:-1]
    parts = value.split('/')
    if len(parts) > 256:
        raise ValueError('unsupported export path depth')
    if value in ('', '.') and directory:
        return '.'
    if any(part in ('', '.', '..') or part.startswith('.wh.') for part in parts):
        raise ValueError('unsafe or whiteout export path')
    return value


def export_header(row):
    checksum = sum(row[:148]) + 8 * 32 + sum(row[156:])
    if tar_number(row[148:156]) != checksum:
        raise ValueError('invalid tar checksum or unsupported format')
    if row[257:265] == b'ustar\0' + b'00':
        if any(row[500:512]):
            raise ValueError('nonzero USTAR header padding')
        prefix = tar_text(row[345:500])
    elif row[257:265] == b'ustar  \0':
        # Old GNU uses this region for timestamps/sparse metadata, never a prefix.
        # Support only its empty extended region, including longname/link records.
        if any(row[345:512]):
            raise ValueError('unsupported GNU extended header metadata')
        prefix = ''
    else:
        raise ValueError('unsupported tar magic/version')
    tar_number(row[136:148])  # Reject unsupported numeric timestamp encodings too.
    name = tar_text(row[:100])
    return {'path': prefix + '/' + name if prefix else name,
            'link': tar_text(row[157:257]), 'kind': row[156:157],
            'mode': tar_number(row[100:108]), 'uid': tar_number(row[108:116]),
            'gid': tar_number(row[116:124]), 'size': tar_number(row[124:136])}
