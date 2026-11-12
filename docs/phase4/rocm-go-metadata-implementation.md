# Bounded embedded Go metadata implementation candidate

This is code and synthetic-test work under the accepted conditional design,
not a protocol freeze or permission to access either selected path or its ancestors.
The fixed entry is zero-argument `rwsp.rocm_go_metadata.main`; the proposed root
and attempt retain the accepted design's distinct future paths. The interpreter
is the historical pinned CPython3.11.15 literal; synthetic tests use the pinned
phase3 CPU environment. Exact interpreter/source/review pins and independent
credential admission remain mandatory before any future sole attempt. This code
has no new protocol, launch receipt or target fixture. Existing156source files
and43protocol blobs from accepted main4edd69c are unchanged.

`rocm_go_buildinfo` and `rocm_go_records` import only struct/re/base64 and each
other. Input is a one-dimensional byte memoryview and role0/1. ELF support is
only ELF64LE/version1/x86-64, ordinary numbering,64-byte header/section entries,
and a unique explicit `.go.buildinfo`. Program-table ranges are checked but
program bytes are never interpreted. File-backed sections cannot overlap the
header, program/section tables or one another. NOBITS selected sections and
extended numbering refuse with a scoped negative. Names cap128bytes; section
and name-table caps4096/256KiB; build-info cap1MiB. Header magic starts exactly
at16-aligned section offset, pointer8, flags exactly2. Varints are canonical,
10-byte maximum with overflow rejection. Toolchain/module caps128bytes/512KiB;
framing constants are exact. Module text is strict UTF8, NUL-free, LF-terminated,
at most4096lines and4096bytes/line. No fallback scans, address dereferences,
string dumps, unknown names, local replacement values or their hashes escape.

The record grammar is literal tab-delimited: `path` has exactly1nonempty field;
`mod`/`dep` exactly2or3 fields (nonempty path; optional checksum may be empty); `=>`
exactly3 fields after tag with nonempty path and ignored possibly-empty version/checksum,
directly following one mod/dep and never another replacement. Main and path
records are singletons; selected module roles/settings are unique. Main-module
role comes from `mod`, never `path`. Replacements erase selected version/checksum
and mark replaced. Build records have a nonempty key followed by `=` and bounded
payload. Unquoted unselected keys are counted and skipped without inspecting
value, including quoted ldflags/tags and raw tab inside their quoted payloads.
Exact quoted selected key spellings (double quote or backtick, no escape decoding)
produce field-only unsupported_value; other quoted keys are counted, never
unquoted or emitted. Selected quoted/unsupported values are null with the field
reason; malformed record grammar clears all selected values. Regexes in
`rocm_go_records.py` freeze the design's exact bounded version/toolchain/revision
and canonical h1 checksum subset. Common unfamiliar legitimate variants stay null.
A modified VCS revision is still an embedded claim, insufficient for exact source.

The fixed row has role, byte_identity_matched, parser_status, toolchain,
settings, five enum module rows, counts, and the constant provenance warning.
Each scalar selected field is `{value,reason}`; reasons are missing,
unsupported_value, devel, replaced or null. No arbitrary fields are admitted.
Statuses are metadata_present, section_absent, unsupported_elf,
unsupported_encoding, unsupported_records, malformed and parser_cap. These
are completed parser negatives, distinct from incomplete I/O/hash/source/cleanup.
The fixed selected arrays/128byte strings keep each row below16KiB; the worker
explicitly checks each row cap16KiB and the entire canonical report cap32KiB. Claims are forgeable metadata, not
authenticated provenance or engine/runtime compatibility.

The new private target adapter inherits accepted nofollow ancestry/ownership,
metadata/name-binding,6-open/32-stat limits and close-all logic. A successful
synthetic trace uses6opens24stats. Only fixed names are opened; exact historical
size/hash pins are enforced. Each target snapshot is one exact-size bytearray,
filled in at most64KiB pieces and hashed through views of that same buffer. No
whole-snapshot copy, persistence or worker-boundary transfer occurs. It is parsed
only after EOF and stability checks, then discarded before the next target.
Maximum successful payload50,252,592bytes plus2one-byte EOF requests. Every
admission/hash/stability/cleanup refusal removes all accepted rows. First refusal
and subsequent close failures remain separate. Atime can change; no atomic
snapshot or writer immunity is claimed.

Controller/worker bootstrap uses `-I -B -S`, literal import/root/worker vectors,
RLIMIT_AS512MiB, CPU15s/5s(controller/worker), FSIZE1MiB, CORE0, NOFILE32,
umask077; limits begin after initial stdlib imports. Main10s+cleanup5s is separate
from external45s source admission/20s launch-cleanup/30s postcheck. Exact inherited
UID1001/GID1004/groups[1002,1004,1005] must be independently admitted or refuse;
no identity/account/group migration. The accepted Clients ownership/EOF/PID-start/
reap/cleanup mechanism is reused. A small subclass changes only capture, bounding
each stream64KiB and aggregate128KiB, discarding a cap sentinel. Payload/stderr
text and stderr digests never enter receipts. Publication caps256KiB aggregate.
A worker report requires matching admission/PID/start, canonical strict schema,
expected exit, EOF and owned absence. Controller report acceptance also requires
final cleanup and immediate future external source/protocol/review postcheck;
an intermediate report alone is never execution GO. Partial CPU stays null.

The new experiment-specific contract/admission/bootstrap paths are intentionally
separate from consumed modules. Safe pure controller validation/accounting/
cleanup functions are reused directly, and the target inherits accepted methods.
Source admission retains c-first provenance helper calls. Experiment-specific
admission and publisher routines duplicate accepted patterns rather than mutate
old globals or change public contracts. The quality scan's nonzero findings and
individual author dispositions are recorded in `rocm-go-metadata-quality.json`;
they require actual independent assessment, not a blanket quality PASS.

No selected binary/ancestor was opened, statted, resolved or executed by this
implementation workflow. No runtime/protocol/service/store/config/Go/compiler/
model/GPU action or paid resource occurred. Synthetic tests do not prove either
historical target currently contains supported metadata. No B1–B10, scientific,
phase, sandbox or rental-readiness gate is closed by this implementation.


The first actual Claude CODE GO for dd192d7 is preserved separately. Root then
identified a valid-format gap: runtime/debug BuildInfo.String emits a trailing
tab even for an empty Sum. A bounded reference-only read of installed pinned
`/usr/lib/go-1.22/src/runtime/debug/mod.go:100–190` confirmed this behavior (no Go
invocation or target/ancestor access). The corrected grammar accepts empty
optional checksums as missing, and ignores empty replacement version/checksum;
selected empty versions are field-only unsupported_value. The code also adopts
the review's LF-only splitting and explicit row-cap suggestions. Record ordering
remains structural rather than requiring path first: output is order-independent
except immediate replacements, and the accepted design imposes no path-first
requirement. A fresh actual complete source/test/conditions review is required.
