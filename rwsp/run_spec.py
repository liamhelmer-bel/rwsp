"""Data-only portable run contracts. A valid spec is never launch authorization."""
import hashlib
import math
import re
from copy import deepcopy

from .targets import canonical_json, require_hash

_FIELDS = {'schema_version', 'run_id', 'code_commit', 'protocol_sha256',
           'model_sha256', 'data_sha256', 'splits', 'seed', 'sampling_seed',
           'backend', 'runtime_backend', 'runtime_lock_sha256', 'image_digest',
           'limits', 'billing', 'network', 'policy_tools'}
_LIMITS = {'wall_seconds': 86400, 'cpu_seconds': 172800, 'memory_bytes': 2**50,
           'artifact_bytes': 2**40, 'cpus': 1024, 'pids': 4096}
_BILLING = {'paid', 'provider', 'resource_id', 'usd_per_hour', 'hard_cap_usd'}
_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}\Z')


def exact_fields(value, fields, label):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError(f'invalid {label} fields')


def identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError('expected bounded public identifier, never a secret or shell fragment')
    return value


def _optional_price(value):
    if value is not None and (type(value) not in (float, int) or not math.isfinite(value) or value <= 0):
        raise ValueError('price/cap must be finite positive or null')


def _validate_billing(billing):
    exact_fields(billing, _BILLING, 'billing')
    if type(billing['paid']) is not bool:
        raise ValueError('paid must be boolean')
    for field in ('provider', 'resource_id'):
        if billing[field] is not None:
            identifier(billing[field])
    for field in ('usd_per_hour', 'hard_cap_usd'):
        _optional_price(billing[field])


def _validate_pins(spec):
    if not isinstance(spec['code_commit'], str) or not re.fullmatch('[0-9a-f]{40}', spec['code_commit']):
        raise ValueError('expected exact git commit')
    for field in ('protocol_sha256', 'model_sha256', 'data_sha256', 'runtime_lock_sha256'):
        require_hash(spec[field])
    exact_fields(spec['splits'], {'reward', 'held_out', 'final'}, 'split pins')
    for digest in spec['splits'].values():
        require_hash(digest)
    for field in ('seed', 'sampling_seed'):
        if type(spec[field]) is not int or not 0 <= spec[field] < 2**63:
            raise ValueError('invalid seed')


def _validate_backend(spec):
    if spec['backend'] not in ('cpu', 'cuda', 'rocm') or spec['runtime_backend'] != spec['backend']:
        raise ValueError('runtime must match requested backend')
    if spec['backend'] != 'cpu' and spec['runtime_lock_sha256'] == '170fae96b494c165ed45143e28730264908410409aa42487d6db62aa25a510ad':
        raise ValueError('CPU-only runtime lock cannot declare GPU support')
    digest = spec['image_digest']
    if digest is not None:
        if not isinstance(digest, str) or not digest.startswith('sha256:'):
            raise ValueError('image requires immutable digest')
        require_hash(digest[7:])


def _validate_limits(limits):
    exact_fields(limits, _LIMITS, 'limits')
    for field, maximum in _LIMITS.items():
        value = limits[field]
        if type(value) is not int or not 0 < value <= maximum:
            raise ValueError(f'invalid bounded limit: {field}')


def validate_run_spec(spec):
    """Reject unknown fields, backend substitutions and unbounded resource requests."""
    exact_fields(spec, _FIELDS, 'run spec')
    if type(spec['schema_version']) is not int or spec['schema_version'] != 1:
        raise ValueError('unsupported run spec')
    identifier(spec['run_id'])
    _validate_pins(spec)
    _validate_backend(spec)
    _validate_limits(spec['limits'])
    _validate_billing(spec['billing'])
    if spec['network'] is not False or spec['policy_tools'] is not False:
        raise ValueError('this offline contract prohibits network and policy tools')
    return deepcopy(spec)


def spec_sha256(spec):
    return hashlib.sha256(canonical_json(validate_run_spec(spec))).hexdigest()


def estimate(spec):
    spec = validate_run_spec(spec)
    hours = spec['limits']['wall_seconds'] / 3600
    rate = spec['billing']['usd_per_hour']
    return {'requested_device_hours': hours, 'usd_per_hour': rate,
            'conditional_compute_usd': None if rate is None else hours * rate,
            'hard_cap_usd': spec['billing']['hard_cap_usd'],
            'billing_bound_verified': False,
            'exclusions': ['storage', 'network', 'tax', 'provider billing after process exit'],
            'throughput_measured': False}


def approval_report(spec, approval=None):
    """Even a matching human approval cannot substitute for provider expiry enforcement."""
    spec = validate_run_spec(spec)
    missing = []
    if spec['image_digest'] is None:
        missing.append('digest-pinned tested image')
    billing = spec['billing']
    approval_matches = False
    if approval is not None:
        exact_fields(approval, {'spec_sha256', 'human_approved'}, 'approval')
        require_hash(approval['spec_sha256'])
        if type(approval['human_approved']) is not bool:
            raise ValueError('human approval must be boolean')
        approval_matches = approval['human_approved'] and approval['spec_sha256'] == spec_sha256(spec)
    if billing['paid']:
        missing.extend(field for field in ('provider', 'resource_id', 'usd_per_hour', 'hard_cap_usd')
                       if billing[field] is None)
        if not approval_matches:
            missing.append('specific human approval bound to spec SHA256')
        missing.append('implemented independently verified provider termination/expiry')
    # Remote execution is deliberately not implemented, including unpaid SSH.
    missing.append('reviewed concrete remote execution adapter')
    return {'spec_sha256': spec_sha256(spec), 'launch_allowed': False,
            'human_approval_matches': approval_matches, 'missing': missing,
            'estimate': estimate(spec)}


def template_spec(code_commit, protocol_sha256):
    """Return a pinned toy-fixture draft; null image and billing remain explicit gaps."""
    return validate_run_spec({
        'schema_version': 1, 'run_id': 'phase4-surgeon-smoke-v1',
        'code_commit': code_commit, 'protocol_sha256': protocol_sha256,
        'model_sha256': '53313d60270cb953e21888844f8be8a4d843888aeb1fd6be8914db88d040c2a6',
        'data_sha256': '66960606cbbef5fe8a049c874c7f8d5d811db6caf7923a2f141b1b776a39289a',
        'splits': {'reward': 'c5bc81c3d4f1ac2d80d25ed7e72874b6096beea77b943ce5ac2ede53da4b86b6',
                   'held_out': 'e3e61a413be6b4e10f2f4da97c856174988e27b6fcd74fcee25e6b5e42c4439d',
                   'final': 'c8d37138db4770794f75a7b76c7933cbf730c6642cc6cec049fb7952bf50f0a8'},
        'seed': 0, 'sampling_seed': 11, 'backend': 'cpu', 'runtime_backend': 'cpu',
        'runtime_lock_sha256': '170fae96b494c165ed45143e28730264908410409aa42487d6db62aa25a510ad',
        'image_digest': None,
        'limits': {'wall_seconds': 600, 'cpu_seconds': 1200, 'memory_bytes': 8589934592,
                   'artifact_bytes': 16777216, 'cpus': 1, 'pids': 128},
        'billing': {'paid': False, 'provider': None, 'resource_id': None,
                    'usd_per_hour': None, 'hard_cap_usd': None},
        'network': False, 'policy_tools': False})
