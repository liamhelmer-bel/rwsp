# Separate local ROCm runtime image preparation

Status: proposed design, awaiting actual Claude design review. Bead
`rwsp-8mu.5.4.4` tracks this assessment. This is design and static filesystem
inspection only: no image build, GPU import, device open, service change,
network call, dependency download or experiment was performed. Host ROCm v3
is accepted at `102f8916b481a6e36c5abcf8f1f53faaa9c31a4f`; that proves neither
container execution nor CUDA or rental readiness.

## Feasibility and scope

A local candidate can be assembled entirely from installed files and the existing
immutable local base. A bounded no-follow stat walk on 2026-11-12 found:

| Selected tree | Regular files | Logical bytes |
|---|---:|---:|
| CPython 3.11.15 prefix | 4,298 | 91,974,994 |
| Phase 3 ROCm venv | 32,294 | 4,633,179,526 |
| Phase 3 CPU verifier venv | 22,346 | 1,116,059,189 |
| `/opt/rocm-7.2.4` | 12,746 | 22,776,840,210 |
| `/opt/amdgpu/lib/x86_64-linux-gnu` | 6 | 226,022 |

Total is 71,690 regular files and 28,618,279,941 logical bytes, plus 1,296
links. These are volatile stat observations, not content pins or copied bytes;
hardlinks can make logical size differ from disk usage. Largest file is
`/opt/rocm-7.2.4/lib/libdevice_conv_operations.a`, 2,220,502,718 bytes;
ROCm venv libmagma is 1,151,733,184 bytes. Copying the whole installed ROCm
prefix is deliberately conservative: `ldd` alone omits compiler resources,
HSACO/device libraries and libraries loaded dynamically. Selecting a smaller
prefix requires a separate explicit reviewed inventory, not omissions inferred
from one successful host run.

No selected tree had special files. The only links resolving outside their
selected tree were the three Python aliases in each venv; these are known
interpreter links, not permission to copy arbitrary external link targets.
Secret-like filenames from the existing runtime filter were absent in the two
venvs and ROCm prefix. That filename check alone is not a complete secrets audit.
The existing CPU bundler's 1 GiB per-file and 3 GiB total limits cannot carry this
runtime. Do not change those constants, remote bundle limits, artifact limits,
patch ingress or the CPU image.

The smallest next implementation is **offline runtime context preparation and
build-plan generation only**. It does not wire container training or execute a
build. A later separately frozen build/validation step can create an image;
a further reviewed container execution successor binds that actual image ID.
This ordering avoids a placeholder image digest or replaying a consumed attempt.
No human provider choice is needed for local preparation. Missing CUDA hardware,
provider/API/billing semantics and paid-run approval remain later inputs.

## Separate trusted-runtime packager

Add a stdlib-only `rocm_container_bundle` module with literal selected roots:
the versioned CPython prefix, the two installed phase3 venvs, `/opt/rocm-7.2.4`
and `/opt/amdgpu/lib/x86_64-linux-gnu`. It accepts only a destination beneath
this worktree's untracked `artifacts/` and fixed identities; it has no arbitrary
source-root, shell, backend or image selector. Reuse pure identity/hash helpers
where appropriate; do not call CPU private copy helpers with raised globals.

Independent fixed budgets are 3 GiB per regular file, 32 GiB total copied regular
bytes (including selected external system dependencies), 100,000 file/link
entries, 512 UTF-8 bytes per relative path, 32 MiB canonical runtime manifest,
600 seconds preparation plus 10 seconds owned-process cleanup, 2 GiB preparation
address space, and 100 GiB free disk before admission. They apply while streaming,
not only after a walk. Refuse overflow, a missing root or changed inventory; do
not silently omit files, raise a cap or retry. A failed exclusive context remains
visibly incomplete. Source cache hardlinks are allowed; outputs must be newly
created single-link files with independent storage. Memory stays bounded by
1 MiB chunks and bounded metadata; no `read_bytes` for large runtime files.

Source/destination traversal needs no-follow directory descriptors, regular-file
`fstat` checks and before/after device/inode/size/mtime/ctime identities, exact
byte counts, incremental SHA256, and exclusive writes beneath a private owned
0700 context root. Refuse special files, unexpected secret-like names, path
traversal, owner-writable-by-others directories and source mutation. Source-root
ownership may be the current account or root; no arbitrary user trees. Internal
relative symlinks are recorded and preserved only if normalized resolution
remains under the same selected root. The six venv interpreter aliases are the
only permitted cross-root links. Output file modes and links enter the manifest;
mode restoration never grants group/other write or set-ID bits. Final verification
must recheck the exact path/type/link/file set and every output hash before
publishing a complete context receipt. It is not enough to trust `RECORD` bytes.

Preserve the two venvs and CPython at their existing absolute paths **inside the
image**, and recreate only the fixed CPython home alias already named in
`pyvenv.cfg`. Preserve `/opt/rocm-7.2.4` and `/opt/amdgpu` paths; create a fixed
`/opt/rocm` alias to the packaged version. This keeps the reviewed CPU relay's
absolute interpreter identity without host runtime bind mounts. The image is
intentionally specific to this local filesystem layout; it is not a portable
rental image. No arbitrary directory from `/home` is copied.

The manifest pins both existing lock hashes, installed distribution/runtime
version identities, all selected file bytes/links/modes, the exact CPython aliases,
the actual copy recipe bytes, selected root identities, preparation source commit,
and base image
`localhost/heterodyne-agent@sha256:8d75b6c8177bf4ac840f5a9fefa6010f2527ae981922722c2b45517462405dc1`.
The host v3 154-file seal is a prerequisite/cross-check, not a full image manifest.
Do not describe installed files as reproducibly rebuilt from their wheel hashes.
The already cached pinned wheels can be rehashed for provenance but no installer
or package resolver runs in this increment.

Resolve dependencies statically from both Python binaries, both Torch `_C`
extensions and every regular Torch `lib/*.so` root as in the accepted host seal.
Any selected external dependency must be a regular file under the fixed system
library directories, content-pinned with its loader/SONAME symlink chain; reject
unknown roots. Include those files at their recorded absolute locations, with
bounded canonical aliases. Loader/libc pairing must be explicit and verified:
copying a newer library over an older base does not prove ABI compatibility.
The recipe must list all deliberate base-file replacements. Do not replace
base files opportunistically after a failed launch. Static resolution does not
prove every installed utility or dynamically loaded component works.

The fixed Containerfile has only pinned `FROM`, enumerated `COPY`, fixed `ENV`,
`WORKDIR`, nonroot `USER` and interpreter `ENTRYPOINT`; no `RUN`, package installs,
network or downloaded source. The build proposal uses existing
`/opt/podman5/bin/podman --runtime /opt/podman5/bin/crun`, `--pull=never`,
`--network=none`, `--layers=false`, a literal local image name and exact context.
It never invokes the engine. A reported build plan is not a built/tested image.

## Build and image validation gate after preparation

Actual Claude must first review the packager code and mocked/synthetic tests.
Root can then prepare the context within the fixed budgets, preserving failure
receipts and actual wall/CPU/I/O identities. A separately reviewed, committed
build/validation protocol pins the complete context manifest and recipe, base,
source and unique attempt identity **before** any build or image execution.
The actual image/config ID stays null until returned and independently inspected.
No floating tag substitutes for it.

A build supervisor needs a unique label/CID where applicable, owned-process
watchdog, bounded logs, resource/disk admission, exact cleanup and post-build
inspection. Build time and engine-client CPU are distinct from engine-service
CPU; unknown service CPU stays unknown. No claiming complete build compute from
client `RUSAGE_CHILDREN`. The reviewed build gate must specify cleanup for an
engine-side build still running after client death; killing its client alone is
not proof. Until that fixed ownership/cleanup contract is implemented and reviewed,
the generated build proposal remains non-executable.

A non-GPU loader/import diagnostic can be a separately frozen validation stage;
it must have its own consumed latch and error report and must not probe devices
or silently evolve into training. The broader local container engineering goal
remains a distinct new experiment, not rerun v3.

## Required container execution successor

This is a boundary sketch, **not** implementation or execution approval. A new
reviewed design and frozen protocol must pin the actual candidate image, accepted
host v3 ledger, new clean execution source/full source manifest, reward bytes,
model/data/split hashes, seeds and unchanged tiny SFT/GRPO numerical contract.
It needs unique source/output/scratch/unit/CID/attempt IDs, actual code GO, exact
raw review hash and one sole root-owned attempt; first failure stops. Host v3 and
CPU devpts protocols/artifacts remain immutable. No held-out/final rows are
packaged or opened, generated Python or policy tool/network access is added.

Do not make the host `inside_preflight` accept generic container overrides.
Its exact host UID/groups/unit/path checks are not container-compatible.
Add a fixed container-specific admission/relay profile selected only by the
trusted entry point; reusing numerical kernels needs a narrowly reviewed wiring
seam in `train_worker`, with no numerical or verifier/scoring/sandbox changes.
Container-specific CPU relay checks must enforce the same 25 s/20 CPU/8 GiB
address-space/1 MiB IPC and inner verifier 15 s/10 CPU/8 GiB/1 MiB contracts,
fixed packaged CPU interpreter and scratch ownership, and no surviving verifier
processes including different sessions. The container PID/cgroup membership proof
must be designed explicitly; host unit-name checks cannot simply be skipped.

Candidate device contract exposes only `/dev/kfd` and `/dev/dri/renderD128`,
currently root:render(993), mode0660, character major/minor511:0 and226:128.
The invoking shell lacks render/video groups while the configured account has
them. Start the **rootless** engine through a uniquely owned bounded service
running as openclaw/claws with SupplementaryGroups render/video, rather than
changing login groups or Qwen. Use crun `--group-add=keep-groups` with explicit
keep-id mapping/nonroot UID; prove actual group/device access inside before GPU
import. Mapping and keep-groups compatibility are untested and may fail; do not
fall back to root, `--privileged`, all of `/dev/dri`, host IPC, extra capabilities
or `seccomp=unconfined`. Bind no host runtime or home directory. A failure needs
negative evidence and a separately reviewed successor.

Retain no-pull/no-network, proxy env refusal, read-only image/source/inputs,
cap-drop ALL, no-new-privileges, exact nonroot identity and mapped private devpts.
Use a 16 GiB memory cgroup with swap0, 1 GiB private scratch tmpfs and fixed
128 MiB worker file limit; keep 16 MiB retained artifacts and existing IPC caps.
One HIP gfx1151 device, ATen GRU path/no MIOpen gradient, 8 GiB Torch allocator
fraction and GPU model/activation/gradient/Adam placement are required, with no
CPU fallback. Check at least32 GiB free RAM and40 GiB free disk for the runtime
attempt, without stopping Qwen. Memory/RSS/tmpfs/GTT/driver observations overlap
and never become a unique physical-memory bound. Device access applies to the
trusted container processes collectively; CPU relay does not establish separate
GPU-device denial for the verifier.

Supervision must own exact container and service identities, observe resource
counters before destruction, stop/kill/remove only owned objects, and prove
container plus escaped-session cleanup. A container PID limit/cgroup does not
prove an individual subprocess was reaped. Freeze at most600 seconds training
with an outer deadline/reserves that cover admission, native termination grace,
cleanup and final integrity; do not borrow the host's budget without accounting
for extra engine clients/service work. Engine-service CPU may stay unknown and
must limit any complete outer-accounting claim. Within-backend restore and
16 successful distinct verifier calls are required. Cross CPU/HIP or host/container
tensor-bit equality is not a new requirement without prior protocol justification.

## Implementation and review scope

The next fresh builder implements only fixed context preparation, full manifest
verification and dry build-plan generation, plus synthetic filesystem tests.
Tests cover sparse/large-file streaming without huge allocations, each budget
boundary, mutation/link/root escape/hardlink/special-file refusal, interpreter
aliases, exact set/hash/mode drift, deadline/partial receipt, offline Containerfile
and fixed argv. No actual installed runtime copying, engine, GPU, network,
protected row reads or new experiment is required for those tests. Preserve all
CPU public contracts and constants. Full pinned CPU tests, ontology, diff and
production quality checks precede actual Claude auto code review. Root then
chooses the next reviewed preparation/build gate from concrete artifacts.
