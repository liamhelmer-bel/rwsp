# Offline ROCm context preparation candidate

This implements the conditional design at `e0e8fc511d74d196452380c5cfd9b01af7ccfa81`.
Actual Claude code review is still required. No installed runtime was copied,
image built, GPU imported, device opened, service changed, or experiment run
while implementing this candidate.

The stdlib entry point is
`rwsp.rocm_container_bundle.prepare_runtime_context(attempt_id)`. It accepts only
a unique lowercase attempt identity. Source roots, destination worktree,
interpreter pins, lock pins, budgets, image proposal and engine paths are private
constants. There is no CLI, environment override, arbitrary root, or build entry
point. A caller must first freeze and commit the separately reviewed preparation
protocol. This document is not that protocol or execution approval.

An attempt lives in this isolated worktree's
`artifacts/rocm-context-<attempt_id>/`. Admission requires nonroot openclaw,
an owned worktree and 100 GiB free disk. Exclusive directory creation, a durable
consumed latch and a started receipt precede copying. The completion receipt is
written exclusively only after exact source rewalks and repeated output rehashes.
An absent or invalid completion receipt means incomplete, including abrupt death.
An incomplete attempt is retained and cannot be reused. Failure receipt creation
is best effort under a separate ten-second reserve; it cannot convert failure to
completion. There are no child processes to terminate.

`rocm_context_fs` inventories with no-follow directory descriptors, owner/mode
checks and device/inode/size/time identities. It resolves links from inventory
strings, independently copies files with at most 1 MiB chunks, normalizes modes,
fsyncs output, and verifies exact paths, types, modes, link targets, single-link
storage and hashes. Source modes are explicitly separate from staged modes.
Source hardlinks are permitted. Source identities detect observed changes and
do not constitute an atomic filesystem snapshot.

`rocm_context_elf` handles bounded little-endian ELF64 x86_64/AMDGPU program
tables, dynamic requirements and GNU version requirements without executing a
loader or tool. Malformed or unsupported ELF refuses preparation. Every selected
regular file is checked for ELF magic; every ELF is inspected, including files
unreachable from Torch or Python. The dependency resolver uses only inventoried
selected paths, lexical `$ORIGIN`, and fixed system directories. It does not model
inherited loader state, unsupported substitutions, or dynamic loading. Missing
or unsupported resolution remains explicit in the manifest. External dependency
closure is recursive; canonical bytes and aliases are copied to private syslibs,
and collisions or core-library names/SONAMEs refuse. No glibc or loader is copied.
GLIBC/GLIBCXX requirements and unknown version names remain per ELF. Base ABI
compatibility and dynamic completeness remain unverified even if static closure
has no unresolved entries.

The accepted host v3 seal is bounded-read from its original isolated worktree,
`/home/openclaw/repos/rwsp-phase4-rocm/runs/phase4-surgeon-rocm-v3/runtime-seal.json`,
with SHA256 `07eaf908ce81e159342eefb956c03f6b1d045fd4e80eb73d6f28575c0b07ba0e`.
Its 154 existing file pins are cross-checked without rewriting the evidence.
Both lock pins are also checked. Those identities remain provenance for installed
files, not a claim that wheels were reproducibly rebuilt.

The canonical manifest contains all copied file bytes, normalized/source modes,
source identities, links, fixed root identities, six interpreter triples, two
synthetic aliases, private library provenance, ELF reports, recipe and source
commit. The compact source identity field order is named in the manifest; each
selected entry's original identity lives alongside its output record rather than
being duplicated in a second full tree. Serialization stops at 32 MiB. The fixed
Containerfile has seven enumerated COPY operations and no RUN. The dry argv never
invokes Podman. `verify_context(attempt_id)` rehashes a completed context and
returns the fixed proposal with `executable=false` and `image_id=null`.

Synthetic tests use temporary owned directories, small generated ELF files and
a sparse file. They cover the independent budgets, source/output drift, links,
hardlinks, special files, modes, six aliases and interpreter pin, private SONAME
collisions, malformed/unreachable ELF, recursive private closure, unresolved ABI,
deadline and incomplete receipts, exclusive attempts, fixed recipe/argv and
refusal of ignored files and public overrides. Tests patch private constants;
none copy installed runtime files. Existing CPU, remote and artifact caps are
unchanged. The initial full pinned CPU suite passed 393 tests (365 inherited and
28 new); this is software validation, not an experiment result.

The real 28.6 GB runtime, complete ELF population, 600-second I/O cap and manifest
size have not been tried. They may refuse. Unsupported input must be recorded as
a failed preparation before any new design is chosen. An actual image requires
the later reviewed build ownership/cleanup and ABI validation protocol; container
execution and GPU training remain further gates.
