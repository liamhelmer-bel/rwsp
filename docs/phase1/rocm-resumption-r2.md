# New ROCm probe after memory recovery

The controller reports explicit user authorization to stop the Semble process and resume Phase1. It verified entrypoint basename `semble` for PID31786 and successfully sent SIGTERM; MemAvailable subsequently reached118,372,784KiB. The editor stays stopped. A separate builder metadata-only snapshot is recorded in `rocm-resumption-r2.json`. Available memory is volatile and the runner must recheck its original32-GiB floor immediately before launch.

The original smoke consumed its one attempt on a failed resource preflight. Its frozen protocol, raw records, manifest and negative Result remain unchanged. It never initialized HIP or tested BF16. The original conditional throughput is abandoned unrun.

The new `-r2` protocols supersede those experiments. The reviewed executable, backend, BF16 dtype, dependency locks, target inputs, generic prompts, seed, thread counts, allocator cap, cgroup limits and deadlines are unchanged. No TimeoutStopSec or other executable adjustment is introduced. Each new experiment retains exactly one attempt; a failed gate consumes it and requires stopping to record evidence. Separate output directories prevent overwriting the original attempt.

After protocol/ontology commit, independent review and explicit smoke GO only:

```sh
.venv/bin/python -m rwsp.rocm experiments/20261108-rocm-operational-r2/protocol.toml --output artifacts/phase1/rocm-operational-r2 > artifacts/phase1/rocm-operational-r2-runner.json
```

Only after a passed r2 smoke is recorded and committed and a separate throughput GO:

```sh
.venv/bin/python -m rwsp.rocm experiments/20261108-rocm-throughput-r2/protocol.toml --output artifacts/phase1/rocm-throughput-r2 > artifacts/phase1/rocm-throughput-r2-runner.json
```

The throughput protocol pins the exact r2 smoke protocol SHA and summary path; its existing runner also requires identical relevant source/environment/target hashes. Both stages are generic unscored engineering probes. This checkpoint authorizes no runtime execution and makes no BF16 compatibility, quality, training or replication claim.
