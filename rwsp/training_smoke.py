"""Bounded, one-attempt, offline tiny-policy engineering experiment."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import resource
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from .targets import canonical_json, read_regular, strict_json

ROOT = Path(__file__).resolve().parent.parent
PROTOCOL = Path('experiments/20261111-surgeon-training-smoke-v1/protocol.toml')
FOLLOWUP_PROTOCOL = Path('experiments/20261112-surgeon-accounting-smoke-v1/protocol.toml')
DEVPTS_PROTOCOL = Path('experiments/20261112-surgeon-devpts-smoke-v1/protocol.toml')
_SELECTIONS = {'original': (PROTOCOL, 'exp-surgeon-training-smoke-v1', 'phase4-surgeon-smoke-v1'),
               'accounting': (FOLLOWUP_PROTOCOL, 'exp-surgeon-accounting-smoke-v1', 'phase4-surgeon-accounting-v1'),
               'devpts': (DEVPTS_PROTOCOL, 'exp-surgeon-devpts-smoke-v1', 'phase4-surgeon-devpts-v1')}


def _selected(selection):
    try:
        return _SELECTIONS[selection]
    except (KeyError, TypeError) as error:
        raise ValueError('unknown fixed smoke selection') from error


def _protocol_path(selection):
    return _selected(selection)[0]


def _experiment_id(selection):
    return _selected(selection)[1]


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def fixture_bytes(split, indices):
    return b''.join(canonical_json({'schema_version': 1, 'id': f'{split}-{i:03}', 'group_id': f'{split}-{i:03}',
                                   'context_tokens': [i % 8, (i + 1) % 8, (i + 2) % 8], 'sft_action': 0,
                                   'anchor_scale': (i + 1) / 2}) + b'\n' for i in indices)


def prepare(root=ROOT, *, reward_only=False):
    manifest = strict_json(read_regular(root / 'docs/phase4/synthetic-data-manifest.json', 65536))
    for split, indices in [('reward', range(4)), ('held_out', range(4, 6)), ('final', range(6, 8))]:
        if reward_only and split != 'reward':
            continue
        expected = manifest['splits'][split]
        payload = fixture_bytes(split, indices)
        if digest(payload) != expected['sha256'] or len(payload) != expected['size_bytes']:
            raise ValueError('declarative fixture differs from committed manifest')
        path = root / expected['path']
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if read_regular(path, 65536) != payload:
                raise ValueError('existing split differs; refusing overwrite')
        else:
            with path.open('xb') as stream:
                stream.write(payload)
    return manifest


def load_reward(root=ROOT):
    manifest = strict_json(read_regular(root / 'docs/phase4/synthetic-data-manifest.json', 65536))
    entry = manifest['splits']['reward']
    payload = read_regular(root / entry['path'], 65536)
    if digest(payload) != entry['sha256'] or len(payload) != entry['size_bytes']:
        raise ValueError('reward identity mismatch')
    rows = [strict_json(line) for line in payload.splitlines()]
    if len(rows) != 4:
        raise ValueError('reward row count mismatch')
    return rows


def write_json(path, value):
    payload = canonical_json(value) + b'\n'
    if len(payload) > 1048576:
        raise ValueError('metadata exceeds IPC bound')
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('wb') as stream:
        stream.write(payload)
    temporary.replace(path)


def _validate_bundle_files(root, manifest, selection='original'):
    files = manifest["files"]
    if not isinstance(files, dict) or len(files) > 4096:
        raise ValueError('invalid source file map')
    package_files = {str(path.relative_to(root)) for path in (root / 'rwsp').rglob('*.py')}
    if not package_files <= set(files):
        raise ValueError('unaccounted package source file')
    required = {str(_protocol_path(selection)), "docs/phase4/model-init-manifest.json", "docs/phase4/synthetic-data-manifest.json", "environments/phase3-cpu/uv.lock"}
    if not required <= set(files) or "rwsp/training_smoke.py" not in files:
        raise ValueError("incomplete source bundle")
    for name, expected in files.items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path.as_posix() != name or root.joinpath(path).is_symlink():
            raise ValueError("unsafe source bundle path")
        if digest(read_regular(root / path, 8 * 1024**2)) != expected:
            raise ValueError("source bundle file mismatch")
    if digest(canonical_json(files)) != manifest["tracked_sha256"]:
        raise ValueError("source bundle aggregate mismatch")


def _bundle_identity(root, manifest_path, selection='original'):
    manifest = strict_json(read_regular(Path(manifest_path), 1048576))
    if set(manifest) != {"schema_version", "commit", "tracked_sha256", "files"} or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ValueError("invalid source bundle manifest")
    if len(manifest["commit"]) != 40 or any(c not in "0123456789abcdef" for c in manifest["commit"]):
        raise ValueError("invalid source commit")
    _validate_bundle_files(root, manifest, selection)
    return {key: manifest[key] for key in ("commit", "tracked_sha256", "files")}


def source_identity(root=ROOT, manifest_path=None, selection='original'):
    _selected(selection)
    if manifest_path is not None:
        return _bundle_identity(root, manifest_path, selection)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    if subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=normal'], cwd=root):
        raise ValueError('execution requires clean committed source')
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')
    pins = {name: digest(read_regular(root / name, 8 * 1024**2)) for name in tracked if name and (root / name).is_file()}
    return {'commit': commit, 'tracked_sha256': digest(canonical_json(pins)), 'files': pins}


def _step(model, loss):
    import torch
    from .surgeon_training import parameter_hashes
    before = parameter_hashes(model)
    if not torch.isfinite(loss):
        raise ValueError('invalid loss')
    gpu = next(model.parameters()).device.type == "cuda"
    optimizer = torch.optim.Adam(model.parameters(), lr=.001, betas=(.9, .999), eps=1e-8, weight_decay=0, capturable=gpu)
    optimizer.zero_grad()
    loss.backward()
    gradients = [parameter.grad for parameter in model.parameters() if parameter.grad is not None]
    norm = sum(float(gradient.double().square().sum()) for gradient in gradients) ** .5
    if not gradients or not all(torch.isfinite(gradient).all() for gradient in gradients) or not norm > 0:
        raise ValueError('invalid or zero gradients')
    if gpu and any(gradient.device.type != 'cuda' for gradient in gradients):
        raise ValueError('gradient not on GPU')
    optimizer.step()
    if gpu and any(value.device.type != 'cuda' for state in optimizer.state.values() for value in state.values() if torch.is_tensor(value)):
        raise ValueError('Adam state not on GPU')
    if parameter_hashes(model) == before:
        raise ValueError('optimizer did not change model bits')
    return {'loss': float(loss.detach()), 'gradient_norm': norm, 'parameter_sha256': parameter_hashes(model)}


def _collect_rollouts(output, old, contexts, rows, bridge, identities):
    import torch
    actions, rewards, trajectories, evidence_rows = [], [], [], []
    last_patch = None
    generator = torch.Generator(device='cpu').manual_seed(11)
    with torch.no_grad():
        old_logits = old(contexts[:2])
        old_probs = old_logits.softmax(-1)
        old_logps = old_logits.log_softmax(-1)
        for group, row in enumerate(rows[:2]):
            sampled = torch.multinomial(old_probs[group].cpu(), 8, replacement=True, generator=generator)
            group_rewards = []
            for sample, action in enumerate(sampled.tolist()):
                write_json(output / 'stage.json', {'stage': 'verifier_pending', 'group': group, 'sample': sample, 'completed_calls': len(evidence_rows)})
                reward, last_patch, evidence = bridge.evaluate(action, row['anchor_scale'])
                evidence_rows.append(evidence)
                candidates = output / 'candidates'
                candidates.mkdir(exist_ok=True)
                artifact_path = candidates / (last_patch.payload_sha256 + '.safetensors')
                if artifact_path.exists():
                    if read_regular(artifact_path, 4096) != last_patch.payload:
                        raise ValueError('immutable candidate identity collision')
                else:
                    with artifact_path.open('xb') as stream:
                        stream.write(last_patch.payload)
                group_rewards.append(reward)
                probability = float(old_probs[group, action])
                trajectories.append({'schema_version': 1, 'id': f'{row["id"]}-{sample}', 'split': 'reward',
                                     'context_tokens': row['context_tokens'], 'action': action, 'old_probability': probability,
                                     'old_log_probability': float(old_logps[group, action]), 'reward': reward,
                                     'provenance': identities, 'verifier': {'source_sha256': digest(read_regular(ROOT / 'rwsp/verifier.py', 65536)),
                                     'evidence_sha256': digest(canonical_json(evidence))}, 'artifact': last_patch.payload_sha256})
                write_json(output / 'verifier-evidence.json', {'calls': evidence_rows, 'accounting': bridge.accounting})
            actions.append(sampled)
            rewards.append(group_rewards)
    return actions, rewards, trajectories, evidence_rows, last_patch, old_logits, old_logps


def _record_runtime(output):
    import torch
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    if platform.python_version() != '3.11.15' or torch.__version__ != '2.10.0+cpu':
        raise ValueError('runtime version mismatch')
    lock = read_regular(ROOT / 'environments/phase3-cpu/uv.lock', 2**20)
    if digest(lock) != '170fae96b494c165ed45143e28730264908410409aa42487d6db62aa25a510ad':
        raise ValueError('runtime lock mismatch')
    import safetensors
    runtime_files = {'python': sys.executable, 'torch_python': torch.__file__, 'safetensors_python': safetensors.__file__}
    runtime = {'python_version': platform.python_version(), 'torch_version': torch.__version__,
               'safetensors_version': safetensors.__version__, 'files': {}}
    for name, filename in runtime_files.items():
        with open(filename, 'rb') as stream:
            runtime['files'][name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    write_json(output / 'runtime.json', runtime)


def _check_restores(output, model, contexts, bridge, last_patch):
    import torch
    from safetensors.torch import load, save
    from .surgeon_training import TinyPolicy, parameter_hashes
    from .registry import Registry
    snapshot = save({name: value.detach().cpu().contiguous() for name, value in model.state_dict().items()})
    (output / 'grpo.safetensors').write_bytes(snapshot)
    restored = TinyPolicy()
    restored.load_state_dict(load(snapshot), strict=True)
    if parameter_hashes(restored) != parameter_hashes(model):
        raise ValueError('CPU snapshot bits differ')
    restored = restored.to(contexts.device)
    if contexts.device.type == 'cuda':
        from .surgeon_rocm_runtime import configure_policy
        configure_policy(restored)
    if parameter_hashes(restored) != parameter_hashes(model) or not torch.equal(restored.greedy(contexts), model.greedy(contexts)):
        raise ValueError('checkpoint restore failed')
    registry = Registry(output / 'registry')
    artifact = registry.store(last_patch)
    restored_patch = registry.rollback(artifact, bridge.target, bridge.base)
    base = registry.rollback(None, bridge.target, bridge.base)
    if not torch.equal(restored_patch['W'].view(torch.uint16), last_patch.tensors()['W'].view(torch.uint16)) or not torch.equal(base['W'], bridge.base['W']):
        raise ValueError('registry restore failed')


def train_worker(output, rocm=False):
    import copy
    import torch
    from safetensors.torch import save
    from .surgeon_training import TinyPolicy, initialize, parameter_hashes, sft_loss, group_advantages, grpo_loss, VerifierRewardBridge
    from .trajectories import write_trajectories
    if rocm:
        from .surgeon_rocm_runtime import record_gpu_runtime, configure_policy, cpu_relay
        record_gpu_runtime(output)
    else:
        _record_runtime(output)
    rows = load_reward()
    model = initialize(TinyPolicy())
    init = strict_json(read_regular(ROOT / 'docs/phase4/model-init-manifest.json', 65536))
    expected = {entry['name']: entry['sha256'] for entry in init['parameters']}
    if parameter_hashes(model) != expected or sum(p.numel() for p in model.parameters()) != 523:
        raise ValueError('model initialization mismatch')
    for entry in init['parameters']:
        if list(dict(model.named_parameters())[entry['name']].shape) != entry['shape']:
            raise ValueError('model shape mismatch')
    contexts = torch.tensor([row['context_tokens'] for row in rows])
    labels = torch.tensor([row['sft_action'] for row in rows])
    if rocm:
        model = configure_policy(model.to('cuda:0'))
        contexts, labels = contexts.to('cuda:0'), labels.to('cuda:0')
    bridge = VerifierRewardBridge(verifier=cpu_relay, launcher_threads=1) if rocm else VerifierRewardBridge()
    provenance = strict_json(read_regular(output / 'provenance.json', 1048576))
    identities = {'code': digest(provenance['source']['commit'].encode()), 'protocol': provenance['protocol_sha256'],
                  'model': digest(read_regular(ROOT / 'docs/phase4/model-init-manifest.json', 65536)),
                  'data': digest(read_regular(ROOT / 'docs/phase4/synthetic-data-manifest.json', 65536)), 'target': bridge.target.sha256}
    write_json(output / 'stage.json', {'stage': 'initialized', 'target_sha256': bridge.target.sha256, 'base_sha256': digest(save(bridge.base))})
    loss = sft_loss(model(contexts), labels)
    if not loss.item() > 0:
        raise ValueError('SFT requires positive loss')
    sft = _step(model, loss)
    (output / 'sft.safetensors').write_bytes(save({name: value.detach().cpu().contiguous() for name, value in model.state_dict().items()}))
    write_json(output / 'stage.json', {'stage': 'sft_complete', 'sft': sft})
    old, reference = copy.deepcopy(model), copy.deepcopy(model)
    for policy in (old, reference):
        policy.requires_grad_(False)
    old_hashes = parameter_hashes(old)
    actions, rewards, trajectories, evidence_rows, last_patch, old_logits, old_logps = _collect_rollouts(output, old, contexts, rows, bridge, identities)
    write_trajectories(output / 'trajectories.jsonl', trajectories)
    advantages = group_advantages(torch.tensor(rewards, dtype=torch.float64)).float()
    action_tensor = torch.stack(actions).to(contexts.device)
    advantages = advantages.to(contexts.device)
    expanded = contexts[:2, None, :].expand(2, 8, 3).reshape(16, 3)
    logits = model(expanded).reshape(2, 8, 3)
    old_expanded = old_logits[:, None, :].expand(2, 8, 3)
    old_distribution = old_logps[:, None, :].expand(2, 8, 3) if rocm else old_expanded.log_softmax(-1)
    old_logp = old_distribution.gather(-1, action_tensor[..., None]).squeeze(-1)
    loss, initial_kl = grpo_loss(logits, action_tensor, old_logp, reference(contexts[:2])[:, None, :].expand(2, 8, 3), advantages, torch.ones((2, 8), dtype=torch.bool, device=contexts.device))
    grpo = _step(model, loss)
    with torch.no_grad():
        _, post_kl = grpo_loss(model(expanded).reshape(2, 8, 3), action_tensor, old_logp, old_expanded, advantages, torch.ones((2, 8), dtype=torch.bool, device=contexts.device))
    if not torch.isfinite(post_kl) or parameter_hashes(old) != old_hashes or parameter_hashes(reference) != old_hashes:
        raise ValueError('reference mutation or nonfinite KL')
    _check_restores(output, model, contexts, bridge, last_patch)
    return {'status': 'ok', 'scope': 'tiny synthetic engineering only', 'sft': sft, 'grpo': grpo,
            'initial_reference_kl': float(initial_kl.detach()), 'post_reference_kl': float(post_kl), 'verifier_calls': len(evidence_rows),
            'model_restore_exact': True, 'patch_restore_exact': True, 'base_restore_exact': True,
            'greedy_actions': model.greedy(contexts).tolist(), 'verifier_accounting': bridge.accounting}


def descendants(pid):
    """Linux descendants by stable parent links; caller owns the root worker."""
    parents = {}
    for path in Path('/proc').iterdir():
        if path.name.isdigit():
            try:
                fields = (path / 'stat').read_text().rsplit(')', 1)[1].split()
                parents[int(path.name)] = int(fields[1])
            except (OSError, ValueError, IndexError):
                continue
    found = {pid}
    while True:
        children = {child for child, parent in parents.items() if parent in found}
        if children <= found:
            return found - {pid}
        found |= children


def require_followup_host(host, source, protocol, selection):
    """A corrected container can consume only its matching corrected host ledger."""
    expected_source = {key: source[key] for key in ('commit', 'tracked_sha256')}
    if (not isinstance(host, dict) or host.get('status') != 'ok'
            or host.get('accounting_complete') is not True or host.get('backend') != 'cpu'
            or host.get('experiment_id') != _experiment_id(selection)
            or host.get('protocol_sha256') != digest(protocol) or host.get('source') != expected_source
            or (selection == 'devpts' and host.get('remaining_descendants') != [])):
        raise ValueError('follow-up host protocol/source identity mismatch')


def _verify_protocol(source_manifest, host_ledger, selection='original', source=None):
    protocol_path = _protocol_path(selection)
    protocol = read_regular(ROOT / protocol_path, 65536)
    import tomllib
    frozen = tomllib.loads(protocol.decode())
    if frozen.get('experiment_id') != _experiment_id(selection):
        raise ValueError('selected experiment identity mismatch')
    for section, path_key, hash_key in [('data', 'manifest', 'manifest_sha256'), ('model', 'manifest', 'revision_sha256'), ('runtime', 'lock', 'lock_sha256')]:
        if digest(read_regular(ROOT / frozen[section][path_key], 2**20)) != frozen[section][hash_key]:
            raise ValueError('frozen manifest or runtime lock mismatch')
    # Protocol equality is checked against committed bytes; ignored run evidence never changes source.
    if source_manifest is None:
        committed = subprocess.check_output(['git', 'show', f'HEAD:{protocol_path}'], cwd=ROOT)
        if protocol != committed:
            raise ValueError('protocol drift')
    else:
        if host_ledger is None:
            raise ValueError('container requires successful host ledger')
        host = strict_json(read_regular(Path(host_ledger), 1048576))
        if not isinstance(host, dict) or host.get('status') != 'ok' or host.get('accounting_complete') is not True or host.get('backend') != 'cpu':
            raise ValueError('container cannot retry failed or unknown host attempt')
        if selection != 'original':
            require_followup_host(host, source, protocol, selection)
    return protocol


def _preflight(output, source_manifest, host_ledger, selection='original'):
    source = source_identity(manifest_path=source_manifest, selection=selection)
    protocol = _verify_protocol(source_manifest, host_ledger, selection, source)
    if int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))) * 1024 < 8 * 1024**3:
        raise ValueError('insufficient available memory')
    output = output.resolve()
    try:
        output.relative_to(ROOT / 'runs')
    except ValueError as error:
        raise ValueError('output must be inside ignored runs/') from error
    run_name = _selected(selection)[2]
    latch = ROOT / 'runs' / (run_name + ('.container.attempt.json' if source_manifest else '.attempt.json'))
    latch.parent.mkdir(exist_ok=True)
    with latch.open('xb') as stream:
        stream.write(canonical_json({'source': source['commit'], 'protocol_sha256': digest(protocol),
                                     'experiment_id': _experiment_id(selection)}))
    output.mkdir(parents=True, exist_ok=False)
    provenance = {'started_utc': datetime.now(timezone.utc).isoformat(), 'source': source, 'protocol_sha256': digest(protocol),
                  'experiment_id': _experiment_id(selection), 'python': sys.version, 'executable': sys.executable,
                  'source_mode': 'offline_verified_bundle' if source_manifest else 'clean_git',
                  'host_ledger_sha256': digest(read_regular(Path(host_ledger), 1048576)) if host_ledger else None,
                  'platform': platform.platform(), 'network': False, 'tools': False, 'backend': 'cpu', 'frozen_sampling_seed': 11}
    write_json(output / 'provenance.json', provenance)
    return output, source


def _remember_descendants(process, known):
    for pid in descendants(process.pid):
        try:
            known[pid] = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
        except OSError:
            continue


def _live_cpu(process, known):
    total = 0.
    for pid in set(known) | {process.pid}:
        try:
            fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
            # This can double-count a still-live child already in parent's cutime;
            # conservative admission only. Final ledger uses reaped-tree usage once.
            total += sum(int(fields[index]) for index in (11, 12, 13, 14)) / os.sysconf('SC_CLK_TCK')
        except OSError:
            continue
    return total


def _artifact_bytes(output):
    total = 0
    for path in output.rglob('*'):
        try:
            if path.is_file():
                total += path.stat().st_size
        except FileNotFoundError:
            continue  # Atomic metadata rename; replacement is checked next poll.
    return total


def _monitor(process, known, output, started):
    while process.poll() is None:
        _remember_descendants(process, known)
        if _live_cpu(process, known) > 1180:
            raise TimeoutError('charged CPU admission budget exhausted')
        if time.monotonic() - started > 595:
            raise TimeoutError('wall budget exhausted')
        if _artifact_bytes(output) > 16 * 1024**2:
            raise ValueError('artifact byte budget exhausted')
        time.sleep(.05)
    if process.returncode != 0:
        raise ValueError(f'worker failed: exit {process.returncode}')


def _kill_owned_descendant(pid, birth):
    try:
        if Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19] == birth:
            os.kill(pid, signal.SIGKILL)
    except (ProcessLookupError, FileNotFoundError):
        return  # A vanished birth identity is already stopped.


def _reap_training_descendants(known):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        alive = []
        for pid in known:
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass  # Reaped by its original parent, or not adopted yet.
            if Path(f'/proc/{pid}').exists():
                alive.append(pid)
        if not alive:
            return []
        time.sleep(.01)
    return alive


def _cleanup_training_tree(process, known):
    if process is not None:
        _remember_descendants(process, known)
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass  # Concurrent exit is confirmed by wait below.
        for pid, birth in known.items():
            _kill_owned_descendant(pid, birth)
        process.wait(timeout=2)
    return _reap_training_descendants(known)


def _execute_worker(output, started):
    process, known, failure = None, {}, None
    alive = []
    try:
        with (output / 'worker.stdout').open('wb') as stdout, (output / 'worker.stderr').open('wb') as stderr:
            process = subprocess.Popen([sys.executable, '-m', 'rwsp.training_smoke', '_worker', '--output', str(output)],
                                       cwd=ROOT, start_new_session=True, stdout=stdout, stderr=stderr,
                                       env={'PATH': os.defpath, 'HOME': str(output), 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                                            'OMP_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1',
                                            'NUMEXPR_NUM_THREADS': '1', 'BLIS_NUM_THREADS': '1', 'VECLIB_MAXIMUM_THREADS': '1',
                                            'TOKENIZERS_PARALLELISM': 'false'})
            _monitor(process, known, output, started)
    except Exception as error:
        failure = f'{type(error).__name__}: {error}'
    finally:
        try:
            alive = _cleanup_training_tree(process, known)
        except (OSError, subprocess.TimeoutExpired) as error:
            alive = list(known)
            failure = failure or f'cleanup unconfirmed: {error}'
    return failure, alive


def _read_worker_result(output):
    try:
        result = strict_json(read_regular(output / 'worker-result.json', 1048576))
        cpu = result.get('descendant_cpu_seconds') if isinstance(result, dict) else None
        if type(cpu) not in (int, float) or not math.isfinite(cpu) or cpu < 0:
            raise ValueError('missing or invalid descendant CPU')
        if result.get('status') != 'ok':
            raise ValueError('worker result is not successful')
        return result, cpu, None
    except (OSError, ValueError, OverflowError) as error:
        return None, None, f'invalid worker result: {error}'


def _hash_worker_artifacts(output):
    return {str(path.relative_to(output)): {'size_bytes': path.stat().st_size, 'sha256': digest(read_regular(path, 16 * 1024**2))}
            for path in output.rglob('*') if path.is_file()}


def _finish(output, source, source_manifest, timing, execution, selection='original'):
    started, cpu_started, child_started = timing
    failure, alive = execution
    worker_result, descendant_cpu, result_failure = _read_worker_result(output)
    failure = failure or result_failure
    protocol_sha256, artifacts = None, {}
    try:
        protocol_sha256 = digest(read_regular(ROOT / _protocol_path(selection), 65536))
        artifacts = _hash_worker_artifacts(output)
        if source_identity(manifest_path=source_manifest, selection=selection) != source:
            raise ValueError('source changed during execution')
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        failure = failure or f'final integrity validation failed: {error}'
    finished_utc = datetime.now(timezone.utc).isoformat()
    # All final input/artifact validation and Git subprocesses precede these snapshots.
    self_usage = resource.getrusage(resource.RUSAGE_SELF)
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    measured_cpu = self_usage.ru_utime + self_usage.ru_stime - cpu_started.ru_utime - cpu_started.ru_stime + children.ru_utime + children.ru_stime - child_started.ru_utime - child_started.ru_stime
    # Linux wait4/getrusage includes recursively waited-for descendant CPU.
    # Worker descendant usage is a cross-check, not an additional double charge.
    complete = not failure and not alive and descendant_cpu is not None
    charged_cpu = measured_cpu + (600 if descendant_cpu is None else 0)
    wall = time.monotonic() - started
    if charged_cpu > 1200 or wall > 600:
        failure = failure or 'total resource cap exceeded'
        complete = False
    ledger = {'finished_utc': finished_utc, 'schema_version': 1, 'backend': 'container_cpu' if source_manifest else 'cpu', 'status': 'ok' if complete else 'error', 'failure': failure,
              'experiment_id': _experiment_id(selection), 'protocol_sha256': protocol_sha256,
              'source': {key: source[key] for key in ('commit', 'tracked_sha256')},
              'accounting_complete': complete, 'wall_seconds': wall, 'charged_cpu_seconds': charged_cpu,
              'reaped_tree_cpu_seconds': measured_cpu, 'descendant_cpu_seconds': descendant_cpu,
              'unmeasured_descendant_conservative_charge_seconds': 600 if descendant_cpu is None else None,
              'remaining_descendants': alive, 'peak_child_rss_kib': children.ru_maxrss,
              'accounting_exclusion': 'final ledger/manifest construction and serialization, hashing the newly written ledger, and CLI response formatting after timing snapshot',
              'result': worker_result, 'container': 'unmeasured', 'cuda': 'unmeasured', 'rocm': 'unmeasured'}
    write_json(output / 'ledger.json', ledger)
    ledger_bytes = read_regular(output / 'ledger.json', 1048576)
    artifacts['ledger.json'] = {'size_bytes': len(ledger_bytes), 'sha256': digest(ledger_bytes)}
    write_json(output / 'artifact-manifest.json', {'schema_version': 1, 'files': artifacts})
    return ledger



def run(output, source_manifest=None, host_ledger=None, selection='original'):
    import ctypes
    if ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0) != 0:
        raise OSError('could not enable child subreaper')
    timing = (time.monotonic(), resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN))
    output, source = _preflight(output, source_manifest, host_ledger, selection)
    execution = _execute_worker(output, timing[0])
    return _finish(output, source, source_manifest, timing, execution, selection)


def add_selection_arguments(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--followup-accounting', dest='selection', action='store_const', const='accounting')
    group.add_argument('--followup-devpts', dest='selection', action='store_const', const='devpts')
    parser.set_defaults(selection='original')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'run', 'summarize', '_worker'])
    parser.add_argument('--output', type=Path)
    add_selection_arguments(parser)
    parser.add_argument('--source-manifest', type=Path)
    parser.add_argument('--host-ledger', type=Path)
    args = parser.parse_args()
    if args.output is None:
        args.output = ROOT / 'runs' / _selected(args.selection)[2]
    if args.command == '_worker':
        resource.setrlimit(resource.RLIMIT_AS, (8 * 1024**3, 8 * 1024**3))
        resource.setrlimit(resource.RLIMIT_CPU, (600, 600))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        try:
            result = train_worker(args.output)
            usage = resource.getrusage(resource.RUSAGE_CHILDREN)
            result['descendant_cpu_seconds'] = usage.ru_utime + usage.ru_stime
            write_json(args.output / 'worker-result.json', result)
        except Exception as error:
            write_json(args.output / 'worker-failure.json', {'error': str(error), 'type': type(error).__name__})
            raise
        return 0
    result = prepare() if args.command == 'prepare' else run(args.output, args.source_manifest, args.host_ledger, args.selection) if args.command == 'run' else strict_json(read_regular(args.output / 'ledger.json', 1048576))
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0 if result.get('status', 'ok') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
