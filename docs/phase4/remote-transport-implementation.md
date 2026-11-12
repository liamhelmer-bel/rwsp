# Bounded transport implementation

This is the stage/collect-only implementation of the accepted
[transport design](remote-transport-design.md). Actual Claude approved revised
source `dd04d83f699ec3a4ec309fc4a27c9e7668dae9fd` for fake-local stage/collect
after the initial GO at `4313061d9aedd702eaf7dd31e1ab01f19f0d9888`.
The [review manifest](remote-transport-code-review.json) preserves both exact
final verdicts separately. Unit-test observations are engineering
evidence, not an experiment result or a remote deployment claim.

The original actual Claude auto review reran 400 tests successfully in 29.6
seconds. Its raw local record is
`runs/reviews/phase4-remote-transport-code-review.jsonl`, 201329 bytes, SHA256
`becca176398b709d6e28ab217ccdf8cf5bc9aada7a42899e4797af214ca231e6`;
wrapper wall time was 162.04123069898924 seconds. This preserves the prior-source
review identity separately from the revised-source decision.

The targeted actual Claude auto review returned **GO**, with no new blockers.
Its raw record is `runs/reviews/phase4-remote-transport-code-review-v2.jsonl`,
131300 bytes, SHA256
`4c8c731816355b31bdd450dd40adc68c89dc865f436ff3fc4000063a2b601ac7`;
wrapper wall time was 123.43886320199817 seconds. The reviewer reported 408
full-suite tests passing in 32.4 seconds, 38 focused transfer tests passing in
10.0 seconds, the combined remote/transfer/process suite passing, ontology tests
passing, and a clean diff and worktree before and after review. The reviewer
made no edits and ran no SSH, network, GPU or service commands. Approval covers
only synthetic stage/collect. Conservative interrupt uncertainty tagging and
observable mutation checks under the same-UID trust assumption remain explicit
nonblocking limitations. Real connections, remote training and paid launches
remain denied. These are review observations, not scientific results.

`remote_transport.prepare_stage` validates a private local bundle, the canonical
CPU fixture spec, protocol/model/data/runtime/split/seed pins, and each selected
tracked path's Git blob against the specified commit and tree. Generated reward
and spec bytes carry content hashes without fabricated Git identities. These
are selected source subset claims; they do not describe the entire repository.
`stage` repeats these checks before transfer. The previous bundle API and global
file/count/aggregate limits remain unchanged. Transport inputs additionally use
owned private directories and read-only regular files.

`remote_wire` provides canonical length-prefixed controls with both manifest and
whole-control limits. `remote_files` walks opened directory descriptors without
following links. `remote_receiver` accepts only stage or collect beneath its
fixed nonroot private `/srv/rwsp` root. A stage mkdir consumes its identity;
failure or watchdog termination leaves it incomplete, with no reusable success
receipt. Collection reads only its fixed output directory and requires an
independently supplied artifact-manifest digest. Read-only, single-link and
before/after inode/size/mtime/ctime checks describe file stability conditions;
they do not prove process quiescence.

The controller builds the design's strict fixed SSH arguments and minimal
environment. A selector pump handles both input and output without pipe-buffer
deadlock, bounds stdout/stderr, and rejects malformed controls early. Stderr is
retained only as a count/hash. The fixed transfer limit is 60 seconds, including
source checks, file hashing and final verification; five seconds within it are
reserved from pipe pumping for final verification. A separate five-second
kill/reap reserve never waits for descendant-held EOF. The owned process group
is signalled while its child PID is still reserved, before reaping. Receipts
record actual reaped child CPU and wall time, exit status, and cleanup evidence.
Escaped-descendant cleanup and remote receiver exit remain unverified; remote
CPU, service CPU and billing remain unknown. Every stage exchange failure,
including a timeout, overflow, nonzero exit or malformed receipt, records
possible remote consumption and denies retry. Request and receipt comparisons
use canonical bytes so booleans and numbers cannot compare as equivalent.
Malformed protocol key/type structure produces a classified `ValueError`.

Collection starts its deadline at entry and publishes only after rechecking
every received digest with a deadline-aware descriptor verifier. This verifier
reuses the public pure artifact-manifest rules, preserving canonical schema,
exact tree, count and aggregate limits; the older path verifier and its defaults
are unchanged. Deadline checks surround bounded reads and final verification.
They are cooperative: they cannot interrupt a filesystem syscall blocked inside
the kernel. Expiry fails verification and preserves the incomplete partial.
A preexisting final directory is rejected.
Failures retain an exclusive private partial directory with a classified error
receipt. The private parent must be owned by the controller and mode 0700; the
trust assumption excludes concurrent writes by the same trusted UID. Publication
uses a check followed by `rename`, not a platform-specific atomic no-replace
syscall. This is the approved private-parent assumption; introducing ctypes or
new platform syscall behavior is outside this increment. It would need stronger
publication machinery before supporting concurrent writers with the same UID.

Production connections are disabled by the literal `CONNECTIONS_ENABLED=False`.
There is no environment, CLI or constructor override. Only tests patch this
constant, the fixed executable and receiver root for local fixtures. Before any
future real connection, a separate review must bind the independently installed
receiver import closure, Python/runtime identity, install
ownership and server-side restricted forced command. A receiver self-reported
hash cannot satisfy that gate. `execute_remote`, training launch and paid launch
remain denied. No real SSH, service, engine, GPU, dependency download or
experiment data access occurred in this increment.

`RECEIVER_IMPORT_FILES` and `CONTROLLER_IMPORT_FILES` name the two module import
closures separately. The current self-identity hashes their explicitly named
`INSTALLED_DISTRIBUTION_FILES` union, a distribution superset of the receiver's
actual imports. `remote_transport.py` and `operational.py` belong to the
controller closure. This union is not falsely described as the exact receiver
import chain, and it still cannot satisfy independent installation evidence.

The new tests construct all source, protocol, reward, spec and artifact bytes in
temporary directories. Coverage includes an end-to-end fake-executable
stage/collect round trip; exact canonical 64 KiB controls/manifests and overflow;
wire/file/count/aggregate limits; invalid pins/source claims; malformed and
truncated streams; exclusive/concurrent/failed stages; links and special files;
same-size mutation with restored mtime; root/ownership/install checks; missing
outputs and corrupt partial collection; strict argv/environment; duplex
backpressure; floods and absolute deadlines; independent receiver watchdogs;
descendant-held pipes, setsid escape with explicit fixture cleanup; and missing
reap evidence. Validation uses the pinned CPU interpreter, not a new runtime.

Builder validation: the full pinned CPU suite passed 400 tests in 30.480 seconds;
the final focused transport suite passed 52 tests in 8.233 seconds. Ontology
validation passed with 229 typed nodes and 308 edges. `git diff --check` passed.
These observations belong to the original builder source. Revised-source
validation passed all 408 tests in 40.957 seconds and the focused transport
suite passed 60 tests in 11.631 seconds, including the review regression cases.
Ontology validation again passed with 229 typed nodes and 308 edges. After
recording both code-review findings, the documentation/ontology seal passed
all 408 tests in 31.802 seconds and ontology validation with 231 typed nodes
and 310 edges; diff checks passed. The seal changes no production code.

Ripwire's quality pass prompted splitting the original pipe loop into focused
methods. The review revision also separates source byte verification from
protocol semantic validation, removing the measured complexity hotspot, and
groups receiver integration, contract, filesystem and review regression tests
into focused classes. A shared mutation fixture removes repeated rewrite logic.
The production-only quality delta against the prior GO source has no regressions.
Remaining new-symbol findings cover explicit argument-rich security
helpers, the separate descriptor/stream short-write loops, and intentional
cleanup handling. The group-signal helper reuses `operational.kill_process_group`;
the distribution seal consequently includes that stdlib-only module too.
Its name-based baseline also conflates the new public
`collect` with unrelated existing `collect` symbols and marks dynamically run
unittest methods as dead code; these are recorded limitations, not a claim of a
clean repository-wide quality gate. The short duplicate assertion shapes in
independent consumed-stage and root-permission tests are retained because they
verify different failures; combining them would hide those separate cases.
No findings have been suppressed. The targeted actual review accepted these tradeoffs without new blockers.
