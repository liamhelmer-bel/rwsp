# Fixed offline preparation supervisor candidate

This implements the conditional supervisor design for Bead `rwsp-8mu.5.4.4.2.1`.
It is pending actual Claude code acceptance. No frozen protocol, preparation,
unit launch, installed-runtime inventory/copy, engine, GPU or model/data access
was performed. The accepted packager sources remain unchanged. Missing protocol
or code-review seal denies admission before consuming the attempt.

The seven new `rwsp/rocm_prepare*` / `rwsp/rocm_context_prepare*` modules implement
literal paths, interpreter, account, unit and command arguments; bounded source
admission; nonce/peercred/source/cgroup admission; blocking FIFO writers and
bounded readers; process-client supervision; ownership checks before every
mutation; independent task/client absence evidence; and completion accounting.
There is no public root, budget, model or executable override. Tests patch private
seams and use temporary directories and synthetic Python processes only.

## Contract refinements requiring code review

Both fixed `-I -B -S -c` bootstraps set an absent, fixed evidence-directory
`sys.pycache_prefix` before importing even `rwsp.__init__`. `-B` alone prevents
cache writes but can still read adjacent stale bytecode. Admission requires the
prefix remain absent. Tests demonstrate wrong-source adjacent bytecode is read
without this protection and bypassed with it; bootstrap import/call names are
checked against actual entrypoints.

The child admission identity read is capped256KiB to hold all113 accepted source
records plus the eight new files; a synthetic full-inventory budget test covers
this envelope. Controller UID/GID must match the fixed nonroot account. Its inherited groups
are observations, not proof of account or service membership. The child's
reported groups must equal both the fixed expected set and independently read
`/proc/<MainPID>/status` groups. No controller group mutation is attempted.

Exclusive files reuse the accepted packager's anchored nofollow exclusive
0400 writer, then verify owner/type/link count and change to0600 with fchmod.
The intermediate mode is stricter than the required final mode; failure leaves
an exclusive consumed file and cannot authorize a retry.

The controller reads the bounded32MiB manifest and parses strict JSON after
checking the completion receipt hash/size. It explicitly requires manifest
`preparation_source_commit` equal execution HEAD. It trusts the admitted accepted
packager's completed validation rather than rewalking installed runtimes or the
context. Expanded JSON may exceed the controller's256MiB address-space limit;
such refusal is a failure, never a weakened source check.

## Future frozen admission glue

Only root may prepare the immutable protocol after actual code GO. The fixed
protocol path is `experiments/20261112-rocm-context-preparation-v1/protocol.toml`.
Its `[preparation]` must equal `rocm_prepare_contract.fixed_protocol()` exactly.
`[supervisor_sources]` maps all eight `ADDITIONS` paths (seven modules and tests)
to SHA256. `[reviews]` supplies `supervisor_seal_sha256`,
`supervisor_reviewed_commit`, and each of `packager_raw_path`,
`packager_raw_sha256`, `supervisor_raw_path`, `supervisor_raw_sha256`,
`design_raw_path`, `design_raw_sha256`. These are committed review-evidence
paths, not model/runtime input paths; reads are bounded2MiB. The fixed code seal
`docs/phase4/rocm-supervisor-code-review.json` must have `status` exactly `GO`,
`reviewed_commit` equal the protocol pin, and `source_sha256` exactly equal the
protocol source map. The113 accepted source blobs remain pinned by the existing
accepted-source manifest and its literal hash. The fixed controller/child
bootstrap bytes are included in the protocol's literal argv tables.

The clean execution commit is observed after protocol commit; no self-referential
commit value is invented. Protocol changes or consumed evidence/output paths
refuse execution. A new attempt requires separately reviewed source/protocol.

## Bounds and remaining uncertainty

Main admission, launch, handshake, API, receipts and source recheck share600s.
Cleanup gets at most10s, clipped to the original610s deadline. Individual clients
reserve termination time inside their command budget. The controller has256MiB
AS,30s CPU and zero core; the service limits apply before Python starts. Hard
controller termination can prevent its failure receipt; systemd RuntimeMaxSec
remains a separate backstop. Kernel uninterruptible I/O cannot be given a true
wall-clock guarantee by userspace checks.

The dedicated controller temporarily enables subreaper behavior and restores it
on exit. Proc scans cap entries, bytes, ancestry depth and elapsed time. PID
start identities protect cleanup; setsid descendants and descendant-held pipes
are handled without waiting indefinitely for EOF. Root/sudo pty descendants can
be impossible for the nonroot controller to kill or prove absent. Such ambiguity
is sticky `cleanup_incomplete`; there is no arbitrary-PID sudo authority.
Service absence and client absence are separate proofs. Mutation ownership is
re-read each time using fixed unit, description, InvocationID, start and cgroup.
Unknown service/manager counters remain null; waited client CPU never replaces
manager CPU and overlapping counters are not summed into invented aggregate CPU.

Effective systemd properties, real sudo pty behavior, retained InvocationID and
real kernel accounting are not established by synthetic adapters. Conservative
identity/property disagreement refuses the attempt. Existing design risks remain:
MemoryMax includes page cache, large manifest expansion can refuse, and roughly
115GB of I/O plus validation may exceed600s. ProtectSystem strict is deferred.
This code makes no image-build, ABI, training or WSP performance claim.

## Candidate validation

The synthetic suite covers source/receipt drift, actual Unix peer credentials,
relative sockets, FIFO EOF/blocking/overflow, preexisting or changed units,
nullable counters, independent group mismatch, client timeout/overflow/reaping,
setsid descendant-held pipes, permission ambiguity, reserve exhaustion, consumed
attempts, and fake-adapter controller success/failure/cleanup disagreement.
It does not launch a real unit or invoke the actual preparation API.

The production ripwire quality pass exits2 with three gating rows: a same-name
`task_absence` comparison to an unchanged existing function and two classifications
of a generic35-token property-check loop shared structurally with
`verify_sources`. The real exclusive-writer clone was removed through reuse.
Visible new-symbol rows include source/IPC validation complexity, stateful class
size, dynamic-constructor reachability and a seven-parameter private pipe driver.
Permission errors are explicitly retained as cleanup ambiguity. No quality
suppression or baseline change was made. Actual Claude must assess these tradeoffs.

## Actual Claude NO GO and targeted correction

Actual Claude rejected candidate `0aa9ab1` for success-path cleanup on an unloaded
transient unit. The immutable rejection record is
`rocm-supervisor-code-rejected-0aa9ab1.json`; it is a code/design finding and
contains no measured systemd observation. The six mandatory design conditions
were otherwise statically accepted. The original verdict remains NO GO.

The correction accepts canonical `not-found`/`inactive`/`dead` defaults after a
successful stop only when `mutate(stop)` freshly verified the owned identity
immediately before the fixed command. That identity is retained in the cleanup
receipt. Missing-unit state requires fixed Id, not-found/inactive/dead, zero MainPID
and empty ControlGroup. Unloaded Description, InvocationID and prior execution
metadata are ignored: their default representation is not independently observed
and they no longer establish ownership. Read-only show accepts
exit0, or exit1 only with these complete defaults; all other exit codes refuse.
No ownership lookup or further mutation is attempted on the unloaded unit.
Independent task and client absence proofs remain mandatory, sticky client
ambiguity blocks confirmation, and a final read-only show rejects reappearance.
Retained-unit identity/state is also rechecked after proofs. Successful failed-unit
reset uses the same strict disappearance/final checks.

Synthetic regressions cover canonical post-stop defaults, show exit codes,
changed identity before stop, foreign identity after stop, unit reappearance,
failed stop, live tasks and ambiguous clients. The 4096-PID task scan cap and
an ESRCH membership-read race still conservatively refuse; no vanished-process
exception was broadened. No actual systemd, sudo or preparation was run. This
corrected candidate requires another actual Claude review before acceptance.

The correction's production quality delta against the rejected candidate reports
two visible gating rows: cleanup cyclomatic complexity10→23 and Service size92→106
lines. These arise from explicit retained/unloaded/reset and final-proof branches;
no baseline or suppression was changed. They remain review tradeoffs rather than
claims that a passing unittest suite proves real systemd behavior.

## Actual Claude code acceptance

Actual Claude accepted corrected code `b768fbc35ac781e40211e94c7cc27364d626d99f`.
The code-only seal `rocm-supervisor-code-review.json` preserves the exact verdict,
raw128388-byte SHA25635a46405e54ba49c2cc9810f4b1948f99c7170dbc64c817506e1ec6f39e74175,
wrapper87.74623794201761s and all eight admitted source hashes. The separate
original NO GO record remains unchanged. The reviewer independently passed440
full tests,47 focused tests and ontology232nodes/319edges. It reviewed the whole
correction diff and cleanup caller, and did not re-audit unchanged six conditions,
pins, cache, source, IPC or hard limits.

This seal accepts code only. The verdict's future-step ordering sentence mentions
protocol review before a seal; the code acceptance itself is explicit. The seal
is recorded now because future protocol admission must pin its SHA256. Root owns
separate freezing and review of that protocol; neither exists in this increment.
Normal-stop worst-case about8.3s fits the9.5s cleanup allocation; kill/reset can
exhaust reserves and honestly refuse. Real systemd property/unload output remains
unobserved, and `_gone` disagreement at initial admission refuses before launch.
There is no runtime approval, actual systemd measurement or preparation result.
Unknown accounting remains null and overlapping counters are not invented totals.
