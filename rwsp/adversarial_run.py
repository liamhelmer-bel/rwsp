"""Fail-closed controller for a future frozen, seccomp-gated adversarial suite.

Importing this module executes no fixture. Current v2 evidence cannot authorize
this runner: security must first implement syscall_policy_digest() and accept a
matching preflight with seccomp_required/seccomp_active and exact policy hash.
Protocol runtime is the complete flat sandbox.frozen_policy(runtime) table;
fixture_sha256 maps every fixed name to its reviewed source-byte hash. No
caller-selected source, executable or fixture subset is supported.
"""
import base64
from dataclasses import fields
import hashlib
import json
import os
from pathlib import Path
import time

from rwsp import sandbox
from rwsp.doctor import resource_snapshot
from rwsp.operational import committed_protocol
from rwsp.provenance import capture, digest, require_constants
from rwsp.sandbox_adversarial import assess_fixture
from rwsp.sandbox_fixtures import FIXTURES
from rwsp.targets import read_regular, require_hash, strict_json

ROOT = Path(__file__).resolve().parent.parent
FIXED = {'execution_enabled':True,'attempts_per_fixture':1,'stop_on_first_failure':True,
         'retries':0,'total_wall_seconds':240,'minimum_launch_reserve_seconds':90,
         'min_available_host_memory_bytes':8589934592,'min_free_disk_bytes':1073741824,
         'cleanup_required_after_every_fixture':True,'seccomp_required':True,
         'fixture_order':[fixture.name for fixture in FIXTURES]}
LIMITS = {'wall_seconds':15,'cpu_seconds':5,'memory_bytes':2147483648,'pids':32,
          'scratch_bytes':67108864,'output_bytes':25165824}


def repository_path(value: str) -> Path:
    if not isinstance(value,str) or not value or Path(value).is_absolute() or '..' in Path(value).parts:
        raise ValueError('expected repository-relative pinned path')
    return ROOT/value


def prepare(protocol_path: Path) -> tuple:
    """Check all policy, source, preflight and fixture pins before hostile launch."""
    protocol = committed_protocol(protocol_path)
    require_constants(protocol,FIXED)
    table = protocol['runtime']
    names = {field.name for field in fields(sandbox.Runtime)}
    values = {name:table[name] for name in names}
    for name in ('python_prefix','site_packages'):
        values[name] = Path(values[name])
    runtime = sandbox.Runtime(**values)
    require_constants(vars(runtime),LIMITS)
    require_constants(table,sandbox.frozen_policy(runtime))
    # The syscall policy is FIXED by trusted implementation, never chosen in jobs.
    policy_function = getattr(sandbox,'syscall_policy_digest',None)
    if not callable(policy_function):
        raise ValueError('approved fixed seccomp implementation unavailable')
    policy_hash = policy_function()
    require_hash(policy_hash)
    require_constants(protocol,{'seccomp_policy_sha256':policy_hash,
                                'boundary_sha256':sandbox.boundary_digest(runtime)})
    pins = {fixture.name:hashlib.sha256(fixture.source).hexdigest() for fixture in FIXTURES}
    if protocol.get('fixture_sha256') != pins:
        raise ValueError('fixed fixture source pins mismatch')
    preflight_path = repository_path(protocol['preflight_manifest'])
    preflight_protocol = repository_path(protocol['preflight_protocol'])
    preflight_bytes = read_regular(preflight_path,1048576)
    for data,key in ((preflight_bytes,'preflight_manifest_sha256'),
                     (read_regular(preflight_protocol,1048576),'preflight_protocol_sha256')):
        require_hash(protocol[key])
        if hashlib.sha256(data).hexdigest() != protocol[key]:
            raise ValueError('preflight artifact/protocol pin mismatch')
    frozen_preflight = committed_protocol(preflight_protocol)
    require_constants(frozen_preflight,sandbox.frozen_policy(runtime))
    attestation = strict_json(preflight_bytes)
    require_constants(attestation,{'accepted':True,'status':'ok','seccomp_required':True,
                                   'seccomp_active':True,'seccomp_policy_sha256':policy_hash,
                                   'boundary_sha256':protocol['boundary_sha256'],
                                   'protocol_sha256':protocol['preflight_protocol_sha256']})
    if attestation.get('cleanup',{}).get('confirmed') is not True:
        raise ValueError('preflight whole-cgroup cleanup missing')
    sources = sorted((ROOT/'rwsp').glob('*.py'))
    provenance = capture([*sources,ROOT/'pyproject.toml',ROOT/'uv.lock',
                          protocol_path.resolve(),preflight_protocol])
    return protocol,runtime,attestation,provenance


def json_evidence(value):
    """Keep exact worker bytes in raw evidence, including malformed UTF-8 output."""
    if isinstance(value,bytes):
        return {'encoding':'base64','data':base64.b64encode(value).decode('ascii')}
    if isinstance(value,dict):
        return {key:json_evidence(item) for key,item in value.items()}
    if isinstance(value,(list,tuple)):
        return [json_evidence(item) for item in value]
    return value


def append_evidence(stream, value: dict) -> None:
    stream.write(json.dumps(json_evidence(value),allow_nan=False)+'\n')
    stream.flush();os.fsync(stream.fileno())


def store_summary(output: Path, summary: dict) -> None:
    """Atomic replacement retains reserved interrupted evidence until full write."""
    temporary = output/'summary.pending'
    with temporary.open('x') as stream:
        json.dump(json_evidence(summary),stream,indent=2,allow_nan=False)
        stream.write('\n');stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,output/'summary.json')
    descriptor = os.open(output,os.O_RDONLY|os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def resources_valid(resources: dict, protocol: dict) -> bool:
    memory,disk = resources.get('memory'),resources.get('disk')
    return (isinstance(memory,dict) and type(memory.get('available_bytes')) is int
            and memory['available_bytes'] >= protocol['min_available_host_memory_bytes']
            and isinstance(disk,dict) and type(disk.get('free_bytes')) is int
            and disk['free_bytes'] >= protocol['min_free_disk_bytes'])


def execute(prepared: tuple, output: Path, started: float, raw, results, summary: dict) -> None:
    protocol,runtime,attestation,provenance = prepared
    summary['provenance'] = provenance
    for fixture in FIXTURES:
        remaining = protocol['total_wall_seconds']-(time.monotonic()-started)
        if remaining < protocol['minimum_launch_reserve_seconds']:
            summary['failure'] = {'status':'budget_exhausted','next_fixture':fixture.name,
                                  'remaining_seconds':remaining}
            return
        resources = resource_snapshot(ROOT)
        if not resources_valid(resources,protocol):
            summary['failure'] = {'status':'resource_failure','next_fixture':fixture.name,
                                  'resources_before':resources}
            return
        # Metadata/resource checks consume total budget too; reserve again before launch.
        if protocol['total_wall_seconds']-(time.monotonic()-started) < protocol['minimum_launch_reserve_seconds']:
            summary['failure'] = {'status':'budget_exhausted','next_fixture':fixture.name}
            return
        before = time.monotonic()
        summary['attempted_fixtures'] += 1
        try:
            record = sandbox.run_candidate(runtime,{'candidate.py':fixture.source},attestation)
        except Exception as error:
            record = {'status':'error','error_type':type(error).__name__,
                      'error':str(error)[:2000],'cleanup':{'confirmed':False}}
        envelope = {'fixture':fixture.name,'record':record,'resources_before':resources,
                    'wall_seconds':time.monotonic()-before}
        append_evidence(raw,envelope)  # Durable unmodified result BEFORE assessment.
        elapsed = time.monotonic()-started
        if elapsed > protocol['total_wall_seconds']:
            append_evidence(results,{**envelope,'accepted':False,'assessed':False,
                                     'reason':'budget_exhausted_after_return'})
            summary['failure'] = {'status':'budget_exhausted','fixture':fixture.name,
                                  'elapsed_seconds':elapsed,'stage':'after_return'}
            return
        accepted,reason = assess_fixture(fixture,record,runtime)
        append_evidence(results,{**envelope,'accepted':accepted,'reason':reason})
        if not accepted:
            summary['failure'] = {'status':'fixture_failed','fixture':fixture.name,'reason':reason}
            return
        summary['accepted_fixtures'] += 1


def run(protocol_path: Path, output: Path) -> dict:
    started = time.monotonic()
    # Exclusive reservation consumes this attempt even if preparation fails/interrupted.
    output.mkdir(parents=True,exist_ok=False)
    summary = {'complete':False,'expected_fixtures':len(FIXTURES),'attempted_fixtures':0,
               'accepted_fixtures':0,'unattempted_fixtures':len(FIXTURES),'provenance':None,
               'failure':{'status':'interrupted_before_completion'},'protocol_sha256':None}
    store_summary(output,summary)
    try:
        with (output/'raw-results.jsonl').open('x') as raw, (output/'results.jsonl').open('x') as results:
            summary['protocol_sha256'] = digest(protocol_path)
            prepared = prepare(protocol_path)
            summary['failure'] = None
            execute(prepared,output,started,raw,results,summary)
    except BaseException as error:
        summary['failure'] = {'status':'infrastructure_failure','error_type':type(error).__name__,
                              'error':str(error)[:2000]}
    summary.update(unattempted_fixtures=len(FIXTURES)-summary['attempted_fixtures'],
                   wall_seconds=time.monotonic()-started)
    if summary['failure'] is None and summary['wall_seconds'] > FIXED['total_wall_seconds']:
        summary['failure'] = {'status':'budget_exhausted','stage':'final_acceptance',
                              'elapsed_seconds':summary['wall_seconds']}
    summary['complete'] = summary['accepted_fixtures'] == len(FIXTURES) and summary['failure'] is None
    store_summary(output,summary)
    return summary


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('protocol',type=Path);parser.add_argument('output',type=Path)
    arguments = parser.parse_args()
    report = run(arguments.protocol,arguments.output)
    print(json.dumps(report))
    raise SystemExit(0 if report['complete'] else 1)
