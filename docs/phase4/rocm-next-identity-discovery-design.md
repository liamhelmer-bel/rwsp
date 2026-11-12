# Next offline discovery: embedded Go build metadata

Design-only successor to accepted passive seal
`32ab155788c84c5d8fd190af16a253165e1cbb71`; Bead
`rwsp-8mu.5.4.4.3.2.5`. No implementation, protocol, target read or execution
occurs in this phase. All 43 existing frozen protocols and accepted source stay
unchanged. Main's later source-union integration is separate from this base.

The smallest useful next experiment is **one passive extraction of a narrow
subset of embedded Go build metadata from the same two known binary paths**.
It can identify candidate source/dependency revisions for B1/B3/B4 contract
review, or record missing/unsupported metadata honestly. It does not need engine
execution, source-store access or a new engine supervisor. Actual design GO
would permit only a fresh implementation candidate; code/protocol GO and a new
frozen sole attempt are still required before opening either target.

## Existing evidence and local feasibility

The accepted sole passive attempt observed:

| Historical target | Bytes | SHA256 |
| --- | ---: | --- |
| `/opt/podman5/bin/podman` | 46220176 | `89825bd632546a9b70a7fdaed4ca929c5cfe405616ea1a0e8e0e1df491127b9c` |
| `/opt/podman5/bin/crun` | 4032416 | `470318b2163fef4e93a09feb28da0157fba05144d444a08d71d6ba268739990c` |

These are historical byte identities, not current identity, version, provenance,
ABI or engine capability. The accepted report/manifest and actual evidence GO
are authoritative. No selected binary was read, statted, resolved or executed
for this design. No config, store, archive, namespace, service, model, GPU or
network action occurred.

Only ordinary installed parser documentation/source was inspected in addition
to repository context: `/usr/bin/go env GOROOT` returned `/usr/lib/go-1.22`;
`go doc debug/buildinfo`, `go doc runtime/debug.BuildInfo` and
`go doc runtime/debug.BuildSetting` describe passive embedded metadata access.
The initial two bounded source reads were
`/usr/lib/go-1.22/src/debug/buildinfo/buildinfo.go` (first300 lines) and
`/usr/lib/go-1.22/src/runtime/debug/mod.go` (first310 lines).
A focused local reference search then located linker framing constants at
`/usr/lib/go-1.22/src/cmd/go/internal/modload/build.go:30` (lines20–35 read).
The [input pins](rocm-next-identity-design-inputs.json) identify these local
source files as design references, not selected-engine provenance. No downloads
or target arguments were supplied to Go. A future experiment invokes neither Go
nor a compiler; these sources justify a small Python-stdlib parser.

The Go reader documents a 32-byte header beginning with14-byte
`ff 20 47 6f 20 62 75 69 6c 64 69 6e 66 3a`, followed by pointer-size and flags.
Flag bit1 denotes two inline unsigned-varint-length-prefixed strings (toolchain,
framed module information), rather than address-based strings. The ELF reader
prefers `.go.buildinfo`, with a writable-segment fallback. This proposal supports
only the explicit section and modern inline encoding; it does not copy that
fallback or the general multi-format Go reader. Unsupported forms give a scoped
negative, not a claim that no metadata exists anywhere in the file. No assumption
is made that crun is Go or that either target has this section.

`rwsp/rocm_context_elf.py` already demonstrates bounded ELF64 little-endian
header/program-table/range handling. Its `inspect_elf` inspects unrelated dynamic
libraries and returns dependency strings, so do not call it on these targets.
Reuse its structural bounds/check patterns where applicable, and the accepted
passive identity ancestry/metadata/source-admission/Clients mechanisms. Keep the
147 accepted source files unchanged: add small new pure parsing and fixed worker
modules rather than change consumed source or generalize old public interfaces.
No new dependency, executable introspector or generic discovery framework.

## Exact future target and snapshot interface

Proposed new attempt identity: `20261112-rocm-image-go-buildinfo-v1`.
Proposed isolated execution root:
`/home/openclaw/repos/rwsp-phase4-rocm-image-go-buildinfo-v1`.
Proposed output directory under it:
`runs/rocm-image-go-buildinfo-20261112-rocm-image-go-buildinfo-v1`.
These are proposed paths, not verified existing paths or created artifacts.
The entire target allowlist is the two absolute paths in the table, in order.
No PATH lookup, glob, directory listing, readlink, xattr/capability read, alternate
binary, config/helper/store/package-database search or engine invocation.

A zero-argument fixed controller admits one nonforking trusted Python worker.
Use the accepted pinned CPU Python with isolated/no-bytecode/no-site bootstrap,
clean source manifest, literal ROOT/import/worker vectors and inherited fixed
UID1001/GID1004/groups1002,1004,1005; enumerate the exact bootstrap and interpreter
pins in code review before freeze. No sudo/systemd/helper subprocess. Controller
uses the existing bounded Clients capture/identity/EOF/owned-descendant cleanup,
without altering its legacy contract. No public path/command/budget/runner/env
injection. Source/bootstrap/receipt I/O is separately counted and bounded from
target-adapter I/O, as in the accepted passive design.

Open `/` then `opt`, `podman5`, `bin` descriptor-relatively with
O_RDONLY/O_DIRECTORY/O_NOFOLLOW/O_CLOEXEC, retain ancestors. Final literal file
uses O_RDONLY/O_NOFOLLOW/O_NONBLOCK/O_CLOEXEC; fstat must show regular before
payload read. Every directory/file owner must be root or UID1001; no group/other
write bits. Exact metadata is observation, not invented expected owner/mode.
Reuse the accepted pre/post metadata tuple and name-to-open-descriptor checks:
type/dev/ino/uid/gid/mode/nlink/size/mtime_ns/ctime_ns, unchanged ancestors and
nofollow child-name binding. No symlink resolution or fallback after refusal.

Require each pre-read size to equal its historical size above. Stream once, at
most64KiB/read, hashing and collecting a **transient in-memory snapshot** on the
same FD. This is a deliberate new difference from the old no-payload-retention
worker: at most46,220,176 snapshot bytes live at once; no snapshot persists,
becomes a file, enters stdout or crosses the worker boundary. Use a bytearray
and memoryview to avoid whole-snapshot copies; discard each before next target.
Keep payload/output buffers separate; never include a payload in exceptions.
Consume exactly the fixed size and one one-byte EOF sentinel, with deadline
checks before/after every open/stat/read. Accepted snapshot SHA256 must equal
the historical digest. Parse only that same hashed buffer after all current
stability checks pass; never reopen/reread the target for parsing. Hash mismatch
or unstable metadata refuses the entire attempt, without an accepted new digest
or metadata rows. Snapshot/hash binding is observational, not writer immunity or
an atomic snapshot claim; atime may change.

Target caps:6 opens,32 stats;50,252,592 successful payload bytes total, plus two
one-byte EOF requests (a returned sentinel byte refuses). The exact six-open
and stat-count boundary includes closure/name checks and must be fixed in code.
All descriptors close on every exit. Controller10s main plus5s cleanup; worker
shares a shrink-only remaining main deadline. Proposed worker RLIMIT_AS512MiB,
RLIMIT_CPU5s, RLIMIT_FSIZE1MiB, RLIMIT_NOFILE32; controller captures stdout and
stderr64KiB each and aggregate128KiB, metadata receipts256KiB total. External
source admission45s, launch/cleanup20s and postcheck30s remain separate bounded
scopes, not a total-host15s guarantee. Pin/verify actual enforcement and any
bootstrap exclusions in code/protocol review. Deadline checks cannot preempt
hostile kernel I/O. Missing/partial CPU accounting remains null.

## Pure parser contract and supported negative results

Proposed pure interface: `parse_go_buildinfo(snapshot: memoryview, role: enum)`
returns a bounded fixed-schema value; it imports no os/subprocess/engine/network
module and has no callable or path input. Role is only0/1, never an arbitrary
name. The worker alone handles real FD access. No filesystem extraction, loader,
`strings`, `readelf`, `go version -m`, binary execution or address dereferencing.

Support only ELF64/little-endian/version1/x86-64 with64-byte header,
64-byte section entries and ordinary non-extended section counts. Validate all
integer offset+length ranges against snapshot length before slicing; reject
wrap/overlap/ambiguous tables, extended numbering or a NOBITS build-info section.
At most4096 sections,256KiB section-header bytes,256KiB section-name bytes,
128 bytes per section name. Names are interpreted only to find one literal
`.go.buildinfo`; never returned or logged. No table/section absence is a license
to scan arbitrary bytes or writable segments. One build-info section at most1MiB;
require its exact header magic at section offset0, file alignment16, pointer-size8
and flags exactly2. Other flags/pointer encodings yield unsupported encoding.

Decode each unsigned varint with at most10 bytes, reject overflow/noncanonical
encoding/truncation and lengths outside the remaining section. Toolchain string
at most128 bytes; module string at most512KiB. Validate module framing exactly
against the local Go linker constants before parsing:16-byte prefix
`3077af0c9274080241e1c107e6d618e6` and16-byte suffix
`f932433186182072008242104116d8f2` (hex). No loose framing strip. Module text must be valid
UTF-8 with LF-terminated lines, no NUL, at most4096 lines and4096 bytes/line.
Do not retain/display the source text. Keep quoted/complex settings unsupported;
never implement Go evaluation/unquoting or a general language parser.

Recognize `path`, `mod`, `dep`, `=>` and `build` records structurally. Require
unique main/path and selected settings/module roles; reject duplicate/conflicting
selected fields and orphan/multiple replacements. A selected replaced module
is marked replaced with version/checksum null, never attributed to its original
version. Unselected paths/settings and replacement payloads are not emitted,
hashed individually, encoded or used as host locations; retain only aggregate
counts. Unsupported record/quoting/framing yields a scoped negative, not partial
trusted values. No full BuildInfo.String dump.

Output is one fixed row per target: role, byte-identity-matched flag, parser
status, selected embedded fields, missing-field enums and numeric accounting.
Statuses distinguish `metadata_present`, `section_absent`, `unsupported_elf`,
`unsupported_encoding`, `unsupported_records`, `malformed`, `parser_cap`.
Absent sections do not assert 'stripped' or 'not Go'. An incomplete I/O/hash/
stability/admission/cleanup attempt is separate from a completed scoped parser
negative. If both snapshots are valid but crun lacks supported metadata, preserve
that negative and any accepted podman row; do not turn it into an overall failure
or infer a runtime version. All accepted rows require both snapshots' admission
and cleanup to pass. No incomplete selected string is published.

The fixed proposed public-module role allowlist is:
`github.com/containers/podman/v5`, `github.com/containers/storage`,
`github.com/containers/common`, `github.com/containers/buildah`,
`github.com/opencontainers/runtime-spec`. These are **selection literals**, not
claims about either binary's contents. Emit enum roles rather than path strings.
Main package path is never output. For selected unreplaced modules emit version
only if it fully matches ASCII
`v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:(?:-?(?:rc|beta)[0-9]{1,6})|(?:-(?:0\.)?[0-9]{14}-[0-9a-f]{12}))?(?:\+incompatible)?`;
this bounded selected subset need not accept every legitimate Go version. `(devel)` is an enum with version null. Emit only strict
`h1:` SHA256-base64 module checksums, not arbitrary sum text. Checksum grammar is `h1:` followed by43 base64 alphabet characters and
one `=`; decoded length must be32 bytes and canonical re-encoding equal.
Toolchain grammar is `go[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?(?:(?:rc|beta)[0-9]{1,3})?`.
Freeze these exact patterns in code review; an unfamiliar version stays null with
`unsupported_value`, never normalized into a fabricated release.

Allowlisted settings: GOOS only `linux`, GOARCH only `amd64`, vcs only `git`,
vcs.revision exactly40/64 lowercase hex, vcs.modified exactly boolean text.
Toolchain only numeric `go` release/rc/beta grammar. Other values become null
and an enum. Never emit build flags, local replacements, paths, CGO environment,
vcs.time, unknown keys or raw errors. A VCS revision may be recorded even if
modified=true, but then is expressly insufficient to identify exact source.
Output at most16KiB per row/32KiB worker report; each selected string at most128
bytes. Embedded statements are observed metadata claims from hashed bytes, not
verified release/provenance or proof of flag/config/store behavior. A forged
embedded string remains possible even when all parsing checks pass.

## Why this slice, fallback and subsequent gates

Known paths and historical hashes make the input set concrete. A module version
or VCS revision can narrow exactly which matching local source/docs to review
for helper selection, config schema, namespace reuse and read-lock transitions.
This is useful partial provenance discovery for B1/B3/B4; it closes none of them.
B2 still needs an exact root-manager delegated NNP=false contract (preparation's
NNP=true/TasksMax1 is unsuitable). B5's historical8d75 base reference remains
unclassified with config/diffIDs unknown; the CPU image is not its substitute.
B6–B10 remain later. No engine operation is broadened by metadata acceptance.

Compared with requiring an operator to supply a matching source package first,
this bounded passive slice can cheaply identify candidate revisions without
inventing helper/config locations. If absent, unsupported, devel, modified,
contradictory or otherwise insufficient, report that limit and stop. Do not
expand to pointer decoding, DWARF, strings scanning, another binary, distro
manual attribution, engine help/version/info/inspect or store access in the same
attempt. The fallback is controller-level identification of an already-held
matching offline source/provenance artifact with exact literal paths and pins;
its existence is unknown here. Actual authentication/build provenance may still
need that input even after successful metadata extraction. No human choice is
needed to prepare this narrow implementation; a scope/source-acquisition choice
is needed only if the bounded evidence cannot support the next contract.

Before any target/ancestor I/O: actual independent code/synthetic-test GO, then
commit a new immutable protocol/planned Experiment with exact source/interpreter/
parser-reference/review hashes, literal commands/caps/schema and fixed attempt
identity. An external clean execution-HEAD admission must verify those pins;
consume one exclusive latch, run once, retain first refusal plus subsequent/
target-close/process-cleanup failures and partial/null accounting, then immediate
source/protocol/review postcheck. No retries or automatic next stage. Source-map
binding is acyclic: freeze blobs first, record containing clean HEAD externally.
Never edit a consumed protocol or trust exit0 alone; evidence review is separate.

Required synthetic tests before code GO: minimal supported metadata; both absent
and valid-but-unsupported encodings; exact digest/same-buffer capture; boundaries
and integer/varint/section/string/line limits; duplicate selected fields and
replacements; malformed framing/UTF-8/quoting; every private-field redaction;
source/hash/stability/EOF/deadline refusals; close failure preserving first error;
partial row rejection and two-target scoped negative; capture/cleanup/postcheck
failure. Use synthetic snapshots only, never installed binaries for testing.
Pure-parser tests must enforce no I/O. This design runs no implementation tests.

Track only manifests, fixed sanitized conclusions and typed evidence. Raw target
bytes/strings, private omission/account/store/image names, their encodings/hashes,
exception payloads, credentials and raw model thinking never enter tracked or
user-facing output. No paid/cloud/internet/model/GPU action, scientific pass,
ABI/runtime readiness or rental readiness follows from design approval.
