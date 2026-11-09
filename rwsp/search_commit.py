"""Root-authorized, bounded manifest-only commit between selection and final."""
import hashlib
from pathlib import Path
import os
import signal
import subprocess

from .targets import canonical_json

ROOT = Path(__file__).resolve().parent.parent
SELECTION_PATH = Path('docs/phase3/selection-v1.json')


def _git(arguments, timeout=10):
    process = subprocess.Popen(['git', *arguments], cwd=ROOT, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate(timeout=2)
        raise
    if process.returncode:
        raise RuntimeError(f'fixed Git operation failed: {stderr[:1024].decode(errors="replace")}')
    return stdout


def commit_selection(selection: dict, source_pins: dict) -> str:
    if _git(['diff','--cached','--name-only']).strip():
        raise ValueError('unrelated staged changes block selection commit')
    expected_head = selection['original_code_commit']
    if _git(['rev-parse','HEAD']).decode().strip() != expected_head:
        raise ValueError('HEAD changed since comparison provenance was captured')
    for name, expected in source_pins.items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest() != expected:
            raise ValueError('executable/protocol input changed during comparison')
    path = ROOT/SELECTION_PATH
    with path.open('xb') as stream:
        stream.write(canonical_json(selection))
        stream.flush()
        os.fsync(stream.fileno())
    _git(['add','--',str(SELECTION_PATH)])
    _git(['-c','core.hooksPath=/dev/null','-c','commit.gpgsign=false','commit','--only','-m',
          'Freeze Phase 3 selected candidates before final scoring','--',str(SELECTION_PATH)], timeout=15)
    if _git(['show',f'HEAD:{SELECTION_PATH}']) != path.read_bytes():
        raise ValueError('selection commit blob mismatch')
    changed = _git(['diff-tree','--no-commit-id','--name-only','-r','HEAD']).decode().splitlines()
    if changed != [str(SELECTION_PATH)]:
        raise ValueError('selection commit included unexpected files')
    for name, expected in source_pins.items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest() != expected:
            raise ValueError('executable input changed during selection commit')
    return _git(['rev-parse','HEAD']).decode().strip()
