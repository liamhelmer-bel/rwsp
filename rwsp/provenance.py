"""Fail closed on dirty executable inputs and mismatched locked runtime versions."""
import hashlib
from importlib.metadata import distributions
from pathlib import Path
import subprocess
import sys
import tomllib
import re

ROOT=Path(__file__).resolve().parent.parent
CPU_CONSTANTS={'threads':4,'interop_threads':4,'address_space_gib':24,'max_output_bytes':1048576,
    'eos_token_ids':[248046,248044],'pad_token_id':248044,'thinking':True,'dtype':'bfloat16',
    'backend':'cpu_transformers_full_multimodal_checkpoint_text_inputs'}


def require_constants(protocol: dict, expected: dict) -> None:
    """Refuse frozen declarations that disagree with this trusted implementation."""
    for name,value in expected.items():
        actual=protocol.get(name)
        if type(actual) is not type(value) or actual!=value:
            raise ValueError(f'protocol {name} differs from fixed runner constant')


def digest(path: Path) -> str:
    with path.open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()


def capture(paths: list[Path], *, lock_path: Path | None = None, venv_path: Path | None = None) -> dict:
    sources={}
    for path in paths:
        relative=path.resolve().relative_to(ROOT)
        frozen=subprocess.check_output(['git','show',f'HEAD:{relative}'],cwd=ROOT)
        if frozen!=path.read_bytes(): raise ValueError(f'uncommitted executable input: {relative}')
        sources[str(relative)]=hashlib.sha256(frozen).hexdigest()
    lock_path=lock_path or ROOT/'uv.lock'
    venv_path=venv_path or ROOT/'.venv'
    lock=tomllib.loads(lock_path.read_text())
    normalize=lambda name:re.sub(r'[-_.]+','-',name).lower()
    versions={normalize(dist.metadata['Name']):dist.version for dist in distributions()}
    # Installer-only extras never participate in inference, rendering or grading.
    installer_extras={'pip','setuptools','wheel'}
    for name,installed in versions.items():
        allowed={p['version'] for p in lock['package'] if normalize(p['name'])==name}
        if not allowed and name in installer_extras: continue
        if installed not in allowed: raise ValueError(f'installed {name} differs from lock')
    required={'torch','transformers','tokenizers','safetensors','numpy','math-verify','jinja2',
              'sympy','latex2sympy2-extended','antlr4-python3-runtime','huggingface-hub'}
    if not required<=versions.keys(): raise ValueError('required locked runtime package missing')
    if Path(sys.prefix).resolve()!=venv_path.resolve(): raise ValueError('runtime must use project .venv')
    return {'code_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'source_sha256':sources,'installed_versions':versions,'python':sys.version,'executable':sys.executable,
            'runtime_lock':str(lock_path.relative_to(ROOT)),'runtime_venv':str(venv_path.relative_to(ROOT))}


def verify_target_directory(manifest_path: Path) -> None:
    """Reject unpinned files HF might load; downloader .cache is metadata only."""
    import json
    target=ROOT/'artifacts/phase1/target'
    expected={Path(item['path']).name for item in json.loads(manifest_path.read_text())['files']
              if (ROOT/item['path']).parent==target}
    if not expected: return
    actual={path.name for path in target.iterdir() if path.name!='.cache'}
    if actual!=expected or any((target/name).is_symlink() or not (target/name).is_file() for name in actual):
        raise ValueError('target directory differs from exact pinned file listing')


def verify_child(job: dict) -> None:
    from rwsp.operational import verify_files
    manifest=ROOT/job['inputs_manifest']
    if digest(manifest)!=job['inputs_manifest_sha256']: raise ValueError('input manifest changed after verification')
    verify_files(manifest)
    verify_target_directory(manifest)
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
