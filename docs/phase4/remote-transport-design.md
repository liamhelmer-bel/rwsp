# Bounded remote transport core

Status: proposed implementation design, awaiting actual Claude review. Beads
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
spec hashes; `approval_report` always denies execution. Reuse those validators
without increasing their 16 MiB file, 32 MiB bundle, 256-file or 16 MiB artifact
budgets. Do not reinterpret a valid spec as authorization.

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
Its manifest and source/spec pins are checked before accepting payload bytes;
validate manifest protocol/runtime/model/data/split/seed fields against the spec,
not just each file's self-reported hash. Bind the source manifest to the approved
code commit and explicit file list. A transport record must never imply that
self-consistent bytes independently prove a git commit's provenance.

Use a simple bounded frame stream, not tar, pickle, recursive SCP or shell
extraction: four-byte unsigned big-endian length, canonical UTF-8 JSON control
frame, then manifest-ordered raw file bytes with their declared lengths. Control
frames are at most 64 KiB; reject duplicate JSON keys, noncanonical JSON,
duplicate/out-of-order paths, missing/extra files, early EOF and trailing bytes.
Bundle limits remain 256 files / 16 MiB each / 32 MiB aggregate. Collection uses
the artifact manifest schema, 256 files / 16 MiB aggregate including manifest;
never fetch by a server-provided absolute path or recursively enumerate a host.
The framing implementation must enforce cumulative wire and file-byte budgets
while reading, including control overhead. Hash incrementally; do not preallocate
from untrusted lengths. An overflow stops both input/output and fails the session.

For `stage`, create `/srv/rwsp/<owner>/<run_id>` exclusively, mode 0700, owned by
the nonroot receiver user, beneath a preinstalled private owned root. Refuse
existing stages, symlink ancestors, hardlinks, devices, FIFOs and other special
files. Walk/create using directory descriptors and no-follow/exclusive opens;
verify owner, type, link count and modes from opened descriptors. Write payloads
0600 and mark verified source files read-only after verification. Publish an
immutable receipt only after exact tree/hash/spec checks. A failed or interrupted
stage remains consumed and visibly incomplete; it cannot be resumed or replaced.
No recursive cleanup against caller-selected paths is exposed.

For `collect`, require the exact owner/run ID, stage receipt and expected
artifact manifest digest. Only emit a quiescent output tree with the exact
allowlisted file set. Receiver verifies and hashes from no-follow descriptors;
controller rechecks received sizes/hashes and calls `verify_artifacts` before
publishing an exclusive final local directory. Failed/incomplete bytes stay in
an exclusive private partial directory with an error receipt and cannot enter
ontology ingestion as a successful run. No existing output is overwritten.
A manifest, byte limit or transport error is distinct from a training failure.
This increment's output fixtures are synthetic and created by tests; the
receiver does not create training outputs or claim remote process quiescence.

## SSH and trusted installation boundary

Only a fixed absolute SSH binary and the fixed command
`/opt/rwsp-control/bin/python -I -m rwsp.remote_receiver --serve-v1` may execute.
The module must be independently installed and sealed outside transferred source;
never run receiver/verifier code from a bundle. Deployment evidence must bind the
receiver distribution hash, Python/runtime identity and install ownership before
any future real connection. A receiver's self-report alone is not that evidence.
Local tests inject a fixed fake SSH executable through a test-only constructor;
the production entry point must not accept an arbitrary executable or command.

Build argv without a local shell. SSH executes one quoted fixed remote command;
no request text is interpolated into it. Use BatchMode, strict host-key checking,
explicit pinned known-hosts input, explicit nonroot public user/host, bounded
connect/keepalive settings, no PTY, no agent/X11/port forwarding, no local command,
no proxy/jump/control-master, no inherited user SSH configuration. Disable password
and keyboard-interactive authentication. Credential and known-hosts paths are
local operator inputs, validated separately and never serialized into run specs
or receipts; never copy private keys. Do not inherit arbitrary environment
variables or log raw SSH argv/stderr. Record public endpoint identity, classified
error, bounded stderr byte count/hash and exit code instead. Keep all local
partial directories private. Filename filtering alone does not prove arbitrary
source or stderr free of secrets; restrict transmitted files and retained fields.

## Deadlines and cleanup

A connection has one absolute monotonic deadline: at most 60 seconds of transfer
plus a separate 5-second local kill/reap reserve. A fixed receiver watchdog has
at most 60 seconds and its own bounded shutdown; it must run independently of
controller liveness and terminate on EOF. Stream reads/writes, selector waits,
hashing and final verification share the transfer deadline. Reserve time for
final integrity work and fail rather than extend the deadline. Tests use shorter
bounds. Stage/collect operations spawn no remote descendants in this increment;
the watchdog terminates only its own receiver process. A future container launch
requires an independent owned-container/cgroup watchdog and cleanup protocol.
Killing SSH never proves remote worker cleanup or stops rental billing.

Start the local SSH client in its own session, drain stdout/stderr while writing
stdin, cap stderr at 64 KiB and terminate on overflow, timeout, malformed frames,
controller exception or nonzero exit. Always close descriptors, kill only that
owned process group and reap within the reserve, including when a descendant
keeps a pipe open. Capture client wall and reaped CPU honestly; remote CPU,
service CPU, disk usage and billing remain unknown unless separately measured.
Receipts distinguish transfer verification, receiver exit and local cleanup.
No verified flag is fabricated after an interrupted cleanup.

## Review and acceptance

Implementation starts only after actual Claude design GO. A fresh builder then
implements framing, transport, receiver and focused adversarial tests. Tests use
no actual SSH endpoint, localhost server, GPU, model data, service or network.
They cover a fixture round trip; short writes/read splits; forged sizes/hashes;
EOF/trailing/duplicate/unknown records; control/frame/file/count/aggregate limits;
protocol/spec/source mismatches; GPU and unknown contracts; existing consumed
stages; link/ancestor/hardlink/special-file and path traversal; concurrent stage
claims; malformed receipts; output floods; hung child and descendant-held pipe;
watchdog timeout and controller disconnect; partial collection; and cleanup/reap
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
