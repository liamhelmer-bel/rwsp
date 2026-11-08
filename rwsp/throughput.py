"""One forced-length, unscored CPU throughput calibration; no benchmark inputs."""
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parent.parent


def run(protocol_path: Path, output: Path) -> dict:
    from rwsp.operational import committed_protocol,verify_files,bounded_worker
    from rwsp.provenance import capture,digest,verify_target_directory,require_constants,CPU_CONSTANTS
    from rwsp.doctor import resource_snapshot
    start=time.monotonic()
    protocol=committed_protocol(protocol_path)
    require_constants(protocol,{**CPU_CONSTANTS,'mode':'greedy','seed':0,'max_new_tokens':2048,'min_new_tokens':2048,'presence_penalty':0.0})
    manifest=ROOT/protocol['inputs_manifest']
    provenance=capture([*sorted((ROOT/'rwsp').glob('*.py')),ROOT/'uv.lock',ROOT/'pyproject.toml',protocol_path,manifest])
    verify_files(manifest);verify_target_directory(manifest)
    snapshot=resource_snapshot(ROOT)
    output.mkdir(parents=True,exist_ok=False)
    if (snapshot['memory'] is None or snapshot['memory']['available_bytes']<protocol['min_available_memory_bytes']
            or snapshot['disk'] is None or snapshot['disk']['free_bytes']<protocol['min_free_disk_bytes']):
        record={'status':'resource_failure'}
    else:
        for entry in json.loads(manifest.read_text())['files']: (ROOT/entry['path']).chmod(0o444)
        job={key:protocol[key] for key in ['mode','max_new_tokens','max_input_tokens','presence_penalty','seed']}
        job.update(action='throughput',problem=protocol['prompt'],inputs_manifest=protocol['inputs_manifest'],
            inputs_manifest_sha256=digest(manifest),source_sha256=provenance['source_sha256'],
            generation_seconds=protocol['total_wall_seconds']-10)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'job.json';path.write_text(json.dumps(job))
            record=bounded_worker([sys.executable,'-I',str(Path(__file__).resolve()),'--child',str(path)],
                max(0.1,protocol['total_wall_seconds']-(time.monotonic()-start)),protocol['max_output_bytes'])
    (output/'raw.json').write_text(json.dumps(record,indent=2)+'\n')
    complete=record['status']=='ok' and record.get('generated_tokens')==protocol['max_new_tokens']
    summary={'complete':complete,'record':record,'resources_before':snapshot,'provenance':provenance,
        'protocol_sha256':digest(protocol_path),'wall_seconds':time.monotonic()-start,
        'scope':'unscored generic-prompt forced-length calibration; EOS suppressed; not math quality or long-context full-run throughput'}
    if complete: summary['generation_tokens_per_second']=record['generated_tokens']/record['generation_seconds']
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


def main() -> int:
    sys.path.insert(0,str(ROOT))
    from rwsp.provenance import experiment_cli
    from rwsp.replay import completion
    return experiment_cli(__doc__,completion,run)


if __name__=='__main__': raise SystemExit(main())
