# Local ROCm feasibility preparation

The single authorized smoke attempt failed its memory preflight before any GPU
initialization, target load, forward pass or generation. See the
[failed-attempt report](../../experiments/20261108-rocm-operational/REPORT.md) and
`rocm-operational-manifest.json`. The conditional throughput protocol is abandoned
without execution. The commands below document the frozen preparation, not retry authorization.
The Qwen editor service remains stopped by the controller; no host accounts or device
ACLs were changed.

The [official AMD wheel directory](https://repo.radeon.com/rocm/manylinux/rocm-rel-7.2.4/)
publishes the pinned CPython 3.11 Linux wheels for torch
`2.10.0+rocm7.2.4.lw.git3d3aa833` and triton
`3.6.0+rocm7.2.4.git4ed88892`. Their exact URLs, byte counts and SHA-256 are in
`rocm-wheels.json`; the independent environment's pyproject and uv.lock also pin them.
Other installed package versions match the CPU calibration environment.

AMD's [Ryzen compatibility matrix](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.2/docs/compatibility/compatibilityryz/native_linux/native_linux_compatibility.html)
lists gfx1151 / Ryzen AI Max+ 395, but its validated framework combination is
PyTorch 2.9 / Python 3.12 and it explicitly validates only FP16. Availability of the
chosen 2.10 / Python 3.11 wheels and host BF16 kernels does not establish support
for this BF16 Qwen model. The staged probe measures that gap without a dtype fallback.
The installed host libraries resolve to ROCm 7.2.4; ldd reports no missing dependencies.
No vLLM environment was installed and no CUDA package assumption is used.

`environments/rocm/.venv` holds 38 metadata-verified locked distributions. CPU
pyproject, uv.lock and `.venv` were preserved. Manual wheel download took 156.58
seconds, uv lock reported 35.55 seconds, and sync preparation/install 37.25/0.152
seconds. Three downloads of the two wheel payloads are conservatively 5.84 GB
(plus small metadata, no retry logged), below the 12-GiB preparation allowance.
Observed free disk decreased by 10.83 GB, below 24 GiB; installation operations
completed within the 20-minute allowance. `rocm-install-manifest.json` hashes the
metadata-only installation and ldd records. Downloaded wheels and environments stay
ignored; tracked records contain no model weights or credentials.

The shell's user lacks direct render access. Non-mutating checks confirmed
noninteractive sudo, systemd 255 and no existing dedicated smoke unit. The runner
uses only one of two fixed transient unit names, runs as openclaw/claws with
supplementary render/video groups, clears inherited environment with `env -i`, and
sets MemoryMax=16 GiB, MemorySwapMax=0 and RuntimeMaxSec=600. The parent also enforces
the 600-second deadline, then stops and checks that exact unit on every launch exit;
cleanup has a separate maximum of 90 seconds. A preexisting unit is never stopped.
The child verifies effective identity and actual cgroup limits before GPU use.
It sets a 1-MiB per-file RLIMIT_FSIZE for files it creates. The parent's 1-MiB
stdout/stderr limit is an accepted-output cap checked after the relay finishes,
not a strict streaming-byte bound through systemd-run; fixed trusted code and the
deadline bound this probe. Compiler/cache writes over the child file cap fail the
attempt and must be reported as that operational restriction.

HIP may reserve more than 24 GiB of virtual address space, so the CPU RLIMIT_AS is
not reused. The child sets the PyTorch device allocator cap to 8 GiB and reports
device allocated/reserved peaks and host RSS. This bounds that allocator, not every
driver allocation or global shared memory. There is no hostile-code or network
sandbox claim. Both probes require at least 32 GiB available RAM and 40 GiB free disk.

The first protocol gates model allocation on a finite exact BF16 16x16 matmul,
then checks CPU/GPU roundtrip bits for the two target language tensors, finite target
logits and one to eight generic greedy tokens. It never opens a patch manifest,
benchmark or answer key. Its output is `artifacts/phase1/rocm-operational/`:

```sh
.venv/bin/python -m rwsp.rocm experiments/20261108-rocm-operational/protocol.toml --output artifacts/phase1/rocm-operational > artifacts/phase1/rocm-operational-runner.json
```

Only after that frozen protocol passes, and another controller GO, the second
protocol may force 2,048 generic thinking tokens. It requires matching smoke
protocol, code, environment and target-manifest hashes. Both protocols are prepared
together; the conditional second execution is not automatically authorized.

```sh
.venv/bin/python -m rwsp.rocm experiments/20261108-rocm-throughput/protocol.toml --output artifacts/phase1/rocm-throughput > artifacts/phase1/rocm-throughput-runner.json
```

Both attempts are unscored engineering probes. A resource preflight failure consumes
the single attempt. Failures retain structured raw/summary records; worker exceptions
retain the last gate and available earlier observations. Hard kills can leave token
counts and device stats unavailable. No retry, backend switch or protocol rewrite
follows a failed gate. Full sampled MATH-500 replay remains unperformed.
