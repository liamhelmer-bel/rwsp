# Inert source intake implementation

This is code acceptance work, not a released network experiment. No frozen
protocol, approval record, external release or downloaded source was created.
No candidate revision availability or repository ownership was verified.

The literal contract lives in `rwsp/rocm_source_intake_contract.py`. The controller
and worker have zero-argument entrypoints. HTTP transport chooses only one of the
two literal requests; no endpoint, revision, proxy, authorization or fallback
comes from environment variables or callers. Imports define code and constants
without probing the future ROOT, source store, selected host or network.

`rocm_source_intake_admission.py` reuses the existing full source admission,
bounded no-follow reads, exclusive owner-only writes, credential checks and
process/cgroup inspectors. Admission requires the exact future ROOT, isolated
fixed interpreter/bootstrap, full pinned source inventory, literal protocol,
actual CODE/DESIGN/PROTOCOL review pins, user-response-bound approval and trusted
external release. No experiment protocol exists in this change. Missing or stale
evidence refuses before transport. Entry in the builder worktree refuses at the
bootstrap check before target I/O. The exact attempt directory is exclusively
created once; any later attempt refuses. Failed partial artifacts stay quarantined
and are never returned as accepted artifacts.

The future launcher must create `ROOT/runs` before launching: a no-follow safe
owner/root directory with no group/world write, and no consumed attempt directory.
The intake does not create parent directories before admission. Pre-latch failures
emit one bounded canonical static JSON stderr record with stage/category and
`detail_unknown=true`; no exception text or private paths are emitted. If the
private final receipt cannot be written, the same static fallback marks
`receipt_unavailable`. The trusted external launcher must exclusively capture
stderr, exit/timeout, EOF, process identity and absence in its own bounded receipt.
No intake-owned receipt is promised when admission or parent creation fails.

The future launcher must be independent of the B2 engine launcher. Before
execution it must create the exact named service, verify its ownership/User UID
1001, Group GID 1004, supplementary groups, process identity, clean execution head,
and property values, then place the controller there. Both controller and its sole
worker must occupy that same exact cgroup. **MemoryMax 1 GiB, swap zero, one CPU
quota and TasksMax 2 apply to their combined scope.** No engine or helper belongs
there. Both processes check their own cgroup and limits; the external release also
binds the controller PID/start, unit UID/GID, source/protocol/review pins and approval
record SHA. AS limits and affinity alone are not cgroup enforcement. The fixed
bootstrap does not create or configure cgroups. Missing external launcher/property
evidence remains a fail-closed prerequisite to the future protocol/root release.

Root must match the actual explicit user approval response to the record's
reference and text SHA before writing it. The record binds the exact protocol SHA,
two URLs and canonical complete caps SHA. Approval of URLs alone is insufficient.
The record is a trusted release attestation, not independent identity authentication.

The worker holds two exclusive bounded files and streams fixed direct verified
TLS connections into them. HTTP/1 framing rejects redirects/non-200 (including
403/429), folded/duplicate/oversized headers, transfer/content-length ambiguity,
nonidentity encoding, chunk extensions/trailers, lying lengths and trailing data.
Missing content length uses EOF with one overflow sentinel. Chunked framing is
strict; unsupported legal variants can fail closed. There are no retries or
redirects. The stdlib resolver/TLS stack is borrowed, not reimplemented or claimed
to have bounded kernel I/O latency. The worker's owned process can be terminated
by the controller; time/resource bounds and confirmed descendant cleanup are hard
acceptance requirements, not a total-host/kernel-latency guarantee.
The remaining socket timeout is refreshed after connect/context setup before the
TLS handshake; ragged TLS EOFs are errors rather than silent EOF framing.

The archive inspector incrementally decodes a single gzip member, verifies its
trailer through zlib and rejects concatenation/trailing bytes. It reuses strict
tar checksum/number/path parsing. Only an optional first global PAX comment of
at most 4096 bytes, exactly matching the revision, is recognized. Remaining records
must be strict root-contained USTAR/GNU-compatible files, directories or inert
links with bounded safe targets. Sparse, long-name and other extensions, devices,
duplicates, unsafe paths, nonzero padding and trailing payloads are refused. No
archive member is extracted, imported or executed. This intentionally narrow
grammar may refuse the real archive; that is an incomplete attempt and cannot
trigger a fetch to debug, retry or silent parser widening.

Metadata JSON has pre-decoder byte/depth limits and post-decoder field/node limits,
plus strict duplicate/nonfinite rejection. Only commit/tree identifiers and static
flags leave it. SHA256 proves retained byte identity; provider association and TLS
do not authenticate the Git tree or prove the installed binary's provenance.

The 180-second main budget includes admission, both requests and validation;
individual commit/archive allocations are 30/120 seconds within it. The owned
controller has 10 further cleanup seconds. The file ledger reserves four 64-KiB
receipt/latch allocations before writing bodies, and bounds combined retained
bytes at 160 MiB. Controller/worker CPU measurements are separately labelled and
never summed across overlapping wait/process scopes. Only static errors and
selected bounded receipts are published. Existing client supervision checks EOF,
owned PID/start identity and descendant absence; cleanup uncertainty is incomplete.

Tests are offline and synthetic. They generate private JSON/gzip/tar bytes,
private files and fake socket/property records; they never fetch downloaded
source/code or probe the selected host/store/directory. The initial full pinned
CPU suite passed 777 tests in 59.603 seconds; expanded focused tests pass 26.
The immutable candidate's final full run passed 781 tests in 59.894 seconds.
The later static-failure/TLS delta passes 30 focused synthetic tests. Actual
Claude reviews ran the focused suite; the final author full-suite gate required
after the ontology addition is recorded separately in the final seal. The seal
records both actual review candidates and scope. Quality findings and
individual dispositions are in `rocm-source-intake-quality-dispositions.json`.
All pre-existing 171 source files, 45 protocols and 339 nodes/465 edges are
preserved. The additive code-review Finding brings the graph to 340 nodes/466
edges.

Actual Claude CODE GO on `7931b32` independently passed all 26 original focused
tests and accepted all 60 original quality dispositions. Its review lacked the
intake-specific manifest (generated afterward). The reviewer disclosed one
unintended `ls` of the future ROOT with output discarded, no inspection or writes;
this violated the no-directory-probe instruction. It is retained as a review
scope limitation, never authorized observation or source/provenance evidence.
No network, downloaded source/code, or selected-host/store probe was reported.

## Corrective encoding review

Root independently found a synthetic local counterexample after the initial GO
lineage: JSON containing an escaped quote followed by 50 nested lists was refused
as UTF8 (`JSON_DEPTH`) but accepted as UTF16LE (actual depth 52). Python's
`json.loads(bytes)` auto-detected UTF16/32 while the lexical depth scanner treated
the bytes as UTF8. This was a concrete parser-cap defect, recorded as a local
code-review observation, never a frozen experiment or scientific Result.

The corrective code strictly decodes UTF8 before scanning and passes that same
decoded text to `strict_json`; the decoder can no longer auto-detect another
encoding. Literal NUL and a leading UTF8 BOM are explicitly refused. UTF16LE/BE,
UTF32LE/BE, BOM variants, invalid UTF8 and the escaped-quote deep UTF8 control are
refused; a valid non-ASCII UTF8 escaped-quote/backslash control remains accepted.
The byte cap remains before decoding; depth remains before recursive parsing.
Existing node/field/deadline/AS limits are unchanged. The 31 focused synthetic
tests pass. The preserved v2 review/seal describe only their earlier source
snapshot; the corrected inventory and final code seal supersede them.

The final author pinned CPU suite passed **786 tests in 62.160 seconds**, after the
UTF8 correction and final Finding update. Final real source admission verified all
178 files (1,684,846 aggregate bytes), and the real review-pin helper accepted the
final thin seal/raw/source map with a private synthetic protocol-review fixture.
Those checks grant no runtime authority. Final metadata was authored after actual
review and was not independently re-reviewed; the reviewed code remains unchanged.
