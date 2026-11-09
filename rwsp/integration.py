"""Trusted registered-snapshot consistency check against frozen ungraded prefixes."""
from dataclasses import asdict
import hashlib
import ast
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
if __package__ in (None, ''):
    sys.path.insert(0, str(ROOT))

from rwsp import prefix
from rwsp.provenance import capture, digest, require_constants
from rwsp.registry import Registry
from rwsp.targets import (TargetSpec, TensorSpec, canonical_json, read_regular,
                          strict_json, tensor_sha256, validate_patch_bytes)

FIXED = {**prefix.FIXED, 'id':'exp-phase2-registered-prefix-integration',
         'max_relative_frobenius':0.11, 'max_patch_bytes':16777216,
         'oracle_sha256':'6eb21dfeb8fdd96a37ece7244030a40e1c404e7689fdae4e61b09a63020f0e2c',
         'oracle_size_bytes':38475,
         'historical_commit':'7af0eeee7e613c0e35ecb435be16fbe744f5067c'}


def validate_oracle(records: list, selected: list, hashes: dict) -> dict:
    """Validate complete, ordered eight-call coverage before any model is loaded."""
    from rwsp.replay import INSTRUCTION
    if len(records) != 8 or tuple(row['id'] for row in selected) != prefix.IDS:
        raise ValueError('oracle selection/coverage mismatch')
    result = {}
    for index, row in enumerate(selected):
        prompt_hash = hashlib.sha256((row['problem']+'\n'+INSTRUCTION).encode()).hexdigest()
        for offset, arm in enumerate(('base','patch')):
            record = records[index*2+offset]
            expected = {'id':row['id'], 'arm':arm, 'sample':0, 'seed':index*1000,
                        'status':'ok', 'prompt_text_sha256':prompt_hash}
            require_constants(record, expected)
            prefix.validate_prefix(record, hashes[arm])
            if type(record.get('prompt_tokens')) is not int or not 0 < record['prompt_tokens'] <= 2048:
                raise ValueError('invalid oracle prompt token count')
            result[row['id'],arm] = record
    return result


def compare_record(record: dict, oracle: dict, expected_hashes: dict) -> None:
    """Require exact returned tokens and termination; elapsed time is not compared."""
    prefix.validate_prefix(record, expected_hashes)
    fields = ('status','token_ids','live_tensor_sha256','prompt_tokens','generated_tokens',
              'finish_reason','eos_suppressed_for_throughput')
    require_constants(record, {field:oracle[field] for field in fields})


def target_from_spec(specification: dict) -> TargetSpec:
    value = dict(specification['target'])
    value['tensors'] = tuple(TensorSpec(**{**item, 'shape':tuple(item['shape'])})
                             for item in value['tensors'])
    target = TargetSpec(**value)
    if target.sha256 != specification['target_sha256']:
        raise ValueError('snapshot target identity mismatch')
    return target


def apply_registered(model, registry: Registry, object_id: str, target: TargetSpec, arm: str) -> tuple:
    """Validate before mutation; apply snapshot then restore SAME model on base arm."""
    import torch
    if arm not in ('base','patch'):
        raise ValueError('unknown integration arm')
    base = {spec.name:model.get_parameter(spec.name).detach().clone() for spec in target.tensors}
    patch = registry.load(object_id, target, base)
    replacements = patch.tensors()
    expected = {spec.name:spec.base_sha256 for spec in target.tensors}
    expected.update({change.name:change.replacement_sha256 for change in patch.changes})
    with torch.no_grad():
        for name, tensor in replacements.items():
            model.get_parameter(name).copy_(tensor)
    applied = {spec.name:tensor_sha256(model.get_parameter(spec.name)) for spec in target.tensors}
    if applied != expected:
        raise ValueError('live registered snapshot mismatch')
    evidence = {'snapshot_object_id':object_id, 'target_sha256':target.sha256,
                'payload_sha256':patch.payload_sha256, 'applied_tensor_sha256':applied,
                'rollback_performed':arm == 'base', 'restored_tensor_sha256':None}
    if arm == 'base':
        restored = registry.rollback(None, target, base)
        with torch.no_grad():
            for name, tensor in restored.items():
                model.get_parameter(name).copy_(tensor)
        hashes = {spec.name:tensor_sha256(model.get_parameter(spec.name)) for spec in target.tensors}
        if hashes != {spec.name:spec.base_sha256 for spec in target.tensors}:
            raise ValueError('live same-model rollback mismatch')
        evidence['restored_tensor_sha256'] = hashes
    else:
        hashes = applied
    return hashes, evidence


def verify_history(manifest: dict, protocol: dict) -> None:
    """Verify historical git objects, not changed working-copy Phase1 source files."""
    commit = protocol['historical_commit']
    if manifest['code_commit'] != commit:
        raise ValueError('historical commit mismatch')
    sources = manifest['verified_sources']
    if {name:item['sha256'] for name,item in sources.items()} != manifest['runtime']['source_sha256']:
        raise ValueError('historical source declarations disagree')
    for name, spec in sources.items():
        # Names cannot inject git revisions or escape the pinned repository tree.
        if name.startswith('/') or '..' in Path(name).parts or ':' in name:
            raise ValueError('invalid historical source path')
        data = subprocess.check_output(['git','show',f'{commit}:{name}'],cwd=ROOT)
        if len(data) != spec['size_bytes'] or hashlib.sha256(data).hexdigest() != spec['sha256']:
            raise ValueError('historical source hash mismatch')
    for spec in manifest['artifacts']:
        data = read_regular(ROOT/spec['path'], 2*1024*1024)
        if len(data) != spec['size_bytes'] or hashlib.sha256(data).hexdigest() != spec['sha256']:
            raise ValueError('historical artifact mismatch')



def verify_decoding_seam(commit: str) -> None:
    """Historical generation AST may differ only by the explicit trusted loader seam."""
    old = subprocess.check_output(['git','show',f'{commit}:rwsp/replay.py'],cwd=ROOT,text=True)
    before = next(node for node in ast.parse(old).body if isinstance(node,ast.FunctionDef) and node.name == 'completion')
    after = next(node for node in ast.parse((ROOT/'rwsp/replay.py').read_text()).body
                 if isinstance(node,ast.FunctionDef) and node.name == 'completion')
    if ([arg.arg for arg in after.args.kwonlyargs] != ['target_loader']
            or len(after.args.kw_defaults) != 1
            or not isinstance(after.args.kw_defaults[0],ast.Name)
            or after.args.kw_defaults[0].id != 'load_target'):
        raise ValueError('unexpected replay loader seam')
    after.args.kwonlyargs = [];after.args.kw_defaults = []
    for node in ast.walk(after):
        if isinstance(node,ast.Name) and node.id == 'target_loader':
            node.id = 'load_target'
    if ast.dump(before,include_attributes=False) != ast.dump(after,include_attributes=False):
        raise ValueError('historical decoding body changed beyond trusted loader seam')


def prepare(protocol_path: Path) -> tuple:
    """Pin code, oracle, snapshot policy and every source input before first forward."""
    protocol, _, selected, hashes = prefix.prepare(protocol_path)
    require_constants(protocol, FIXED)
    extras = [ROOT/protocol['oracle_manifest'], ROOT/protocol['snapshot_spec']]
    provenance = capture([*sorted((ROOT/'rwsp').glob('*.py')),ROOT/'pyproject.toml',ROOT/'uv.lock',
                          ROOT/protocol['inputs_manifest'],ROOT/protocol['selection'],protocol_path,*extras])
    for key in ('oracle_manifest','snapshot_spec'):
        if digest(ROOT/protocol[key]) != protocol[key+'_sha256']:
            raise ValueError(f'{key} hash mismatch')
    manifest = strict_json(read_regular(ROOT/protocol['oracle_manifest'],65536))
    verify_history(manifest,protocol)
    verify_decoding_seam(protocol['historical_commit'])
    if manifest['runtime']['installed_versions'] != provenance['installed_versions']:
        raise ValueError('oracle installed runtime differs from integration')
    raw = read_regular(ROOT/protocol['oracle'],protocol['oracle_size_bytes'])
    if len(raw) != protocol['oracle_size_bytes'] or hashlib.sha256(raw).hexdigest() != protocol['oracle_sha256']:
        raise ValueError('oracle byte identity mismatch')
    records = [strict_json(line) for line in raw.splitlines()]
    oracle = validate_oracle(records,selected,hashes)
    specification = strict_json(read_regular(ROOT/protocol['snapshot_spec'],65536))
    target = target_from_spec(specification)
    if (specification['source_model_revision'] != protocol['model_revision']
            or digest(ROOT/'artifacts/phase1/target/config.json') != specification['source_config_sha256']):
        raise ValueError('snapshot source model/config identity mismatch')
    if {spec.name:spec.base_sha256 for spec in target.tensors} != hashes['base']:
        raise ValueError('snapshot base specification disagrees with published identity')
    require_constants(asdict(target), {'max_relative_frobenius':protocol['max_relative_frobenius'],
                                       'max_patch_bytes':protocol['max_patch_bytes']})
    return protocol,provenance,selected,hashes,oracle,specification


def build_snapshot(protocol: dict, specification: dict, registry_path: Path) -> str:
    """Reconstruct only selected tensors, validate typed ingress and register snapshot."""
    from safetensors import safe_open
    from safetensors.torch import save
    from rwsp.replay_patch import reconstruct_patch, SAFETENSORS_NAME
    target = target_from_spec(specification)
    base_path = ROOT/'artifacts/phase1/target'/SAFETENSORS_NAME
    if digest(base_path) != target.checkpoint_sha256:
        raise ValueError('snapshot source checkpoint mismatch')
    with safe_open(base_path,framework='pt',device='cpu') as source:
        base = {spec.name:source.get_tensor(spec.name) for spec in target.tensors}
    edit = ROOT/'artifacts/phase1/upstream/exp8_math/runs/p50c/edit'
    payload = save(reconstruct_patch(base_path,edit/'edit.npz',ROOT/protocol['patch_manifest']))
    if len(payload) != specification['payload_size_bytes'] or hashlib.sha256(payload).hexdigest() != specification['payload_sha256']:
        raise ValueError('reconstructed snapshot bytes mismatch')
    envelope = canonical_json({'schema_version':1,'base_checkpoint_sha256':target.checkpoint_sha256,
                               'payload_sha256':specification['payload_sha256']})
    patch = validate_patch_bytes(envelope,payload,target,base)
    object_id = Registry(registry_path).store(patch)
    if object_id != specification['snapshot_object_id']:
        raise ValueError('registered snapshot object mismatch')
    return object_id


def completion(job: dict) -> dict:
    """Fixed trusted loader closure; no callable, module or generated code from jobs."""
    from rwsp.provenance import verify_child
    from rwsp.replay import completion as generate, load_target
    verify_child(job)
    specification = strict_json(read_regular(ROOT/job['snapshot_spec'],65536))
    if digest(ROOT/job['snapshot_spec']) != job['snapshot_spec_sha256']:
        raise ValueError('snapshot policy changed after preparation')
    target = target_from_spec(specification)
    evidence = {}
    def registered_loader(arm):
        model, _ = load_target('base')
        hashes, verified = apply_registered(model,Registry(Path(job['registry_path'])),
                                            specification['snapshot_object_id'],target,arm)
        evidence.update(verified)
        return model,hashes
    if job.get('action') is not None:
        raise ValueError('integration has no alternate actions')
    result = generate(job,target_loader=registered_loader)
    evidence['worker_pid'] = os.getpid()
    result['snapshot_evidence'] = evidence
    return result


def validate_snapshot_evidence(record: dict, specification: dict, hashes: dict, arm: str) -> None:
    expected = {'snapshot_object_id':specification['snapshot_object_id'],
                'target_sha256':specification['target_sha256'],
                'payload_sha256':specification['payload_sha256'],
                'applied_tensor_sha256':hashes['patch'], 'rollback_performed':arm == 'base',
                'restored_tensor_sha256':hashes['base'] if arm == 'base' else None}
    require_constants(record.get('snapshot_evidence',{}),expected)
    pid = record['snapshot_evidence'].get('worker_pid')
    if type(pid) is not int or pid <= 0 or pid == os.getpid():
        raise ValueError('fresh trusted worker PID missing')


def integration_job(protocol: dict, provenance: dict, row: dict, index: int,
                    arm: str, remaining: float, registry_path: Path) -> dict:
    job = {key:protocol[key] for key in ('mode','max_new_tokens','max_input_tokens',
           'presence_penalty','temperature','top_p','top_k')}
    job.update(inputs_manifest=protocol['inputs_manifest'],
               inputs_manifest_sha256=protocol['inputs_manifest_sha256'],
               source_sha256=provenance['source_sha256'],arm=arm,problem=row['problem'],
               seed=index*1000,generation_seconds=min(110,max(1,remaining-10)),
               registry_path=str(registry_path),snapshot_spec=protocol['snapshot_spec'],
               snapshot_spec_sha256=protocol['snapshot_spec_sha256'])
    return job


def launch(protocol: dict, job: dict, path: Path, remaining: float) -> dict:
    """Reuse resource gates/budgets with an entrypoint fixed by trusted source."""
    return prefix.launch(protocol,job,path,remaining,child_script=Path(__file__).resolve())


def persist(record: dict, reference: dict, specification: dict, hashes: dict, arm: str, raw, validated) -> None:
    """Flush untouched evidence before exact compatibility checks, preserving failures."""
    raw.write(json.dumps(record)+'\n');raw.flush()
    if record['status'] == 'ok':
        try:
            compare_record(record,reference,hashes[arm])
            validate_snapshot_evidence(record,specification,hashes,arm)
        except (ValueError,KeyError,TypeError) as error:
            record.update(status='integration_mismatch',error=str(error)[:2000])
    validated.write(json.dumps(record)+'\n');validated.flush()


def generate(prepared: tuple, output: Path, started: float):
    from rwsp.replay import INSTRUCTION
    protocol,provenance,selected,hashes,oracle,specification = prepared
    registry_path = (output/'registry').resolve()
    build_snapshot(protocol,specification,registry_path)
    with tempfile.TemporaryDirectory() as temporary, (output/'raw-prefixes.jsonl').open('x') as raw, (output/'prefixes.jsonl').open('x') as validated:
        for index,row in enumerate(selected):
            for arm in ('base','patch'):
                remaining = protocol['total_wall_seconds']-(time.monotonic()-started)
                if remaining <= 0:
                    return
                job = integration_job(protocol,provenance,row,index,arm,remaining,registry_path)
                record = launch(protocol,job,Path(temporary)/'job.json',remaining)
                record.update(id=row['id'],arm=arm,sample=0,seed=job['seed'],
                              prompt_text_sha256=hashlib.sha256((row['problem']+'\n'+INSTRUCTION).encode()).hexdigest())
                persist(record,oracle[row['id'],arm],specification,hashes,arm,raw,validated)
                yield record
                if record['status'] != 'ok':
                    return


def run(protocol_path: Path, output: Path) -> dict:
    return prefix.run(protocol_path,output,prepare_inputs=prepare,generate_records=generate,
                      scope='Registered snapshot engineering compatibility only; no quality or sandbox acceptance claim.')


def main() -> int:
    from rwsp.provenance import experiment_cli
    return experiment_cli(__doc__,completion,run)


if __name__ == '__main__':
    raise SystemExit(main())
