"""Bounded, unscored target smoke. No benchmark answers enter this process."""
import argparse
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import tempfile
import time
import tomllib

ROOT = Path(__file__).resolve().parent.parent


def verify_files(manifest_path: Path) -> None:
    for entry in json.loads(manifest_path.read_text())["files"]:
        path = ROOT / entry["path"]
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if path.stat().st_size != entry["size_bytes"] or digest != entry["sha256"]:
            raise ValueError(f"input mismatch: {entry['path']}")


def committed_protocol(path: Path) -> dict:
    relative = path.resolve().relative_to(ROOT)
    frozen = subprocess.check_output(["git", "show", f"HEAD:{relative}"], cwd=ROOT)
    if path.read_bytes() != frozen:
        raise ValueError("protocol differs from committed HEAD")
    return tomllib.loads(frozen.decode())


def kill_process_group(process) -> bool:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return False  # Group already exited; cleanup is complete.
    return True


def _monitor_worker(process, streams, seconds: float, output_bytes: int) -> str | None:
    deadline = time.monotonic() + seconds
    while True:
        if max(os.fstat(stream.fileno()).st_size for stream in streams) > output_bytes:
            return "output_limit"
        if process.poll() is not None:
            return None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "timeout"
        time.sleep(min(.02, remaining))


def _cleanup_worker(process, cleanup: Callable[[], None] | None) -> dict:
    state = {}
    # A privileged relay must have its owned service stopped before reaping.
    try:
        if cleanup is not None:
            cleanup()
    finally:
        try:
            kill_process_group(process)
        except PermissionError:
            state['process_group_kill_denied'] = True
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            state['relay_reap_unconfirmed'] = True
    return state


def _decode_worker(raw: bytes, diagnostic: str, returncode: int | None) -> dict:
    try:
        report = json.loads(raw)
    except (ValueError, UnicodeError):
        return {"status":"error", "error":"worker emitted malformed JSON",
                "returncode":returncode, "diagnostic":diagnostic}
    if not isinstance(report, dict) or report.get("status") not in {"ok", "error", "timeout"}:
        return {"status":"error", "error":"worker emitted invalid status"}
    if returncode:
        report['returncode'] = returncode
        if report['status'] == 'ok':
            report.update(status='error',error='worker exited unsuccessfully after reporting success')
    return report


_WORKER_ENVIRONMENT = ContextVar('trusted_worker_environment', default=None)


@contextmanager
def trusted_worker_environment(environment):
    """Trusted fixed CPU relay transport scope; never a policy-selected setting."""
    required = {'PATH', 'HOME', 'TMPDIR', 'XDG_CACHE_HOME', 'HF_HUB_OFFLINE',
                'TRANSFORMERS_OFFLINE', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS',
                'OPENBLAS_NUM_THREADS', 'TOKENIZERS_PARALLELISM'}
    if type(environment) is not dict or set(environment) != required or any(type(value) is not str for value in environment.values()):
        raise ValueError('invalid trusted worker environment contract')
    expected = {'PATH': os.defpath, 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                'OMP_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1',
                'TOKENIZERS_PARALLELISM': 'false'}
    if any(environment[key] != value for key, value in expected.items()):
        raise ValueError('unapproved offline/thread worker controls')
    scratch = Path('/tmp/rwsp-phase4-surgeon-rocm-v3')
    for key in ('HOME', 'TMPDIR', 'XDG_CACHE_HOME'):
        path = Path(environment[key])
        if '..' in path.parts or (path != scratch and scratch not in path.parents):
            raise ValueError('worker cache outside fixed private scratch')
    token = _WORKER_ENVIRONMENT.set(dict(environment))
    try:
        yield
    finally:
        _WORKER_ENVIRONMENT.reset(token)


def bounded_worker(arguments: list[str], seconds: float, output_bytes: int,
                   cleanup: Callable[[], None] | None = None) -> dict:
    """Total deadline, process-group cleanup and file-backed bounded child output."""
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(arguments, stdout=output, stderr=errors, start_new_session=True,
                                   cwd=ROOT, env=_WORKER_ENVIRONMENT.get() or {"PATH": os.defpath, "HOME": str(ROOT / "artifacts/phase1/offline-home"),
                                       "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                                       "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4",
                                       "TOKENIZERS_PARALLELISM": "false"})
        try:
            reason = _monitor_worker(process, (output, errors), seconds, output_bytes)
        finally:
            cleanup_state = _cleanup_worker(process, cleanup)
        sizes = {'stdout_bytes':os.fstat(output.fileno()).st_size,
                 'stderr_bytes':os.fstat(errors.fileno()).st_size}
        output.seek(0)
        errors.seek(max(0, sizes['stderr_bytes'] - 2000))
        raw, diagnostic = output.read(output_bytes + 1), errors.read(2000).decode(errors="replace")
        if max(sizes.values()) > output_bytes:
            reason = "output_limit"
        if reason or cleanup_state.get('relay_reap_unconfirmed'):
            return {'status':'timeout' if reason == 'timeout' else 'error',
                    'error':'worker output limit exceeded' if reason == 'output_limit' else
                            'worker deadline exceeded' if reason == 'timeout' else 'relay cleanup unconfirmed',
                    'wall_seconds_cap':seconds,'returncode':process.returncode,
                    'diagnostic':diagnostic,**sizes,**cleanup_state}
        report = _decode_worker(raw, diagnostic, process.returncode)
        report.update(diagnostic=diagnostic,**sizes,**cleanup_state)
        return report


def smoke_child(protocol: dict) -> dict:
    limit = protocol["address_space_gib"] * 2**30
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    resource.setrlimit(resource.RLIMIT_FSIZE, (protocol["max_output_bytes"], protocol["max_output_bytes"]))
    import torch
    from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration
    torch.set_num_threads(protocol["threads"])
    torch.manual_seed(protocol["seed"])
    start = time.monotonic()
    target = ROOT / "artifacts/phase1/target"
    tokenizer = AutoTokenizer.from_pretrained(target, local_files_only=True, trust_remote_code=False)
    model = Qwen3_5ForConditionalGeneration.from_pretrained(
        target, dtype=torch.bfloat16, local_files_only=True, trust_remote_code=False,
        attn_implementation="eager").eval()
    loaded = time.monotonic()
    tokens = tokenizer.apply_chat_template([{"role": "user", "content": protocol["prompt"]}],
        tokenize=True, add_generation_prompt=True, enable_thinking=False, return_tensors="pt")
    # New tokenizers may return a BatchEncoding rather than a bare tensor.
    inputs = tokens if isinstance(tokens, Mapping) else {"input_ids": tokens}
    if inputs["input_ids"].shape[-1] > protocol["max_input_tokens"]:
        raise ValueError("smoke input exceeds token cap")
    with torch.inference_mode():
        logits = model(**inputs).logits[:, -1, :]
        finite = bool(torch.isfinite(logits).all())
        generated = model.generate(**inputs, do_sample=False, max_new_tokens=protocol["max_new_tokens"])
    count = generated.shape[-1] - inputs["input_ids"].shape[-1]
    return {"status": "ok" if finite and 1 <= count <= protocol["max_new_tokens"] else "error",
            "load_seconds": loaded - start, "generation_seconds": time.monotonic() - loaded,
            "generated_tokens": count, "finite_logits": finite,
            "peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
            "torch": torch.__version__, "backend": "cpu", "dtype": "bfloat16"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    if args.child:
        try:
            report = smoke_child(tomllib.loads(args.protocol.read_text()))
        except Exception as error:
            report = {"status": "error", "error_type": type(error).__name__, "error": str(error)[:2000]}
    else:
        from rwsp.doctor import resource_snapshot
        protocol = committed_protocol(args.protocol)
        verify_files(ROOT / protocol["inputs_manifest"])
        snapshot = resource_snapshot(ROOT)
        if snapshot["memory"] is None or snapshot["memory"]["available_bytes"] < protocol["min_available_memory_gib"] * 2**30:
            raise ValueError("insufficient available memory")
        if snapshot["disk"] is None or snapshot["disk"]["free_bytes"] < protocol["min_free_disk_gib"] * 2**30:
            raise ValueError("insufficient free disk")
        report = bounded_worker([sys.executable, "-I", str(Path(__file__).resolve()),
            str(args.protocol.resolve()), "--child"], protocol["wall_seconds"], protocol["max_output_bytes"])
        report["resources_before"] = snapshot
        report["code_commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
