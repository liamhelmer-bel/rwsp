"""Private bounded descriptor traversal. Regular payloads and link targets are never opened."""
import base64
import os
import stat

from . import rocm_context_fs as fs
from . import rocm_input_contract as c
from .rocm_prepare_provenance import check
from .targets import canonical_json


def _reasons(path):
    """Preserve original first refusal separately from explanatory component matches."""
    first = None
    try:
        fs.relative(path)
    except UnicodeEncodeError:
        first = 'encoding'
    except ValueError as error:
        first = {'invalid runtime relative path': 'invalid_shape',
                 'unexpected secret-like or ignored runtime input': 'name_policy'}.get(str(error), 'unknown_policy_error')
    reasons = []
    for index, part in enumerate(path.split('/')):
        for rule in ('.env', 'id_rsa', 'id_ed25519', '.containerignore'):
            if part == rule:
                reasons.append({'component': index, 'rule': rule})
        for rule in ('.key', '.pem'):
            if part.endswith(rule):
                reasons.append({'component': index, 'rule': rule})
    return first, reasons


def _tuple(info):
    return [info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
            info.st_size, info.st_nlink, info.st_mtime_ns, info.st_ctime_ns]


def _encoded(text):
    return base64.b64encode(os.fsencode(text)).decode('ascii')


class _Stop(ValueError):
    pass


class _Inventory:
    def __init__(self, deadline):
        self.deadline = deadline
        self.entries = 0
        self.rows = []
        self.categories = {}
        self.row_bytes = 0
        self.gaps = 0
        self.roots = []

    def _check(self):
        check(self.deadline)

    def _row(self, label, path, categories, info=None, reasons=(), parent=None, name=None):
        self._check()
        row = {'root': label, 'categories': list(categories), 'stat': _tuple(info) if info else None,
               'reasons': list(reasons)}
        if parent is None:
            row['path_base64'] = _encoded(path)
        else:
            row.update(parent_base64=_encoded(parent), name_base64=_encoded(name))
        size = len(canonical_json(row)) + 1
        if len(self.rows) >= c.MAX_ROWS or self.row_bytes + size > c.REPORT_BYTES - 65536:
            raise _Stop('report_cap')
        self.rows.append(row)
        self.row_bytes += size
        for category in categories:
            self.categories[category] = self.categories.get(category, 0) + 1

    def _gap(self, label, path, category, info=None):
        self.gaps += 1
        self._row(label, path, [category], info)

    def _names(self, fd):
        names = []
        with os.scandir(fd) as entries:
            for entry in entries:
                self._check()
                self.entries += 1
                if self.entries > c.MAX_ENTRIES:
                    raise _Stop('entry_cap')
                names.append(entry.name)
        return sorted(names)

    def _entry(self, fd, label, prefix, name, depth):
        self._check()
        path = prefix + '/' + name if prefix else name
        if len(os.fsencode(path)) > c.MAX_PATH:
            self.gaps += 1
            self._row(label, '', ['oversized_path'], parent=prefix, name=name)
            return
        first, reasons = _reasons(path)
        categories = [first] if first else []
        if first == 'unknown_policy_error':
            self.gaps += 1
        if depth > c.MAX_DEPTH:
            self.gaps += 1
            self._row(label, path, categories + ['depth_cap'], reasons=reasons)
            return
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except OSError:
            self.gaps += 1
            self._row(label, path, categories + ['stat_error'], reasons=reasons)
            return
        directory = stat.S_ISDIR(info.st_mode)
        if directory and (info.st_uid not in (0, c.UID) or info.st_mode & 0o022):
            categories.append('unsafe_directory')
            self.gaps += 1
        elif stat.S_ISREG(info.st_mode) and info.st_uid not in (0, c.UID):
            categories.append('foreign_file_owner')
        elif not (directory or stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
            categories.append('special_file')
        if categories:
            self._row(label, path, categories, info, reasons)
        if directory and 'unsafe_directory' not in categories:
            self._descend(fd, name, label, path, depth, info)

    def _descend(self, fd, name, label, path, depth, info):
        child = None
        try:
            self._check()
            child = os.open(name, fs._DIRECTORY, dir_fd=fd)
            if _tuple(os.fstat(child)) != _tuple(info):
                self._gap(label, path, 'directory_changed', info)
                return
            self._walk(child, label, path, depth)
            if _tuple(os.fstat(child)) != _tuple(info):
                self._gap(label, path, 'directory_changed', info)
        except OSError:
            self._gap(label, path, 'directory_error', info)
        finally:
            if child is not None:
                os.close(child)

    def _walk(self, fd, label, prefix, depth):
        for name in self._names(fd):
            self._entry(fd, label, prefix, name, depth + 1)

    def run(self, roots):
        """Private seam for synthetic roots; production worker supplies only literal roots."""
        stop = None
        try:
            for path, label in roots:
                self._check()
                row = {'root': label, 'before': None, 'after': None}
                self.roots.append(row)
                try:
                    with fs.open_absolute(path, fs.Budget(self.deadline)) as fd:
                        row['before'] = _tuple(os.fstat(fd))
                        self._walk(fd, label, '', 0)
                        row['after'] = _tuple(os.fstat(fd))
                        if row['after'] != row['before']:
                            self._gap(label, '', 'root_changed')
                except (OSError, ValueError) as error:
                    if isinstance(error, _Stop):
                        raise
                    self._gap(label, '', 'root_error')
        except (_Stop, TimeoutError) as error:
            stop = str(error) if isinstance(error, _Stop) else 'wall_cap'
        result = {'status': 'complete' if stop is None and not self.gaps else 'incomplete',
                  'stop': stop, 'entries_encountered': self.entries, 'coverage_gaps': self.gaps,
                  'categories': self.categories, 'rows': self.rows, 'roots': self.roots,
                  'file_contents_read': False, 'link_targets_read': False, 'atomic_snapshot': False}
        if len(canonical_json(result)) > c.REPORT_BYTES:
            result.update(status='incomplete', stop='report_overhead_cap', omitted_rows=len(self.rows), rows=[])
            result['coverage_gaps'] += 1
        return result
