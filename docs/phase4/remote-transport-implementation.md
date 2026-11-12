# Bounded transport implementation

This is the stage/collect-only implementation of the accepted
[transport design](remote-transport-design.md). Independent actual Claude code
review is pending. Unit-test observations are engineering evidence, not an
experiment result or a remote deployment claim.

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
CPU, service CPU and billing remain unknown. A local stage receipt failure can
follow a successful consumed remote stage: its exception receipt records this
uncertainty and never authorizes retry.

Collection publishes only after rechecking every received digest and calling
the existing artifact verifier. A preexisting final directory is rejected.
Failures retain an exclusive private partial directory with a classified error
receipt. The private parent must be owned by the controller and mode 0700; the
trust assumption excludes concurrent writes by the same trusted UID.

Production connections are disabled by the literal `CONNECTIONS_ENABLED=False`.
There is no environment, CLI or constructor override. Only tests patch this
constant, the fixed executable and receiver root for local fixtures. Before any
future real connection, a separate review must bind the independently installed
full receiver import-chain distribution, Python/runtime identity, install
ownership and server-side restricted forced command. A receiver self-reported
hash cannot satisfy that gate. `execute_remote`, training launch and paid launch
remain denied. No real SSH, service, engine, GPU, dependency download or
experiment data access occurred in this increment.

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
These observations precede the independent actual Claude code review.

Ripwire's quality pass prompted splitting the original pipe loop into focused
methods. Remaining new-symbol findings cover explicit argument-rich security
helpers, the separate descriptor/stream short-write loops, and intentional
cleanup handling. The group-signal helper reuses `operational.kill_process_group`;
the distribution seal consequently includes that stdlib-only module too.
Its name-based baseline also conflates the new public
`collect` with unrelated existing `collect` symbols and marks dynamically run
unittest methods as dead code; these are recorded limitations, not a claim of a
clean quality gate. The independent code review must assess these tradeoffs.
