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

## Actual review and author postreview dispositions

Actual Claude AUTO returned **GO, no blockers** for immutable
`8bc1d5213ab7f5695a0d1b388a0fbefe44319977`. The frozen protocol is 2,290 bytes,
SHA256 `e25aec7f17e38bda0cb01629241ef3edeffb11dff428f021381c7e44d107a1bc`.
The final actual raw is 277,822 bytes, SHA256
`ed230bf13714ce35fe19f8b7e9d19a635f135badaf149af2cdcc858a3aedf571`.
It composes the completed local checks from the first 300-second audit, which
ended without a verdict. That partial raw is preserved unchanged under
`runs/reviews/rocm-source-intake-protocol-accepted-partial-v1.jsonl` (480,694
bytes, SHA256 `10231d43d0666501b9be0a689eec343ab648b7ed8e62e5763c1c450d86cdb005`),
with original paths and all moved-file hashes recorded. No audit evidence was
overwritten or discarded. The final continuation took 178.9244 seconds and
explicitly accepted the privilege/clock boundaries and all 33 quality rows.
The initial quality file's 32 pending rows are a historical freeze record; the
actual final grouped dispositions and extra bookkeeping row are in the review
seal/details. Author validation before freeze was 786 repository tests passing
in 61.611 seconds, ontology 349 nodes/478 edges with 10 tests passing, and five
private synthetic checks passing. Actual final synthetic checks passed in
0.058 seconds under a future-ROOT/network audit hook with zero attempts.

The reviewer measured private fixture atime and queried fixture/home mount
metadata outside the intended audit scope. Those outputs are preserved in the
raw and excluded from operational evidence. No claim about the selected
filesystem follows from them, and no future ROOT/selected target/network action
was observed. This deviation does not consume the proposed experiment's
execution authority. It does not justify another live check.

The tiny entry loaders' full `stat_result` comparison includes access time and
can conservatively refuse due to reading a file. No availability guarantee is
made. The reviewer's read-back/24-hour workaround is **not adopted**. The first
target invocation consumes authorization even if it fails before INVOCATION or
the controller latch: the reviewer's statement that nothing is consumed cannot
grant retry authority. No reset, read-back workaround or new invocation is
added after review. A loader change would require a compliant reviewed successor.
The reviewer's numeric Git preload/thread threshold is also unverified; the
fixed TasksMax=2 requirement remains and Git can fail closed under it. Splitting
`inputs` into smaller helpers is a successor-only maintenance suggestion.

For setup after an actual human answer, **use an isolated detached Git
worktree**, not an ordinary clone: `identity.source_commit` requires `.git` to
be a regular gitdir-pointer file. Its detached HEAD must identify this branch's
final sealed commit. That HEAD must retain the accepted 178 source bytes even
when main later contains additional preparation code. Root verifies the exact
source and driver pins, frozen recipe/protocol ancestry, actual raw copies and
actual human response before issuing its separate release. The final source
intake cannot silently use later main.

These paragraphs, review seals and ontology Finding are author postreview
metadata. The frozen protocol, recipe, driver files and source remain unchanged;
no mechanical rereview of the added metadata is claimed. The actual review is
technical acceptance only. No human record/root release was created, and no
production service, source acquisition or downloaded-code execution ran.

## Concrete human approval still required

The proposed one-attempt, **$0** experiment makes only these HTTPS requests:

- `https://api.github.com/repos/containers/podman/commits/ee099ca84b6c99376cefa765c84bf2082628e336`
- `https://codeload.github.com/containers/podman/tar.gz/ee099ca84b6c99376cefa765c84bf2082628e336`

It retains at most 1 MiB commit JSON and 128 MiB compressed source, within the
160 MiB retained cap, and inspects bounded JSON/gzip/tar bytes without extraction
or execution. Controller and worker share a fixed 1 GiB, one-CPU, two-task unit;
180 seconds includes bootstrap and admission, with 10 seconds cleanup and a
190-second outer service cap. The short root inline setup drops exact groups,
GID and UID before reading any repository code. There are no credentials,
proxy, redirects, retries, paid resources, model loading, build, engine or GPU
execution. Failure remains failure; it does not authorize another attempt.

The pending human decision is whether to approve **this specific frozen
internet-and-tools source-intake experiment**. Existing local-experiment
approval does not answer that question. A JSON file cannot stand in for the
actual response. Technical review acceptance does not grant execution authority.
