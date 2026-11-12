"""Fixed offline fixture data. No engine, process, environment or service path."""
import hashlib

from .rocm_image_alias import alias_archive

_BASE = 'localhost/heterodyne-agent@sha256:8d75b6c8177bf4ac840f5a9fefa6010f2527ae981922722c2b45517462405dc1'
_DESTINATIONS = (
    ('cpython', 'home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu'),
    ('rocm-venv', 'home/openclaw/repos/rwsp-phase3/environments/phase3-rocm/.venv'),
    ('cpu-venv', 'home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv'),
    ('rocm', 'opt/rocm-7.2.4'), ('amdgpu', 'opt/amdgpu/lib/x86_64-linux-gnu'),
    ('syslibs', 'opt/rwsp-syslibs'),
)
_SENTINEL = b'rwsp metadata fixture v1\n'
_PROTECTED = frozenset({'etc/passwd', 'etc/group', 'etc/os-release'} |
                       {path + '/rwsp-metadata-sentinel' for _, path in _DESTINATIONS})


def metadata_fixture_plan():
    """Return fresh inert data; even a future protocol cannot turn this API on."""
    return {'schema_version': 1, 'executable': False, 'service_authorized': False,
            'protocol_freeze_authorized': False, 'image_id': None,
            'historical_base_reference': _BASE, 'base_config_id': None, 'diff_ids': None,
            'engine_sha256': None, 'runtime_sha256': None, 'config_hashes': None,
            'helper_hashes': None, 'command_vectors': None, 'protocol_sha256': None,
            'recipe_shape': [{'instruction': 'FROM', 'unresolved_slot': 'verified_loaded_config_id'}] +
                            [{'instruction': 'COPY', 'source': 'fixture/' + name + '/',
                              'destination': '/' + path + '/'} for name, path in _DESTINATIONS] +
                            [{'instruction': 'ADD', 'source': 'fixture-aliases.tar', 'destination': '/'}],
            'fixture': {'sentinel': _SENTINEL.decode('ascii'), 'file_mode': 0o444,
                        'tree_mode': 0o555, 'uid': 0, 'gid': 0,
                        'implicit_parent_mode': 0o755, 'alias_archive_size': 10240,
                        'alias_archive_sha256': hashlib.sha256(alias_archive()).hexdigest()},
            'proposed_budgets': {'main_seconds': 600, 'cleanup_seconds': 60,
                                 'total_seconds': 660, 'memory_bytes': 8 * 1024**3,
                                 'initial_free_bytes': 200 * 1024**3,
                                 'retained_free_floor_bytes': 100 * 1024**3},
            'blockers': ['B' + str(number) for number in range(1, 11)]}
