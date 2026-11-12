# Offline ROCm image compatibility and build gates

Status: actual Claude **GO WITH CONDITIONS** for design direction and the first
pure-planner/validator/fake-state increment at
`052b146a20dd286e0e67d5827a33050046e8019a`. Service/supervisor or real-engine
implementation is **NO GO** pending B1–B5; freezing the fixture is **NO GO** pending
B1–B10. These scopes and the exact verdict are preserved in the
[review seal](rocm-image-gate-design-review.json). The amendments below do not
assert a new unconditional review. Bead `rwsp-8mu.5.4.4.3`. Based on accepted main
`13cb242e1e5aadd780fa2588c9040706185f70b5`. No engine, service, installed-runtime
walk/copy, device, model, data or network operation was used to write this proposal.
It freezes no experiment and authorizes no build. Preparation, image construction,
non-GPU compatibility and GPU execution remain different gates.

The normative first-increment contract is [pure planner and validators](rocm-image-planner-contract.md). The separate [B1–B10 operational contract](rocm-image-operational-gates.md) records decisions, remaining unknowns and refusal rules; none is silently discharged by a pure test.

## Inputs and evidence boundary

The [packager code review](rocm-context-code-review.json) accepts exact source
`42a9a426ea9578f910b3bf3803dcf4a7b1dc498c` for preparation only. The
[integration review](transport-packager-integration-review.json) accepts the
code-only merge; neither establishes a completed runtime context or image.
The [conditional preparation design](rocm-container-design.md) remains binding.

The immutable base reference is
`localhost/heterodyne-agent@sha256:8d75b6c8177bf4ac840f5a9fefa6010f2527ae981922722c2b45517462405dc1`.
This is distinct from the accepted CPU runtime image
`sha256:f7311c497ab54e9f1e1177cfff20ba03caa1ed6b4c68fba7fb0088d910f8f56d`.
The CPU [private-devpts report](../../experiments/20261112-surgeon-devpts-smoke-v1/REPORT.md)
proves one fixed CPU container run, not this base's ABI, a ROCm image or rootless
build supervision. Host ROCm v3 remains separately accepted; v2 failure stays
negative evidence. No scientific Phase 3 pass, efficacy or rental readiness follows.

A full build requires a successful, independently accepted preparation receipt,
its canonical manifest and every context-file identity. The current sole
preparation attempt is still pending outside this branch. A failed preparation
stops that attempt; this proposal does not permit a retry or partial-context use.
Image IDs stay null until a successful build and independent inspection.

## First gate: a tiny base-only metadata fixture

Before copying the full runtime into an image, implement and review a fixed
synthetic fixture. It needs no prepared runtime or GPU. Freeze its source,
exact engine/runtime identities, pinned local base, complete fixture bytes,
expected metadata rules, budgets and unique attempt identity before engine action.
Its candidate identity is `20261112-rocm-image-metadata-v1`; a freeze may choose
a later date before execution, but a consumed identity is never reused.

The fixture inspects the fixed base without executing its entrypoint. It records
the exact image/config/manifest identities, OS/architecture, configured user,
environment and entrypoint. Image metadata is data, never an implicit command.
A bounded, non-executing image-filesystem export supplies a static inventory of
existing destination ancestors, alias leaves, account files and ELF providers.
Do not mount the image root onto the host or use its loader/`ldd` on the host.
Use a bounded parser of the exported final filesystem, not host tar extraction
or a naive union of raw layers that ignores whiteouts. If a stopped inspection
container is required, create and inspect its exact ID without starting it;
it is an owned object subject to the same cleanup proof. The implementation
must distinguish manifest/repository digests from image/config IDs and verify
their recorded relationship instead of comparing unlike hashes.
Read-only inspection/export is still included in the frozen attempt and its
resource/ownership accounting.

The fixture then builds a tiny image with a fixed sentinel tree and the proposed
alias operation below, with no `RUN`, entrypoint execution, GPU or host runtime.
Export/inspect its filesystem and compare it to the base:

- Every preexisting ancestor's type, uid, gid, mode and symlink target must stay
  identical. Content hashes for protected existing regular files must match.
- Existing alias leaves or runtime destination subtrees cause refusal before
  build; the initial deliberate base-replacement list is empty. An ancestor that
  is a symlink is not silently followed. Missing parents are enumerated as newly
  created directories with explicit acceptable metadata.
- The two new alias leaves must be symlinks with exactly the declared targets;
  dereferencing, directory substitution and extra archive entries fail.
- The sentinel tests directory-bearing `COPY` destination/ancestor behavior as
  well as alias extraction. No assumption that only the old broad alias COPY
  can change metadata is permitted.

An engine/extraction mismatch is a failed fixture, not permission to change the
recipe and rerun. Preserve it and review a successor. Static synthetic tests
alone cannot establish the selected engine's actual metadata semantics.

## Recipe correction without rewriting accepted preparation evidence

Never edit the prepared `Containerfile`, manifest or completion receipt. A new
stdlib-only recipe compiler produces a separate exclusive derived context and
manifest, naming the original input manifest/hash/source and the new compiler
source. The accepted packager's dry plan remains non-executable.

The candidate correction replaces `COPY runtime/aliases/ /` with a tiny canonical
uncompressed tar consumed by an explicit local `ADD`. The archive contains only
these two symlink headers, with no directory headers:

| Member name | Literal target |
|---|---|
| `opt/rocm` | `rocm-7.2.4` |
| `home/openclaw/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu` | `cpython-3.11.15-linux-x86_64-gnu` |

The six original venv interpreter links remain in their respective copied trees;
they are not additional archive members. Reject absolute member names, `..`,
duplicate names, hardlinks, files, devices, FIFOs, directory records, PAX/GNU
extensions, arbitrary link targets and trailing nonzero data. Encode fixed
uid/gid/mode/mtime and deterministic padding exactly as the pure contract states:
10,240 bytes, root-owned two-link ustar, independently validated before build. Sparse headers prevent an explicit request to
replace ancestor metadata; **they do not prove engine extraction preserves it**.
Only the base-only fixture can establish that behavior for the pinned engine.

The other six tree COPY operations use fixed destinations from the accepted
design. Their destination subtrees must be absent in the base and ancestor
metadata must satisfy the fixture's preservation checks. Their normalized file
modes and numeric ownership stay explicit. No COPY/ADD may target base `/lib`,
`/usr/lib`, `/etc` or a symlink-equivalent destination; no RUN repairs ownership.
New image runtime files may be root-owned and read-only if separately reviewed;
do not quietly reinterpret the original 1001:1004 recipe contract.

The compiler must not hardlink files into the original context: that changes its
single-link evidence. A derived copy uses independent inodes, no-follow opens,
bounded streaming and observed identity checks. A reviewed reflink optimization
may replace physical copying only with independent-inode/content verification;
otherwise stream-copy or refuse. Preserve source and derived modes/hashes and
exact tree sets. Derivation has its own frozen preparation stage and disk/I/O
budget; no extra 28.6 GB copy or rehash is hidden inside a cheap recipe operation.

## Proposed fixed interface and ordered implementation

There is no new executable API in this proposal. A fresh implementation should
add one narrow module for fixed plan/admission/recipe rules and a separate
supervisor for engine ownership. Candidate interfaces are:

| Trusted entry point | Contract |
|---|---|
| `metadata_fixture_plan()` | Pure fixed fixture/recipe-shape manifest; always hardcoded executable false, with unresolved operational fields explicitly null |
| `derive_image_context()` | One fixed accepted input/unique output; no caller-supplied roots, recipe, image, command or budgets |
| `build_local_image()` | Sole admitted offline build, exact owned state and reviewed derived manifest only |
| `validate_local_image()` | Separately frozen non-GPU diagnostics for one inspected image ID, never training |

Start only with pure planners, canonical archive/schema validators and fake-state
lifecycle tests under the four conditions in the linked pure contract. The module imports no
subprocess or engine code, has no live runner and accepts no public CLI,
environment or parameter overrides. A pure event/state reducer suffices for
fake-engine tests; do not add an injectable arbitrary callable. Its false flag
is not flipped after review. A future separate executor needs its own acceptance.
Then obtain actual Claude code review. Service implementation and fixture freeze
remain blocked as specified by B1–B10; planner acceptance cannot bypass them.
Implement derivation and full build only after the fixture and successful context
preparation provide actual immutable inputs. Dynamic compatibility and GPU
execution each need their own reviewed successor. Test-only private constant
patching does not become a CLI/environment override. No automatic stage chaining
continues past a failed gate.

## Engine ownership, offline operation and proposed budgets

Use only the selected existing `/opt/podman5/bin/podman` with
`--runtime /opt/podman5/bin/crun`, exact version/binary/config/subuid/subgid pins
verified by bounded admission. Do not substitute the distro manual or binary.
Every image acquisition is local: `--pull=never`, `--network=none`, no proxy or
credential environment, no socket mounts, no registry login or dependency
installation. The fixed recipe grammar permits only pinned FROM, allowlisted
COPY/ADD, literal ENV/WORKDIR/USER/ENTRYPOINT; no RUN, URL ADD, remote/named-network
context, ONBUILD trigger or unreviewed base trigger. Base ONBUILD metadata must
be empty before build. Image entrypoints are never executed by build acceptance.

Each attempt owns exclusive graphroot/runroot, image name/label, iidfile, export
paths, evidence directory and system-manager unit. A fixed VFS storage profile
avoids assuming host FUSE exposure, but its disk expansion is an unverified
feasibility gate. Export the already-local pinned base from the existing store,
then load it into the private store; bound and hash that OCI archive, and independently
verify the loaded base identity. Normal bounded read locks used by image save
are permitted; copying a live engine database, exclusive maintenance locks or
changing shared storage is forbidden. Existing engine objects, images and Qwen
remain untouched. No shared
prune/reset/remove-all or cleanup selected by a name substring is allowed.

The chosen engine profile is ordinary rootless Podman as openclaw (1001), group
claws (1004), launched by root into a fixed delegated system unit. It may use only
the already-installed, separately hash-pinned `newuidmap`/`newgidmap` helpers and
existing subordinate-ID assignments. The engine ancestor must not set
NoNewPrivileges: it blocks those setuid helpers and cannot preserve a multi-owner
base. Do not invent a single-UID ownership-flattening fallback. This explicit
choice applies to the trusted engine only; a later diagnostic container remains
nonroot, cap-drop ALL and no-new-privileges. No host policy, sudoers, account,
subuid/subgid, helper mode/capability or persistent config is changed. Missing or
incompatible existing helper support refuses. Do not reuse the preparation
supervisor's TasksMax=1/NNP profile. Rootless namespace/cgroup compatibility is
still untested and exact selected-engine commands/config remain B1–B5 gates.
No privileged
container, rootful engine, host namespace/device/runtime bind, security-profile
disablement or unreviewed helper fallback follows a failure. A need to change
host policy is a new design gate, not an implementation convenience.

Proposed separate ceilings, to be fixed before their respective freezes:

| Resource | Tiny fixture | Derived context/full image build |
|---|---|---|
| Main wall, including admission/export/import/build/audit | 600 s | 900 s derivation; separate 900 s build |
| Additional cleanup reserve | 60 s (660 s total) | 120 s per stage (1,020 s total each) |
| Unit memory / swap / tasks | 8 GiB / 0 / 512 | 8 GiB / 0 / 512 |
| CPU rate | 400% quota | 400% quota |
| Initial free disk | 200 GiB | 200 GiB |
| Base archive / per engine file | 64 GiB | 64 GiB |
| Derived runtime input | not applicable | original 32 GiB / 3 GiB per file / 100k entries |
| Streaming stdout/stderr / all metadata | 4 MiB each / 32 MiB | 4 MiB each / 32 MiB |

These are proposals, not observed requirements or widened packager limits.
Image-storage and archive bytes are distinct from the 32 GiB runtime payload.
Record per-stage bytes and free-space low-water marks; stop on the fixed floor,
not only ENOSPC. Disk admission and sampling are refusal/watchdog rules, not a
kernel disk quota or an absolute prevention of overshoot. Final exact storage
accounting requires implementation proof before freeze. A CPU quota limits rate, not total CPU;
sample unit CPU with separate controller/reaped-client measures and retain null
for unavailable engine/manager cost. Do not sum overlapping samples or claim
complete build compute from client RUSAGE_CHILDREN.

All commands need bounded outputs and process groups, individual deadlines within
the outer budget, and exact ownership evidence before each mutation. Record
InvocationID/cgroup and owned engine object IDs before stop/kill/remove. Killing
the client is not engine cleanup. Require cgroup task absence, no surviving owned
helper/client sessions and an empty owned build/container inventory in the private
store before success. Inspect counters/state before destruction. If engine-side
objects or their ownership cannot be established, preserve private state and
record cleanup incomplete; do not delete the store to pretend cleanup succeeded.
Uninterruptible tasks can defeat physical termination; report that at the outer
deadline without extending it or claiming absence. No retry of a consumed attempt.

## ABI and runtime compatibility after a built image exists

Static image inspection must compare every ELF's recorded version requirements
and DT_NEEDED resolution against the **actual image** providers/search paths,
including private `/opt/rwsp-syslibs`. Record exact required/provided versions,
unknown GNU version namespaces and missing providers. The current parser's
highest GLIBC/GLIBCXX requirement is not by itself a proof of every required
versioned symbol or correct runtime resolution. Do not copy host glibc/loader
or repair the base opportunistically. Unsupported static analysis refuses.

A later bounded non-GPU container diagnostic uses the inspected image ID,
read-only root, no network/devices, private devpts, nonroot identity, fixed scratch
and no host runtime mounts. Verify interpreter and both venv aliases, account and
directory permissions, actual loader/provider identities and safe Python/CPU
imports. Do not import Torch before the diagnostic explicitly permits it; even an
import may load native code or create threads. No source from the image is run on
the host. Successful static analysis or one import does not establish all dlopen,
compiler-resource, HIP, driver or kernel paths.

GPU execution remains a further frozen experiment with only `/dev/kfd` and
`/dev/dri/renderD128`, exact device identity/groups, rootless keep-id/keep-groups
and an in-container access proof before GPU import. Missing supplementary groups
are not fixed by broad device binds or privileges. Preserve the accepted design's
16 GiB memory, swap0, 1 GiB scratch, 8 GiB Torch allocator, 16 MiB retained
artifacts, 25 s/20 CPU relay and 15 s/10 CPU verifier contracts. Its tiny numerical
SFT/GRPO fixture and 16 distinct verifier calls need separate code/protocol review;
host ROCm success cannot stand in for this container result. CUDA/provider/billing
expiry and specifically approved spend remain later missing gates.

## Validation and acceptance

Synthetic tests must reject archive/path/target/type changes, stale manifests,
existing destinations, ancestor symlinks, base/config/ONBUILD drift, omitted
files, mutable/hardlinked inputs, missing counters, source/receipt mismatches,
timeouts, partial iidfiles, ambiguous launches, changed unit/object identities,
late descendant sessions, log overflow and cleanup failure. Test exact offline
argv and no public roots/recipe/image/budget overrides. No new test executes a
real engine, image, runtime, network or GPU before a frozen experiment.

Each real gate requires an actual Claude design/code/protocol review, committed
immutable protocol and sole consumed latch, measured evidence report, independent
evidence review and ontology validation. Missing measurements remain missing.
Models/datasets/splits/LoRA/seeds are explicitly not applicable to the metadata
fixture and build; do not open evaluation rows for provenance. Record image IDs,
source/protocol/context/recipe/archive hashes and hardware/engine identities.
Bulk stores, archives and contexts stay untracked. This proposal makes no claim
that the sparse ADD, rootless profile, static ABI check or build cleanup is already
implemented or proven. The conditional review above does not establish operational acceptance.
