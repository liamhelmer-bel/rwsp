"""Ungraded, bounded CPU token prefixes for same-backend engineering checks."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from rwsp.doctor import resource_snapshot
from rwsp.operational import bounded_worker, committed_protocol, verify_files
from rwsp.provenance import CPU_CONSTANTS, capture, digest, require_constants, verify_target_directory

FIXED = {**CPU_CONSTANTS, 'mode':'greedy', 'samples':1, 'seed':0, 'max_new_tokens':256,
         'max_input_tokens':2048, 'presence_penalty':1.5, 'completion_wall_seconds':120,
         'total_wall_seconds':1200, 'arms':['base','patch'], 'maximum_completion_calls':8}
IDS = ('test/number_theory/417.json', 'test/algebra/224.json',
       'test/algebra/1199.json', 'test/prealgebra/1298.json')


def prepare(protocol_path: Path) -> tuple:
    """Verify committed inputs and retain only problem IDs/text, never gold, for jobs."""
    protocol = committed_protocol(protocol_path)
    require_constants(protocol, FIXED)
    paths = [*sorted((ROOT/'rwsp').glob('*.py')), ROOT/'pyproject.toml', ROOT/'uv.lock',
             ROOT/protocol['inputs_manifest'], ROOT/protocol['selection'], protocol_path]
    provenance = capture(paths)
    for field, path in [('inputs_manifest_sha256',protocol['inputs_manifest']),
                        ('runtime_lock_sha256','uv.lock'), ('selection_sha256',protocol['selection'])]:
        if digest(ROOT/path) != protocol[field]:
            raise ValueError(f'{field} mismatch')
    verify_files(ROOT/protocol['inputs_manifest'])
    verify_target_directory(ROOT/protocol['inputs_manifest'])
    selection = json.loads((ROOT/protocol['selection']).read_text())['ids']
    if tuple(selection) != IDS:
        raise ValueError('prefix selection differs from frozen first four IDs')
    rows = [json.loads(line) for line in (ROOT/protocol['dataset']).read_text().splitlines()]
    selected = []
    for identifier in selection:
        matches = [row for row in rows if row['unique_id'] == identifier]
        if len(matches) != 1 or not isinstance(matches[0]['problem'], str):
            raise ValueError('selected problem missing, duplicate or invalid')
        selected.append({'id':identifier, 'problem':matches[0]['problem']})
    specs = json.loads((ROOT/protocol['patch_manifest']).read_text())['tensors']
    hashes = {arm:{s['name']:s['edited_sha256' if arm == 'patch' else 'base_sha256']
                   for s in specs} for arm in protocol['arms']}
    return protocol, provenance, selected, hashes


def validate_prefix(record: dict, expected_hashes: dict) -> None:
    """Only returned EOS/length prefixes with exact live tensors qualify; never grade."""
    tokens = record.get('token_ids')
    if (not isinstance(tokens, list) or not 1 <= len(tokens) <= FIXED['max_new_tokens']
            or any(type(token) is not int or token < 0 for token in tokens)
            or type(record.get('generated_tokens')) is not int
            or record.get('generated_tokens') != len(tokens)):
        raise ValueError('invalid prefix token IDs/count')
    reason = record.get('finish_reason')
    if reason == 'stop':
        if tokens[-1] not in FIXED['eos_token_ids']:
            raise ValueError('stop prefix lacks terminal EOS')
    elif reason != 'length' or len(tokens) != FIXED['max_new_tokens'] or tokens[-1] in FIXED['eos_token_ids']:
        raise ValueError('prefix did not return EOS or full token cap')
    if record.get('live_tensor_sha256') != expected_hashes:
        raise ValueError('prefix live tensor identity mismatch')
    if record.get('eos_suppressed_for_throughput') is not False:
        raise ValueError('prefix EOS behavior not verified')


def launch(protocol: dict, job: dict, path: Path, remaining: float, *, child_script: Path | None = None) -> dict:
    """Resource preflight and one existing bounded fresh-process generation."""
    snapshot = resource_snapshot(ROOT)
    if (snapshot['memory'] is None or snapshot['memory']['available_bytes'] < protocol['min_available_memory_bytes']
            or snapshot['disk'] is None or snapshot['disk']['free_bytes'] < protocol['min_free_disk_bytes']):
        return {'status':'resource_failure', 'resources_before':snapshot}
    path.write_text(json.dumps(job))
    before = time.monotonic()
    record = bounded_worker([sys.executable,'-I',str(child_script or Path(__file__).resolve()),
                             '--child',str(path)], min(120,remaining), protocol['max_output_bytes'])
    record.update(wall_seconds=time.monotonic()-before,resources_before=snapshot)
    return record


def persist_prefix(record: dict, expected_hashes: dict, raw, stream) -> None:
    """Flush untouched worker evidence before applying the engineering contract."""
    raw.write(json.dumps(record)+'\n'); raw.flush()
    if record['status'] == 'ok':
        try:
            validate_prefix(record, expected_hashes)
        except ValueError as error:
            record.update(status='invalid_prefix',error=str(error))
    stream.write(json.dumps(record)+'\n'); stream.flush()


def generate(prepared: tuple, output: Path, started: float):
    """Persist raw records before validation and stop immediately on any failed gate."""
    from rwsp.replay import INSTRUCTION
    protocol, provenance, selected, hashes = prepared
    with tempfile.TemporaryDirectory() as temp, (output/'raw-prefixes.jsonl').open('x') as raw, (output/'prefixes.jsonl').open('x') as stream:
        for index, row in enumerate(selected):
            for arm in protocol['arms']:
                remaining = protocol['total_wall_seconds'] - (time.monotonic()-started)
                if remaining <= 0:
                    return
                job = {key:protocol[key] for key in ['mode','max_new_tokens','max_input_tokens',
                       'presence_penalty','temperature','top_p','top_k']}
                job.update(inputs_manifest=protocol['inputs_manifest'],
                           inputs_manifest_sha256=protocol['inputs_manifest_sha256'],
                           source_sha256=provenance['source_sha256'], arm=arm,
                           problem=row['problem'], seed=protocol['seed']+1000*index,
                           generation_seconds=min(110,max(1,remaining-10)))
                record = launch(protocol,job,Path(temp)/'job.json',remaining)
                record.update(id=row['id'],arm=arm,sample=0,seed=job['seed'],
                              prompt_text_sha256=hashlib.sha256((row['problem']+'\n'+INSTRUCTION).encode()).hexdigest())
                persist_prefix(record,hashes[arm],raw,stream)
                yield record
                if record['status'] != 'ok':
                    return


def run(protocol_path: Path, output: Path, *, prepare_inputs=None, generate_records=None,
        scope: str | None = None) -> dict:
    started = time.monotonic()
    output.mkdir(parents=True,exist_ok=False)
    records, provenance, failure = [], None, None
    try:
        prepared = (prepare_inputs or prepare)(protocol_path)
        provenance = prepared[1]
        for record in (generate_records or generate)(prepared,output,started):
            records.append(record)
    except Exception as error:
        failure = {'status':'error','error_type':type(error).__name__,'error':str(error)[:2000]}
    completed = sum(record['status'] == 'ok' for record in records)
    summary = {'complete':completed == 8 and failure is None, 'expected_prefixes':8,
               'attempted_prefixes':len(records), 'completed_prefixes':completed,
               'missing_prefixes':8-completed, 'failure':failure,
               'wall_seconds':time.monotonic()-started, 'provenance':provenance,
               'protocol_sha256':digest(protocol_path), 'run_utc':datetime.now(timezone.utc).isoformat(),
               'scope':scope or 'Ungraded partial-thinking engineering prefixes only; no quality or replication claim.'}
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


def main() -> int:
    from rwsp.provenance import experiment_cli
    from rwsp.replay import completion
    return experiment_cli(__doc__,completion,run)


if __name__ == '__main__':
    raise SystemExit(main())
