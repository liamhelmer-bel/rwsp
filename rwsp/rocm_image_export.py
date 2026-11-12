"""Data-only final-filesystem tar inspection; no extraction or host path access."""
import hashlib
import re

from .rocm_image_plan import _PROTECTED
from .rocm_image_tar import ExportReader, export_header, export_path, tar_text, _MAX_FILE, _MAX_NAME
from .targets import canonical_json

_MAX_MEMBERS = 500000
_MAX_EXTENSION = 65536
_MAX_EXTENSIONS_TOTAL = 64 * 1024**2
_MAX_PAX_RECORDS = 64
_MAX_PAX_TOTAL = 1000000
_MAX_PAX_RECORD = 16384
_MAX_METADATA = 16 * 1024**2
_FIELDS = {'path', 'linkpath', 'size', 'uid', 'gid', 'mtime', 'atime', 'ctime', 'uname', 'gname'}


def _pax_record(payload, position):
    separator = payload.find(b' ', position, position + 12)
    prefix = payload[position:separator] if separator >= 0 else b''
    if not re.fullmatch(b'[1-9][0-9]{0,8}', prefix):
        raise ValueError('invalid PAX record length')
    count = int(prefix)
    end = position + count
    if not 1 <= count <= _MAX_PAX_RECORD or end > len(payload) or payload[end - 1:end] != b'\n':
        raise ValueError('PAX record length or termination mismatch')
    raw = payload[separator + 1:end - 1]
    if b'=' not in raw or b'\0' in raw:
        raise ValueError('invalid PAX key/value')
    key, value = (part.decode('utf-8', 'strict') for part in raw.split(b'=', 1))
    if key.startswith('GNU.sparse.') or not (key in _FIELDS or key.startswith('SCHILY.xattr.')):
        raise ValueError('unsupported or sparse PAX metadata')
    if not key or not value:
        raise ValueError('PAX key deletion/empty values are unsupported')
    return key, value, end


def _pax_payload(payload):
    records = {}
    position = 0
    while position < len(payload):
        key, value, position = _pax_record(payload, position)
        if key in records or len(records) >= _MAX_PAX_RECORDS:
            raise ValueError('duplicate PAX key or record budget exceeded')
        records[key] = value
    return records


def _pax_number(value, ceiling):
    if not re.fullmatch(r'[0-9]{1,20}', value) or int(value) > ceiling:
        raise ValueError('invalid or oversized PAX number')
    return int(value)


def _effective_header(header, overrides):
    result = dict(header)
    for key, value in overrides.items():
        if key in ('path', 'linkpath'):
            result['path' if key == 'path' else 'link'] = value
        elif key in ('size', 'uid', 'gid'):
            result[key] = _pax_number(value, _MAX_FILE if key == 'size' else 2**32 - 1)
        elif key in ('mtime', 'atime', 'ctime') and not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value):
            raise ValueError('unsupported PAX timestamp')
    return result


class _ExportInventory:
    def __init__(self, stream):
        if len(_PROTECTED) > 256:
            raise ValueError('fixed protected schema exceeds path budget')
        self.reader = ExportReader(stream)
        self.entries = {}
        self.retained = 2
        self.members = 0
        self.extension_bytes = 0
        self.pax_records = 0
        self.global_fields = {}
        self.local_fields = None
        self.long_fields = {}

    def extension(self, header):
        size = header['size']
        if size > _MAX_EXTENSION or self.extension_bytes + size > _MAX_EXTENSIONS_TOTAL:
            raise ValueError('extension payload budget exceeded')
        self.extension_bytes += size
        payload = self.reader.take(size)
        if any(self.reader.take((-size) % 512)):
            raise ValueError('nonzero extension padding')
        if header['kind'] in (b'L', b'K'):
            self.gnu_field(header['kind'], payload)
        else:
            self.pax_fields(header['kind'], payload)

    def gnu_field(self, kind, payload):
        field = 'path' if kind == b'L' else 'linkpath'
        if field in self.long_fields or not payload.endswith(b'\0') or len(payload) > _MAX_NAME + 1:
            raise ValueError('invalid GNU long name/link')
        value = tar_text(payload)
        if '\0' in value or len(value.encode()) + 1 != len(payload):
            raise ValueError('GNU name must have exactly one terminal NUL')
        self.long_fields[field] = value

    def pax_fields(self, kind, payload):
        values = _pax_payload(payload)
        self.pax_records += len(values)
        if self.pax_records > _MAX_PAX_TOTAL:
            raise ValueError('aggregate PAX record budget exceeded')
        if kind == b'x':
            if self.local_fields is not None:
                raise ValueError('stacked local PAX headers are unsupported')
            self.local_fields = values
            return
        if self.local_fields is not None or self.long_fields or set(values) & set(self.global_fields):
            raise ValueError('ambiguous global PAX lifetime or redefinition')
        self.global_fields.update(values)
        if len(canonical_json(self.global_fields)) > _MAX_EXTENSION:
            raise ValueError('live global PAX metadata exceeds cap')

    def member(self, header):
        fields = {**self.global_fields, **self.long_fields, **(self.local_fields or {})}
        header = _effective_header(header, fields)
        self.local_fields, self.long_fields = None, {}
        kind = header['kind']
        if kind not in (b'0', b'\0', b'5', b'1', b'2'):
            raise ValueError('unsupported export member type, including sparse/special')
        directory = kind == b'5'
        name = export_path(header['path'], directory)
        if name in self.entries or header['mode'] > 0o7777:
            raise ValueError('duplicate effective path or unsupported mode')
        record = self.member_record(header, name)
        self.retained += len(canonical_json(name)) + len(canonical_json(record)) + 2
        if self.retained > _MAX_METADATA:
            raise ValueError('retained lexical metadata exceeds budget')
        self.entries[name] = record

    def member_record(self, header, name):
        kind, link = header['kind'], header['link']
        _check_link_field(kind, link)
        record = {'type': {b'0': 'file', b'\0': 'file', b'5': 'directory', b'1': 'hardlink', b'2': 'symlink'}[kind],
                  'mode': header['mode'], 'uid': header['uid'], 'gid': header['gid']}
        if kind in (b'0', b'\0'):
            digest = hashlib.sha256() if name in _PROTECTED else None
            self.reader.body(header['size'], digest)
            record.update(size_bytes=header['size'], sha256=digest.hexdigest() if digest is not None else None)
        else:
            if header['size'] != 0:
                raise ValueError('non-file export member has body')
            if kind in (b'1', b'2'):
                record['target'] = export_path(link) if kind == b'1' else link
        return record

    def finish(self):
        if self.local_fields is not None or self.long_fields:
            raise ValueError('dangling export extension')
        _validate_links(self.entries)
        result = {'entries': self.entries, 'stream_bytes': self.reader.total,
                'members': self.members, 'extension_bytes': self.extension_bytes,
                  'pax_records': self.pax_records, 'extracted': False}
        if len(canonical_json(result)) > _MAX_METADATA:
            raise ValueError('resolved export metadata exceeds budget')
        return result


def _check_link_field(kind, link):
    if kind in (b'0', b'\0', b'5') and link:
        raise ValueError('non-link member has a link target')
    if kind in (b'1', b'2') and not link:
        raise ValueError('empty export link target')
    if len(link.encode()) > _MAX_NAME or '\0' in link:
        raise ValueError('export link target exceeds bound')


def _resolve_hardlink(name, entries, resolved):
    seen = set()
    current = name
    while current not in resolved and current in entries and entries[current]['type'] == 'hardlink':
        if current in seen:
            raise ValueError('hardlink cycle')
        seen.add(current)
        current = entries[current]['target']
    if current in resolved:
        row = resolved[current]
    elif current in entries and entries[current]['type'] == 'file':
        row = entries[current]
    else:
        raise ValueError('missing or nonregular hardlink target')
    for visited in seen:
        resolved[visited] = row
    if name in _PROTECTED and row['sha256'] is None:
        raise ValueError('protected hardlink target was not in fixed hash schema')
    return row


def _validate_links(entries):
    resolved = {}
    for name, record in entries.items():
        parts = name.split('/')
        for count in range(1, len(parts)):
            ancestor = '/'.join(parts[:count])
            if ancestor in entries and entries[ancestor]['type'] != 'directory':
                raise ValueError('export entry traverses non-directory ancestor')
        if record['type'] == 'hardlink':
            target = _resolve_hardlink(name, entries, resolved)
            if (record['mode'], record['uid'], record['gid']) != (target['mode'], target['uid'], target['gid']):
                raise ValueError('hardlink inode metadata disagrees')
            if name in _PROTECTED:
                record.update(sha256=target['sha256'], size_bytes=target['size_bytes'])


def parse_filesystem_export(stream):
    """Consume a bounded binary stream, returning metadata, never extracted bytes.

    Local PAX overrides GNU long fields, which override global PAX and raw fields.
    Unknown PAX keys, sparse encodings, global redefinitions and special files refuse.
    Reads are bounded but cooperative: a caller must supervise blocking read calls.
    """
    inventory = _ExportInventory(stream)
    while True:
        row = inventory.reader.take(512)
        if not any(row):
            inventory.reader.end()
            return inventory.finish()
        inventory.members += 1
        if inventory.members > _MAX_MEMBERS:
            raise ValueError('export member count exceeds budget')
        header = export_header(row)
        if header['kind'] in (b'x', b'g', b'L', b'K'):
            inventory.extension(header)
        else:
            inventory.member(header)
