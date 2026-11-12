# Successor offline ROCm preparation design

Amended design candidate, Bead `rwsp-8mu.5.4.4.5.2`; first actual Claude review
is GO_WITH_CONDITIONS at exact `6a590b0bfc38317909ceb55082b7f897dd12a829`.
All C1–C11 below are mandatory; targeted review resolves C1–C11; R1 below is incorporated without a further
design-review requirement.
This author has made no implementation, protocol, runtime or service change.
The base is narrow-packaging design `37b11cbb5f0a4d6a789d85afcee9cafe895ae0a7`
with accepted diagnostic evidence `88c4c5e607ffc34dfcb5818c5cc8c896a74f3749`
merged before this proposal. The [narrow packaging design](rocm-narrow-packaging-design.md)
and all its nine initial and seven final conditions remain binding.

The consumed preparation-v1 failed. Preserve its original worktree
`/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol`, frozen protocol at
`1ac598b`, execution `95206c69ed7fee200b934809974770e315890042`, negative evidence
`6f6d3a6`, artifacts and latches. Do not rerun, repair or retarget it.
The accepted diagnostic is **INCOMPLETE**: metadata for one blocked regular file
and one pruned directory, unknown directory contents and unknown original causal
path. Its private-output filter deviation remains recorded. The private report
is 2135 bytes, SHA256
`235b17bb01511e864ea19753c4dbbc018b3e94115067ece06db3a9ee0402f59e`.
No report rows, observed names, encoded paths or exception strings belong here.
No success, dispensability or causality follows from these metadata categories.

## Smallest implementation boundary

Reuse the accepted `rocm_context_prepare`, child, `rocm_prepare_provenance`, IPC,
`Clients` and `Service` algorithms. Add one successor literal-contract module and
two zero-argument trusted entry stubs, controller and child. Factor only helpers
that actually need different bindings to receive one **private immutable binding**
selected by those stubs. Keep contract-independent clients/process identities,
streaming, budgets and cleanup algorithms shared. No second controller, client,
IPC or service implementation; no extensible profile registry or policy framework.

The binding is a frozen value with deeply immutable collections and derived
argv. The legacy literal object remains reference data; the executable internal
allowlist contains only the code-defined successor object. Internal shared
entry functions reject anything other than the exact permitted object by `is`
before side effects; an equal-valued copy is rejected. In the successor source
tree, the old zero-argument controller `run()` and child `main()` refuse
unconditionally before any side effect, even if old latches are absent. New
zero-argument stubs select only the successor object. Legacy literals remain
reference data; their original consumed worktree is untouched. An entry cannot select by
attempt string, environment, CLI, protocol content, worktree location or a public
keyword argument. Never replace module-global `c`, monkeypatch imported modules,
or infer a profile from a path. Existing legacy literal constants and
`fixed_protocol()` remain static; no automatic successor fallback.

This small explicit threading seam is preferable to process-wide contract
switching: controller, independent child admission, IPC paths, per-instance
service effective-property tables and provenance must agree visibly on the same
object. Keep pure helpers free of a binding where they do not consume it.
An immutable module-constant object supplies configuration, not executable hooks,
caller callbacks, arbitrary paths or alternate launch mechanisms. Tests may use
synthetic private fixtures; production selection remains the literal allowlist.
The code reviewer must reject redundant wrappers or broad injection surfaces.
An AST test proves shared controller/child/provenance/IPC/service/client modules
import neither contract module: only literal binding construction and fixed
entry stubs may do so. Per-instance effective-property/allowlist tables derive
from that binding; no stale import-time `_EFFECTIVE` or global unit/evidence
reference survives. Contract-independent `ENV` may live in neutral constants.
Tests patch private bindings or their identity allowlist only through
`unittest.mock`; there is no production test mode, setter, parameter, environment
variable or path-inferred bypass.

The packager public contracts remain exactly
`prepare_runtime_context(attempt_id)` and `verify_context(attempt_id)`, with no
budget/root/omission override. The narrow builder supplies its private fixed
`rocm_context_omission` report reader and selection propagation; supervisor code
must not duplicate or parameterize that policy. The new child still calls only
`prepare_runtime_context` once after release, no fork or worker subprocess inside
the service, and no second verification walk. The controller never calls the API
in its own process. It only hashes bounded completion metadata after termination.
No numerical, verifier, scoring or training interfaces change.

## Proposed literal successor identities

These are design choices for later reviewed code, not created directories or a
frozen protocol. All old identities remain separate.

| Binding | Proposed value |
|---|---|
| Worktree | `/home/openclaw/repos/rwsp-phase4-rocm-successor-preparation-protocol` |
| Attempt | `20261112-local-rocm-context-narrow-v2` |
| Unit | `rwsp-phase4-rocm-context-narrow-preparation-v2.service` |
| Cgroup | `/system.slice/rwsp-phase4-rocm-context-narrow-preparation-v2.service` |
| Description | `rwsp local ROCm context preparation 20261112-local-rocm-context-narrow-v2` |
| Protocol | `experiments/20261112-rocm-context-narrow-preparation-v2/protocol.toml` under new worktree |
| Evidence | `runs/rocm-context-preparation-20261112-local-rocm-context-narrow-v2` under new worktree |
| Output | `artifacts/rocm-context-20261112-local-rocm-context-narrow-v2` under new worktree |
| Admission manifest | `docs/phase4/rocm-narrow-preparation-accepted-source-manifest.json` under new worktree |
| Code acceptance seal | `docs/phase4/rocm-successor-preparation-code-review.json` under new worktree |
| Controller entry | `rwsp.rocm_context_prepare_narrow.run()` |
| Child entry | `rwsp.rocm_context_prepare_narrow_child.main()` |

The new contract derives exact env/interpreter/isolated bootstrap and ordered argv
from these literals with the same trusted fixed launch pattern. Spell out
controller and child payloads independently; do not construct one with `.replace()`
on the other. The successor uses `sys.path.append(ROOT)` after the standard
library, never `insert(0, ROOT)`, so ignored root-level `.pyc` files cannot shadow
stdlib modules. Tests compare every argv byte, imported module under `ROOT`,
controller/child/show/mutations and exact properties; payloads must not name the
other binding’s entry modules. Only Description and WorkingDirectory properties
change; unit/cgroup identity is independently fixed. Pin all bytes in
the future protocol; do not parse this document at runtime. Preserve the exact
CPython path, size and SHA256 in `rocm_prepare_contract`, `-I -B -S`, a new absent
bytecode prefix beneath new evidence, and the three-value sanitized environment.
The root manager launch remains fixed `sudo -n systemd-run --system`, with service
User=openclaw UID1001 / Group=claws GID1004, expected groups
`[4,27,44,993,1004]`, and identical properties except worktree/unit/description.
Fixed show/stop/kill/reset argv name only the new unit. No shell, user manager,
arbitrary sudo PID kill, sudoers change, host group change or service workaround.
`PrivateDevices`, closed device policy, private network and AF_UNIX restriction
remain. SupplementaryGroups reset does not remove account-derived groups.

## Fresh admission, legacy compatibility

The original provenance implementation combines an old accepted-source manifest
with eight supervisor additions. It is insufficient for the changed packager,
new omission module and shared supervision refactor. Do not replace individual
hashes in the old protocol or silently expand its accepted set.

For the successor, create a new bounded manifest for the exact final union of
all `rwsp/` and `tests/` files, including `__init__`, import closure, the omission
module, both literal contracts, shared helpers, entry stubs and synthetic tests.
Pin mode, size, SHA256 and git blob as today. Exact importable file-set checks,
no symlinks/native extras, no adjacent bytecode reads, entry cap and per-file
bounds remain fail-closed. If the final union exceeds the current metadata bound,
stop and revise this design rather than raise it implicitly. Do not layer the
new code atop the stale 113-file map or assume eight additions still suffice.
Only accepted final code determines the exact new source count and hashes.

No separate legacy source-map reader is needed in the successor tree: its old
entry points refuse before any side effect. Old literal constants and
`fixed_protocol()` remain unchanged for reference. The successor rejects old
protocol bytes even if copied to the new protocol path. Never rely on old source
pins to deny legacy execution: the old ROOT still names the original unchanged
worktree, whose pins could pass. Compatibility means preserved historical data
and explicit rejection, not a runnable legacy launch on a changed checkout.

The successor controller and child independently require the exact new
preparation table, source inventory and code GO seal/source map. Include the
accepted narrow-packager and successor-supervisor review references, raw bounded
review hashes, accepted diagnostic evidence seal and amended design review.
New changed bytes cannot inherit prior GO just because a helper was reused.
Require a source-bound actual integration review when composing independently
reviewed changes. Record the clean actual execution HEAD after protocol freeze;
no circular protocol self-commit pin. Use an acyclic artifact chain: code
literals contain fixed paths and tables,
never the digest of a manifest or review seal that itself includes those source
files. First accepted code determines the full manifest. The source-bound code
GO seal names its reviewed commit and per-file source map exactly equal to that
manifest. The later frozen protocol pins manifest SHA256 and size, code-seal
SHA256 and bounded raw review identities. The protocol review binds those exact
protocol bytes externally; the code does not contain their future hash. Require
all tables and fixed paths exactly before following them. Raw review names and
absolute locations are code literals too; a different path in the protocol
refuses before any latch, rather than being opened. Fix every code-checked raw-review absolute location before submitting code for
review, including the successor code review’s own predeclared raw filename.
The wrapper writes there, or exact accepted raw bytes are copied there. After
code review only the protocol adds raw SHA256 and size; no path literal or
reviewed source changes. The protocol review’s own raw output stays external
and is not checked by code.
No arbitrary protocol-supplied raw path is accepted.
All final code commits, manifest hashes, review hashes and protocol bytes remain
missing until the relevant accepted artifacts exist; no placeholders authorize
launch. Missing or mismatched admission refuses before consumption.

Freeze also binds report path/2135-byte hash, selector version/actions/digests,
recorded nine-field metadata and fixed root-label mapping exactly as the narrow
design requires. The report reader remains nofollow, capped and identity-checked.
A final-worktree **existing-records-only** lexical preflight compares all 154 host
pins and four lock path variants to selectors using fixed alias mapping, emitting
counts only. Any conflict stops; required pins are never dropped. Prior zero
matches are historical, not admission for a different `_ROOT`. No runtime stat,
readlink, payload or directory inventory is needed for this prefreeze check.

## Supervision, resources and receipts

Preserve 600 seconds main from controller start through all admission, clients,
launch, handshake, API, receipt and final source checks; at most 10 seconds
cleanup clipped to the original 610-second outer deadline. Child uses the
minimum of its own and controller main deadlines. No new reserve, nested timeout
restart or second API call extends the outer budget. Preserve 2 GiB hard/soft AS
and 600 CPU seconds before service Python, 2 GiB MemoryMax, swap zero, TasksMax1,
3 GiB file limit, zero cores, controller 256 MiB AS/30 CPU seconds, 100 GiB disk
floor, 32 GiB included payload, 100000 entries, 512-byte paths, 32 MiB manifest,
1 MiB per stream and 16 MiB aggregate controller metadata. Two omitted entries
consume entry counts and zero payload bytes; descendant counts/bytes stay unknown.

Preserve exclusive controller evidence and API output latches; an existing unit,
evidence/output path, consumed marker, partial publication or changed identity
refuses. Once exclusive evidence creation begins, preserve even a partially
written latch as possible consumption. Never repair/delete it or infer an unused
attempt from missing final receipts. Before release require private relative
socket/nonce/FIFOs, peer credentials, controller/child PID starts, MainPID,
InvocationID/cgroup, effective properties/groups/limits, exact imported module
and independently equal source/protocol hashes. Importing the bundle must do no
runtime I/O. Source checks repeat after API completion without another runtime
walk. Completion checks require strict schema version 2, scope `omission-limited`,
selector version, exact root labels/digests/actions and nine-field stat records,
report SHA256 and 2135-byte size, omitted count 2, charged payload bytes 0,
unknown descendant counts/bytes as null, new attempt, preparation source commit
equal to execution HEAD, null image ID and false build execution. Each changed
field fails; the complete receipt must pin the exact manifest hash and size.
External trusted admission ties protocol bytes to reviewed full source/clean
HEAD, and controller completion ties that HEAD to the completed manifest hash.
The packager needs no future protocol hash, getter or protocol argument; a
manifest-to-future-protocol hash requirement would create an impossible cycle.
The packager supplies the independent unfiltered destination verification.

Any exception path that can carry a selected path is redacted before formatting:
fixed category/status strings only, no `str(exc)`, traceback, parser fragments or
raw API stderr retained. This applies to controller outer catch, API failures,
child top-level exit, `Service.cleanup`, captured client streams, IPC failures,
packager `incomplete.json` and unexpected exceptions, not just
`OmittedInputError`. Do not let inherited controller `str(error)` or Python's
unhandled traceback disclose a private name through bounded FIFO logs. Preserve
failure type/category, terminal signal/status and receipt-presence booleans;
privacy does not turn failures into success. Child failure exits nonzero with a
fixed category and no chained traceback (`from None` where applicable). Inject
an invented private sentinel at every catch/output site and assert absence from
receipts, logs, FIFO bytes and `incomplete.json`. A hard kill may leave no API/final
receipt; record that absence without synthesizing content.

Reuse owned-unit revalidation before each mutation, exact unloaded-unit handling,
subreaper/client PID-start ownership across setsid, bounded drain/reap and separate
service-task/client absence proofs. Never mutate an unbound/foreign unit. Root
manager/sudo descendants that cannot be killed or proved absent make cleanup
sticky incomplete. Cleanup has no privileged arbitrary-PID fallback. Record
terminal service counters before teardown, each manager-client wall/wait4 CPU,
controller wall/self CPU and API accounting with scope. Manager CPU and a valid
nonoverlapping aggregate may remain null; overlapping counters cannot be summed.
Admission/review hashing, setup, copy/validation and cleanup are within runtime
wall accounting; engineering tests/reviews and final receipt serialization tail
are excluded explicitly. Kernel-blocked calls, signal loss, page-cache charging,
manifest expansion, PID scans and cleanup reserve exhaustion can still fail.
No complete physical-memory or total-compute claim is justified.

## Ordered increments and acceptance

Accepted main `e93d843` (including integration acceptance `745fdeb`) is merged
into this design branch before implementation, preserving all existing ontology
nodes, source and frozen protocols. First finish and independently review the narrow packager with synthetic inputs.
Obtain actual Claude review of this successor design and incorporate findings.
Then a fresh builder implements only the immutable binding seam, literal entries,
fresh admission and redacted receipts; compose accepted packager bytes and review
the exact union, not a presumed compatible merge. Synthetic tests must prove old
and new protocols cannot cross-admit, old entries always refuse even without
legacy latches, equal-valued binding copies are rejected, missing seals
refuse before latches, extra/missing source files and stray `rwsp/*.pyc` fail, final admission manifest
fits the unchanged 65536-byte read cap, all new literal paths and
argv/properties match, and no externally supplied profile or override is accepted.
Reuse existing lifecycle tests plus new cross-binding/partial-latch/privacy traps;
cover fixed child module/nonce/deadline matching, no-fork API invocation, arbitrary
exception redaction, omission receipt mismatch and unchanged caps. Also simulate a crash after evidence mkdir and before the consumed marker:
the next invocation must refuse. Check missing manifest and missing seal before
any latch, manifest digest mismatch against protocol, changed raw review path,
old protocol bytes copied to the new path, all completion-field mutations,
stdlib-shadow-safe exact payload, and contract-import AST rules. The child uses
the fixed module/nonce/minimum deadline and invokes the API exactly once with no
fork. Explicitly assert unchanged 600+10/610-second, 2 GiB, 100 GiB, 32 GiB and
100000-entry limits. The final-worktree pin preflight precedes protocol freeze.
Manifest overflow beyond 65536 bytes stops for a revised design/review; never
raise the cap or omit source entries. No test uses observed report names/rows or
an installed runtime.

After code and integration acceptance, prepare the final new worktree, record the
counts-only pin preflight and freeze a distinct protocol with planned ontology
entry; commit it before any runtime action and obtain actual protocol review.
Preserve every existing frozen protocol byte. Only then admit one sole offline
attempt under existing local authorization. Failure consumes it and stops for
negative evidence audit. Success means only an explicitly omission-limited
context; unresolved ordinary closure, unknown base ABI and later build/image
validation gates remain. No engine, model/data/GPU, network, paid resources,
training or scientific efficacy follows. No new user permission is needed to
produce this design; this candidate is not implementation or execution approval.

## Author validation

Documentation/ontology only. Ontology validation passes with 285 nodes and 396
edges; all 42 existing frozen protocol blobs remain identical to the merged
baseline `3c1e374`. `git diff --check` passes. Precommit `ripwire . --quality-delta`
against that HEAD reports zero regressions and zero new symbols; this is not a
measurement of the future implementation.

An initial full-suite command incorrectly used system `python3` (3.12), which
lacks Torch/Transformers: 554 tests, 4 failures, 19 errors and 30 skips in 36.666s.
Dependency import errors and consequent assertions prevent treating that run as
validation. No dependencies were installed or environment changed. The applicable
suite uses the existing pinned Phase 3 CPU interpreter, as earlier accepted
validation does; its result is recorded below. These are synthetic engineering
checks, not preparation, GPU or experiment evidence. The first source-bound Claude review and amendment status are recorded below;
no final review seal or verdict is fabricated.

Pinned CPU validation command
`/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv/bin/python -m unittest discover -s tests`
passes all 576 tests in 39.272s. The separate 10 ontology tests pass in 0.240s.
The untracked validation log is `/tmp/rwsp-successor-preparation-design-tests.log`;
no runtime inputs or report names were read to prepare this design.


## First actual review and mandatory amendment criteria

Actual Claude Opus 5.5 returned **GO_WITH_CONDITIONS, design only** for exact
`6a590b0bfc38317909ceb55082b7f897dd12a829`. Raw review 447253 bytes, SHA256
`b02fd46cae8e3f9ef8352cf6b030cada42728a740a82b0e3d63304a46b6372f5`;
wrapper wall 284.372381150024s. Reviewer independently passed 576 pinned CPU
tests in 40.98s and ontology 285/396, checked 42 protocols unchanged, and made
no runtime/report/service/GPU/network observations. All eleven conditions are
incorporated above and remain implementation/code-review acceptance criteria:

| Condition | Binding requirement |
|---|---|
| C1 | Acyclic paths-only source constants → full manifest → source-bound GO seal → frozen protocol pins → external protocol review; reject manifest digest mismatch. |
| C2 | Successor-tree legacy run/main always refuse before side effects, even without old latches; historical worktree/constants remain unchanged. |
| C3 | Append ROOT after stdlib, exact bootstrap/module-path tests; root-level ignored bytecode cannot shadow stdlib. |
| C4 | AST proves no shared-module contract imports; immutable binding identity checks reject equal copies; all contract-sensitive helpers use the same binding. |
| C5 | Test-only mock patches, no production hook or configurable bypass. |
| C6 | Independently literal exact argv/payloads, no replacement surgery or cross-profile module names; unchanged hard properties except identity-specific Description/WorkingDirectory. |
| C7 | Redact every textual catch/output site including packager incomplete receipt, client streams and child tracebacks; sentinel tests at every sink. |
| C8 | Fixed raw-review names/locations, reject changed protocol path before latch. |
| C9 | Merge accepted main before implementation/integration; e93d843 including745fdeb is now merged, retaining prior ontology and protocol bytes. |
| C10 | Strict schema2 completion validates every omission field plus manifest hash/size, attempt and source HEAD; mutate each to prove refusal. |
| C11 | Cross-protocol rejection, missing seal/manifest, source-set/bytecode, partial mkdir latch, one no-fork fixed child/API call, minimum deadline, caps, 65536-byte admission cap and final-root prefreeze pin-count tests. |

This records the exact first verdict, not independent acceptance of these
amendments. The targeted actual Claude rereview is recorded in the final handoff below;
this paragraph preserves the first-review amendment stage. No implementation or new frozen
protocol is produced by this task; the design Bead closes only after the source-bound reviews and conditions are recorded.

Amendment validation: ontology 287 nodes / 399 edges, all 10 ontology tests
pass in 0.246s, `git diff --check` passes, and all 42 frozen protocols and
production/test source files remain unchanged. Prior author and actual-reviewer
576-test passes cover this unchanged code; no new suite run is claimed here.
Precommit ripwire quality-delta has zero gating/preexisting-worse findings; its
one new-symbol verbosity row is the ignored reviewer-created summary JSON under
`runs/reviews/`, not production/test code. No baseline or suppression changed.


## Final design handoff seal

Targeted actual Claude Opus 5.5 **GO_WITH_CONDITIONS, design only** binds exactly
to `510fde229027201081dc4fc818b15bae6b32fdbd`. Raw review 167112 bytes, SHA256
`c1cb44c902cd340bf693e1d87a203380ac02aec2d81be94076f6d0d805cc9c15`; wrapper
wall 79.96795327501604s. It resolves all C1–C11 and independently passes 10
ontology tests at 287 nodes / 399 edges. No full suite rerun or runtime/report
access occurred. The [review record](rocm-successor-preparation-design-review.json)
retains both exact source-bound verdicts; this final text is not claimed rereviewed.

R1 is binding: code must fix every checked raw-review path before code review,
including its own review’s predeclared raw filename. The wrapper writes there or
exact accepted raw bytes are copied there. Later protocol records add hashes and
sizes only; no post-review source/path edits. Protocol-review raw remains external.
The reviewer explicitly requires no further design review for this clarification.
Existing lifecycle tests of legacy run/main migrate to successor stubs or shared
internals with mocked bindings; a separate test proves legacy unconditional
refusal, preserving all prior lifecycle coverage.

Implementation Bead `rwsp-8mu.5.4.4.5.2.1` records C1–C11 and R1, blocking on this
design and narrow-packager implementation `rwsp-8mu.5.4.4.5.1`. Its dotted ID
records the logical child; native Beads disallows simultaneous parent-child and
blocking edges to the same design, so explicit blocking dependencies take
precedence. Root will dispatch a fresh builder only after accepted narrow code.
This design closes only design work. Code/manifest/seal, integration union and
immutable protocol still require source-bound review before any sole new attempt.

Final seal validation: ontology 289 nodes / 402 edges, all 10 ontology tests pass
in 0.230s, diff checks pass and production/tests/all 42 frozen protocols remain
unchanged from the source reviewed at510fde2. No additional full-suite run is
claimed for this documentation seal.
