"""Fail closed on dirty executable inputs and mismatched locked runtime versions."""
import hashlib
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT=Path(__file__).resolve().parent.parent


def digest(path: Path) -> str:
    with path.open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()


def capture(paths: list[Path]) -> dict:
    sources={}
    for path in paths:
        relative=path.resolve().relative_to(ROOT)
        frozen=subprocess.check_output(['git','show',f'HEAD:{relative}'],cwd=ROOT)
        if frozen!=path.read_bytes(): raise ValueError(f'uncommitted executable input: {relative}')
        sources[str(relative)]=hashlib.sha256(frozen).hexdigest()
    lock=tomllib.loads((ROOT/'uv.lock').read_text())
    versions={name:version(name) for name in ['torch','transformers','tokenizers','safetensors','numpy','math-verify']}
    for name,installed in versions.items():
        allowed={p['version'] for p in lock['package'] if p['name']==name}
        if installed not in allowed: raise ValueError(f'installed {name} differs from lock')
    return {'code_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'source_sha256':sources,'installed_versions':versions,'python':sys.version,'executable':sys.executable}


def verify_child(job: dict) -> None:
    from rwsp.operational import verify_files
    manifest=ROOT/job['inputs_manifest']
    if digest(manifest)!=job['inputs_manifest_sha256']: raise ValueError('input manifest changed after verification')
    verify_files(manifest)
    for name,expected in job['source_sha256'].items():
        if digest(ROOT/name)!=expected: raise ValueError('source changed after verification')


def experiment_cli(description: str, worker, runner) -> int:
    """Shared trusted-pilot CLI; child receives JSON data, never executable code."""
    import argparse
    import json
    import resource
    parser=argparse.ArgumentParser(description=description)
    parser.add_argument('protocol',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--child',action='store_true')
    args=parser.parse_args()
    try:
        if args.child:
            resource.setrlimit(resource.RLIMIT_AS,(24*2**30,24*2**30))
            resource.setrlimit(resource.RLIMIT_FSIZE,(1048576,1048576))
            result=worker(json.loads(args.protocol.read_text()))
        else:
            result=runner(args.protocol,args.output)
    except Exception as error:
        result={'status':'error','error_type':type(error).__name__,'error':str(error)[:2000]}
    print(json.dumps(result))
    return 0 if result.get('complete',result.get('status')=='ok') else 1
