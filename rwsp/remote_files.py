"""Private descriptor-relative trees for transport; never follow incoming links."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import PurePosixPath
import stat

from .remote_wire import check_time
from .remote import validate_artifact_manifest
from .targets import canonical_json, strict_json

_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_REGULAR = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def relative_parts(name):
    if not isinstance(name, str) or not name:
        raise ValueError('unsafe descriptor relative path')
    path = PurePosixPath(name)
    if (len(name) > 200 or path.is_absolute() or
            str(path) != name or any(p in ('.', '..') for p in path.parts)):
        raise ValueError('unsafe descriptor relative path')
    return path.parts


def private_directory(fd):
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError('directory must be private and owned')


def open_root(path):
    path = PurePosixPath(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('expected absolute root')
    fd = os.open('/', _DIRECTORY)
    try:
        for part in path.parts[1:]:
            next_fd = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        private_directory(fd)
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def directory(root, parts, create=False):
    fd = os.dup(root)
    try:
        for part in parts:
            if not isinstance(part, str) or part in ('', '.', '..') or '/' in part:
                raise ValueError('unsafe directory component')
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            next_fd = os.open(part, _DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = next_fd
            private_directory(fd)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def regular(root, name, writable=False):
    parts = relative_parts(name)
    with directory(root, parts[:-1], create=writable) as parent:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC if writable else _REGULAR
        fd = os.open(parts[-1], flags, 0o600, dir_fd=parent)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid() or
                    stat.S_IMODE(info.st_mode) not in (0o400, 0o444, 0o600)):
                raise ValueError('unsafe regular file')
            yield fd
        finally:
            os.close(fd)


def identity(fd):
    info = os.fstat(fd)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_mode, info.st_nlink)


def readonly(fd):
    if os.fstat(fd).st_mode & 0o222:
        raise ValueError('file is not read-only')


def write_fd(fd, data, deadline):
    view = memoryview(data)
    while view:
        check_time(deadline)
        count = os.write(fd, view)
        if not count:
            raise ValueError('short filesystem write')
        view = view[count:]


def save_bytes(root, name, data, deadline):
    with regular(root, name, writable=True) as fd:
        write_fd(fd, data, deadline)
        os.fchmod(fd, 0o444)
        os.fsync(fd)


def receive_file(root, name, record, reader, deadline, size_field='size'):
    digest, remaining = hashlib.sha256(), record[size_field]
    with regular(root, name, writable=True) as fd:
        while remaining:
            check_time(deadline)
            data = reader.read(min(65536, remaining))
            digest.update(data)
            write_fd(fd, data, deadline)
            remaining -= len(data)
        if digest.hexdigest() != record['sha256']:
            raise ValueError('payload digest mismatch')
        os.fchmod(fd, 0o444)
        os.fsync(fd)


def stream_file(root, name, record, deadline, emit, size_field='size', require_readonly=True):
    check_time(deadline)
    with regular(root, name) as fd:
        if require_readonly:
            readonly(fd)
        before = identity(fd)
        if before[2] != record[size_field]:
            raise ValueError('payload size mismatch')
        remaining, digest = before[2], hashlib.sha256()
        while remaining:
            check_time(deadline)
            data = os.read(fd, min(65536, remaining))
            if not data:
                raise ValueError('file shrank')
            digest.update(data)
            emit(data)
            remaining -= len(data)
        if os.read(fd, 1) or identity(fd) != before or digest.hexdigest() != record['sha256']:
            raise ValueError('file changed or digest mismatch')
        check_time(deadline)


def read_bytes(root, name, limit, deadline):
    with regular(root, name) as fd:
        readonly(fd)
        before = identity(fd)
        if before[2] > limit:
            raise ValueError('file exceeds read budget')
        data = bytearray()
        while len(data) <= limit:
            check_time(deadline)
            chunk = os.read(fd, min(65536, limit + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
        if identity(fd) != before or len(data) != before[2]:
            raise ValueError('file changed during read')
        return bytes(data)


def exact_tree(root, expected, deadline):
    allowed_dirs = {str(p) for n in expected for p in PurePosixPath(n).parents if str(p) != '.'}
    seen = set()

    def visit(fd, prefix):
        check_time(deadline)
        private_directory(fd)
        with os.scandir(fd) as entries:
            for entry in entries:
                check_time(deadline)
                name = prefix + entry.name
                if name in allowed_dirs:
                    child = os.open(entry.name, _DIRECTORY, dir_fd=fd)
                    try:
                        visit(child, name + '/')
                    finally:
                        os.close(child)
                elif name in expected:
                    with regular(root, name) as file_fd:
                        readonly(file_fd)
                    seen.add(name)
                else:
                    raise ValueError('unexpected tree member')
    visit(root, '')
    if seen != set(expected):
        raise ValueError('tree file set mismatch')


def verify_artifact_tree(root, expected_manifest, deadline):
    """Reuse pure artifact rules with cooperative descriptor I/O deadlines.

    The caller owns a private collected tree. Checks surround bounded reads;
    they cannot interrupt a filesystem syscall blocked inside the kernel.
    """
    check_time(deadline)
    manifest_bytes = read_bytes(root, 'artifact-manifest.json', 65536, deadline)
    manifest = validate_artifact_manifest(strict_json(manifest_bytes))
    if (canonical_json(manifest) != manifest_bytes or
            manifest_bytes != canonical_json(expected_manifest)):
        raise ValueError('artifact manifest mismatch')
    expected = set(manifest['files']) | {'artifact-manifest.json'}
    exact_tree(root, expected, deadline)
    for name, record in manifest['files'].items():
        stream_file(root, name, record, deadline, lambda chunk: None, 'size_bytes')
    stream_file(root, 'artifact-manifest.json',
                {'size': len(manifest_bytes), 'sha256': hashlib.sha256(manifest_bytes).hexdigest()},
                deadline, lambda chunk: None)
    exact_tree(root, expected, deadline)
    check_time(deadline)
    return {'schema_version': 1, 'status': 'integrity_verified_only', 'manifest': manifest,
            'manifest_sha256': hashlib.sha256(manifest_bytes).hexdigest(),
            'total_bytes': sum(record['size_bytes'] for record in manifest['files'].values())}
