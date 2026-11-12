"""Inventory-backed static dependency accounting, never host loader execution."""
import os
import posixpath
import re
import stat

from . import rocm_context_fs as fs
from . import rocm_context_omission as omission
from . import rocm_closure_diagnostic as diagnostic
from .rocm_context_elf import inspect_elf

_SYSTEM = ('/usr/lib/x86_64-linux-gnu', '/usr/lib64')
_SYSTEM_ALIASES = {'/lib/x86_64-linux-gnu': '/usr/lib/x86_64-linux-gnu', '/lib64': '/usr/lib64'}
_CORE = re.compile(r'^(?:ld-linux[^/]*|lib(?:c|m|pthread|dl|rt)(?:\.so(?:\..*)?|-[0-9].*\.so))$')


def core(name):
    return bool(_CORE.fullmatch(posixpath.basename(name)))


def _canonical(path):
    for alias, target in _SYSTEM_ALIASES.items():
        if path == alias or path.startswith(alias + '/'):
            return target + path[len(alias):]
    return path


def _selected(path, inventories):
    return _selected_target(path, inventories, set())


def _selected_target(path, inventories, seen):
    path = omission.guard(path)
    if path in seen or len(seen) >= 128:
        raise diagnostic.tag(ValueError('runtime symlink cycle'), 'selected_link_cycle')
    seen.add(path)
    root = next((root for root in inventories if path.startswith(root + '/')), None)
    if root is None:
        return None
    return _selected_in_root(root, path, inventories, seen)


def _selected_in_root(root, path, inventories, seen):
    inv = inventories[root]
    relative = path[len(root) + 1:]
    try:
        resolved = fs.resolve_link(root, relative, inv['entries'])
    except ValueError as error:
        if str(error) == 'runtime link target missing from inventory':
            return None
        raise
    if resolved.startswith(root + '/'):
        row = inv['entries'].get(resolved[len(root) + 1:])
        return resolved if row and row['kind'] == 'file' else None
    if omission.current() is None:
        return None
    canonical = omission.guard(resolved)
    if not any(canonical.startswith(r + '/') for r in inventories):
        raise omission.OmissionContractError()
    return _selected_target(canonical, inventories, seen)


def _system(path, budget):
    """Inspect one allowlisted basename chain using no-follow descriptors."""
    links, seen = [], set()
    path = _canonical(omission.guard(path))
    while True:
        budget.check()
        path = omission.guard(path)
        root, name = posixpath.dirname(path), posixpath.basename(path)
        if root not in _SYSTEM or not name or name in seen or len(seen) >= 128:
            raise diagnostic.tag(ValueError('external library escapes literal system directories or cycles'), 'system_link_boundary')
        seen.add(name)
        try:
            with fs.open_absolute(root, budget) as fd:
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                omission.check_identity(st)
                row = {'identity': fs.identity(st)}
                if stat.S_ISREG(st.st_mode):
                    row['kind'] = 'file'
                    return {'root': root, 'name': name, 'row': row, 'links': links}
                if not stat.S_ISLNK(st.st_mode):
                    raise diagnostic.tag(ValueError('external dependency is not a regular file or alias'), 'system_entry_kind')
                target = os.readlink(name, dir_fd=fd)
                try:
                    if len(target.encode()) > fs._MAX_PATH:
                        raise diagnostic.tag(ValueError('external library alias too long'), 'system_alias_length')
                except UnicodeError as error:
                    diagnostic.tag(error, 'system_alias_encoding')
                    raise
                links.append({'path': path, 'target': target, 'identity': row['identity']})
                path = _canonical(posixpath.normpath(target if target.startswith('/') else root + '/' + target))
        except FileNotFoundError as error:
            diagnostic.tag(error, 'system_io')
            return None
        except OSError as error:
            if not isinstance(error, TimeoutError):
                diagnostic.tag(error, 'system_io')
            raise


def _paths(origin, report):
    """No inherited loader state: unsupported search components stay unknown."""
    paths, unknown = [], []
    for item in report['runpath'] or report['rpath']:
        expanded = item.replace('${ORIGIN}', origin).replace('$ORIGIN', origin)
        if not expanded.startswith('/') or '$' in expanded or not item:
            unknown.append(item)
        else:
            paths.append(posixpath.normpath(expanded))
    return paths, unknown


def _dependency(needed, origin, report, inventories, budget):
    if not needed or '/' in needed or '\\' in needed:
        return {'needed': needed, 'status': 'unresolved', 'reason': 'non-basename dependency'}
    # Even a core dependency's explicit candidates must not touch an omission.
    paths, unknown = _paths(origin, report)
    for directory in paths:
        omission.guard(posixpath.join(directory, needed))
    if core(needed):
        return {'needed': needed, 'status': 'base-ABI-unverified'}
    if unknown:
        return {'needed': needed, 'status': 'unresolved', 'reason': 'unsupported loader search', 'search': unknown}
    # Only the ELF's explicit paths and fixed default directories are searched.
    # No guessed Torch/ROCm globals or LD_LIBRARY_PATH from the host are inherited.
    for directory in paths + list(_SYSTEM):
        budget.check()
        path = posixpath.normpath(directory + '/' + needed)
        selected = _selected(path, inventories)
        if selected:
            return {'needed': needed, 'status': 'selected', 'path': selected}
        if _canonical(directory) in _SYSTEM:
            found = _system(path, budget)
            if found:
                if core(found['name']):
                    return {'needed': needed, 'status': 'base-ABI-unverified'}
                return {'needed': needed, 'status': 'external', 'path': found['root'] + '/' + found['name'], 'candidate': found}
    return {'needed': needed, 'status': 'unresolved', 'reason': 'no inventory-backed candidate'}


def _inspect(root, name, expected, budget):
    omission.guard(root + '/' + name)
    try:
        with fs.open_absolute(root, budget) as fd, fs.regular_fd(fd, name, budget) as stream:
            if fs.identity(os.fstat(stream)) != expected:
                raise diagnostic.tag(ValueError('ELF input changed before inspection'), 'elf_identity_before')
            report = inspect_elf(stream, budget.check)
            if fs.identity(os.fstat(stream)) != expected:
                raise diagnostic.tag(ValueError('ELF input changed during inspection'), 'elf_identity_after')
            return report
    except OSError as error:
        if not isinstance(error, TimeoutError):
            diagnostic.tag(error, 'input_io')
        raise


class _Resolution:
    """One bounded work queue; no loader state or inherited environment."""
    def __init__(self, inventories, budget):
        self.inventories, self.budget = inventories, budget
        for inv in inventories.values():
            for name, row in inv['entries'].items():
                budget.check()
                if row['kind'] != 'directory' and core(name):
                    raise diagnostic.tag(ValueError('selected tree contains excluded core library or alias'), 'selected_core_entry')
        self.reports, self.external, self.names = {}, {}, {}
        self.queue = [(root, name, row['identity']) for root, inv in inventories.items()
                      for name, row in inv['entries'].items() if row['kind'] == 'file']

    def _name(self, name, canonical):
        fs.relative(name)
        if '/' in name or core(name) or name in self.names and self.names[name] != canonical:
            raise diagnostic.tag(ValueError('private library name collision or core replacement'), 'private_name_conflict')
        self.names[name] = canonical

    def _external(self, needed, canonical, candidate):
        aliases = {needed, candidate['name']} | {posixpath.basename(link['path']) for link in candidate['links']}
        for alias in aliases:
            self._name(alias, canonical)
        if canonical not in self.external:
            self.budget.entry(candidate['name'], candidate['row']['identity'][2])
            self.external[canonical] = candidate
            self.queue.append((candidate['root'], candidate['name'], candidate['row']['identity']))
            return
        known = self.external[canonical]['links']
        known.extend(link for link in candidate['links'] if link not in known)

    def record(self, root, name, expected):
        self.budget.check()
        path = root + '/' + name
        if path in self.reports:
            return
        if core(name):
            raise diagnostic.tag(ValueError('selected tree contains excluded core library'), 'selected_core_file')
        report = _inspect(root, name, expected, self.budget)
        if report is None:
            return
        if report['soname'] and core(report['soname']):
            raise diagnostic.tag(ValueError('selected ELF has excluded core SONAME'), 'selected_core_soname')
        self.reports[path] = report
        report['dependencies'] = []
        loader = report['interpreter']
        if loader:
            omission.guard(loader)
        if loader:
            report['dependencies'].append({'needed': loader, 'status': 'base-ABI-unverified' if core(loader) else 'unresolved',
                                           'reason': 'interpreter requires independent base validation'})
        for needed in report['needed']:
            item = _dependency(needed, posixpath.dirname(path), report, self.inventories, self.budget)
            candidate = item.pop('candidate', None)
            report['dependencies'].append(item)
            if candidate:
                self._external(needed, item['path'], candidate)

    def result(self):
        for path, candidate in self.external.items():
            report = self.reports.get(path)
            if report is None:
                raise diagnostic.tag(ValueError('external dependency is not ELF'), 'external_not_elf')
            if report['soname']:
                self._name(report['soname'], path)
            candidate['aliases'] = sorted(n for n, target in self.names.items() if target == path and n != candidate['name'])
        return {'elf': dict(sorted(self.reports.items())), 'external': self.external,
                'unresolved': [{'elf': path, **item} for path, report in self.reports.items()
                               for item in report['dependencies'] if item['status'] == 'unresolved'],
                'base_abi_verified': False, 'dynamic_loading_complete': False}


def closure(inventories, budget):
    """Inspect every selected ELF and recursively account for external candidates."""
    state = _Resolution(inventories, budget)
    for root, name, expected in state.queue:
        state.record(root, name, expected)
    return state.result()


def verify_external(candidate, budget):
    found = _system(candidate['root'] + '/' + candidate['name'], budget)
    if found is None or found['row'] != candidate['row']:
        raise ValueError('external canonical library changed')
    for link in candidate['links']:
        root, name = posixpath.dirname(link['path']), posixpath.basename(link['path'])
        with fs.open_absolute(root, budget) as fd:
            budget.check()
            if fs.identity(os.stat(name, dir_fd=fd, follow_symlinks=False)) != link['identity'] or os.readlink(name, dir_fd=fd) != link['target']:
                raise ValueError('external library alias changed')
