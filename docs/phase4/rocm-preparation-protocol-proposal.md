# Sole local ROCm context preparation: protocol and supervisor proposal

Status: actual Claude **GO WITH CONDITIONS** on design commit
`8974f3228ffa156d84aa1543bea394d27e60ee84`. All six essential conditions are
incorporated below as mandatory builder requirements; this is not a new
unconditional reviewer verdict. The [design review seal](rocm-supervisor-design-review.json)
preserves the exact original verdict. Bead `rwsp-8mu.5.4.4.2` stays open through
freeze/run evidence. This is an operational design, not a frozen protocol or
copy approval. No service, installed-runtime walk/copy, build, GPU or experiment
was performed by this design task.

The [accepted packager code seal](rocm-context-code-review.json) is integrated
from `7c693cd2299fa424764c0c8427afa724e7475181`, whose accepted implementation is
`42a9a426ea9578f910b3bf3803dcf4a7b1dc498c`. Its raw review is215894 bytes,
SHA256 `3489e49fa60d19645c359bf523925ab512ea23cc92ed1e8b08e047b33bbb5605`,
wrapper137.8227628269815 seconds;393 CPU tests passed30.7 seconds.
The [accepted source manifest](rocm-preparation-accepted-source-manifest.json)
pins every sealed `rwsp/` and `tests/` blob, mode, size and SHA256. The original raw code review remains at
`/home/openclaw/repos/rwsp-phase4-rocm-context/runs/reviews/phase4-rocm-context-code-review.jsonl`;
its exact byte/hash identity is rechecked before freeze. Both source trees are
byte/blob-identical here. Fresh supervisor work must use this existing
execution worktree and preserve those pins except changes independently reviewed
in its own actual code GO; there is no arbitrary source-root option.

## Exact scope and remaining gates

One controller-orchestrated, nonroot invocation of
`rwsp.rocm_container_bundle.prepare_runtime_context(attempt_id)` prepares an
installed-runtime build context and dry non-executable plan. There is no CLI in
the candidate. There is no image, build, dependency download, network operation,
model load, data scoring, training, provider action or Qwen change. Image ID stays
null. Unresolved static closure and unknown base ABI remain explicit even after
a successful copy; neither authorizes building.

Before a frozen protocol exists, a fresh builder must implement the fixed
supervisor specified here with synthetic tests. Actual Claude must review that
code, its tests and this operational contract; root incorporates findings. The integrated
packager code GO and its exact source/raw seal must be rechecked before freeze.
Supervisor code GO and frozen protocol GO cannot be inferred from
the earlier conditional design GO. No human input is currently required: these
are concrete local engineering and review prerequisites.

Only after the code/supervisor/design are reviewable should root commit a new
`experiments/20261112-rocm-context-preparation-v1/protocol.toml` plus a planned
ontology node. Its bytes are then immutable. Corrections after freezing require
a new protocol/attempt that supersedes it, and a new review; no retry is implied.
This proposal deliberately creates no incomplete `protocol.toml` today.

## Fixed identities and exact child command

Proposed sole attempt ID is `20261112-local-rocm-context-v1`; any existing
controller latch, output, or service identity refuses before launch. Refusal
stops this protocol; choosing a successor requires a separate review.

| Identity | Literal value |
|---|---|
| Execution worktree | `/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol` |
| API output | `/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol/artifacts/rocm-context-20261112-local-rocm-context-v1/` |
| Controller evidence | `/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol/runs/rocm-context-preparation-20261112-local-rocm-context-v1/` |
| Unit | `rwsp-phase4-rocm-context-preparation-v1.service` |
| Description | `rwsp local ROCm context preparation 20261112-local-rocm-context-v1` |
| User/group | `openclaw` UID1001 / `claws` GID1004 |
| Interpreter | `/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11` |
| Interpreter pin | 21,609,352 bytes, SHA256 `6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e` |
| Accepted host seal | `/home/openclaw/repos/rwsp-phase4-rocm/runs/phase4-surgeon-rocm-v3/runtime-seal.json` |
| Host seal SHA256 | `07eaf908ce81e159342eefb956c03f6b1d045fd4e80eb73d6f28575c0b07ba0e` |

The supervisor uses an argv vector, never shell evaluation. Its fixed child argv
is the following command, shown for review only, not to run by hand:

```text
/usr/bin/env -i HOME=/home/openclaw LANG=C.UTF-8 PATH=/usr/bin:/bin /home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 -I -B -S -c "import sys; sys.path.insert(0, '/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol'); from rwsp.rocm_container_bundle import prepare_runtime_context; prepare_runtime_context('20261112-local-rocm-context-v1')"
```

The `-c` text is a literal trusted entry point, never model-generated code or a
user-supplied string. `-I -B -S` prevents environment/site/bytecode surprises;
explicit insertion selects only the reviewed clean source. No torch/GPU import
is intended or needed. The supervisor must verify the imported module's source
location and source manifest before admitting the child. It does not call
`verify_context` as a second full runtime walk: preparation already performs
multiple final verifications within its single budget. A separately proposed
later full re-verification would need its own reviewed bounded stage.

The service's primary group is fixed to claws. Account supplementary groups
observed through `id openclaw` on2026-11-12 were4,27,44,993,1004. A blank
`SupplementaryGroups=` resets explicit additions but does **not** remove
systemd's account-derived groups; do not claim it does. The frozen protocol
pins/validates that actual set. `PrivateDevices=yes` and `DevicePolicy=closed`
remove GPU device exposure regardless of membership. No login-group mutation,
render-group workaround or host-GPU service constant is reused.

## Fixed budgets and kernel enforcement

| Budget | Contract |
|---|---|
| Copied regular file | 3 GiB, existing separate packager cap plus hard `LimitFSIZE=3221225472:3221225472` |
| Copied regular bytes | 32 GiB across selected roots and private system closure, streamed packager counter |
| Inventory | 100,000 entries; 512 UTF-8 bytes per relative path |
| Manifest | 32 MiB canonical bytes; overflow refuses |
| Main wall | 600 seconds from controller admission start through preparation; outer monotonic watchdog |
| Termination/failure reserve | At most 10 additional seconds; no extended cleanup retry |
| Address space | Hard and soft `LimitAS=2147483648:2147483648` before Python starts |
| Main CPU | Hard/soft `LimitCPU=600:600`; one process, no children or threads allowed |
| Service resources | `MemoryMax=2147483648`, `MemorySwapMax=0`, `TasksMax=1`, `LimitCORE=0`, CPU/Memory/IO accounting enabled |
| Disk admission | At least 100 GiB available to openclaw on the actual destination filesystem before launch and again by API |
| Controller evidence/logs | 1 MiB stdout, 1 MiB stderr, 16 MiB total retained controller metadata; bounded streaming, overflow fails |
| Buffering | At most 1 MiB per read/hash chunk; no accumulating context bytes in memory |
| Supervisor resources | 256 MiB address space and 30 CPU seconds; metadata/monitoring only, no runtime hashing or copying |

The reviewed implementation may perform roughly 115 GB aggregate I/O (copy,
accepted-seal checks, ELF reads and two output rehashes) inside 600 seconds; it
may refuse on time, 32 MiB serialization, unsupported ELF32/machine, dangling or
absolute aliases, or other fixed validation. Failure is preserved without retry.
The future COPY of the aliases tree to `/` may affect base ancestor ownership/
modes through chown; that is an unresolved later build gate, not permission to
build and not evidence the base remains unchanged.

`MemoryMax=2 GiB` also charges page cache and dirty writeback. Roughly115 GB
in600 seconds needs about190 MB/s sustained; cache pressure makes honest memory
or time refusal plausible. `TasksMax=1` matches static source/systemd255 exec
analysis but unexpected threads fail with EAGAIN; actual compliance is unproven
until the sole launch. `LimitFSIZE` may surface as EFBIG because Python ignores
SIGXFSZ. SIGXCPU, SIGKILL or cgroup OOM may prevent `incomplete.json`; the outer
receipt must record signal/result and absent API failure receipt without repair.

The packager's cooperative deadline is insufficient for blocking read/fsync.
Use a **system-manager** transient service, created as root through the fixed
sudo-n mechanism, with service User=openclaw/Group=claws. No `--user` manager,
login-group changes, alternate privilege mechanism or sudoers override is
allowed. The launcher must explicitly pass the one fixed `--unit`; an existing
unit must fail, never be renamed. Requested unit properties are fixed:

```text
Description=rwsp local ROCm context preparation 20261112-local-rocm-context-v1
User=openclaw
Group=claws
SupplementaryGroups=
WorkingDirectory=/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol
LimitAS=2147483648:2147483648
LimitCPU=600:600
LimitFSIZE=3221225472:3221225472
LimitCORE=0
MemoryMax=2147483648
MemorySwapMax=0
TasksMax=1
CPUAccounting=yes
MemoryAccounting=yes
IOAccounting=yes
UMask=0077
NoNewPrivileges=yes
KillMode=control-group
SendSIGKILL=yes
RuntimeMaxSec=600
TimeoutStopSec=10
RemainAfterExit=yes
PrivateDevices=yes
DevicePolicy=closed
PrivateNetwork=yes
RestrictAddressFamilies=AF_UNIX
StandardOutput=null
StandardError=null
```

The exact mutation argv vectors are fixed below. In the launch vector, each
line in the property block above becomes one ordered `--property=<line>` token;
the builder must materialize and test the full literal vector, not parse this
Markdown at runtime. `CHILD` below is exactly the env/interpreter/flags from the
API command above with its `-c` payload replaced by the single literal
`import sys; sys.path.insert(0, '/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol'); from rwsp.rocm_context_prepare_child import main; main()`.
That fixed module accepts no roots, budgets, strings or attempt overrides.

```text
LAUNCH: /usr/bin/sudo -n /usr/bin/systemd-run --system --no-ask-password --quiet --service-type=exec --unit=rwsp-phase4-rocm-context-preparation-v1.service [each fixed --property token above] -- [CHILD tokens]
STOP: /usr/bin/sudo -n /usr/bin/systemctl --system --no-ask-password stop rwsp-phase4-rocm-context-preparation-v1.service
KILL: /usr/bin/sudo -n /usr/bin/systemctl --system --no-ask-password kill --kill-whom=all --signal=SIGKILL rwsp-phase4-rocm-context-preparation-v1.service
RESET-FAILED: /usr/bin/sudo -n /usr/bin/systemctl --system --no-ask-password reset-failed rwsp-phase4-rocm-context-preparation-v1.service
SHOW (read only, no sudo): /usr/bin/systemctl --system --no-ask-password show --all --no-pager rwsp-phase4-rocm-context-preparation-v1.service
```

SHOW has a1-second deadline and output bounded to256 KiB and parsed only for an explicit frozen
property allowlist. LAUNCH/STOP/KILL/RESET output each have64 KiB caps, independent
3-second command deadlines clipped to remaining main/cleanup time. Reserve the
last2 cleanup seconds for SHOW, task/client absence evidence and receipt write;
do not start a mutation without that reserve. Do not use `--collect`, `--wait`
or `--pipe`. No reset/stop/kill is issued merely because the unit name matches.
Every mutation requires the launch/handshake ownership proof below immediately
before invoking its exact argv. Successful exit with empty tasks uses STOP;
KILL only follows failed bounded termination, RESET only a proven owned failed
unit after counter capture. A preexisting/mismatched unit is never mutated.

Host sudo has `Defaults use_pty`: retain it and record that sudo may supervise
pty monitor/command descendants in distinct sessions. No `!use_pty` override or
assumption that process-group kill reaps every sudo descendant is allowed.
Capture the owned client process tree, start identities and wait statuses with
bounded pty output; after timeout, kill/reap only proven owned client identities
and verify their absence. If a killed sudo may have left systemctl/systemd-run
alive or ownership cannot be determined, record client ambiguity and
`cleanup_incomplete`; no mutation retry or claim of absence follows. Synthetic
multi-session client tests must cover this. Unknown system-manager CPU remains
unknown regardless of these client counters.

ProtectSystem=strict is deliberately deferred in this preparation design:
although exact RW artifacts/evidence parents could be precreated without the
API attempt, the mount namespace/path exceptions and cross-worktree read
coverage have not been implemented or reviewed. Do not silently add it or
claim read-only source isolation. Frozen source hashes and no model-generated
code are current integrity controls. A later reviewed hardening proposal may
precreate only0700 owned parent directories (never the API attempt/latch) and
prove exact ReadWritePaths; existing accepted runtime/source pins stay fixed.

The controller exclusively creates two0600 FIFOs under its fixed evidence
directory and opens nonblocking readers before launch. The child opens only
those exact FIFOs O_NOFOLLOW|O_NONBLOCK, validates owner/type/dev/inode, then
**clears O_NONBLOCK with fcntl before dup2/redirection** and verifies blocking
status. The controller continuously drains bounded stdout/stderr. EOF before a
writer connects means "not started", not exit/completion; only the separately
verified service/PID/handshake lifecycle establishes terminal state. Poll/HUP
must not busy-loop. Synthetic tests fill/drain the pipe, prove no
BlockingIOError and handle early EOF, late writer, writer death and overflow.
Before redirection startup errors may have no captured logs and still fail.
No journal/unbounded-file fallback is allowed.

For admission, each process is single-threaded and changes cwd once to the
fixed evidence directory after opening/verifying it by no-follow descriptor.
Bind/connect the **relative filesystem** name `admission.sock` (14 bytes), not
the134-byte absolute path; the parent0700 directory is fixed, owner1001. Do not
use an abstract socket across PrivateNetwork namespaces, do not change cwd
concurrently, and use absolute paths for every other file operation. The
controller chmods the socket0600 before accepting and records dev/inode/UID/mode
in exclusive0600 `socket-identity.json`.

Nonce delivery is exactly one exclusive0600 O_NOFOLLOW file `admission-nonce`
in that directory, containing64 lowercase ASCII hex characters from32 bytes of
OS randomness, fsynced with its parent before launch. No nonce comes through
argv, environment or user input. Bounded0600 `admission-identity.json` records
controller PID/start identity/UID/GID and expected socket identity. The child
checks directory/file ownership, modes, single-link regular type and stable
identity before/after reading; no source/runtime inventory precedes release.

The child lstat-checks socket type/owner1001/mode0600/dev/inode against the
identity record before and after connecting `admission.sock`; checks server
SO_PEERCRED matches the recorded controller PID/UID/GID and start identity;
then sends one bounded JSON hello with nonce, PID, actual UID/GID/groups,
rlimits, cgroup, module `__file__` and accepted-source blob/hash identities.
The controller independently checks SO_PEERCRED PID equals the captured unit
MainPID, UID1001/GID1004; `/proc/<pid>/cgroup` equals its exact ControlGroup;
process start identity, InvocationID, Description and effective properties;
and reported `rwsp.rocm_container_bundle.__file__` is the fixed worktree path
with source blobs matching the accepted manifest and independently reviewed
wrapper/supervisor additions. Reported values alone are insufficient. Require
nonce equality and reject duplicate/oversized/invalid messages. Only then send
one nonce-bound release on the same verified connection. The child rechecks
socket identity and controller credentials before trusting release, refuses
unexpected/duplicate release and only then invokes the literal API. Bound
socket operations by remaining outer deadline. The trusted wrapper implementation
and exact final argv need actual Claude code review before freeze.

Service runtime is an independent kernel/systemd backstop. The outer deadline
starts earlier, immediately before admission/source/protocol checks, and ends
main work at T0+600 even if service launch was delayed. At T0+600 initiate owned
unit stop; use the remaining10 seconds for bounded TERM/KILL/absence evidence.
The API's own ten-second best-effort failure receipt is inside this outer
reserve, never added as another ten seconds. No full rehash is started after
the main deadline. A stalled/uninterruptible kernel task can defeat a physical
termination guarantee: at T0+610 record cleanup incomplete, stop this workflow
and do not claim absence, success or permission to retry. Future remediation
needs explicit reviewed ownership-aware recovery; unrelated units remain alone.

All systemctl/sudo/launch subprocesses have individual deadlines within the
remaining outer budget, bounded output and separate process groups. Kill and
reap only those owned clients after timeout. No command's fixed timeout may
extend the total610 seconds. Kernel-uninterruptible client/child state remains
an explicit failure, never a fabricated hard-completion guarantee.

## Ownership, latches and lifecycle

1. Before any service mutation, no-follow open the reviewed worktree, its Git
   identity, frozen protocol and code-review seals. Verify clean tracked status,
   exact source blob manifest, no unexpected staged/untracked executable source,
   literal output/evidence parents, openclaw ownership, effective resource and
   disk admission, and absence of the exact unit and both attempt outputs.
   Checking absence is read-only; never reset/stop a preexisting unit.
2. Exclusively create the controller evidence directory and consumed latch with
   O_EXCL and fsync. Record attempt/protocol SHA256/execution HEAD/review hashes,
   literal unit Description and requested unit properties before launch.
   A partial launch consumes the sole attempt. The API independently creates
   its own exclusive context, `consumed` and `started.json` before any copying;
   do not precreate its output directory or replace its latch.
3. Launch the exact service, then require a successful uniquely owned launch job and a handshake bound to the
   controller's exclusive admission token, then capture and bind InvocationID, MainPID,
   ControlGroup, Description and start identity to the controller's receipt.
   Release the handshake only after effective properties and MainPID/cgroup/
   nonroot identity match. A launch failure does not authorize blind cleanup:
   if ownership cannot be proven, record ambiguity and stop without mutating
   the possibly preexisting unit. Description alone is never sufficient proof.
4. Monitor from a separate parent, drain logs within caps and retain actual
   counter samples. The service creates no child processes; exact cgroup task
   emptiness after termination is the cleanup proof. Unit cgroup membership
   must not be inferred solely from one PID that could be reused.
5. On API exception, timeout, property drift or any failed gate, first failure
   stops. Preserve partial files and the best-effort `incomplete.json`; absence
   of a valid complete receipt is authoritative. No deletion, resume or retry.
6. On nominal exit or failure, verify the captured InvocationID/Description/
   cgroup identity again **before every** stop/kill/reset mutation. Capture
   terminal exit/result and CPUUsageNSec, MemoryPeak and IO counters before
   stopping/collection can remove them; take final counters after stop while
   the retained unit is inspectable. Boundedly stop/kill only the owned unit,
   then prove no live cgroup tasks, inactive unit and no owned clients. Reset
   only the exact owned failed unit after evidence capture. Never reset a
   successful or unrelated unit merely to force a desired absence check.
7. Require eventual unit absence or an explicitly retained inactive unit with
   stable identity and empty task set; record which proof was obtained. Runtime
   success additionally requires a valid API completion receipt/manifest binding,
   exit0, no exceeded budgets and complete cleanup evidence. A `complete.json`
   beside a timeout/failed cleanup does not make the outer attempt successful.

## Provenance and frozen source handshake

There are no model revisions, dataset splits, scoring seeds or LoRA baseline
in this filesystem-engineering attempt; mark them explicitly not applicable
rather than opening reward/held-out/final rows. Hardware/OS/kernel/systemd and
filesystem identities are recorded through bounded metadata probes only.

The protocol records the implementation parent reviewed by Claude, final
supervisor module/handshake SHA256s, exact review verdicts/raw hashes, command,
unit properties, attempt paths, runtime/lock/host-seal pins, budgets, resource
sampling and stopping rules. It records `execution_source_policy` as “the clean
commit containing these frozen protocol bytes and accepted reviewed source”.
It does not guess its own containing commit hash.

After the freeze commit, root records actual clean execution HEAD and protocol
byte size/SHA256 in an exclusive external controller admission receipt, then
rechecks them immediately before and after execution. The packager manifest's
`preparation_source_commit` must equal that actual HEAD. Review seals bind code
blob identities: documentation-only freeze descendants are allowed only after
an exact source-blob equality check, including the supervisor/handshake. A code
change after review requires new actual code review and a new freeze; do not
silently inherit GO through a changed code tree. No fake self-pin is committed.

The API manifest supplies full installed file hashes, original stat identities,
source/output modes, interpreter aliases, both lock hashes, full ELF closure,
unknown base ABI, recipe and dry plan. Preserve its canonical bytes and hash.
Do not rewalk installed runtime for provenance outside the admitted attempt.
The controller records UTC/monotonic launch, release, exit and cleanup times;
its own and waited-client CPU; sampled/final service CPU, memory and IO when
available; `/proc/<PID>/io` if obtainable before exit; actual wall and receipt
hashes. `ru_inblock/ru_oublock` are block counters, not unique byte totals.
Cache effects and overlapping IO/memory measures stay explicit. API self counters
stop before completion encoding/fsync; controller final service counters cover
that tail when available. Unknown service/manager CPU remains null/unknown;
client CPU is not substituted and complete aggregate CPU is never inferred.

Controller final receipt is exclusive and independently names `success`,
`failed` or `cleanup_incomplete`, observed API receipt states, source/protocol
hashes and reasons. It cannot synthesize an API completion receipt after SIGKILL.
Partial context and bounded evidence remain untracked; only manifests/reports
and typed observations are later committed. No weights or bulk context enter Git.

## Reviewable implementation work

The supervisor Bead owns fixed source/protocol admission, the nonroot handshake,
bounded log wiring, hard-limit property verification, one-unit ownership and
all lifecycle/accounting receipts. Synthetic subprocess/service-adapter tests
must exercise relative socket path length,0600 nonce/socket identity and peercred
refusals, source/module mismatch, blocking FIFO writes and earlyEOF, preexisting/
mismatched units, sudo pty descendants and launch ambiguity, changed InvocationID,
missing counters, source/protocol drift, deadline/TERM/KILL reserve, blocked I/O
simulation, partial/complete disagreement, output overflow and exact empty-task
proof. They must create no real services or installed-runtime walks/copies.

Actual Claude must review both operational contract and implemented supervisor
before root freezes the sole protocol and performs the attempt. This proposal
includes the durable packager code GO seal and accepted-source equality, but
leaves supervisor code GO, frozen protocol GO, execution HEAD and all run
measurements pending;
it reports no preparation result.

Supervisor implementation is tracked by Bead `rwsp-8mu.5.4.4.2.1`, pending
root acceptance of the conditional design requirements and fresh builder assignment.
The existing execution worktree is handed to that fresh builder unchanged;
changing paths through a dynamic root parameter is outside this design.

## Implementation candidate refinement

The fresh builder's fixed supervisor and synthetic tests are described in
[the implementation record](rocm-supervisor-implementation.md). Both literal
bootstraps now redirect bytecode reads before importing rwsp; controller inherited
groups are observations while child groups are independently enforced; exclusive
0600 files reuse an intermediate stricter0400 writer. Bounded strict manifest
parsing preserves execution-HEAD binding and may honestly refuse under256MiB.
These refinements await actual code review and do not replace the conditional
design verdict or authorize protocol execution.
