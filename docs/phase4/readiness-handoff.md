# Phase 4 local readiness and approval handoff

Accepted evidence covers tiny offline CPU host/container consistency and a
separate local host ROCm engineering pass. It does not establish GPU-container,
CUDA, remote execution, rental readiness or WSP efficacy. The
[sealed devpts report](../../experiments/20261112-surgeon-devpts-smoke-v1/REPORT.md)
and [sealed ROCm v3 report](../../experiments/20261112-surgeon-rocm-smoke-v3/REPORT.md)
bind each execution to its own source, protocol, runtime and artifacts. No
execution is authorized by this handoff.

## Concrete CPU packaging reference

The [reference spec](cpu-container-reference-spec.json) is a validated data-only
transcription of the accepted CPU container configuration, with canonical spec
SHA256 `c17cf7c2dec03eedf675bf7fa302bb244c6556784eb91eceb4379eff3a8e0ea2`.
It replaces the generic template's original run/protocol identities and null
image with the actual accepted devpts identities. Its run ID identifies an
already consumed attempt; it must never be submitted as another execution.
It provides a concrete CPU packaging reference for reviewing a successor
design. It is not a future GPU run spec; changing its backend or image cannot
create one.

| Pin | Accepted reference |
|---|---|
| Executed source | `be6f2ed13da4cd529162de2cc95fe1017084a941` |
| Frozen protocol | `experiments/20261112-surgeon-devpts-smoke-v1/protocol.toml`, SHA256 `a591d4a2c4ac7aa5f5caa5df5014fd3b6974291f9c7214e9b0d5ddc26ec37e3e` |
| Model and data | Exact model initialization, synthetic manifest and three split hashes in the reference spec; seed 0, sampling seed 11 |
| Runtime | CPU Python 3.11.15, Torch 2.10.0+cpu, CPU lock SHA256 `170fae96b494c165ed45143e28730264908410409aa42487d6db62aa25a510ad` |
| Local image/config ID | `sha256:f7311c497ab54e9f1e1177cfff20ba03caa1ed6b4c68fba7fb0088d910f8f56d` |
| Tracked source aggregate | `abb8880b439fd8dbbc71181be8d88290a7dfc8c21c713fc65027ef7d4ad9b596` |

The image field is the tested local image/config ID, not a published registry
manifest digest or proof of portability to another OS/architecture. The CPU
image proves no GPU compatibility. The spec captures bounded inner run limits;
the frozen protocol and report additionally bind private-devpts argv, source
bundle, reviewed supervisor, outer limits/latches and cleanup evidence. A spec
alone does not encode or replace those execution requirements.

The 523-parameter unpretrained typed-action model performed one SFT update and
one GRPO update using reward-only synthetic rows. All 16 fresh verifier calls,
model/patch/base restores and exact host/container parameter-hash comparisons
passed. Container inner wall was 37.14034703996731 seconds and charged CPU was
36.873268 seconds; outer wall was 38.06231937103439 seconds. Engine-service CPU
remains unknown, so complete outer compute accounting is not claimed. These
measurements are specific to the accepted fixture, not throughput estimates
for a pretrained model or rented hardware.

The [estimate](cpu-container-reference-estimate.json) keeps rate, conditional
cost and hard cap null. Its requested 600-second bound is a limit, not a
measured device workload or price quote. The [approval report](cpu-container-reference-approval.json)
returns `launch_allowed: false`; no human approval is asserted. This reference
is unpaid, so the validator's missing list does not enumerate paid-provider
gaps. Those gaps remain mandatory for a paid successor.

## Separate GPU and remote gates

ROCm v2 failed with LLVM's file-too-large error. Its incomplete statistics and
initial cleanup uncertainty remain negative evidence; no successful GRPO,
restore or complete GPU result is inferred. Actual Claude accepted the v2
negative evidence without required corrections;
all 27 manifest files were verified. The audited negative-evidence tree is
`2d27ad871761b9f9e84f7ecd9480fba35b51b20b`; the audit ran at its design-only
descendant `9b0e758b3d343d28116ca32d20351fca41e5dc2a`. Raw audit: 215,206 bytes,
SHA256 `fd4505e87feb8c12f63ad8754d29cd5524fc6646f62835544e373740334f9593`,
wrapper wall 134.16647906799335 seconds. The local review summary is
`/home/openclaw/repos/rwsp-phase4-rocm/runs/reviews/phase4-rocm-v2-evidence-audit-summary.json`;
the [tracked v2 audit seal](rocm-v2-evidence-review.json) now records that
acceptance. This confirms a failed attempt with incomplete accounting; the
original ledger and external reset remain separate.

The sole ROCm v3 host attempt passed at source
`1571ed4ee31a1c58d83de50e46f989625157d8fe`, tracked-source SHA256
`622c53b261949dd965b8471a046663efe3529b13f427013fa1df4324c8dd0caa`.
It used the admitted local gfx1151/HIP 7.2.53211 runtime, the same tiny
523-parameter FP32 fixture and seeds, one SFT/GRPO step, 16 unchanged trusted
CPU verifier calls, and exact within-backend model/patch/base restores.
Wall was 45.12668514001416 seconds and charged CPU was 47.665083 seconds;
scoped accounting and cleanup passed, with final serialization excluded.
Nullable TasksCurrent stayed null and independent task-absence proof was
retained. CPU/HIP checkpoint bits differ as allowed; these runs support no
backend speed or quality comparison. The partial runtime seal and Torch
allocator counters are not a complete reproducible image or full shared
GPU/driver-memory accounting. The successful successor does not prove the
v2 failure cause.

Actual Claude accepted v3 evidence at
`daef37fedc34d5bbeb6c3d12e6baceea7f461c2e`, with no blockers, checking
all 24 manifested files, 19 original artifact entries, 334 source blobs and
27 preserved v2 evidence files, and passing 365 CPU tests. The
[tracked v3 audit seal](rocm-v3-evidence-review.json) records raw 159,617 bytes,
SHA256 `1b1e09c217bd1a5297807e49fb6e090542c8a9edd47334df20342175d4387ee1`,
wrapper wall 101.6987763409852 seconds. The accepted branch seal is
`102f8916b481a6e36c5abcf8f1f53faaa9c31a4f`.

This establishes only the local host ROCm engineering path. GPU-container
execution, CUDA, a tested GPU image, a concrete remote execution adapter and
independently verified provider termination/expiry remain untested or
unimplemented. Neither the CPU container nor the ROCm host pass discharges
these separate gates.

## Local preparation increment

The separately reviewed offline ROCm context packager is integrated from seal
`7c693cd2299fa424764c0c8427afa724e7475181`; actual Claude accepted code
`42a9a426ea9578f910b3bf3803dcf4a7b1dc498c`. This is code acceptance for a
later separately frozen preparation-only attempt, with synthetic CPU tests.
No installed runtime copy, real context preparation, build or image exists
from this increment. The [packager implementation note](rocm-container-implementation.md)
and [code review](rocm-context-code-review.json) record its limits and scope.

The fixed trusted-runtime context has separate budgets from CPU packaging and
remote/artifact ingress. Its dry build plan remains `executable=false` and
`image_id=null`. Real-scale I/O/deadline and manifest/memory limits may refuse
honestly. Base ABI, dynamic loading, UID/GID, kernel/driver and alias COPY
ancestor ownership/modes remain unresolved build gates. An independent hard
OS preparation supervisor and separately frozen attempt protocol are distinct
requirements; the pending supervisor proposal is not integrated or accepted
by this code merge. None of these source preparations proves GPU-container
execution or portability. Independent actual Claude review accepts the combined code-only increment;
its limited scope is recorded below.

The bounded remote stage/collect transport is integrated from seal
`0911ebbbe66261a78af5a777e4cf0ef98ce4228b`, with actual Claude code acceptance
at `dd04d83f699ec3a4ec309fc4a27c9e7668dae9fd`. Acceptance covers synthetic
CPU fixtures and fake local processes only; see the
[transport review](remote-transport-code-review.json). Real connections remain
literally disabled and public `execute_remote` still denies execution. There
is no execution opcode, provider adapter or independently installed receiver
provenance. Source transfer is a bounded allowlisted subset, not a complete
source-closure claim. Local receipts do not establish remote CPU, billing or
termination. Cooperative filesystem deadlines and collection's private-parent,
no-same-UID-writer assumption remain explicit. No SSH connection was attempted.

The combined increment passes 458 pinned CPU tests in 34.639 seconds and the
ontology validates at 246 nodes and 333 edges. Actual Claude accepts this code-only integration at `a51d61c`, with no
blockers, 458 tests in 35.949 seconds and ontology 246/333. The
[review seal](transport-packager-integration-review.json) records exact findings
and coverage limits, including no new reviewer-authored adversarial tests or
audit of individual test assertions. Provider-specific execution, independent hard
preparation supervision and actual GPU-container validation remain separate
work; neither the transport nor packager acceptance completes Phase 4.

## Provider-specific paid-run gate

A provider-specific GPU proposal needs the provider and exact resource/hardware,
backend/runtime/image identities, billing rate and hard monetary cap. Missing
provider/resource/rate/cap values remain null. With those inputs, a separate
successor protocol and run spec must bind the accepted source, model/data/split
pins, unique run identities, resource limits, execution adapter and independently
verified termination/expiry behavior. Freeze and commit that protocol before
execution, obtain actual Claude review, and obtain the user's specific paid-run
approval bound to the final immutable spec hash and cost estimate. The existing
CPU protocol's attempts are consumed, and the integration source has not been
experimentally executed. Neither local-experiment approval nor a valid JSON
contract authorizes a paid launch.

## Human interface and internal boundary

The frontend must accept human-language intent and present understandable
plans, results and approval choices. Internally, orchestration may use typed
actions, tensor/weight patches or other efficient representations; English is
not a constraint. The present tiny fixture exercises three typed action IDs,
context tokens and hashed artifact/evidence references. It does not demonstrate
a conversational frontend or a pretrained general-purpose orchestrator.

Any future language frontend should translate intent into explicit typed task,
action and artifact contracts at the trusted boundary. Independent verifier
results and resource/approval checks continue to bind exact identities. A more
efficient nonlanguage representation must account for its encoding, transfer,
decoding and compute costs before an efficiency claim. This preserves a usable
human interface without assuming that inter-model communication must be prose.

## Integration review scope

This handoff records source-bound evidence and data-only references; it does
not change frozen protocols or authorize experiments or services. The
initial integrated implementation passed all 348 pinned CPU tests. Actual
Claude accepted the evidence-integrated milestone at `5ee1ac9`, with no
blockers, 348 passing CPU tests and ontology 225/302 before sealing. Acceptance
covered that earlier milestone. The v3 integration adds the independently
accepted lifecycle implementation, tests and host evidence. Actual Claude
accepted this integration at `c9a9aae`, with no blockers, 370 passing CPU tests
and ontology 235/317 before sealing. The
[separate ROCm integration audit](rocm-integration-review.json) preserves its
exact final text and limited milestone scope. The merged source has not itself
been experimentally executed. The 21 historical inherited
quality findings remain documented. Review metadata and scope are recorded in
[the integration note](integration.md) and [review record](integration-review.json).

At the merged source, the reviewed ROCm hook adds
`inner_verifier_launcher_threads` and rewords the OpenBLAS accounting note
for CPU records without changing numerics. The accepted `be6f2ed` evidence
remains bound to its own source; a new experiment must freeze its own protocol
and source. This handoff does not authorize a replay.

## Subsequent preparation and planner integration candidate

The later isolated candidate includes the independently accepted preparation
supervisor and the audited negative preparation v1 evidence, plus the accepted
pure image planner. Its sole preparation failed the name policy before copying;
the exact rejected input is unknown and cleanup is confirmed. No complete ROCm
context, image build or GPU-container run is available. The original attempt
remains consumed, and no retry is authorized by this integration.

The combined source passes 534 CPU tests in 39.000 seconds and ontology validation
at 263 nodes / 363 edges after two test-only fixture corrections. Existing
production bytes and all accepted added production bytes are unchanged, and all
41 frozen protocols are preserved. Failed validation runs, the two test deltas
and nonzero quality findings are explicitly recorded in the
[integration manifest](preparation-planner-integration.json) and
[integration note](integration.md). Actual Claude integration GO at `153b828` accepts landing this source milestone
only; the [review seal](preparation-planner-integration-review.json) records its
69 focused tests, independent source/protocol/evidence checks and coverage limits.
The seal adds one Finding (264 nodes / 365 edges) without source changes.
B1–B10 image operational gates, exact-input diagnosis, scientific gates and the
provider-specific paid-run gate remain open.
