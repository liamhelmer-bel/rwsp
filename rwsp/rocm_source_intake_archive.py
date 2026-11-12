"""Bounded inert gzip/tar inspection. No extraction, links followed, or code import."""
import hashlib
import re
import zlib

from . import rocm_source_intake_contract as c
from .rocm_image_tar import export_header, export_path
from .rocm_prepare_provenance import check
from .targets import strict_json


class GzipReader:
    def __init__(self, stream, deadline):
        self.stream, self.deadline = stream, deadline
        self.decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        self.pending = b''
        self.total = self.compressed = 0
        self.digest = hashlib.sha256()
        self.finished = False

    def read(self, count):
        if type(count) is not int or not 0 < count <= c.CHUNK:
            raise ValueError('ARCHIVE_READ_CAP')
        while not self.finished:
            check(self.deadline)
            if not self.pending:
                self.pending = self.stream.read(min(c.CHUNK, 128 * 1024**2 - self.compressed + 1))
                self.compressed += len(self.pending)
                self.digest.update(self.pending)
                if self.compressed > 128 * 1024**2 or not self.pending:
                    raise ValueError('GZIP_TRUNCATED_OR_CAP')
            block = self.decoder.decompress(self.pending, count)
            self.pending = self.decoder.unconsumed_tail
            self.total += len(block)
            if self.total > c.DECODED_BYTES:
                raise ValueError('DECODED_CAP')
            if self.decoder.eof:
                if self.decoder.unused_data or self.stream.read(1):
                    raise ValueError('GZIP_TRAILING')
                self.finished = True
            if block or self.finished:
                return block
        return b''

    def take(self, count):
        value = bytearray()
        while len(value) < count:
            block = self.read(min(c.CHUNK, count - len(value)))
            if not block:
                raise ValueError('TAR_TRUNCATED')
            value.extend(block)
        return bytes(value)


def _pax(data):
    # Exactly one bounded Git archive global comment; no path/size interpretation.
    if len(data) > 4096 or not re.fullmatch(rb'[1-9][0-9]{0,3} comment=[0-9a-f]{40}\n', data):
        raise ValueError('PAX_GRAMMAR')
    size, body = data.split(b' ', 1)
    if int(size) != len(data) or body != b'comment=' + c.REVISION.encode() + b'\n':
        raise ValueError('PAX_REVISION')


def _body(reader, size):
    left = size
    while left:
        block = reader.take(min(c.CHUNK, left))
        left -= len(block)
    if any(reader.take((-size) % 512)):
        raise ValueError('TAR_PADDING')


def inspect_archive(stream, deadline):
    reader = GzipReader(stream, deadline)
    seen = set()
    total = entries = links = files = directories = 0
    pax_seen = False
    root = 'podman-' + c.REVISION
    while True:
        row = reader.take(512)
        if not any(row):
            if any(reader.take(512)):
                raise ValueError('TAR_END')
            tail = 0
            while True:
                block = reader.read(c.CHUNK)
                if not block:
                    break
                tail += len(block)
                if any(block) or tail > 10240:
                    raise ValueError('TAR_TRAILING')
            if (reader.total % 512 or not entries or root not in seen):
                raise ValueError('TAR_ROOT_OR_ALIGNMENT')
            return {'entries': entries, 'files': files, 'directories': directories,
                    'links': links, 'logical_bytes': total, 'decoded_bytes': reader.total,
                    'compressed_bytes': reader.compressed, 'compressed_sha256': reader.digest.hexdigest(),
                    'leading_pax_comment': pax_seen, 'git_tree_verified': False}
        header = export_header(row)
        if header['kind'] == b'g':
            if entries or pax_seen or header['path'] != 'pax_global_header' or header['size'] > 4096:
                raise ValueError('PAX_POSITION')
            payload = reader.take(header['size'])
            _pax(payload)
            if any(reader.take((-len(payload)) % 512)):
                raise ValueError('PAX_PADDING')
            pax_seen = True
            continue
        entries += 1
        if entries + int(pax_seen) > c.ENTRIES:
            raise ValueError('TAR_ENTRY_CAP')
        kind, size = header['kind'], header['size']
        if kind not in (b'0', b'\0', b'5', b'1', b'2'):
            raise ValueError('TAR_KIND')
        path = export_path(header['path'], kind == b'5')
        if path in seen or (path != root and not path.startswith(root + '/')):
            raise ValueError('TAR_PATH_OR_DUPLICATE')
        if path == root and (entries != 1 or kind != b'5'):
            raise ValueError('TAR_ROOT')
        seen.add(path)
        total += size
        if size > c.MEMBER_BYTES or total > c.LOGICAL_BYTES:
            raise ValueError('TAR_LOGICAL_CAP')
        if kind in (b'1', b'2'):
            export_path(header['link'])  # inert, never resolved or followed
            links += 1
        elif header['link']:
            raise ValueError('TAR_UNEXPECTED_LINK')
        if kind in (b'5', b'1', b'2') and size:
            raise ValueError('TAR_NONFILE_DATA')
        files += int(kind in (b'0', b'\0'))
        directories += int(kind == b'5')
        _body(reader, size)


def commit_metadata(data, deadline):
    if len(data) > 1024**2:
        raise ValueError('JSON_BYTES')
    # json.loads(bytes) auto-detects UTF16/32. The lexical guard below is
    # deliberately UTF8-only, so the parser must receive that same decoded text.
    text = data.decode('utf-8', errors='strict')
    if '\x00' in text or text.startswith('\ufeff'):
        raise ValueError('JSON_ENCODING')
    # Refuse excessive nesting before handing any input to the recursive decoder.
    depth = 0
    string = escaped = False
    for byte in data:
        if string:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                string = False
        elif byte == 34:
            string = True
        elif byte in (91, 123):
            depth += 1
            if depth > 32:
                raise ValueError('JSON_DEPTH')
        elif byte in (93, 125):
            depth -= 1
    value = strict_json(text)
    pending, nodes, fields = [value], 0, 0
    while pending:
        check(deadline)
        item = pending.pop()
        nodes += 1
        if nodes > 50000:
            raise ValueError('JSON_NODES')
        if isinstance(item, dict):
            fields += len(item)
            if fields > 10000:
                raise ValueError('JSON_FIELDS')
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    if not isinstance(value, dict) or value.get('sha') != c.REVISION:
        raise ValueError('COMMIT_REVISION')
    commit = value.get('commit')
    tree = commit.get('tree') if isinstance(commit, dict) else None
    sha = tree.get('sha') if isinstance(tree, dict) else None
    if not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{40}', sha):
        raise ValueError('COMMIT_TREE')
    return {'commit_sha': c.REVISION, 'tree_sha': sha, 'git_tree_verified': False,
            'binary_provenance_verified': False}
