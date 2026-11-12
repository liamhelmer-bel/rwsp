"""Fixed offline ROCm build-context preparation. Never builds or invokes children."""
import os
from pathlib import Path
import re
import resource
import time

from . import rocm_context_fs as fs
from . import rocm_context_omission as omission
from . import rocm_context_identity as identity
from . import rocm_context_resolve as resolver
from .rocm_prepare_environment import failure_category

_ROOT = Path(__file__).absolute().parent.parent
_PYTHON = '/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu'
_HOME_ALIAS = '/home/openclaw/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu'
_ROCM_VENV = '/home/openclaw/repos/rwsp-phase3/environments/phase3-rocm/.venv'
_CPU_VENV = '/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv'
_ROOTS = ((_PYTHON, 'cpython'), (_ROCM_VENV, 'rocm-venv'), (_CPU_VENV, 'cpu-venv'),
          ('/opt/rocm-7.2.4', 'rocm'), ('/opt/amdgpu/lib/x86_64-linux-gnu', 'amdgpu'))
_ALIASES = ((_HOME_ALIAS, 'cpython-3.11.15-linux-x86_64-gnu'), ('/opt/rocm', 'rocm-7.2.4'))
_INTERPRETER = {'size_bytes': 21609352, 'sha256': '6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e', 'mode': 0o755}
_LOCKS = (('environments/phase3-cpu/uv.lock', '170fae96b494c165ed45143e28730264908410409aa42487d6db62aa25a510ad'),
          ('environments/phase3-rocm/uv.lock', 'dffe226c2eecd209acd59d73020daf0ef39778ed6693045b61693dcf5496714e'))
_HOST_SEAL = Path('/home/openclaw/repos/rwsp-phase4-rocm/runs/phase4-surgeon-rocm-v3/runtime-seal.json')
_HOST_SEAL_SHA = '07eaf908ce81e159342eefb956c03f6b1d045fd4e80eb73d6f28575c0b07ba0e'
_BASE = 'localhost/heterodyne-agent@sha256:8d75b6c8177bf4ac840f5a9fefa6010f2527ae981922722c2b45517462405dc1'
_SECONDS = 600
_CLEANUP_SECONDS = 10
_ADDRESS_SPACE = 2 * 1024**3
_FREE_DISK = 100 * 1024**3
_UID = 1001
_IMAGE = 'localhost/rwsp-rocm-context:phase4-offline'


_DIAGNOSTIC_STAGES = frozenset(('unknown', 'limits', 'omission', 'source-before',
    'inventory', 'aliases', 'pins', 'closure', 'copy', 'interpreter', 'supplemental-copy',
    'recipe', 'sources-after-copy', 'records', 'verify-context', 'sources-before-manifest',
    'manifest', 'verify-publication', 'completion', 'restore-limits'))
_DIAGNOSTIC_CATEGORIES = frozenset(('TimeoutError', 'PermissionError', 'FileNotFoundError',
    'FileExistsError', 'OSError', 'ValueError', 'MemoryError', 'KeyboardInterrupt',
    'RuntimeError', 'OmittedInputError', 'OmissionContractError'))


def _failure_diagnostic(stage, error):
    # Never retain an exception or consult its formatter, args or custom type name.
    category = ('OmittedInputError' if isinstance(error, omission.OmittedInputError) else
                'OmissionContractError' if isinstance(error, omission.OmissionContractError) else
                failure_category(error))
    return {'version': 1, 'stage': stage if type(stage) is str and stage in _DIAGNOSTIC_STAGES else 'unknown',
            'category': category}


def _attempt_path(attempt_id):
    if not isinstance(attempt_id, str) or not re.fullmatch('[a-z0-9][a-z0-9-]{0,63}', attempt_id):
        raise ValueError('invalid unique preparation attempt ID')
    return _ROOT / 'artifacts' / ('rocm-context-' + attempt_id)


def _mkdir(parent, name, budget):
    budget.check()
    with fs.open_absolute(str(parent), budget) as fd:
        os.mkdir(name, 0o700, dir_fd=fd)
        os.fsync(fd)


def _admit(attempt_id, budget):
    if os.geteuid() != _UID or os.geteuid() == 0:
        raise ValueError('preparation requires nonroot openclaw')
    with fs.open_absolute(str(_ROOT), budget) as fd:
        st = os.fstat(fd)
        if st.st_uid != os.geteuid():
            raise ValueError('preparation requires an owned worktree')
        disk = os.fstatvfs(fd)
        if disk.f_bavail * disk.f_frsize < _FREE_DISK:
            raise ValueError('preparation requires 100 GiB free disk')
        budget.check()
        try:
            os.mkdir('artifacts', 0o700, dir_fd=fd)
        except FileExistsError:
            pass
    attempt = _attempt_path(attempt_id)
    _mkdir(attempt.parent, attempt.name, budget)
    identity.write_exclusive(attempt, 'consumed', b'consumed\n', budget)
    identity.write_exclusive(attempt, 'started.json', identity.json_bytes({'attempt_id': attempt_id, 'status': 'started'}, budget), budget)
    return attempt


def _cross_aliases(inventories):
    result = {}
    for root in (_ROCM_VENV, _CPU_VENV):
        for name, literal in (('python', _HOME_ALIAS + '/bin/python3.11'), ('python3', 'python'), ('python3.11', 'python')):
            path = 'bin/' + name
            omission.guard(root + '/' + path)
            omission.guard(_PYTHON + '/bin/python3.11')
            omission.guard(literal if literal.startswith('/') else root + '/bin/' + literal)
            row = inventories[root]['entries'].get(path)
            if row is None or row['kind'] != 'link' or row['target'] != literal:
                raise ValueError('one of six literal interpreter aliases is missing or changed')
            result[(root, path)] = {'literal': literal, 'resolved_alias': _HOME_ALIAS + '/bin/python3.11',
                                    'final': _PYTHON + '/bin/python3.11', **_INTERPRETER,
                                    'final_source_identity': inventories[_PYTHON]['entries']['bin/python3.11']['identity']}
    return result


def _lock_pins(budget):
    pins = []
    for path, expected in _LOCKS:
        if omission.guard(_ROOT / path) != str(_ROOT / path):
            raise omission.OmissionContractError()
        payload = identity.bounded_read(_ROOT / path, 1024 * 1024, budget)
        if identity.digest(payload) != expected:
            raise ValueError('fixed environment lock changed')
        pins.append({'path': path, 'size_bytes': len(payload), 'sha256': expected})
    return pins


def _pins(inventories, budget):
    pins = _lock_pins(budget)
    if omission.guard(_HOST_SEAL) != str(_HOST_SEAL):
        raise omission.OmissionContractError()
    seal_bytes = identity.bounded_read(_HOST_SEAL, 1024 * 1024, budget)
    if identity.digest(seal_bytes) != _HOST_SEAL_SHA:
        raise ValueError('accepted host v3 seal changed')
    seal = identity.strict_json(seal_bytes)
    if not isinstance(seal.get('files'), list) or len(seal['files']) != 154:
        raise ValueError('accepted host v3 seal must contain 154 pins')
    lock_paths = [str(base / item[0]) for base in (_ROOT, _HOST_SEAL.parents[2]) for item in _LOCKS]
    for pin in seal['files']:
        budget.check()
        path = pin['path']
        if omission.guard(path) != path:
            raise omission.OmissionContractError()
        selected = resolver._selected(path, inventories)
        if selected != path and resolver._canonical(str(Path(path).parent)) not in resolver._SYSTEM and path not in lock_paths:
            raise ValueError('host v3 seal contains an unexpected source')
        with fs.open_absolute(str(Path(path).parent), budget) as root, fs.regular_fd(root, Path(path).name, budget) as fd:
            if os.fstat(fd).st_size != pin['size_bytes'] or fs.hash_fd(fd, budget) != pin['sha256']:
                raise ValueError('accepted host runtime content changed')
    return {'locks': pins, 'host_v3_seal': {'path': str(_HOST_SEAL), 'sha256': _HOST_SEAL_SHA, 'file_count': 154},
            'installed_identities': {'python': '3.11.15', 'torch_distribution': '2.10.0+rocm7.2.4.lw.git3d3aa833',
                                     'torch_runtime': '2.10.0+rocm7.2.4.git3d3aa833', 'rocm': '7.2.4', 'hip': '7.2.53211'}}


def _interpreter(output):
    omission.guard(_PYTHON + '/bin/python3.11')
    row = output['cpython'].get('bin/python3.11')
    if row is None or any(row.get(key) != _INTERPRETER[key] for key in ('size_bytes', 'sha256')) or row['mode'] != (_INTERPRETER['mode'] & 0o555) or row['source_identity'][6] != _INTERPRETER['mode']:
        raise ValueError('final pinned interpreter changed')


def _stage_aliases(destination, budget):
    expected = {}
    with fs.open_absolute(str(destination), budget) as fd:
        for path, target in _ALIASES:
            omission.guard(path)
            omission.guard(str(Path(path).parent / target))
            name = path[1:]
            with fs.parent_fd(fd, name, create=True, budget=budget) as (parent, leaf):
                budget.entry(name)
                os.symlink(target, leaf, dir_fd=parent)
            expected[name] = {'kind': 'link', 'target': target}
            parts = name.split('/')[:-1]
            for count in range(1, len(parts) + 1):
                directory = '/'.join(parts[:count])
                if directory not in expected:
                    budget.entry(directory)
                    expected[directory] = {'kind': 'directory', 'mode': 0o555}
        _seal_directories(fd, expected, budget)
    return dict(sorted(expected.items()))


def _seal_directories(fd, records, budget):
    for name in sorted(records, key=lambda item: item.count('/'), reverse=True):
        budget.check()
        if records[name]['kind'] == 'directory':
            with fs.parent_fd(fd, name, budget=budget) as (parent, leaf):
                child = os.open(leaf, fs._DIRECTORY, dir_fd=parent)
                try:
                    budget.check()
                    os.fchmod(child, 0o555)
                    os.fsync(child)
                finally:
                    os.close(child)
    budget.check()
    os.fsync(fd)


def _stage_external(closure, destination, budget):
    expected = {}
    with fs.open_absolute(str(destination), budget) as dst:
        for candidate in closure['external'].values():
            resolver.verify_external(candidate, budget)
            with fs.open_absolute(candidate['root'], budget) as src:
                name = candidate['name']
                omission.guard('/opt/rwsp-syslibs/' + name)
                if name in expected:
                    raise ValueError('private canonical name collision')
                expected[name] = fs.copy_file(src, name, candidate['row'], dst, budget)
            for alias in candidate['aliases']:
                omission.guard('/opt/rwsp-syslibs/' + alias)
                budget.entry(alias)
                if alias in expected:
                    raise ValueError('private alias collision')
                os.symlink(name, alias, dir_fd=dst)
                expected[alias] = {'kind': 'link', 'target': name}
    return dict(sorted(expected.items()))


def _recipe():
    lines = ['FROM ' + _BASE]
    for root, stage in _ROOTS:
        lines.append('COPY --chown=1001:1004 runtime/' + stage + '/ ' + root + '/')
    lines.extend(['COPY --chown=1001:1004 runtime/syslibs/ /opt/rwsp-syslibs/',
                  'COPY --chown=1001:1004 runtime/aliases/ /',
                  'ENV LD_LIBRARY_PATH=/opt/rwsp-syslibs:/opt/rocm-7.2.4/lib',
                  'ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1',
                  'WORKDIR /opt/rwsp', 'USER 1001:1004', 'ENTRYPOINT ["' + _ROCM_VENV + '/bin/python"]'])
    return ('\n'.join(lines) + '\n').encode()


def _build_plan(context, closure):
    gates = ['base GLIBC/GLIBCXX compatibility unverified', 'base UID/GID unverified',
             'engine ownership, watchdog and cleanup protocol not reviewed', 'dynamic loading completeness unverified',
             'separate frozen build/validation protocol required']
    if closure['unresolved']:
        gates.append('static ELF dependency closure unresolved')
    return {'executable': False, 'image_id': None, 'base_replacements': [], 'gates': gates,
            'argv': ['/opt/podman5/bin/podman', '--runtime', '/opt/podman5/bin/crun', 'build',
                     '--pull=never', '--network=none', '--layers=false', '--tag', _IMAGE,
                     '--file', str(context / 'Containerfile'), str(context)]}


def _copy_context(attempt, budget, cursor):
    cursor[0] = 'inventory'
    inventories = {root: fs.inventory(root, budget) for root, _ in _ROOTS}
    cursor[0] = 'aliases'
    aliases = _cross_aliases(inventories)
    for root, inv in inventories.items():
        fs.validate_links(root, inv, aliases)
    cursor[0] = 'pins'
    pins = _pins(inventories, budget)
    cursor[0] = 'closure'
    closure = resolver.closure(inventories, budget)
    cursor[0] = 'copy'
    _mkdir(attempt, 'context', budget)
    context = attempt / 'context'
    _mkdir(context, 'runtime', budget)
    output = {}
    for root, stage in _ROOTS:
        _mkdir(context / 'runtime', stage, budget)
        output[stage] = fs.copy_tree(root, inventories[root], context / 'runtime' / stage, budget)
    cursor[0] = 'interpreter'
    _interpreter(output)
    cursor[0] = 'supplemental-copy'
    for stage in ('aliases', 'syslibs'):
        _mkdir(context / 'runtime', stage, budget)
    output['aliases'] = _stage_aliases(context / 'runtime/aliases', budget)
    output['syslibs'] = _stage_external(closure, context / 'runtime/syslibs', budget)
    cursor[0] = 'recipe'
    recipe = _recipe()
    identity.write_exclusive(context, 'Containerfile', recipe, budget)
    return inventories, output, aliases, pins, closure


def _verify_sources(inventories, closure, budget):
    final_budget = fs.Budget(budget.deadline)
    for root, expected in inventories.items():
        if fs.inventory(root, final_budget) != expected:
            raise ValueError('runtime source inventory changed after copy')
    for candidate in closure['external'].values():
        resolver.verify_external(candidate, budget)


def _verify_attempt(attempt, attempt_id, completed, budget):
    names = {'consumed', 'started.json', 'manifest.json', 'context'}
    if completed:
        names.add('complete.json')
    with fs.open_absolute(str(attempt), budget) as fd:
        if set(fs._names(fd, budget)) != names:
            raise ValueError('unexpected preparation attempt entry')
    if identity.bounded_read(attempt / 'consumed', 64, budget) != b'consumed\n':
        raise ValueError('consumed preparation latch changed')
    started = identity.strict_json(identity.bounded_read(attempt / 'started.json', 1024, budget))
    if started != {'attempt_id': attempt_id, 'status': 'started'}:
        raise ValueError('preparation started receipt changed')


def _context_records(output, recipe):
    records = {'runtime': {'kind': 'directory', 'mode': 0o555},
               'Containerfile': {'kind': 'file', 'mode': 0o400, 'size_bytes': len(recipe), 'sha256': identity.digest(recipe)}}
    for stage, entries in output.items():
        records['runtime/' + stage] = {'kind': 'directory', 'mode': 0o555}
        mapped = dict((label, root) for root, label in _ROOTS)
        mapped.update(aliases='', syslibs='/opt/rwsp-syslibs')
        if stage not in mapped:
            raise ValueError('unexpected context stage')
        for name, row in entries.items():
            omission.guard(mapped[stage] + '/' + name)
            if row['kind'] == 'link':
                target = row['target']
                omission.guard(target if target.startswith('/') else str(Path(mapped[stage] + '/' + name).parent / target))
            records['runtime/' + stage + '/' + name] = row
    return dict(sorted(records.items()))


def _prepare(attempt, attempt_id, budget, cursor):
    cursor[0] = 'source-before'
    source = identity.source_commit(_ROOT, budget)
    inventories, output, aliases, pins, closure = _copy_context(attempt, budget, cursor)
    cursor[0] = 'sources-after-copy'
    _verify_sources(inventories, closure, budget)
    cursor[0] = 'records'
    records = _context_records(output, _recipe())
    context = attempt / 'context'
    cursor[0] = 'verify-context'
    with fs.open_absolute(str(context), budget) as fd:
        _seal_directories(fd, records, budget)
    fs.verify_tree(str(context), records, budget)
    cursor[0] = 'sources-before-manifest'
    _verify_sources(inventories, closure, budget)
    if identity.source_commit(_ROOT, budget) != source:
        raise ValueError('preparation source commit changed')
    cursor[0] = 'manifest'
    manifest = {'schema_version': 2, 'attempt_id': attempt_id, 'preparation_source_commit': source,
                'base': _BASE, 'pins': pins, 'omissions': omission.current().manifest(),
                'selected_roots': {root: {'stage': stage, 'root_identity': inventories[root]['root_identity']} for root, stage in _ROOTS},
                'source_identity_fields': ['device', 'inode', 'size_bytes', 'mtime_ns', 'ctime_ns', 'uid', 'mode', 'nlink'],
                'context_entries': records,
                'interpreter_aliases': [{'root': root, 'path': path, **row} for (root, path), row in aliases.items()],
                'synthetic_aliases': list(_ALIASES), 'closure': closure,
                'recipe_sha256': identity.digest(_recipe()), 'build_plan': _build_plan(context, closure),
                'scope': 'offline context only; no image or runtime execution; stat identities are not an atomic snapshot'}
    payload = identity.json_bytes(manifest, budget)
    identity.write_exclusive(attempt, 'manifest.json', payload, budget)
    # Re-open all output bytes after manifest publication, before the completion commit marker.
    cursor[0] = 'verify-publication'
    fs.verify_tree(str(context), records, budget)
    _verify_sources(inventories, closure, budget)
    if 'locks' in pins and _lock_pins(budget) != pins['locks']:
        raise ValueError('environment lock changed during preparation')
    _verify_attempt(attempt, attempt_id, False, budget)
    return {'status': 'complete', 'attempt_id': attempt_id, 'manifest_sha256': identity.digest(payload),
            'manifest_size_bytes': len(payload), 'image_id': None, 'build_executable': False}


def _redacted_failure(error):
    if isinstance(error, (omission.OmittedInputError, omission.OmissionContractError)):
        return SystemExit('fatal redacted omission failure')
    # Classes come from this trusted list, never from type(error) or its text.
    for kind in (TimeoutError, PermissionError, FileNotFoundError, FileExistsError, OSError,
                 ValueError, MemoryError, KeyboardInterrupt):
        if isinstance(error, kind):
            return kind('runtime preparation failed')
    return RuntimeError('runtime preparation failed')


def _failure_diagnostic_v2(stage, error):
    from . import rocm_closure_diagnostic as diagnostic
    result = _failure_diagnostic(stage, error)
    reason = diagnostic.take(error, result['stage'], result['category'])
    if result['stage'] == 'closure':
        if isinstance(error, omission.OmittedInputError):
            reason = 'omitted_input'
        elif isinstance(error, omission.OmissionContractError):
            reason = 'omission_contract'
    return {**result, 'version': 2, 'reason': reason}


def prepare_runtime_context(attempt_id):
    """Consume one local attempt; caller must first freeze the reviewed protocol."""
    started = time.monotonic()
    budget = fs.Budget(started + _SECONDS)
    attempt = _admit(attempt_id, budget)
    cursor = ['unknown']
    previous = None
    changed = False
    diagnostic = redacted = None
    try:
        cursor[0] = 'limits'
        previous = resource.getrlimit(resource.RLIMIT_AS)
        before = resource.getrusage(resource.RUSAGE_SELF)
        hard = previous[1]
        if hard != resource.RLIM_INFINITY and hard < _ADDRESS_SPACE:
            raise ValueError('existing address space limit below fixed preparation cap')
        resource.setrlimit(resource.RLIMIT_AS, (_ADDRESS_SPACE, hard))
        changed = True
        cursor[0] = 'omission'
        with omission.activate(omission.load(budget)):
            receipt = _prepare(attempt, attempt_id, budget, cursor)
            cursor[0] = 'omission'
        cursor[0] = 'restore-limits'
        # Clear before checking/restoring: even a failed restoration is attempted once.
        changed = False
        budget.check()
        resource.setrlimit(resource.RLIMIT_AS, previous)
        budget.check()
        cursor[0] = 'completion'
        after = resource.getrusage(resource.RUSAGE_SELF)
        receipt['accounting'] = {'wall_seconds': time.monotonic() - started,
                                 'self_cpu_seconds': after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime,
                                 'self_inblock': after.ru_inblock - before.ru_inblock,
                                 'self_oublock': after.ru_oublock - before.ru_oublock,
                                 'children_created': False, 'cleanup_seconds_reserved': _CLEANUP_SECONDS,
                                 'scope': 'self only; includes AS restoration; counters end before completion receipt encoding and fsync'}
        identity.write_exclusive(attempt, 'complete.json', identity.json_bytes(receipt, budget), budget)
        return receipt
    except BaseException as error:
        from . import rocm_closure_diagnostic as closure_diagnostic
        diagnostic = (_failure_diagnostic_v2(cursor[0], error) if closure_diagnostic.active()
                      else _failure_diagnostic(cursor[0], error))
        redacted = _redacted_failure(error)
    # Freeze first failure before cleanup. Never let cleanup/reporting replace it.
    try:
        failure_budget = fs.Budget(min(started + _SECONDS + _CLEANUP_SECONDS,
                                      time.monotonic() + _CLEANUP_SECONDS))
        if changed:
            changed = False
            try:
                failure_budget.check()
                resource.setrlimit(resource.RLIMIT_AS, previous)
                failure_budget.check()
            except BaseException:
                pass
        from . import rocm_prepare_provenance as provenance
        from .rocm_prepare_binding import _SUCCESSOR
        failure = {'status': 'incomplete', 'error_type': diagnostic['category'],
                   'reason': 'fatal omitted runtime input' if diagnostic['category'] == 'OmittedInputError' else 'runtime preparation failed',
                   'diagnostic': diagnostic}
        # Existing exclusive writer seals0400 then relaxes only owner-write to0600.
        provenance.exclusive(_SUCCESSOR, attempt / 'incomplete.json',
                             identity.json_bytes(failure, failure_budget, 8192), failure_budget.deadline)
    except BaseException:
        pass  # Missing complete is authoritative; reporting cannot mask first failure.
    # Raise after leaving all handlers: no private original exception context.
    raise redacted from None


def _verify_context(attempt_id, selection):
    """Rehash a completed fixed context; a verified proposal still cannot build."""
    attempt = _attempt_path(attempt_id)
    budget = fs.Budget(time.monotonic() + _SECONDS)
    _verify_attempt(attempt, attempt_id, True, budget)
    receipt = identity.strict_json(identity.bounded_read(attempt / 'complete.json', 8192, budget))
    payload = identity.bounded_read(attempt / 'manifest.json', fs._MAX_MANIFEST, budget)
    if receipt.get('status') != 'complete' or receipt.get('attempt_id') != attempt_id or identity.digest(payload) != receipt.get('manifest_sha256') or len(payload) != receipt.get('manifest_size_bytes'):
        raise ValueError('context completion receipt mismatch')
    manifest = identity.strict_json(payload)
    if manifest.get('schema_version') != 2 or manifest.get('omissions') != selection.manifest():
        raise omission.OmissionContractError()
    output = {stage: {} for _, stage in _ROOTS}
    output.update(aliases={}, syslibs={})
    for path, row in manifest['context_entries'].items():
        if path.startswith('runtime/') and path.count('/') >= 2:
            _, stage, name = path.split('/', 2)
            output.setdefault(stage, {})[name] = row
    if _context_records(output, _recipe()) != manifest['context_entries']:
        raise omission.OmissionContractError()
    if manifest['attempt_id'] != attempt_id or manifest['base'] != _BASE or manifest['recipe_sha256'] != identity.digest(_recipe()):
        raise ValueError('fixed context identity mismatch')
    if identity.bounded_read(attempt / 'context/Containerfile', 16384, budget) != _recipe():
        raise ValueError('fixed recipe changed')
    fs.verify_tree(str(attempt / 'context'), manifest['context_entries'], budget)
    plan = _build_plan(attempt / 'context', manifest['closure'])
    if manifest['build_plan'] != plan or receipt['image_id'] is not None or receipt['build_executable'] is not False:
        raise ValueError('dry build plan changed')
    return plan


def verify_context(attempt_id):
    """Rehash an omission-limited completed context with unfiltered output inventory."""
    budget = fs.Budget(time.monotonic() + _SECONDS)
    try:
        selection = omission.load(budget)
        with omission.activate(selection):
            return _verify_context(attempt_id, selection)
    except BaseException as error:
        redacted = _redacted_failure(error)
    raise redacted from None
