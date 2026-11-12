# Successor offline ROCm preparation design

Candidate design only, Bead `rwsp-8mu.5.4.4.5.2`; actual Claude review is pending.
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
argv, selected from the two code-defined literal objects only. Internal shared
entry functions reject anything other than these exact objects before side
effects. Existing zero-argument entry points select the legacy object; new
zero-argument stubs select only the successor object. An entry cannot select by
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
from these literals with the same trusted fixed launch pattern. Pin all bytes in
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

Keep a separate legacy source-map reader with unchanged semantics. The original
protocol is rejected by the successor entry before any latch; a new protocol is
rejected by the old entry. Running the old entry against modified shared code
must fail its unchanged exact source pins/file-set checks. This is expected
compatibility behavior: consumed legacy code is not promised runnable on a new
checkout. Its original worktree and committed source remain untouched.

The successor controller and child independently require the exact new
preparation table, source inventory and code GO seal/source map. Include the
accepted narrow-packager and successor-supervisor review references, raw bounded
review hashes, accepted diagnostic evidence seal and amended design review.
New changed bytes cannot inherit prior GO just because a helper was reused.
Require a source-bound actual integration review when composing independently
reviewed changes. Record the clean actual execution HEAD after protocol freeze;
no circular protocol self-commit pin. Protocol/manifest/seal paths and digests are
literal fixed admission inputs, never selected from arbitrary protocol paths.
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
walk. Completion must bind new attempt/source/manifest and the omission-limited
schema, report/selector/metadata contract, null image ID and false build execution.
The packager supplies the independent unfiltered destination verification.

Any exception path that can carry a selected path is redacted before formatting:
fixed category/status strings only, no `str(exc)`, traceback, parser fragments or
raw API stderr retained. This applies to controller outer catch, API failures,
child top-level exit, IPC failures and unexpected exceptions, not just
`OmittedInputError`. Do not let inherited controller `str(error)` or Python's
unhandled traceback disclose a private name through bounded FIFO logs. Preserve
failure type/category, terminal signal/status and receipt-presence booleans;
privacy does not turn failures into success. A hard kill may leave no API/final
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

First finish and independently review the narrow packager with synthetic inputs.
Obtain actual Claude review of this successor design and incorporate findings.
Then a fresh builder implements only the immutable binding seam, literal entries,
fresh admission and redacted receipts; compose accepted packager bytes and review
the exact union, not a presumed compatible merge. Synthetic tests must prove old
and new contracts cannot cross-admit, old maps reject new code, missing seals
refuse before latches, extra/missing source files fail, all new literal paths and
argv/properties match, and no externally supplied profile or override is accepted.
Reuse existing lifecycle tests plus new cross-binding/partial-latch/privacy traps;
cover fixed child module/nonce/deadline matching, no-fork API invocation, arbitrary
exception redaction, omission receipt mismatch and unchanged caps. No test uses
observed report names/rows or an installed runtime.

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
checks, not preparation, GPU or experiment evidence. Actual Claude review remains
pending; no review seal or verdict is fabricated.

Pinned CPU validation command
`/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv/bin/python -m unittest discover -s tests`
passes all 576 tests in 39.272s. The separate 10 ontology tests pass in 0.240s.
The untracked validation log is `/tmp/rwsp-successor-preparation-design-tests.log`;
no runtime inputs or report names were read to prepare this design.
