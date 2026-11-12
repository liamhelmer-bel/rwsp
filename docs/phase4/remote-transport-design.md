# Bounded remote transport core

Status: actual Claude GO for stage/collect-only implementation at `df4d024`,
after NO GO on the original `5ed2d66` proposal. Both reviews and proposals remain
in git history. The acceptance seal below includes four nonblocking builder requirements. Beads
`rwsp-8mu.5.4.1` records design work; implementation and acceptance are separate
children of `rwsp-8mu.5.4`. This document changes no frozen experiment or run spec.

## Purpose and present evidence

Implement the missing provider-independent transfer boundary using a real SSH
subprocess interface and a fixed trusted receiver. Exercise it only with local
fake executables and synthetic files in this increment. The public
`execute_remote` function and every training/paid launch remain disabled.
A successful transport test means bounded bytes were transferred and verified;
it is not remote training, a trusted installation, billing enforcement or GPU
readiness.

The accepted CPU devpts run is a consumed reference, not a new executable run.
The main branch at `f86a04673657376865db81b4c12f39a8c08a54d7` contains its accepted
report. Host ROCm v3 evidence is being reviewed on a separate branch. Neither
result establishes a GPU image or CUDA execution. Do not change existing
protocols, old reference identities, numerical code or backend claims here.

## Reuse and seams

`rwsp.remote` already supplies canonical relative paths, strict source-bundle
allowlisting, count/size/hash validation, exact tree verification, and artifact
restoration checks. `rwsp.run_spec` supplies exact spec validation and immutable
spec hashes; `approval_report` always denies execution. Reuse only their pure manifest-validation logic, exposed through narrow public
`validate_bundle_manifest` and `validate_artifact_manifest` functions rather than
importing underscore-prefixed names. Do not reuse the path-based `_trusted_file`,
`_check_tree` or `Path.mkdir` as a receiver security boundary: their separate
checks and opens can race. Preserve the existing 16 MiB file, 32 MiB bundle,
256-file and 16 MiB artifact budgets. Do not reinterpret a valid spec as authorization.

`operational.kill_process_group` and the incremental selector loop in
`sandbox._capture` demonstrate owned child cleanup and bounded pipe draining.
The sandbox loop has privileged cgroup-specific behavior: copy its bounded
structure into a small transport helper rather than call the sandbox or widen
its API. Existing `bounded_worker` captures to temporary files and is not the
right primitive for a bidirectional stream whose output must stop before disk
exhaustion. No runtime, sandbox or trusted-worker environment change is needed.

The new seam is controller -> bounded subprocess -> receiver -> private files.
Keep it in stdlib-only `remote_transport.py` and `remote_receiver.py`, with small
framing helpers if required; retain `remote.py`'s existing dry plan and denial
behavior. Do not rewrite historical dry-plan output as though it were executable.

## Fixed operations and contract

The receiver protocol has only `stage` and `collect`. There is no shell command,
module name, interpreter, environment, device, image, backend selector, execution,
remove or training opcode in a request. An operation is exactly one request per
SSH connection. Any unknown field, operation or trailing byte fails closed.
The controller accepts only reviewed CPU fixture bundle shapes; GPU and unknown
protocol/runtime combinations are rejected. Initial transport compatibility may
use an explicitly enumerated existing CPU protocol as data, with no execution
permission. Adding any successor protocol requires a literal reviewed allowlist
entry; paths supplied by a policy cannot extend it. Actual training wiring later
requires a new frozen successor experiment, unique identities, source pin and
reviewed CPU container command, not a replay of consumed CPU or ROCm attempts.

A stage request binds schema version, public owner/run identifiers, canonical
bundle SHA256, exact spec SHA256 and the expected installed receiver identity.
Carry the canonical spec object in the control frame; validate its schema and
canonical SHA256 before accepting any file payload. `run-spec.json` in the
manifest must have exactly the size and SHA256 of `canonical_json(spec)`, and its
body must match those bytes. The controller checks protocol TOML semantics,
runtime/model/data/split/seed pins and the explicit selected source files against
its trusted local repository/catalog before constructing the request. The
receiver does not parse TOML or claim independent git verification: it checks
exact requested path sets, digests and spec pins against that approved contract.

The existing allowlist is 63 `rwsp/*.py` files plus seven fixed input paths, about
70 files; this is an explicit subset of 342 tracked files at the proposal commit
and of the accepted experiment's 314+ source files. The contract records selected
tracked paths' git blob object IDs, commit and tree ID as claims checked by the
controller, plus byte sizes and SHA256. Git claims live in a separate control-frame
object, counted toward the 64 KiB whole-frame limit; the existing bundle
manifest schema remains `{size, sha256}` for each file. Generated reward/spec inputs have pinned
content hashes and no fabricated git blob ID. Validate claimed git object IDs
and source path sets against the trusted controller repository before transfer.
Never label this subset “the source at commit X” or reuse the full source_identity
aggregate for it. More than 256 files needs a new reviewed design, not a cap
increase. No source subset or self-consistent byte stream alone proves provenance.

Use a simple bounded frame stream, not tar, pickle, recursive SCP or shell
extraction: four-byte unsigned big-endian length, canonical UTF-8 JSON control
frame, then manifest-ordered raw file bytes with their declared lengths. The canonical bundle/artifact manifest itself must be at most 64 KiB; check this
before any payload. The entire canonical control frame, including manifest,
spec and identifiers, must also be at most 64 KiB. A manifest below its own
limit can still make an oversized control frame and must then be rejected.
Test both exact limits and one-byte overflow without raising either cap. Reject
duplicate JSON keys, noncanonical JSON,
duplicate/out-of-order paths, missing/extra files, early EOF and trailing bytes.
Bundle limits remain 256 files / 16 MiB each / 32 MiB aggregate. Collection uses
the artifact manifest schema, 256 files / 16 MiB aggregate including manifest;
never fetch by a server-provided absolute path or recursively enumerate a host.
The framing implementation must enforce cumulative wire and file-byte budgets
while reading, including control overhead: a stage request is at most
4 + 65536 + 32 MiB wire bytes, and a collection response at most
4 + 65536 + 16 MiB, with its artifact manifest included in the 16 MiB
artifact budget. Other requests/receipts have one control frame only.
Hash incrementally; do not preallocate
from untrusted lengths. An overflow stops both input/output and fails the session.

For `stage`, create `/srv/rwsp/<owner>/<run_id>` exclusively, mode 0700, owned by
the nonroot receiver user, beneath a preinstalled private owned root. Refuse
existing stages, symlink ancestors, hardlinks, devices, FIFOs and other special
files. Implement a new directory-descriptor walker with `os.open`/`os.mkdir` and
`dir_fd` (openat/mkdirat semantics), `O_NOFOLLOW|O_DIRECTORY` for directory
traversal and `O_CREAT|O_EXCL|O_NOFOLLOW` for new regular files. Verify owner,
type, link count and modes from opened descriptors; never close a directory
descriptor and then trust the corresponding path string for a later open. Write payloads
0600 and mark verified source files read-only after verification. The receiver
writes canonical `bundle-manifest.json` itself from the validated control manifest;
that name is never an incoming payload path. Reserve `output/`, receipt names
and manifest names against payload collisions; retain the strict allowlist,
which already excludes `output/`. Publish an
immutable receipt only after exact tree/hash/spec checks. A failed or interrupted
stage remains consumed and visibly incomplete; it cannot be resumed or replaced.
No recursive cleanup against caller-selected paths is exposed.

For `collect`, require the exact owner/run ID, stage receipt and expected
artifact manifest digest. The fixed output path is `<stage>/output`, never a caller-supplied path. The
receiver does not create it: production `collect` with no output fails closed.
Only a future separately reviewed trusted launcher may create real outputs;
current tests construct synthetic output fixtures directly beneath a temporary
receiver root. The controller supplies the expected artifact manifest digest
from its trusted test fixture/catalog; an untrusted server-provided digest cannot
authorize collection. “Stable output” means only receiver-checked preconditions:
all files read-only, regular, single-linked, and `fstat` inode/size/mtime_ns/ctime_ns stable
before and after hashing/streaming, with the exact allowlisted tree. These
checks are not proof that remote processes stopped or cannot mutate files.
Receiver verifies and hashes from no-follow descriptors;
controller rechecks received sizes/hashes and calls `verify_artifacts` before
publishing a final local directory beneath a private 0700 parent owned only by
the controller. Reserve that parent exclusively, reject an existing final name,
and publish without allowing another actor into the parent. Do not use rename
over an existing empty directory; reject it. The trust assumption excludes
concurrent writers running as the same trusted UID in that private parent. Failed/incomplete bytes stay in
an exclusive private partial directory with an error receipt and cannot enter
ontology ingestion as a successful run. No existing output is overwritten.
A manifest, byte limit or transport error is distinct from a training failure.
This increment's output fixtures are synthetic and created by tests; the
receiver does not create training outputs or claim remote process quiescence.

## SSH and trusted installation boundary

Only a fixed absolute SSH binary and the fixed command
`/opt/rwsp-control/bin/python -I -m rwsp.remote_receiver --serve-v1` may execute.
The module and its full transitive import chain, including `rwsp/__init__.py`,
`run_spec.py`, `remote.py`, `targets.py`, `replay_patch.py` and new framing
dependencies, must be independently installed and sealed outside transferred source;
the installation distribution hash covers this entire chain. Module-level imports
remain stdlib-only; never load Torch/NumPy merely to stage or collect files.
never run receiver/verifier code from a bundle. Deployment evidence must bind the
receiver distribution hash, Python/runtime identity and install ownership before
any future real connection. A receiver's self-report alone is not that evidence.
Production SSH binary and `/srv/rwsp` receiver root are fixed module constants,
with no override keyword argument, environment variable or CLI flag. Tests may
patch constants or use subclasses defined only under `tests/` to substitute a
temporary root and fake executable; no injection constructor is public. The
production receiver rejects `geteuid()==0` and checks owner/private modes from
opened root descriptors. Test-only root injection must not bypass production
nonroot or ownership checks outside the test fixture. The production entry point
must not accept an arbitrary executable or command.

Build argv without a local shell. SSH executes one quoted fixed remote command;
no request text is interpolated into it. A real deployment also requires a
server-side `restrict,command="<fixed receiver invocation>"` authorized_keys entry,
owned and installed independently of the bundle. Forced-command identity and
restrictions are installation evidence; sending a fixed command from the client
alone is not a server security boundary. Never trust SSH_ORIGINAL_COMMAND as code.

The exact client controls are `-F /dev/null -T`,
`UserKnownHostsFile=<pin>`, `GlobalKnownHostsFile=/dev/null`,
`StrictHostKeyChecking=yes`, `UpdateHostKeys=no`, `IdentitiesOnly=yes`,
`IdentityAgent=none`, `ClearAllForwardings=yes`, `PermitLocalCommand=no`,
`ProxyCommand=none`, `ProxyJump=none`, `ControlMaster=no`, `ControlPath=none`,
`PasswordAuthentication=no`, `KbdInteractiveAuthentication=no`, `BatchMode=yes`,
`ForwardAgent=no`, `ForwardX11=no`, `ConnectTimeout=10`,
`ServerAliveInterval=5`, `ServerAliveCountMax=1`, explicit `IdentityFile=<local>`,
explicit `-l <nonroot-public-user>`, and `--` before the validated host. Build
these as discrete argv entries. The fixed remote command follows the destination.
Run with exactly fixed `PATH` and `LANG=C`; no SSH_AUTH_SOCK, HOME, proxy, user SSH
configuration or other inherited environment. Credential and known-hosts paths
are validated local operator inputs, never serialized into run specs or receipts;
never copy private keys. Do not log raw argv or stderr. Record public endpoint
identity, classified error, bounded stderr byte count/hash and exit code instead.
Keep all local partial directories private. Filename filtering alone does not
prove arbitrary source or stderr free of secrets; restrict transmitted files and
retained fields.

## Deadlines and cleanup

A connection has one absolute monotonic deadline: at most 60 seconds of transfer
plus a separate 5-second local kill/reap reserve. A fixed receiver watchdog has at most 60 seconds and runs independently of
reads and controller liveness: install `signal.alarm` before reading a request,
with a handler that calls `os._exit` without blocking cleanup work. Terminate on
EOF too. The exclusive stage mkdir is the consumed marker; watchdog exit leaves
it visibly incomplete. Stream reads/writes, selector waits,
hashing and final verification share the transfer deadline. Reserve time for
final integrity work and fail rather than extend the deadline. Tests use shorter
bounds. Stage/collect operations spawn no remote descendants in this increment;
the watchdog terminates only its own receiver process. A future container launch
requires an independent owned-container/cgroup watchdog and cleanup protocol.
Killing SSH never proves remote worker cleanup or stops rental billing.

Start the local SSH client in its own session, drain stdout/stderr while writing
stdin, cap stdout by the cumulative wire budget and stderr at 64 KiB, and
terminate on overflow, timeout, malformed frames,
controller exception or nonzero exit. Kill only that owned process group, close the controller's own pipe ends and
reap only the SSH process ID within the reserve; never wait for pipe EOF after
kill because descendants can hold it open. A descendant that calls setsid can
escape the process group. Without a separate containment/proof mechanism, report
local client reaped and group kill attempted, with descendant cleanup unverified;
never infer complete descendant cleanup from reaping SSH. Test a setsid escape
case using test-owned fixture cleanup so tests themselves leave no process. Capture client wall and reaped CPU honestly; remote CPU,
service CPU, disk usage and billing remain unknown unless separately measured.
Receipts distinguish transfer verification, receiver exit and local cleanup.
No verified flag is fabricated after an interrupted cleanup.

## Review and acceptance

Implementation starts only after actual Claude design GO. A fresh builder then
implements framing, transport, receiver and focused adversarial tests. Tests use
no actual SSH endpoint, localhost server, GPU, model data, service or network.
Tests create all source/reward/spec/artifact bytes synthetically in temporary
directories; never read repo `data/phase4/synthetic-v1/reward.jsonl`, held-out or
final rows. They cover a fixture round trip; exact canonical manifest/control
frame boundaries; short writes/read splits; forged sizes/hashes;
EOF/trailing/duplicate/unknown records; control/frame/file/count/aggregate limits;
protocol/spec/source mismatches; GPU and unknown contracts; existing consumed
stages; link/ancestor/hardlink/special-file and path traversal; concurrent stage
claims; malformed receipts; output floods; hung child and descendant-held pipe;
watchdog timeout and controller disconnect; production root/nonroot rejection
and test-only constant/root injection isolation; installed-dependency identity
and forced-command evidence rejection; partial collection; and cleanup/reap
failure reporting. Test strict SSH arguments and secret-safe diagnostics.

Run the full pinned CPU unittest suite, ontology validation, diff checks and
ripwire quality delta. Actual Claude independently reviews and tests the code,
then the builder incorporates corrections and repeats review. No experimental
protocol is created for ordinary synthetic filesystem/process unit tests.
Any real training or network integration attempt needs its own reviewed frozen
protocol and source, explicit endpoint/installation evidence and distinct latches.

## Work left after this increment

The public runner will still deny execution. A subsequent CPU successor design
must wire a separately frozen training selector, pinned trusted image/receiver,
owned container supervision, remote output quiescence and artifact collection.
GPU images, device/driver/runtime contracts and CUDA execution require separate
review and measurements. A provider-specific paid path requires actual provider,
resource/hardware, rate, hard cap, independently verified expiry/termination and
specific human approval bound to the immutable spec. No LeaseGuard success mock
can satisfy that gate; adding a speculative provider interface now is unnecessary.
These are separate readiness dimensions, not proof that local transport work
must wait for a provider selection.

## First design review and disposition

Actual Claude auto reviewed exact `5ed2d6653e9f195aa5dbed5cbe8146a0bf5856de`
and returned NO GO with seven fixable blockers. Raw transcript: 126,045 bytes,
SHA256 `e39097e3aa24bd93e48d71f44722a209ca02de0ab10e81dc65480f8250b43642`,
wrapper wall 81.0552339219721 seconds, local artifact
`runs/reviews/phase4-remote-transport-design-review.jsonl`. The review ran no
workload, tests or validator and made no edits. This revised proposal addresses
manifest/control bounds, canonical spec ordering/controller semantic checks,
pure-validator versus descriptor-walker boundaries, honest subset source claims,
fixed output stability semantics, server forced command/exact SSH controls and
production-versus-test root isolation. Smaller cleanup, watchdog, publication,
fixture-data and installed-dependency requirements are included above. These
were author dispositions awaiting actual Claude rereview when committed at `df4d024`.

## Revised design acceptance

Actual Claude auto returned GO for exact
`df4d024f5378abc6223f7ca62b474a136c1e6116`, with no essential blockers. Raw
159,116 bytes, SHA256
`40d3cd24362f56a9df1e573fa7f888e4125d616e1faa1e498f22b11de9d03091`,
wrapper wall 69.38994984299643 seconds. The reviewer validated ontology 228/307,
ran 17 remote/ontology tests, confirmed clean diff and worktree, and used no
network, GPU or services. It did not run the full suite. The precise final result
and identities are sealed in [the review record](remote-transport-design-review.json).

This seal incorporates all four nonblocking builder notes: full installed import
chain; separate git-claims control object; ctime_ns stability; receiver-written
canonical bundle manifest with reserved output/metadata paths. It changes no
accepted boundary. Approval permits implementation and synthetic local tests
only, with public execution still denied and real network/training/provider gates
unchanged. A fresh builder and independent code review remain mandatory.
