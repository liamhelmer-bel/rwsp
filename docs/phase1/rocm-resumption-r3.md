# R3 bounded file/output remedy

R2 failed with native LLVM `File too large` stderr and no valid child JSON. Its 256-MiB replacement file cap addresses a plausible 1-MiB RLIMIT_FSIZE restriction; the offending file is unknown. The R2 negative Result, protocol and manifest remain unchanged. This remedy does not presume BF16 compatibility.

The GPU child now validates `max_child_file_bytes=268435456` separately from `max_output_bytes=1048576`. RLIMIT_FSIZE permits each child-created file up to 256 MiB; it is not an aggregate cache quota. CPU child address-space and file caps remain unchanged. Fixed GPU code emits short flushed stderr markers before runtime import, device initialization, BF16 matmul, model load, logits and generation. A marker denotes entry into a stage, not stage completion. A native crash retains only available stderr; absent gate results stay unknown.

The shared parent worker polls stdout/stderr temporary-file sizes at most every 20 ms while the relay runs. It initiates cleanup when either exceeds 1 MiB or the experiment deadline passes, including when the other stream is quiet. This is an intervention threshold: bytes written between polls and during cleanup can overshoot. It is not a strict disk-byte quota. Final stream sizes and up to 2000 bytes of trailing stderr are retained for overflow/deadline/native-failure diagnostics.

The GPU worker passes its exact-unit service cleanup into the parent worker. This executes before relay process-group cleanup and reaping, on normal completion as well as timeout/overflow. The service now freezes TimeoutStopSec=20 seconds, within the existing bounded stop/kill/state-check operations (up to 90 seconds); relay wait is separately bounded to 1 second. A privileged relay can deny process-group SIGKILL; that denial is recorded and cannot cause an unbounded wait. A still-unreaped relay fails the attempt even if unit inactivity is confirmed. Unconfirmed unit cleanup also fails. The outer service finally remains a fallback if launch fails before the callback. A preexisting unit is still never launched or stopped.

Both new R3 protocols retain BF16/backend, public target, generic prompts, seeds, threads, cgroup 16 GiB/no-swap and torch allocator 8 GiB caps. Each is one attempt; resource failure consumes it. No dtype/backend fallback or automatic retry. Original, R2 and their unrun conditional protocols remain untouched. New conditional throughput requires a passed exact R3 smoke with identical relevant source/environment/target hashes and separate controller GO.

After committed checkpoint, actual independent review and explicit smoke GO only:

```sh
.venv/bin/python -m rwsp.rocm experiments/20261108-rocm-operational-r3/protocol.toml --output artifacts/phase1/rocm-operational-r3 > artifacts/phase1/rocm-operational-r3-runner.json
```

After a passed R3 smoke is recorded/committed and separate throughput GO only:

```sh
.venv/bin/python -m rwsp.rocm experiments/20261108-rocm-throughput-r3/protocol.toml --output artifacts/phase1/rocm-throughput-r3 > artifacts/phase1/rocm-throughput-r3-runner.json
```

No GPU/model/service runtime occurred during this implementation. Regression tests use ordinary CPU subprocesses and mocked service/runtime boundaries. Next actual Claude review must include R2 raw/summary/wrapper-to-manifest integrity, unknown-stage interpretation, output-overflow intervention and privileged-relay cleanup. No scored benchmark, training or replication claim follows this engineering checkpoint.
