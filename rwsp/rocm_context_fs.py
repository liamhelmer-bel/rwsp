"""Descriptor-relative runtime inventory and independent streamed copies."""
from contextlib import contextmanager
import hashlib
import os
import posixpath
import stat
import time

from . import rocm_context_omission as omission
from . import rocm_closure_diagnostic as diagnostic

_CHUNK = 1024 * 1024
_MAX_FILE = 3 * 1024**3
_MAX_TOTAL = 32 * 1024**3
_MAX_ENTRIES = 100000
_MAX_PATH = 512
_MAX_MANIFEST = 32 * 1024**2
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class Budget:
    def __init__(self, deadline):
        self.deadline = deadline
        self.entries = 0
        self.total = 0

    def check(self):
        if time.monotonic() >= self.deadline:
            raise diagnostic.tag(TimeoutError('runtime preparation deadline'), 'deadline')

    def omitted_entry(self):
        self.check()
        self.entries += 1
        if self.entries > _MAX_ENTRIES:
            raise ValueError('runtime inventory budget exceeded')

    def entry(self, path, size=0):
        self.check()
        relative(path)
        self.entries += 1
        self.total += size
        if size > _MAX_FILE or self.entries > _MAX_ENTRIES or self.total > _MAX_TOTAL:
            raise diagnostic.tag(ValueError('runtime inventory budget exceeded'), 'inventory_budget')


def relative(path):
    try:
        if not isinstance(path, str) or len(path.encode('utf-8')) > _MAX_PATH or not path:
            raise diagnostic.tag(ValueError('invalid runtime relative path'), 'path_shape')
    except UnicodeError as error:
        diagnostic.tag(error, 'path_encoding')
        raise
    if path.startswith('/') or any(p in ('', '.', '..') for p in path.split('/')) or '\\' in path or '\x00' in path:
        raise diagnostic.tag(ValueError('invalid runtime relative path'), 'path_shape')
    if any(p in ('.env', 'id_rsa', 'id_ed25519', '.containerignore') or p.endswith(('.key', '.pem')) for p in path.split('/')):
        raise diagnostic.tag(ValueError('unexpected secret-like or ignored runtime input'), 'path_name_policy')
    return path


def _directory(st):
    if not stat.S_ISDIR(st.st_mode) or st.st_uid not in (0, os.geteuid()) or st.st_mode & 0o022:
        raise diagnostic.tag(ValueError('unsafe runtime directory ownership or mode'), 'directory_policy')


def identity(st):
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_uid, stat.S_IMODE(st.st_mode), st.st_nlink]


@contextmanager
def open_absolute(path, budget=None):
    """Open every absolute directory component without following links."""
    value = omission.guard(path)
    if not value.startswith('/') or posixpath.normpath(value) != value:
        raise diagnostic.tag(ValueError('noncanonical absolute directory'), 'directory_canonical')
    fd = os.open('/', _DIRECTORY)
    try:
        if budget:
            budget.check()
        _directory(os.fstat(fd))
        for part in value.split('/')[1:]:
            if not part:
                continue
            if budget:
                budget.check()
            omission.check_identity(os.stat(part, dir_fd=fd, follow_symlinks=False))
            child = os.open(part, _DIRECTORY, dir_fd=fd)
            try:
                omission.check_identity(os.fstat(child))
                _directory(os.fstat(child))
            except BaseException:
                os.close(child)
                raise
            os.close(fd)
            fd = child
        omission.register(fd, value)
        yield fd
    finally:
        omission.unregister(fd)
        os.close(fd)


@contextmanager
def parent_fd(root_fd, path, create=False, budget=None):
    absolute = omission.descriptor_path(root_fd, path)
    parts = relative(path).split('/')
    fd = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            if budget:
                budget.check()
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            omission.check_identity(os.stat(part, dir_fd=fd, follow_symlinks=False))
            child = os.open(part, _DIRECTORY, dir_fd=fd)
            try:
                omission.check_identity(os.fstat(child))
                _directory(os.fstat(child))
            except BaseException:
                os.close(child)
                raise
            os.close(fd)
            fd = child
        if absolute is not None:
            omission.register(fd, posixpath.dirname(absolute))
        yield fd, parts[-1]
    finally:
        omission.unregister(fd)
        os.close(fd)


@contextmanager
def regular_fd(root_fd, path, budget=None):
    with parent_fd(root_fd, path, budget=budget) as (directory, name):
        if budget:
            budget.check()
        omission.check_identity(os.stat(name, dir_fd=directory, follow_symlinks=False))
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=directory)
        try:
            st = os.fstat(fd)
            omission.check_identity(st)
            if not stat.S_ISREG(st.st_mode) or st.st_uid not in (0, os.geteuid()):
                raise diagnostic.tag(ValueError('unsafe runtime file'), 'file_policy')
            absolute = omission.descriptor_path(root_fd, path)
            if absolute is not None:
                omission.register(fd, absolute)
            yield fd
        finally:
            omission.unregister(fd)
            os.close(fd)


def _names(fd, budget):
    names = []
    with os.scandir(fd) as entries:
        for item in entries:
            budget.check()
            if len(names) >= _MAX_ENTRIES:
                raise ValueError('directory entry budget exceeded')
            names.append(item.name)
    return sorted(names)


def _source_names(fd, prefix, budget):
    """Prune exact stat-pinned omissions before ordinary name admission."""
    for name in _names(fd, budget):
        path = name if not prefix else prefix + '/' + name
        if not omission.prune(fd, name, path, budget):
            omission.descriptor_path(fd, name)
            yield name, path


def _walk(fd, prefix, records, budget):
    for name, path in _source_names(fd, prefix, budget):
        relative(path)
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        omission.check_identity(st)
        size = st.st_size if stat.S_ISREG(st.st_mode) else 0
        budget.entry(path, size)
        row = {'identity': identity(st)}
        if stat.S_ISLNK(st.st_mode):
            row.update(kind='link', target=os.readlink(name, dir_fd=fd))
            if len(row['target'].encode()) > _MAX_PATH:
                raise ValueError('oversized runtime link')
        elif stat.S_ISDIR(st.st_mode):
            _directory(st)
            row['kind'] = 'directory'
            child = os.open(name, _DIRECTORY, dir_fd=fd)
            try:
                omission.check_identity(os.fstat(child))
                if identity(os.fstat(child)) != row['identity']:
                    raise ValueError('runtime directory changed before traversal')
                omission.register_child(fd, child, name)
                _walk(child, path, records, budget)
                if identity(os.fstat(child)) != row['identity']:
                    raise ValueError('runtime directory changed during traversal')
            finally:
                omission.unregister(child)
                os.close(child)
        elif stat.S_ISREG(st.st_mode) and st.st_uid in (0, os.geteuid()):
            row['kind'] = 'file'
        else:
            raise ValueError('special or foreign-owned runtime input')
        omission.guard_entry(omission.descriptor_path(fd) or '/', name, row)
        records[path] = row


def inventory(path, budget):
    with open_absolute(path, budget) as fd:
        root_identity = identity(os.fstat(fd))
        records = {}
        with omission.source_pass(omission.descriptor_path(fd) or str(path)):
            _walk(fd, '', records, budget)
        if identity(os.fstat(fd)) != root_identity:
            raise ValueError('runtime root changed during inventory')
        return {'root_identity': root_identity, 'entries': dict(sorted(records.items()))}


def _resolve_components(path, entries, root, seen):
    """Resolve using inventoried strings only; never follow an OS symlink."""
    omission.guard(path)
    if path == root:
        return path
    if not path.startswith(root + '/'):
        return path
    pieces = path[len(root) + 1:].split('/')
    for index in range(len(pieces)):
        key = '/'.join(pieces[:index + 1])
        row = entries.get(key)
        if row is None:
            raise diagnostic.tag(ValueError('runtime link target missing from inventory'), 'link_missing')
        if row['kind'] != 'link':
            if index + 1 < len(pieces) and row['kind'] != 'directory':
                raise diagnostic.tag(ValueError('runtime link traverses non-directory'), 'link_traversal')
            continue
        if key in seen or len(seen) >= 128:
            raise diagnostic.tag(ValueError('runtime symlink cycle'), 'link_cycle')
        seen.add(key)
        target = row['target']
        target = target if target.startswith('/') else posixpath.join(root, posixpath.dirname(key), target)
        target = posixpath.normpath(posixpath.join(target, *pieces[index + 1:]))
        return _resolve_components(target, entries, root, seen)
    return path


def resolve_link(root, path, entries):
    omission.guard(posixpath.join(root, path))
    relative(path)
    return _resolve_components(posixpath.join(root, path), entries, root, set())


def validate_links(root, inv, cross_aliases):
    for path, row in inv['entries'].items():
        if row['kind'] != 'link':
            continue
        target = resolve_link(root, path, inv['entries'])
        if target == root or target.startswith(root + '/'):
            continue
        if (root, path) not in cross_aliases or row['target'] != cross_aliases[(root, path)]['literal']:
            raise ValueError('runtime symlink escapes selected root')
        if target != cross_aliases[(root, path)]['resolved_alias']:
            raise ValueError('runtime interpreter alias target mismatch')


def hash_fd(fd, budget):
    omission.descriptor_path(fd)
    omission.check_identity(os.fstat(fd))
    before = identity(os.fstat(fd))
    size, digest = 0, hashlib.sha256()
    while True:
        budget.check()
        block = os.read(fd, _CHUNK)
        if not block:
            break
        size += len(block)
        if size > _MAX_FILE:
            raise ValueError('runtime file grew beyond budget')
        digest.update(block)
    if size != before[2] or identity(os.fstat(fd)) != before:
        raise ValueError('runtime file changed while hashing')
    return digest.hexdigest()


def copy_file(source_fd, path, row, destination_fd, budget):
    with regular_fd(source_fd, path, budget) as src:
        if identity(os.fstat(src)) != row['identity']:
            raise ValueError('runtime input changed before copy')
        with parent_fd(destination_fd, path, create=True, budget=budget) as (directory, name):
            dst = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=directory)
            try:
                digest, size = hashlib.sha256(), 0
                while True:
                    budget.check()
                    block = os.read(src, _CHUNK)
                    if not block:
                        break
                    size += len(block)
                    if size > row['identity'][2] or size > _MAX_FILE:
                        raise ValueError('runtime input grew during copy')
                    digest.update(block)
                    view = memoryview(block)
                    while view:
                        budget.check()
                        written = os.write(dst, view)
                        if not written:
                            raise OSError('short runtime write')
                        view = view[written:]
                if size != row['identity'][2] or identity(os.fstat(src)) != row['identity']:
                    raise ValueError('runtime input changed during copy')
                mode = row['identity'][6] & 0o555
                os.fchmod(dst, mode)
                budget.check()
                os.fsync(dst)
                if os.fstat(dst).st_nlink != 1 or os.fstat(dst).st_ino == row['identity'][1] and os.fstat(dst).st_dev == row['identity'][0]:
                    raise ValueError('runtime output is not independent storage')
                return {'kind': 'file', 'mode': mode, 'source_mode': row['identity'][6], 'size_bytes': size, 'sha256': digest.hexdigest(), 'source_identity': row['identity']}
            finally:
                os.close(dst)


def copy_tree(source, inv, destination, budget):
    result = {}
    with open_absolute(source, budget) as src, open_absolute(destination, budget) as dst:
        if identity(os.fstat(src)) != inv['root_identity']:
            raise ValueError('runtime root changed before copy')
        for path, row in inv['entries'].items():
            budget.check()
            omission.guard_entry(source, path, row)
            if row['kind'] == 'file':
                result[path] = copy_file(src, path, row, dst, budget)
                continue
            with parent_fd(dst, path, create=True, budget=budget) as (directory, name):
                if row['kind'] == 'link':
                    with parent_fd(src, path, budget=budget) as (sd, sn):
                        if identity(os.stat(sn, dir_fd=sd, follow_symlinks=False)) != row['identity'] or os.readlink(sn, dir_fd=sd) != row['target']:
                            raise ValueError('runtime link changed before copy')
                    os.symlink(row['target'], name, dir_fd=directory)
                    result[path] = {'kind': 'link', 'target': row['target'], 'source_mode': row['identity'][6], 'source_identity': row['identity']}
                else:
                    try:
                        os.mkdir(name, 0o700, dir_fd=directory)
                    except FileExistsError:
                        pass
                    child = os.open(name, _DIRECTORY, dir_fd=directory)
                    try:
                        _directory(os.fstat(child))
                    finally:
                        os.close(child)
                    result[path] = {'kind': 'directory', 'mode': 0o555, 'source_mode': row['identity'][6], 'source_identity': row['identity']}
        for path, row in reversed(list(result.items())):
            if row['kind'] == 'directory':
                with parent_fd(dst, path, budget=budget) as (directory, name):
                    child = os.open(name, _DIRECTORY, dir_fd=directory)
                    try:
                        os.fchmod(child, 0o555)
                        budget.check()
                        os.fsync(child)
                    finally:
                        os.close(child)
    return result


def verify_tree(root, expected, budget):
    """Check exact names/types/modes/links and rehash all independent output bytes."""
    actual = inventory(root, Budget(budget.deadline))
    if set(actual['entries']) != set(expected):
        raise ValueError('runtime output path set changed')
    with open_absolute(root, budget) as fd:
        for path, row in expected.items():
            budget.check()
            found = actual['entries'][path]
            if row['kind'] != found['kind']:
                raise ValueError('runtime output type changed')
            if row['kind'] == 'link':
                if found['target'] != row['target']:
                    raise ValueError('runtime output link changed')
            elif row['kind'] == 'directory':
                if found['identity'][6] != row['mode']:
                    raise ValueError('runtime output directory mode changed')
            else:
                if found['identity'][6] != row['mode'] or found['identity'][7] != 1 or found['identity'][2] != row['size_bytes']:
                    raise ValueError('runtime output file metadata changed')
                with regular_fd(fd, path, budget) as file_fd:
                    if hash_fd(file_fd, budget) != row['sha256']:
                        raise ValueError('runtime output bytes changed')
    if inventory(root, Budget(budget.deadline)) != actual:
        raise ValueError('runtime output changed during final verification')
