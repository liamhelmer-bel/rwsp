# Pure image planner contract

This is the first increment conditionally permitted by actual Claude's
[design review](rocm-image-gate-design-review.json), conditions 1–4. It implements
no service, engine operation, filesystem extraction, context derivation or build.
All B1–B10 [operational gates](rocm-image-operational-gates.md) remain distinct.

## 1. No live path

`metadata_fixture_plan()` accepts no arguments and returns a fresh fixed data
structure with literal `executable: false`, `service_authorized: false`,
`protocol_freeze_authorized: false` and `image_id: null`. Unknown base config ID,
engine/config/helper hashes, final command vectors and protocol hashes stay null,
with named blockers. It must not replace unknown values with the historical
`8d75…` reference or fabricate an executable Dockerfile. A recipe shape can name
a typed unresolved FROM config-ID slot; it is data and cannot be submitted to
an engine. Both review and a later protocol leave this pure API's flag false.

The module imports no subprocess, engine, network or service module. It exposes
no CLI, environment reader, arbitrary path/root/image/recipe/budget parameter,
shell command, callable runner injection or automatic next-stage execution.
Pure validators may accept bytes/events to validate; their inputs never become
commands. Only a pure fake-state reducer is wired to fake-engine test events.
No input invokes a real process. Private constants may be patched only by tests.

## 2. Exact synthetic alias archive

Emit exactly 10,240 uncompressed bytes: two 512-byte ustar headers in this order,
then two zero end blocks, then zero padding to the 10,240-byte record boundary.
Neither symlink has data blocks. Every byte after the second header is zero.
The only name/target pairs are:

| Name | Link target |
|---|---|
| `opt/rocm` | `rocm-7.2.4` |
| `home/openclaw/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu` | `cpython-3.11.15-linux-x86_64-gnu` |

Both headers have typeflag ASCII `2`, magic `ustar\0`, version `00`, mode
ASCII `0000777\0`, uid/gid `0000000\0`, size/mtime `00000000000\0`, empty
zero-filled uname/gname, devmajor/devminor `0000000\0`, zero prefix and final
padding fields. Name and target fields are exact ASCII strings followed by zeros.
For checksum calculation the checksum field is eight ASCII spaces; store the
unsigned byte sum as six octal digits followed by NUL and space. Verify checksum
and the entire canonical representation, not just selected parsed values.

The archive changes the successor alias ownership contract explicitly to 0:0;
the accepted packager recipe remains 1001:1004 and immutable. This is a proposed
new recipe, not reinterpretation of earlier approval. No `--chown` or `--chmod`
is allowed in the successor fixture. Symlink mode is declared metadata, not a
claim that the engine can enforce Linux symlink permission bits.

Reject compressed magic, size other than 10,240, checksum/encoding variation,
ustar prefix, duplicate/extra/missing/reordered entries, absolute or traversal
names, `.wh.*`/`.wh..wh..opq`, GNU/PAX extensions, directory or regular-file
records, hardlinks, special files and any target other than its exact literal.
The six existing venv links are separate runtime entries and never tar members.
The byte constructor and independent validator need mutation tests that recompute
a valid checksum after changing a forbidden field; invalid checksum alone is
insufficient coverage. Hash these generated fixture bytes into the later source
manifest; no hash is guessed in this design document.

## 3. Separate bounded final-filesystem export parser

Do not reuse the sparse alias grammar for `podman export`. That final-filesystem
stream may legitimately contain ordinary files/directories, links, PAX xattrs and
bounded GNU long names/links. The parser performs no extraction, file creation,
loader call or content execution. It incrementally consumes at most 1 MiB chunks,
skips unprotected file bodies while checking exact lengths and padding, and hashes
only a fixed protected-file allowlist selected by the fixture schema.

Candidate private ceilings for this increment (all must be in the later freeze):

| Item | Ceiling |
|---|---|
| Entire export stream | 64 GiB including headers/padding |
| Members | 500,000 including extension records |
| Effective UTF-8 path or linkname | 4,096 bytes |
| A regular file's effective size | 64 GiB, also subject to stream ceiling |
| One extension payload | 64 KiB |
| PAX records per header / total | 64 / 1,000,000 |
| One PAX key/value record | 16 KiB including its length prefix |
| GNU longname/longlink | 4,097 bytes including terminal NUL |
| Fixed protected path set | 256 entries |
| Retained parser output | 16 MiB canonical metadata |

Interpret standard PAX overrides with explicit precedence and validated lengths;
bound local/global header lifetime and reject conflicting duplicate keys.
Treat xattrs as bounded metadata only. Reject GNU sparse type `S`, every
`GNU.sparse.*` key and unsupported sparse encoding; no holes are materialized.
Reject checksum/truncation/padding/count/length/size overflow, duplicate effective
paths, unbounded numeric encodings, unsafe path normalization and final-filesystem
whiteouts. A layer archive or compressed stream is not a final-filesystem export.
Hardlinks resolve only against bounded lexical records, never host paths; a
protected hardlink's bytes must resolve unambiguously to a streamed hashed member
or refuse. Tests include forward links, cycles and missing targets. Unsupported
legitimate export forms may refuse honestly instead of being guessed.

The builder may define narrower supported PAX fields explicitly but must document
them; silently discarding path/link/size overrides is forbidden. Validate declared
effective sizes against actually consumed bytes, cap aggregate extension bytes
inside the stream budget, and retain only required metadata. The parser must not
accumulate regular-file contents. Synthetic files generate bounded streams without
allocating the 64 GiB limit. No installed runtime or real exported image is read.

## 4. Fake-engine ownership state machine

Use synthetic events, not a real/fake executable dispatcher. Events distinguish
an exclusive consumed attempt, requested unit, verified InvocationID/cgroup,
known client identities, exact engine object IDs, inspected image/config identity,
terminal counters and independent absence proof. Never equate EOF, client exit,
an empty iidfile or a stop request with quiescence.

Partial iidfile, ambiguous launch, changed unit/object identity, a late descendant
session, a surviving pause process/conmon, a root helper the controller cannot
reap, or any object whose ownership cannot be shown must end `cleanup_incomplete`
with success false and retry false. Preserve null missing counters. Malformed or
contradictory evidence refuses. The reducer cannot authorize stopping a preexisting
unit or deleting shared/private state to fabricate absence. Include positive
tests only when every required ownership, terminal and absence event is present.
