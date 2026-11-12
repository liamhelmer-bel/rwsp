# Source intake protocol preparation

This prepares one source-only attempt; it does not authorize or start it. The
specific human approval for an experiment combining internet ingestion and tool
use remains missing. No approval record or root release is created by this phase.
No future execution checkout is needed during preparation.

The source snapshot is accepted main `b2e53b5`, with 178 source/test files and 46
historical protocols. The accepted manifest is 36,095 bytes, SHA256
`536f4a3c8945f88df57061dc67235440784ae386c81c703433f69cfd1b0489d3`.
The final CODE review composes actual Claude reviews of `7931b32`, `0795cb6`, and
`b31611e`; the latter enforces UTF-8 before JSON depth checking and recursive
parsing. The final thin seal is 40,040 bytes, SHA256
`692e908291e1cf51c46621b68247031079a5933e293fbaf7fd79c37e3b2834ed`.
These code bytes remain fixed even if main later accepts another preparation
implementation. An eventual execution checkout must use this phase's sealed
commit rather than silently following main.

The fixed contract's three TOML tables remain exactly `intake`,
`source_manifest`, and `reviews`. The parsed intake values equal
`rocm_source_intake_contract.fixed_protocol()` including types. Driver provenance
is separate from the library's `rwsp/` and `tests/` inventory: a protocol comment
records the exact unit-gate pin; the frozen recipe and root release bind the
driver files and Git tree. No driver is disguised as an admitted library file,
and no new parsed field is added to the closed protocol schema.

The literal controller's admission requires its PID/start identity in the
external record before it runs. Starting it and racing to discover its PID would
be unreliable. A fixed trusted `unit-gate.py` therefore creates that exclusive
record and calls the zero-argument controller in the same process. The gate's
own pin and the shared guard's pin are verified from the private root release
before the guard is loaded; complete source, review, real human-record,
root-release, clean HEAD, frozen recipe and actual cgroup checks precede the
external admission write. The controller repeats its actual admission before
any request. This is driver provenance, separate from the CODE manifest.

Only a pinned interpreter's fixed inline constant runs during the transient
unit's initial root setup. It imports trusted `os`, `sys`, `time`, `resource`,
sets the original main clock, clears the environment to literal HOME/LANG/PATH,
sets limits/affinity/umask, drops supplementary groups exactly to
`[1002,1004,1005]`, then all GIDs to 1004 and UIDs to 1001. It verifies all real,
effective and saved IDs, exact groups, zero effective/permitted/inheritable/ambient capabilities, bounding set
exactly SETUID/SETGID, and NoNewPrivs before importing stdlib `runpy` and before reading any repository
file. The unit initially has only SETUID/SETGID bounding capabilities and no
ambient capabilities. The repository gate never executes as root. Its same PID
and original 180-second clock are preserved. Interpreter startup, its environment before the inline clear, and its trusted
installed standard library are an explicit platform trust boundary; no host startup
configuration was newly measured here. Environment variables for SSL key logs,
certificate overrides, Python paths, proxy and authorization cannot reach the
repository or TLS imports. The worker still uses the unchanged literal worker
bootstrap and fixed minimal inherited environment. A mock-only prelude test
proves ordering; it does not claim a real unit has run successfully.

The outer release scope is 190 seconds from the service-launch call, containing
the existing 180-second main and 10-second cleanup allowances. Prelaunch source
and metadata verification has its own 45-second scope; immediate independent
stdlib postcheck has its own 30-second scope before tracked writes. Startup,
manager CPU, overlapping waits and serialization tails remain explicitly scoped;
there is no whole-host termination guarantee for uninterruptible kernel I/O.
Counters from overlapping scopes are not summed; unavailable values stay null.

The review raws have predeclared future destinations, but actual review happens
in the protocol work checkout. The final CODE raw must be copied exclusively
from the builder's `runs/reviews/rocm-source-intake-code-accepted-v3.jsonl`,
134,065 bytes, SHA256
`3b86f08460228023d2f4ffa7cdda4fbb556203c09f93d2ae9b6e1ed3f1027da5`.
The older unsuffixed builder alias contains v2 evidence and is not its substitute.
The actual protocol-review raw is likewise retained at its real review location,
then later copied unchanged to the literal future destination. No directory is
created just to make a raw path appear to have existed during review.

Only after an actual human answer may root create the fresh fixed execution
checkout, prepare its private role parents, copy exact raw evidence, bind the
answer's reference/text hash to the frozen protocol, verify the complete actual
admission, and issue a separate one-attempt release. A JSON approval record is
not human authentication; root must compare it with the actual conversation.
The first invocation consumes authorization even if it fails before its latch.
Failure is retained; no reset, retry, alternate URL or parser widening is implied.

The proposed request pair, zero-dollar cap, archive/JSON/framing limits,
non-execution rule, provider-provenance limitations, and still-open B1–B10 gates
remain those in the accepted source-intake design. No availability, source/binary
identity, cryptographic Git-tree verification or rental readiness is established
by this preparation.
