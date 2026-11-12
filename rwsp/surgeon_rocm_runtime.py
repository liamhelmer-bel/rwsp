"""Fixed host runtime and CPU relay contracts; importing this module never imports torch."""
import hashlib
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "rwsp"
from .targets import read_regular, strict_json
from .training_smoke import ROOT, digest, write_json

CPU_PYTHON = Path('/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv/bin/python')
ROCM_PYTHON = Path('/home/openclaw/repos/rwsp-phase3/environments/phase3-rocm/.venv/bin/python')
SCRATCH = Path('/tmp/rwsp-phase4-surgeon-rocm-v3')
UNIT = 'rwsp-phase4-surgeon-rocm-v3.service'
CAP = 8 * 1024**3


def _file_pin(path):
    path = Path(path).resolve(strict=True)
    with path.open('rb') as stream:
        value = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'path': str(path), 'size_bytes': path.stat().st_size, 'sha256': value}


def _resolved_libraries(path):
    result = subprocess.run(['/usr/bin/ldd', str(path)], capture_output=True, text=True,
                            timeout=30, env={'PATH': os.defpath})
    if result.returncode or 'not found' in result.stdout:
        raise ValueError('runtime shared-library resolution failed')
    paths = set()
    for line in result.stdout.splitlines():
        for token in line.split():
            if token.startswith('/'):
                paths.add(Path(token).resolve(strict=True))
    return paths


def _torch_library_roots(packages):
    """Import extensions and every regular Torch library are independent ldd roots."""
    extensions = {path for path in (packages / 'torch').glob('_C*.so') if path.is_file()}
    libraries = {path for path in (packages / 'torch/lib').rglob('*.so') if path.is_file()}
    if not extensions or not libraries:
        raise ValueError('missing torch extension/shared-library inventory')
    return extensions | libraries


def _library_closure(roots, deadline):
    """Keep root files as well as their dependencies, within admission time."""
    paths = set(roots)
    for library in sorted(roots):
        if time.monotonic() >= deadline:
            raise TimeoutError('runtime library resolution deadline exceeded')
        paths.update(_resolved_libraries(library))
    return paths


def seal_runtime(deadline):
    """Seal both interpreters/RECORDs and resolved libraries inside outer accounting."""
    observation = strict_json(read_regular(ROOT / 'docs/phase4/rocm-runtime-observation.json', 65536))
    for entry in observation['files']:
        path = Path(entry['path'])
        path = path if path.is_absolute() else ROOT / path
        if _file_pin(path)['sha256'] != entry['sha256']:
            raise ValueError('observed runtime identity changed')
    paths = {Path(entry['path']) if Path(entry['path']).is_absolute() else ROOT / entry['path'] for entry in observation['files']}
    links = {}
    for python in (CPU_PYTHON, ROCM_PYTHON):
        links[str(python)] = str(python.resolve(strict=True))
        paths.add(python.resolve(strict=True))
        prefix = python.parent.parent
        paths.add(prefix / 'pyvenv.cfg')
        packages = prefix / 'lib/python3.11/site-packages'
        records = sorted(packages.glob('*.dist-info/RECORD'))
        if not records or len(records) > 512:
            raise ValueError('invalid installed RECORD inventory')
        paths.update(records)
        paths.add(packages / 'torch/version.py')
        metadata = list(packages.glob('torch-*.dist-info/METADATA'))
        if len(metadata) != 1:
            raise ValueError('ambiguous installed torch metadata')
        paths.update(metadata)
        paths.update(_library_closure({python.resolve(strict=True)} | _torch_library_roots(packages), deadline))
    pins = []
    for path in sorted(paths):
        if time.monotonic() >= deadline:
            raise TimeoutError('runtime sealing deadline exceeded')
        pins.append(_file_pin(path))
    return {'schema_version': 1, 'python_links': links, 'files': pins}


def verify_runtime_seal(seal, deadline):
    for link, resolved in seal['python_links'].items():
        if str(Path(link).resolve(strict=True)) != resolved:
            raise ValueError('interpreter symlink changed')
    for pin in seal['files']:
        if time.monotonic() >= deadline or _file_pin(pin['path']) != pin:
            raise ValueError('sealed runtime changed or verification deadline exceeded')


def relay_environment():
    return {'PATH': os.defpath, 'HOME': str(SCRATCH), 'TMPDIR': str(SCRATCH),
            'XDG_CACHE_HOME': str(SCRATCH / 'cache'), 'HF_HUB_OFFLINE': '1',
            'TRANSFORMERS_OFFLINE': '1', 'OMP_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1',
            'OPENBLAS_NUM_THREADS': '1', 'TOKENIZERS_PARALLELISM': 'false'}


def pseudo_read(path, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            payload = stream.read(limit + 1)
        if len(payload) > limit:
            raise ValueError('pseudo-file exceeds read budget')
        return payload
    finally:
        os.close(fd)


def inside_preflight():
    """All service/namespace admission checks precede any torch import."""
    import grp
    import pwd
    if os.geteuid() != pwd.getpwnam('openclaw').pw_uid or os.getegid() != grp.getgrnam('claws').gr_gid:
        raise ValueError('unexpected GPU service identity')
    if not {993, 44} <= set(os.getgroups()):
        raise ValueError('render/video groups absent inside service')
    descriptor = os.open('/dev/kfd', os.O_RDWR | os.O_NOFOLLOW)
    os.close(descriptor)
    cgroup = _owned_cgroup()
    if pseudo_read(cgroup / 'memory.max').strip() != b'17179869184' or pseudo_read(cgroup / 'memory.swap.max').strip() != b'0':
        raise ValueError('actual GPU cgroup memory limits differ')
    mounts = pseudo_read(Path('/proc/self/mountinfo'), 1048576).decode().splitlines()
    temporary = [line.split() for line in mounts if line.split()[4] == '/tmp']
    if len(temporary) != 1:
        raise ValueError('private tmpfs mount missing')
    fields = temporary[0]; separator = fields.index('-')
    if fields[separator + 1] != 'tmpfs' or 'size=1048576k' not in fields[separator + 3].split(','):
        raise ValueError('scratch mount is not canonical 1GiB tmpfs')
    stats = os.statvfs('/tmp')
    if stats.f_blocks * stats.f_frsize != 1073741824:
        raise ValueError('scratch statvfs size differs from 1GiB')
    SCRATCH.mkdir(mode=0o700, exist_ok=False)
    for name in ('HOME', 'TMPDIR', 'XDG_CACHE_HOME', 'TORCH_HOME', 'MIOPEN_USER_DB_PATH', 'MIOPEN_CUSTOM_CACHE_DIR'):
        value = Path(os.environ.get(name, '/unapproved'))
        if value != SCRATCH and SCRATCH not in value.parents:
            raise ValueError('runtime cache outside private scratch')
        value.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_expected_processes()
    return {'cgroup': str(cgroup), 'groups': os.getgroups(), 'tmpfs_size_bytes': 1073741824,
            'memory_accounting_note': 'tmpfs,RSS and GPU shared-memory observations overlap; GTT/KFD may escape memory cgroup.'}


def _owned_cgroup():
    lines = pseudo_read(Path('/proc/self/cgroup'), 65536).decode().splitlines()
    groups = [line[3:] for line in lines if line.startswith('0::')]
    expected = '/system.slice/' + UNIT
    if groups != [expected]:
        raise ValueError('unexpected GPU worker cgroup')
    return Path('/sys/fs/cgroup') / expected.lstrip('/')


def check_expected_processes():
    values = pseudo_read(_owned_cgroup() / 'cgroup.procs', 65536).decode().split()
    if set(values) != {str(os.getpid())}:
        raise ValueError('unexpected remaining relay/verifier process in owned cgroup')


def cpu_relay(target, patch, base_tensors, inputs, mask, tensor_name):
    """Fixed trusted callable; policy cannot choose an interpreter or executable."""
    from safetensors.torch import save
    from .operational import bounded_worker
    with tempfile.TemporaryDirectory(prefix='relay-', dir=SCRATCH) as directory:
        directory = Path(directory)
        for name, payload in {'base.safetensors': save(base_tensors), 'patch.safetensors': patch.payload,
                              'patch.json': patch.envelope,
                              'anchors.safetensors': save({'inputs': inputs, 'mask': mask})}.items():
            with (directory / name).open('xb') as stream:
                stream.write(payload)
        job = {'directory': str(directory), 'target': asdict(target), 'tensor_name': tensor_name,
               'source_sha256': digest(read_regular(Path(__file__), 65536))}
        write_json(directory / 'job.json', job)
        command = ['/usr/bin/env', '-i'] + [key + '=' + value for key, value in relay_environment().items()]
        command += [str(CPU_PYTHON), '-I', str(Path(__file__).resolve()), '--relay', str(directory / 'job.json')]
        try:
            result = bounded_worker(command, 25, 1048576)
        finally:
            # The inner verifier starts a different session; cgroup containment is authoritative.
            check_expected_processes()
    return result


def relay_job(path):
    """CPU-only transport followed by the unchanged, fresh trusted verifier."""
    resource.setrlimit(resource.RLIMIT_AS, (CAP, CAP))
    resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    from safetensors.torch import load
    from .targets import validate_patch_bytes, verified_base
    from .verifier import _target_from_dict, verify_synthetic
    job = strict_json(read_regular(path, 65536))
    if set(job) != {'directory', 'target', 'tensor_name', 'source_sha256'}:
        raise ValueError('invalid relay job contract')
    if job['source_sha256'] != digest(read_regular(Path(__file__), 65536)):
        raise ValueError('relay source changed')
    directory = Path(job['directory'])
    if directory.is_symlink() or directory.parent != SCRATCH or path != directory / 'job.json':
        raise ValueError('unowned relay directory')
    target = _target_from_dict(job['target'])
    if target.max_patch_bytes != 4096 or target.max_relative_frobenius != 1. or len(target.tensors) != 1 or target.tensors[0].name != 'W' or target.tensors[0].shape != (3, 3):
        raise ValueError('relay target exceeds frozen fixture contract')
    base = verified_base(target, load(read_regular(directory / 'base.safetensors', 32 * 1024**2)))
    patch = validate_patch_bytes(read_regular(directory / 'patch.json', 65536),
                                 read_regular(directory / 'patch.safetensors', target.max_patch_bytes), target, base)
    anchors = load(read_regular(directory / 'anchors.safetensors', 1048576))
    if set(anchors) != {'inputs', 'mask'} or job['tensor_name'] != 'W':
        raise ValueError('invalid relay anchor/tensor contract')
    from .operational import trusted_worker_environment
    with trusted_worker_environment(relay_environment()):
        return verify_synthetic(target, patch, base, anchors['inputs'], anchors['mask'], job['tensor_name'])


def _native_forward(module, arguments):
    import torch
    if torch.backends.cudnn.enabled is not False:
        raise ValueError('native GPU GRU requires cudnn disabled')
    if any(tensor.device.type != 'cuda' for tensor in arguments):
        raise ValueError('policy activation is not on GPU')
    if any(parameter.device.type != 'cuda' for parameter in module.parameters()):
        raise ValueError('policy parameter is not on GPU')


def _native_gru_output(module, arguments, output):
    import torch
    tensor = output[0]
    if tensor.device.type != 'cuda':
        raise ValueError('GRU output is not on GPU')
    pending, visited = [tensor.grad_fn], set()
    if torch.is_grad_enabled() and any(p.requires_grad for p in module.parameters()) and tensor.grad_fn is None:
        raise ValueError('GPU GRU gradient graph missing')
    while pending:
        node = pending.pop()
        if node is None or node in visited:
            continue
        visited.add(node)
        if type(node).__name__.lower().startswith('miopen'):
            raise ValueError('MIOpen GRU graph forbidden')
        pending.extend(child for child, _ in node.next_functions)


def configure_policy(model):
    model.register_forward_pre_hook(_native_forward)
    model.gru.register_forward_hook(_native_gru_output)
    return model


def record_gpu_runtime(output):
    import importlib.metadata
    import torch
    if platform.python_version() != '3.11.15' or torch.__version__ != '2.10.0+rocm7.2.4.git3d3aa833':
        raise ValueError('ROCm runtime version mismatch')
    if importlib.metadata.version('torch') != '2.10.0+rocm7.2.4.lw.git3d3aa833':
        raise ValueError('ROCm distribution version mismatch')
    torch.set_num_threads(1); torch.set_num_interop_threads(1); torch.manual_seed(0)
    torch.backends.cudnn.enabled = False
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    if torch.version.hip != '7.2.53211' or not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise ValueError('single pinned HIP device unavailable')
    props = torch.cuda.get_device_properties(0)
    if getattr(props, 'gcnArchName', '').split(':')[0] != 'gfx1151' or props.total_memory < CAP:
        raise ValueError('unsupported device architecture/memory')
    fraction = CAP / props.total_memory
    torch.cuda.set_per_process_memory_fraction(fraction, 0)
    torch.cuda.reset_peak_memory_stats(0)
    write_json(output / 'runtime.json', {'python_version': platform.python_version(), 'torch_version': torch.__version__,
               'torch_distribution': importlib.metadata.version('torch'), 'hip': torch.version.hip,
               'device': props.name, 'architecture': props.gcnArchName, 'device_total_memory_bytes': props.total_memory,
               'allocator_cap_bytes': CAP, 'allocator_fraction': fraction, 'cudnn_enabled': False,
               'scope': 'Caching allocator only; driver/GTT allocations may escape memory cgroup.'})


if __name__ == '__main__':
    # Isolated script entrypoint adds only this exact trusted source root.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    try:
        if len(sys.argv) != 3 or sys.argv[1] != '--relay':
            raise ValueError('fixed CPU relay arguments required')
        print(__import__('json').dumps(relay_job(Path(sys.argv[2])), allow_nan=False))
    except Exception as error:
        print(__import__('json').dumps({'status': 'error', 'error': str(error)[:1000]}))
        raise SystemExit(1)
