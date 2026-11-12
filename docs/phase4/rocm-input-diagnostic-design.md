# Proposed names/stat-only ROCm input diagnostic

Design candidate, 2026-11-12; no implementation, protocol or execution approval.
Bead `rwsp-8mu.5.4.4.4`. Source inspected at
`95206c69ed7fee200b934809974770e315890042`.

The consumed preparation v1 failed in `rocm_context_fs.relative()` during initial
inventory with `unexpected secret-like or ignored runtime input`. Its exact path
and input class remain unknown. This proposal neither guesses a cause nor retries
that preparation. Accepted negative-evidence audit is a prerequisite to any
successor execution. Preserve its protocol, source, output and stop unchanged.

## Question and literal scope

Identify all name-policy rejection occurrences within a bounded metadata walk of
the five original literal roots. Enumerate names and obtain nofollow metadata;
never open regular files, read their contents, hash their contents, copy them,
resolve symlink targets, import torch, load models/data, access GPU devices,
invoke an engine, or contact a network. Reading reviewed Python source/protocol
and necessary OS supervision metadata is separately enumerated control activity,
not a claim that Python starts without reading its interpreter/stdlib.

| Label | Literal runtime root |
| --- | --- |
| cpython | `/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu` |
| rocm-venv | `/home/openclaw/repos/rwsp-phase3/environments/phase3-rocm/.venv` |
| cpu-venv | `/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv` |
| rocm | `/opt/rocm-7.2.4` |
| amdgpu | `/opt/amdgpu/lib/x86_64-linux-gnu` |

Aliases `/opt/rocm` and the unversioned Python alias are outside this traversal.
No positional root, environment override, arbitrary command or budget option.
The original source policy remains byte-identical: `rocm_context_fs.py` git blob
`66db5a30e180dab4bd2d146eb329c24c735015b1`; root declaration source
`rocm_container_bundle.py` blob `9e10302663ee5a1df4d36b42f62adb5f7e78584c`.
Freeze corresponding SHA256/size pins and the diagnostic source map in its later
protocol; git blob identity alone is not a runtime content verification method.

## Traversal and report semantics

Open each absolute directory component with `O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`,
descriptor relative throughout. Require directories owned by root or UID1001
and not group/world writable, exactly as existing directory admission requires.
For each encountered entry, classify its relative name independently of stat;
then `stat(..., follow_symlinks=False)`. Never open a regular file, special file
or link. Do not call `readlink`: link names/types suffice for this question.
Safe directories with rejected names are still traversed, so one `.env` directory
cannot hide further bounded occurrences. Unsafe directories are reported and
pruned; symlinks are never traversed, even when pointing inside a root.

Apply the unchanged `relative()` result to every representable path, catching its
known rejection categories. Use the exact surrogateescape str from scandir(fd),
joined with the original prefix rules; store os.fsencode(path) losslessly.
Undecodable bytes cause UnicodeEncodeError (a ValueError subclass) at the first
UTF-8 encoding operation in relative(), with a different message; they cannot
explain the observed secret-like ValueError. Preserve that actual first-raised
category separately from explanatory multi-reason matches. Report all matching forbidden components, their
indices and rule identifiers (`.env`, `id_rsa`, `id_ed25519`, `.containerignore`,
`.key`, `.pem`); preserve separate invalid-shape, oversized-path and encoding
categories. A path can carry several reasons. The diagnostic's explanatory rule
table must be exhaustively tested against the pinned original predicate; it
does not become a new packager policy. Metadata classification additionally
reports unsafe directory ownership/mode, foreign regular-file owner and special
file type separately from name rejection. Permission errors, disappearing entries
and unsafe/pruned subtrees are coverage gaps, not benign exclusions.

Record private rejected-name rows using lossless filesystem-byte encoding in JSON
(base64, bounded before encoding), root label, rule/category and observed stat
tuple: device, inode, type/mode, UID/GID, size, nlink, mtime_ns and ctime_ns.
For an oversized joined path, record bounded parent and final component
separately. Undecodable bytes receive an encoding category without lossy decoding.
Plain rendered names are escaped, never terminal control sequences. Raw names
remain only in exclusive0600 untracked evidence; tracked manifests contain report
path/size/SHA256 and aggregate categories, never discovered names. No file payload,
environment values or lexical link target is collected.

For opened directories compare pre/post `fstat` and opened-child versus entry
identity. Record changed directories and incomplete coverage rather than claiming
a stable snapshot. Stable observed tuples do not prove atomic inventory, byte
identity or future reproducibility. Root observations are timestamps/metadata,
not model/runtime revision pins. No automatic follow-up run follows a race.

## Fixed bounds and terminal states

Across all roots: 100,000 encountered entries, depth64 (root depth0), relative
path512 filesystem bytes, 8,192 rejection rows and 8MiB encoded report. Collect
and sort one directory's bounded names at a time; count every encountered name
against the global budget, including rejected names. No unbounded list/scandir
materialization. Reject malformed/overlength paths before constructing larger
reports; prune their subtrees and mark coverage incomplete. A refusal to enumerate
a root does not prevent attempting other roots while aggregate limits remain.

On any global count/report/CPU/wall/resource cap, stop further traversal, preserve
bounded partial counts and a reason. Never silently truncate a list and label it
complete. Reserve 64KiB within the report cap for terminal summary. `complete`
means all five rooted traversals finished without pruning, mutation or errors
under these bounds; rejection rows may still exist. `incomplete` and
`cleanup_incomplete` are distinct failure states. No result authorizes copying,
changing an exclusion or retrying preparation.

## Fixed supervision and provenance

Proposed future execution worktree
`/home/openclaw/repos/rwsp-phase4-rocm-input-diagnostic-protocol`; attempt
`20261112-local-rocm-input-diagnostic-v1`. Evidence is only
`runs/rocm-input-diagnostic-20261112-local-rocm-input-diagnostic-v1/` there; no
context output directory. Later protocol pins these literals and exact controller/
worker argv. Exclusive directory plus exclusive consumed latch before traversal;
interrupted attempts remain consumed.

Reuse `rocm_prepare_clients.Clients` for one fixed trusted nonroot worker,
with the narrowly additive evidence API specified below. It invokes Popen with a new session, DEVNULL stdin, captured pipes and
literal `c.ENV`, using `p.check` and bounded IPC process-identity helpers. It
provides subreaper/descendant accounting, held-exit identity, bounded pipe draining,
timeout, start-identity-before-kill and absence checks. It does not itself reject
unexpected descendants, check UID/groups, prove pipe EOF or enforce per-stream
caps: the new controller and additive evidence path must add those checks. This invoked dependency
path does not call old unit/source/admission functions. Baseline inspected client blob
`be729ed0060b784c25f6d1e3639f46475b2f54b1`, IPC blob
`f60f9c08de98412807c384204ac9617d1a193a24`, provenance blob
`3520d4d6f0fc6e82a298de92d5045687d66398e9` and all transitive imports (including rocm_context_identity, targets and
replay_patch) enter the later SHA256/size source map.
No monkeypatch, extraction, contract injection, duplicate supervisor, systemd,
sudo or old preparation launcher. New public diagnostic entry accepts no args.
Actual Claude must confirm this bounded reuse path during design/code review.

Dedicated controller and worker require nonroot UID1001/GID1004 and exact inherited
supplementary groups `[1002,1004,1005]`, from existing admission receipt evidence.
Before consuming the attempt, compare sorted os.getgroups() to independently
parsed /proc/self/status Groups; mismatch refuses without consumption. Verify
real/effective/saved/filesystem UID/GID values via getresuid/getresgid and bounded
/proc status (all UIDs1001, all GIDs1004), with matching worker observations.
Configured account groups `[4,27,44,993,1004]` are context only, not inherited or
enforced. No setgroups/initgroups/setgid, newgrp/sg/su, sudo, login or identity
mutation. Missing video44/render993 supports the no-GPU scope as an observation,
not kernel device isolation.

Parent hard AS512MiB/CPU80s/FSIZE16MiB/CORE0 and umask0077 are set before source
admission/project imports. Popen inherits these limits and umask because Clients
has no preexec hook; worker bootstrap lowers CPU to60s before project imports
and verifies its hard limits. Python startup preceding that lowering is covered
by inherited CPU80s/AS512MiB, not an invented pre-start worker60s limit.
Worker verifies fixed source/protocol and its own UID/GID/groups before traversal. Use the pinned existing CPython
interpreter with isolated `-I -B -S` and absent attempt-local bytecode prefix
before any project import. Parent admission limits/deadline begin before source
checking; one aggregate60s main deadline includes admission, worker launch and
traversal, plus a separate10s cleanup reserve. Compute remaining positive time
immediately before explicit run(cmd, main_deadline, seconds=remaining, cap=9MiB,
observe=fixed_observer). Defaults3s/64KiB are forbidden. The existing run method
reserves only min(.25,seconds/4) internally. On ClientError, call
clients.cleanup(main_deadline + 10) once more; all later cleanup/receipt work
shares that fixed outer deadline, never adds another10s. More than4096 host PIDs
in the accepted ancestry scan refuses; no larger scan or silent omission. CPU80s parent/60s worker are per-process, not an
aggregate CPU guarantee; record parent/worker usage separately. AS bounds
virtual memory, without claiming cgroup/pagecache limits. The trusted worker
never forks, invokes tools, opens devices, creates network sockets or executes
generated/untrusted code; this is not a hostile-worker sandbox.

Only controller writes persistent evidence, exclusive0600, nofollow anchored in
owned0700 attempt directory. Worker returns one bounded JSON report on stdout;
stderr is bounded failure diagnostics, never tracebacks containing discovered
names. `Clients.run` enforces combined9MiB capture cap before continuing drain;
report limit8MiB and remaining diagnostic allowance1MiB. One read can cross the
capture threshold by at most8192 bytes before immediate refusal, with bounded
memory; no excess is persisted. Total persistent evidence hard cap32MiB is
reserved and checked before each write, including partial/temporary files;
controller receipts at most16MiB. After capture, independently require stdout
at most8MiB and stderr at most1MiB before persistence; combined cap alone does
not enforce these. Forbid p.write(), which targets old c.EVIDENCE; use only
p.exclusive(fixed_new_attempt_path / fixed_filename, bounded_payload, deadline),
plus explicit private-parent/total-budget checks. p.exclusive checks UID/type/
mode/link count, not groups or new-root identity; controller checks those.
Validate schema/identity/byte limits and child
exit before publication. Missing/malformed/trailing JSON or any cap means failure,
never an empty successful report.

The unchanged Clients return tuple cannot distinguish trailing BlockingIOError
from EOF or expose the actual worker PID soon enough for independent credentials.
A narrowly additive backward-compatible API is therefore required: optional
keyword observe=None on run, with no behavioral change for existing callers.
Record actual Popen PID/start identity and stream terminal states only in the
opted-in run record; legacy records must retain their exact existing schema. Invoke the fixed observer immediately after spawn/identity capture,
on captured poll snapshots, and immediately before wait4 while WNOWAIT retains
exit identity. Callback gets actual PID/start and a copy of current captured descendants;
it reads bounded proc status/groups, checks UID/GID/groups and verifies identity
before/after reads. Missing or drifting identity refuses; no post-reap credential
inference. Callback failures enter the same cleanup path. Controller requires
clients.known keys exactly equal the actual Popen worker PID (not a report PID),
including history of killed unexpected descendants, and matching start identity.

Add evidence to existing stream-drain operations distinguishing read0 EOF from
BlockingIOError and preserving true EOF already observed. At terminal draining,
any still-open stream ending in would_block is a failure even if child exit0;
record it as held_or_not_closed, not EOF. Do not introduce an unbounded drain or
wait for EOF past the same deadline. Existing read return/control semantics must
remain unchanged for legacy calls, but opted-in evidence must capture what occurred.
Synthetic tests exercise observer timing on an immediate-exit worker, UID/group
mismatch, descendants reparenting, PID reuse, one/two held pipes and true EOF.
Both opt-in and legacy Clients callers require regression/code review; the new
source blob supersedes its pinned ancestor only in the new accepted source map,
never by editing the frozen preparation protocol or its original worktree.

The controller consumes only its exclusive attempt and owns only descendants of
its dedicated process. Use the accepted client's bounded proc ancestry/start
checks and cleanup within the outer deadline; no arbitrary PID/process-group
kill. Success needs exit0, complete report and independent all-descendant absence;
EOF alone is insufficient. Timeout/error kills only start-identity-matching owned
descendants, reaps and records absence. Unexpected children, privilege changes,
PID reuse, signals, unreadable identities, held pipes or exhausted cleanup reserve
fail closed. No operation targets a systemd unit, Qwen or unrelated process.
Parent hard CPU/AS limits or uncatchable signals can prevent a final receipt:
consumed/incomplete remains failure requiring external evidence audit before any
further work; no automatic retry. Kernel-blocked calls can outlive kill requests;
absence must be proven rather than promised by a timer.

Admission checks clean committed execution HEAD, SHA256/size of complete reviewed
source dependency map, policy/root source blobs, design/code review seals,
frozen protocol and absent attempt directory. Source reads are bounded, do not
walk runtime roots, and are reverified by child before traversal and echoed in
its report. Bind report to actual Popen PID/start identity and attempt/source/
protocol digests, not a generic socket peer. Record execution commit separately
from reviewed implementation commit and prior negative-evidence seal; no
self-referential future commit pin. External admission receipt precedes
consumption. Missing accounting stays null with reason; parent/client wait usage
may overlap and must not be blindly summed.

## Review and stopping gates

This is engineering diagnosis: dollar cap0, GPU seconds0, internet0. Model and
dataset revisions, seeds, decoding, reward/held-out/final splits, LoRA baseline,
training and scientific metrics are all explicitly not applicable. Engineering
wall/CPU/resource observations are not WSP or ROCm training evidence.

Actual Claude Opus5.5 auto reviewed cf7f2e980f398450eb95f2c601c84d43c795f042:
GO_WITH_CONDITIONS, not unconditional approval of this amendment. All seven
required changes are incorporated here; the newly explicit additive evidence API
needs targeted review before implementation. Raw170509bytes SHA256
97b5180d1be439e1f190a9a496a8d836e640f65f58c7418c11b31ac70e0460fe,
wrapper114.81779302697396s; source/ontology-only review, no runtime activity.
See rocm-input-diagnostic-design-review-v1.json for the source-bound verdict.
Negative preparation evidence audit prerequisite is now met by accepted seal
6f6d3a6b63b44eb7949d714aa9dff22a302ccfca; this branch references that seal without
merging or rewriting its measured evidence.

Actual Claude reviews this amended design before implementation. A fresh builder then implements only
the accepted design with synthetic temporary-directory tests: every name rule
and inherited reason, exact first-raised order (encoding/invalid shape before
secret-like, rejected parent before descendants) and full multi-reason table
agreement with pinned relative(), symlink escape/cycle without traversal, forbidden-name
directory continuation, invalid-byte/long paths, depth/count/report limits,
permissions/ownership/special files, mutation/disappearance, exclusive attempts,
source mismatch, fixed-worker identity, time/resource/output caps, held pipes,
unexpected children, PID reuse and kill/absence regressions. Tests never walk
installed roots, launch services or access GPU/network/model/data. Review code
with actual Claude; freeze a separate protocol only after code GO. Execute once
only after protocol GO and accepted v1 negative-evidence audit. No protocol is
created by this design increment.

After independently audited diagnostic evidence, consider a separately reviewed
policy proposal for exact demonstrated benign runtime paths, choosing explicit
allow or exclusion semantics. A secret-like name alone proves neither secret
content nor harmlessness; this diagnostic cannot establish either. Never copy
secrets or adopt blanket suffix/name bypasses. Any preparation successor needs
new code/protocol review and a new consumed attempt, leaving v1 immutable.

## Binding implementation acceptance criteria from targeted review

Actual Claude Opus5.5 auto reviewed e79e8023f5d86306df214e033dfb8010f2869064:
GO_WITH_CONDITIONS authorizing a fresh builder to implement this design only.
It does not authorize diagnostic execution. Raw160685bytes SHA256
e42295168c4a8a2af61bb5238730b452d05f45560ce67e0238435f4768cbae17,
wrapper62.024043096986134s; Git/docs/source-only review, no runtime activity or
ontology validation by that reviewer. Exact verdict is preserved in
rocm-input-diagnostic-design-review-v2.json. These six code conditions bind the
implementation and later actual Claude code review:

1. Post-spawn identity capture and the first observer call go inside the existing
   cleanup-protected try, never in the unprotected Popen-to-try gap. Every observer
   BaseException enters cleanup and raises ClientError with its record attached.
2. With observe=None, legacy control flow, return tuple, exceptions, timing and
   records schema must remain byte-for-byte equivalent. New PID/stream evidence
   fields exist only on opt-in records. Clients must not newly reject held pipes
   for legacy calls; that decision belongs to the diagnostic controller.
3. One fixed controller observer receives a copy of the descendant snapshot and
   must not mutate known, kill, wait or spawn. All reads are bounded against
   work_end, with an identity check before and after reading status/groups.
   It is not a public parameter of the diagnostic entry point. No root, budget
   or command overrides or second supervisor.
4. Each opted-in stream has exactly one terminal state: eof, would_block (held
   or not closed), cap, or error. Preserve an EOF already observed; add no
   blocking operation or unbounded drain. Any non-eof state refuses diagnostic
   success, without changing legacy behavior.
5. Editing Clients intentionally makes old preparation admission fail at new
   commits: rocm_prepare_contract.ADDITIONS includes its source, and the frozen
   v1 protocol pins its old SHA256. Never refresh those legacy pins or rewrite
   sealed evidence. Legacy evidence remains bound to the original source/blob;
   new diagnostic source acceptance needs a separate reviewed map.
6. All existing ClientProcessTests and preparation-controller tests pass
   unchanged. Add legacy record keys/values regression coverage. At each of the
   three observer call points, observer failure must produce ClientError with
   attached record and confirmed cleanup. A failure immediately after spawn of
   a long-sleeping worker must not leak it. An immediate-exit worker must have
   credentials observed before reap. Include the earlier synthetic policy,
   bounds, stream-state, identity and cleanup cases without installed-root reads.

The check-then-kill race remains non-atomic without pidfd. Trusted worker nofork
is a source guarantee, not kernel enforcement. No new file-content, runtime,
GPU/network/model/data or experiment authority is added by this review seal.
