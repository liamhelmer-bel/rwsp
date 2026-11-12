"""Bounded canonical frames and the data-only CPU transfer contract."""
import hashlib
import re
import struct
import time

from .remote import validate_bundle_manifest, validate_artifact_manifest
from .run_spec import exact_fields, identifier, validate_run_spec
from .targets import canonical_json, require_hash, strict_json

CONTROL_BYTES = 65536
BUNDLE_BYTES = 32 * 1024**2
ARTIFACT_BYTES = 16 * 1024**2
STAGE_WIRE_BYTES = 4 + CONTROL_BYTES + BUNDLE_BYTES
COLLECT_WIRE_BYTES = 4 + CONTROL_BYTES + ARTIFACT_BYTES
PROTOCOL_PATH = 'experiments/20261111-surgeon-training-smoke-v1/protocol.toml'
CPU_PINS = {
    'protocol_sha256': '72aa562d47294a0c1ba5358172a603e1836444bf7531fcfb30bc39aaec0c7c74',
    'runtime_lock_sha256': '170fae96b494c165ed45143e28730264908410409aa42487d6db62aa25a510ad',
    'model_sha256': '53313d60270cb953e21888844f8be8a4d843888aeb1fd6be8914db88d040c2a6',
    'data_sha256': '66960606cbbef5fe8a049c874c7f8d5d811db6caf7923a2f141b1b776a39289a'}
REWARD_PATH = 'data/phase4/synthetic-v1/reward.jsonl'
FIXED_INPUTS = {'pyproject.toml', 'environments/phase3-cpu/uv.lock', PROTOCOL_PATH,
                'docs/phase4/model-init-manifest.json', 'docs/phase4/synthetic-data-manifest.json'}
REMOTE_COMMAND = '/opt/rwsp-control/bin/python -I -m rwsp.remote_receiver --serve-v1'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_time(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError('transfer deadline')


def control_bytes(value):
    data = canonical_json(value)
    if not 1 <= len(data) <= CONTROL_BYTES:
        raise ValueError('control frame exceeds budget')
    return data


def frame(value):
    data = control_bytes(value)
    return struct.pack('!I', len(data)) + data


class Reader:
    """Exact incremental reads with cumulative wire and absolute time limits."""
    def __init__(self, stream, maximum, deadline):
        self.stream, self.maximum, self.deadline = stream, maximum, deadline
        self.count = 0

    def read(self, size):
        if type(size) is not int or size < 0 or self.count + size > self.maximum:
            raise ValueError('wire budget exceeded')
        result = bytearray()
        while len(result) < size:
            check_time(self.deadline)
            chunk = self.stream.read(min(65536, size - len(result)))
            if not chunk:
                raise ValueError('early EOF')
            result.extend(chunk)
            self.count += len(chunk)
        return bytes(result)

    def control(self):
        size = struct.unpack('!I', self.read(4))[0]
        if not 1 <= size <= CONTROL_BYTES:
            raise ValueError('invalid control length')
        data = self.read(size)
        value = strict_json(data)
        if control_bytes(value) != data:
            raise ValueError('noncanonical control')
        return value

    def eof(self):
        check_time(self.deadline)
        if self.stream.read(1):
            raise ValueError('trailing bytes')


def write_all(stream, data, deadline):
    view = memoryview(data)
    while view:
        check_time(deadline)
        size = stream.write(view)
        if not size:
            raise ValueError('short write')
        view = view[size:]


def public_id(value):
    identifier(value)
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}', value):
        raise ValueError('unsafe stage identifier')
    return value


def cpu_spec(spec):
    spec = validate_run_spec(spec)
    if spec['backend'] != 'cpu' or spec['billing']['paid']:
        raise ValueError('only unpaid CPU fixture transfer is supported')
    if any(spec[key] != value for key, value in CPU_PINS.items()):
        raise ValueError('unknown CPU fixture contract')
    if (spec['seed'], spec['sampling_seed']) != (0, 11):
        raise ValueError('fixture seed mismatch')
    return spec


def git_claims(claims, spec, names):
    exact_fields(claims, {'commit', 'tree', 'blobs'}, 'git claims')
    if claims['commit'] != spec['code_commit'] or not re.fullmatch('[0-9a-f]{40}', str(claims['tree'])):
        raise ValueError('git commit/tree claim mismatch')
    blobs = claims['blobs']
    expected = set(names) - {REWARD_PATH, 'run-spec.json'}
    if not isinstance(blobs, dict) or set(blobs) != expected:
        raise ValueError('git subset claim mismatch')
    if any(not re.fullmatch('[0-9a-f]{40}', str(value)) for value in blobs.values()):
        raise ValueError('invalid git blob claim')


def stage_contract(value):
    exact_fields(value, {'schema_version', 'operation', 'owner', 'run_id', 'receiver_sha256',
                         'bundle_sha256', 'spec_sha256', 'manifest', 'spec', 'git_claims'}, 'stage request')
    common_contract(value, 'stage')
    spec = cpu_spec(value['spec'])
    manifest = validate_bundle_manifest(value['manifest'])
    names = set(manifest['files'])
    if not FIXED_INPUTS | {REWARD_PATH, 'run-spec.json', 'rwsp/__init__.py'} <= names:
        raise ValueError('missing fixed fixture inputs')
    if value['run_id'] != spec['run_id']:
        raise ValueError('run identifier mismatch')
    if sha(canonical_json(manifest)) != require_hash(value['bundle_sha256']):
        raise ValueError('bundle digest mismatch')
    data = canonical_json(spec)
    if sha(data) != require_hash(value['spec_sha256']):
        raise ValueError('spec digest mismatch')
    if manifest['files']['run-spec.json'] != {'size': len(data), 'sha256': sha(data)}:
        raise ValueError('spec payload mismatch')
    git_claims(value['git_claims'], spec, names)
    control_bytes(value)
    return value


def common_contract(value, operation):
    if type(value['schema_version']) is not int or value['schema_version'] != 1 or value['operation'] != operation:
        raise ValueError('unsupported operation')
    public_id(value['owner'])
    public_id(value['run_id'])
    require_hash(value['receiver_sha256'])


def collect_contract(value):
    exact_fields(value, {'schema_version', 'operation', 'owner', 'run_id', 'receiver_sha256',
                         'stage_receipt_sha256', 'artifact_manifest_sha256'}, 'collect request')
    common_contract(value, 'collect')
    require_hash(value['stage_receipt_sha256'])
    require_hash(value['artifact_manifest_sha256'])
    control_bytes(value)
    return value


def artifact_response(value, request):
    exact_fields(value, {'schema_version', 'operation', 'manifest', 'stage_receipt_sha256'}, 'collection response')
    if type(value['schema_version']) is not int or value['schema_version'] != 1 or value['operation'] != 'collected':
        raise ValueError('invalid collection response')
    validate_artifact_manifest(value['manifest'])
    if (sha(canonical_json(value['manifest'])) != request['artifact_manifest_sha256'] or
            value['stage_receipt_sha256'] != request['stage_receipt_sha256']):
        raise ValueError('collection identity mismatch')
    control_bytes(value)
    return value
