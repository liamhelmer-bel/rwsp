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
known rejection categories. Report all matching forbidden components, their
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

Reuse `rocm_prepare_clients.Clients` unchanged for one fixed trusted nonroot
worker. It invokes Popen with a new session, DEVNULL stdin, captured pipes and
literal `c.ENV`, using `p.check` and bounded IPC process-identity helpers. It
provides subreaper/descendant accounting, held-exit identity, bounded pipe draining,
timeout, start-identity-before-kill and absence checks. This invoked dependency
path does not call old unit/source/admission functions. Pin client blob
`be729ed0060b784c25f6d1e3639f46475b2f54b1`, IPC blob
`f60f9c08de98412807c384204ac9617d1a193a24`, provenance blob
`3520d4d6f0fc6e82a298de92d5045687d66398e9` and all transitive imports.
No monkeypatch, extraction, contract injection, duplicate supervisor, systemd,
sudo or old preparation launcher. New public diagnostic entry accepts no args.
Actual Claude must confirm this bounded reuse path during design/code review.

Dedicated controller and worker require nonroot UID1001/GID1004, checked groups
`[4,27,44,993,1004]`, umask0077 and hard AS512MiB/CPU60s/FSIZE16MiB/CORE0.
Worker bootstrap sets and verifies limits before project imports, then verifies
fixed source/protocol identity before traversal. Use the pinned existing CPython
interpreter with isolated `-I -B -S` and absent attempt-local bytecode prefix
before any project import. Parent admission limits/deadline begin before source
checking; one aggregate60s main deadline includes admission, worker launch and
traversal, plus a separate10s cleanup reserve. CPU60s is per process, not an
aggregate60s CPU guarantee; record parent/worker usage separately. AS bounds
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
controller receipts at most16MiB. Validate schema/identity/byte limits and child
exit before publication. Missing/malformed/trailing JSON or any cap means failure,
never an empty successful report.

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

Actual Claude reviews this design first. A fresh builder then implements only
the accepted design with synthetic temporary-directory tests: every name rule
and inherited reason, symlink escape/cycle without traversal, forbidden-name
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
