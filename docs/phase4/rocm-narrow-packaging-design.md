# Narrow, omission-limited ROCm packaging proposal

Design candidate only, 2026-11-12; Bead `rwsp-8mu.5.4.4.5`.
Source baseline: `7e383f8b8cb5f44717e32bcaeb3b8a9dc6331386`.
No implementation, protocol, runtime traversal or execution is authorized by this document.
The diagnostic evidence final seal is
`88c4c5e607ffc34dfcb5818c5cc8c896a74f3749`, retaining initial GO at
`98b60732cc18490399e924788f0ccdde4c0597e2` and scoped targeted GO at
`73e1713a8ac320014389197c67f27155cdd5f592`. These accept the negative evidence
within its recorded incomplete-coverage limits; they do not authorize packaging
execution or establish the original failure's causal path.
Actual Claude design review of `f943588916a8c3cb148f2493e31d1bc838a6a6df`
returned GO_WITH_CONDITIONS. The second review binds exactly to
`2c51178916678c3784ced2857687adc6ad2a1dbc` and permits a fresh implementation
agent under existing user-local authorization subject to the binding criteria
below. It is not a protocol/runtime GO or a rereview of this final seal text.

## Evidence and limits

The one existing diagnostic report is 2135 bytes, raw SHA256
`235b17bb01511e864ea19753c4dbbc018b3e94115067ece06db3a9ee0402f59e`.
Its private location is the fixed diagnostic attempt's `runs/rocm-input-diagnostic-20261112-local-rocm-input-diagnostic-v1/report.json`.
Controller execution and cleanup observations remain the responsibility of the separate evidence audit.
The parent-supplied diagnostic summary is incomplete coverage after 78,366 entries:
one name-policy refusal, one unsafe-directory refusal and one coverage gap.
The existing report identifies a `.pem`-suffix regular file under `cpython`
(mode 0644, UID 1001, GID 1004, size 272441) and a pruned directory under
`rocm` (mode 0775, UID/GID 0). The directory's contents are unknown.
Neither file contents nor whether these inputs are necessary is established.
This does not identify the original preparation-v1 failing path.

Names, including encoded names, stay private and are absent from this proposal.
Digests provide exact selectors, not a promise of anonymity against guessing.
Only bounded existing-report parsing and source inspection informed this design.
No new installed-runtime reads, stat, readlink, traversal or payload reads occurred.

## Choice and alternatives

Prefer an explicit, fixed two-selector omission experiment: omit the observed file
and the entire observed directory subtree. Preserve the existing included-input
name, ownership, mode, nofollow and budget policy. This avoids a host permission
change and avoids opening a secret-like payload merely to classify it. It may
produce an unusable context; that is a valid negative result, not a reason to
silently broaden the selection.

The simplest alternative is to stop with the accepted negative result and retain
no context. It is viable if runtime packaging has no immediate value. Packaging
an explicitly reviewed minimal runtime allowlist might eventually remove more
unneeded inputs, but needs independent dependency evidence and a larger design;
it is not presently simpler. Copying then deleting would read forbidden content
and is rejected. Chmod/chown modifies shared runtime state, while permitting all
`.pem` files weakens admission without evidence; neither is selected. Reinstalling
or rebuilding a clean runtime changes provenance and requires a separate proposal.

## Fixed selector contract

Define selector version 1 as SHA256 of the byte concatenation:

`ASCII("rwsp-rocm-omit-v1") || NUL || u32be(len(root)) || root || u32be(len(path)) || path`

`root` is the exact ASCII selected-root label. Resolve a report label to an
absolute source root only through a fixed constant label-to-root table built
from `_ROOTS`; never treat a label as an absolute path. Unknown labels, path-form
labels, unmapped roots, or nonabsolute/nonnormalized mapped roots fail with a
fixed error. `path` is the exact filesystem-byte
root-relative path recovered privately from the pinned report, with slash
separators and no normalization, lossy decoding, replacement or case folding.
Reject malformed base64, noncanonical components, unsupported byte encoding,
unknown root labels, duplicate selectors or unexpected report schema.
The implementation must preserve bytes via `os.fsencode`/`os.fsdecode` round trips;
ordinary UTF-8 conversion must not replace undecodable bytes.

| Root | Action | Selector SHA256 |
|---|---|---|
| cpython | omit exactly one regular file | `274618a06b90791d8192f28560641faadaa749e951bdc16049f99100376628f7` |
| rocm | prune exactly one directory and every descendant | `3b2bbe1a5c466e86197dde5e3328281cb05b507be3298538dbdc5ed59e3743f3` |

A future frozen protocol must bind this exact report's bytes/hash, selector
version/table, accepted evidence seal, full reviewed source map, selected roots,
full recorded stat tuples and a new unique attempt identity. The report remains
private. Its exact absolute path, 2135-byte size, SHA256 and both selectors are
module constants. There is no CLI/environment/keyword-argument omission override;
`prepare_runtime_context(attempt_id)` and `verify_context(attempt_id)` keep their
existing signatures. Open every report-path directory component nofollow with
existing safe-directory checks, then open the report nofollow and require a
regular file owned by UID 1001 / GID 1004, permission mode 0600 and link count 1.
These are future admission requirements, not newly observed report metadata.
Require pre-read size 2135, read at most 2135 bytes once, verify EOF and unchanged
full identity, and hash/parse those exact bytes. A read cap of 2135 is not a
permission to accept a shorter report. Require strict schema and parsing errors
to use fixed strings; never publish `str(exc)`, filenames, report contents or
parser fragments. Carry immutable decoded selectors through the attempt; no
report content or decoded name may enter tracebacks, logs or tracked files.

Each selected object must occur exactly once in each source inventory pass and
match the pinned recorded stat tuple, including object type. The report's nine
fields are `[dev, ino, full_mode, uid, gid, size, nlink, mtime_ns, ctime_ns]`.
`fs.identity` is eight differently ordered fields:
`[dev, ino, size, mtime_ns, ctime_ns, uid, S_IMODE(full_mode), nlink]`.
Map explicitly; never compare these arrays directly. Also check GID and
`S_IFMT(full_mode)` separately, and compare all nine recorded fields using the
same mapping on every source pass. Missing/changed
selectors, a newly rejected input, encoding ambiguity, duplicate match, inaccessible
parent or budget exhaustion stops the attempt. The observed root-owned writable
directory is *not* admitted for traversal: only its parent's bounded enumeration
and nofollow stat identify the exact object; never open it or inspect descendants.
The file is likewise stat-only and never opened. Count each observed omitted
object against entry limits with **zero payload
bytes** charged to the 32 GiB included-source-byte budget. Thus the omitted
file's recorded size 272441 is metadata, not copied/hash-read bytes and not
charged to that total. Record this accounting choice in the manifest. Do not
invent a descendant count or byte total.
Inherited diagnostic coverage remains explicitly incomplete.

## One admission boundary, every path

Use one immutable selection object for both inclusion checks and omission
accounting. The walk order is parent bounded listing, exact lexical selector
recognition, nofollow stat of that one observed object, recorded metadata/type
comparison, and omission accounting/prune. This happens before `relative()`,
`Budget.entry()`'s old name check, `_directory()` or a directory-descending
`os.open`. A dedicated omission entry-accounting path preserves the count cap
without passing the excluded name through ordinary included-name admission.
Recognize only the exact fixed selectors before the old name-policy and
directory-mode checks at those two objects. For every other input, execute
the unchanged checks. A directory descendant is excluded by component-prefix
comparison against the privately decoded anchor, never by enumerating its tree
or by string-prefix matching unrelated siblings. An unreviewed refusal never
becomes another omission.

The implementation review must trace all of these seams:

| Existing seam | Required behavior |
|---|---|
| `fs.inventory`, `_walk`, `Budget.entry` | Match and stat the exact anchors, account the omissions, prune before opening the directory; preserve included-input policy and caps. |
| `_copy_context`, `copy_tree`, `copy_file`, `regular_fd` | Copy only sealed included inventory entries; reject an omitted anchor/descendant before any payload open, including direct helper calls. No caller-supplied inventory can bypass the selection check. |
| `_pins`, `_interpreter`, `_cross_aliases`, `_lock_pins` | Required interpreter/host-seal/lock/alias pins remain required. Check source and resolved paths before reads; any required pin intersecting an omission fails rather than dropping a pin. Fixed nonruntime lock/seal inputs retain their existing admission. |
| `resolve_link`, `validate_links`, resolver `_selected` | Check every component and every expanded symlink target, including fixed cross-root aliases. A link into an omitted anchor/subtree raises a distinct fatal `OmittedInputError` that does **not** subclass `ValueError`, never the existing missing-inventory `ValueError`. `_selected` must not catch this type, and `_dependency` must not continue search after it. No dangling link or external fallback is permitted. The top-level failure receipt records its fixed fatal category, with no traceback or exception text. |
| Resolver `_dependency`, `_inspect`, `_system`, `verify_external`, `_stage_external` | Check logical and canonical candidates before stat/open/readlink/ELF reads and after every permitted resolution step. An explicit search candidate blocked by omission is fatal; do not substitute a later system library. External aliases cannot reintroduce a selected-root omission. Fixed external directories and nofollow policy remain unchanged. |
| `_verify_sources` | Every final source rewalk uses the identical selection and verifies the same two omission records and stat tuples; never compare filtered initial inventory against an unfiltered final walk. |
| `_context_records`, `fs.verify_tree`, `verify_context` | Destination verification is deliberately **unfiltered**, with exact expected names and full rehashing: unexpected output must fail, not disappear behind the source omission filter. Independently reject any output path mapped to omitted root coordinates, including generated aliases/syslibs. Validate the fixed omission contract and manifest schema at re-verification. |

Before omission checks, normalize lexical dot components and expand only the
two fixed root aliases (`/opt/rocm` to `/opt/rocm-7.2.4`, and `_HOME_ALIAS` to
`_PYTHON`), plus the existing fixed `_SYSTEM_ALIASES` for system directories.
Recheck each expansion and all six pinned interpreter alias mappings against the
same selection object; literal-root-prefix matching alone is insufficient.
No OS `realpath`, guessed prefix, or dynamic alias discovery is allowed. Known
literal selected roots and fixed system directories are the only candidate
namespaces. An alias transition requiring any other mapping fails with a fixed
unsupported-alias error rather than being treated as an absent candidate or
search fallback. This is fail-closed handling of unresolved alias identity, not
a claim to detect every unknown host alias without inspecting the host.
Paths outside known selected roots do not gain exemption. Path equality does
not establish content independence:
included hard-link aliases to the omitted file's recorded device/inode must fail
before payload reads. Physical aliases into the pruned subtree cannot be fully
identified without inspecting that subtree; do not claim inode/content-level
exclusion of unknown descendants. The guarantee is exclusion of the selected
namespace subtree and known file identity, plus descriptor nofollow boundaries.
Stat identities are not an atomic snapshot; retain all existing before/after
identity checks and report that limitation. If an omission overlaps any required
source, dependency, alias or synthetic output, fail; do not suppress dependency
errors or change loader search to make the context pass.

## Manifest, tests and gates

A new versioned manifest must state `omission-limited` scope, both root labels,
selector digests/actions, stat-only metadata identities, report hash/size, source
and protocol pins, observed omitted count 2, unknown descendant count/bytes, and
incomplete diagnostic coverage. Do not record names, encoded names, guessed
content hashes, zero-filled missing measurements or an assertion of full coverage.
Completion may mean only successful production of this explicit limited context;
image ID stays null and build execution remains false. Only resolution paths
that touch an omitted anchor/subtree/known identity are
new fatal omission failures. Ordinary unresolved dependency rows preserve the
existing completion behavior and blocked build-plan gate; no unrelated closure
strictness is added. Unsupported alias transitions above remain fatal identity
failures, never a license for fallback. Existing base ABI and dynamic-loading
uncertainty remain separate blocked gates.

Future implementation tests use synthetic fixtures only: exact file and subtree
pruning with traps on forbidden open/scandir; unchanged sibling/name-policy
refusals; changed/missing/duplicate selectors and metadata; round-trip byte paths;
source mutation and final-rewalk omission accounting; direct helper bypasses;
symlink chains, cross-root aliases, hard links and dependency fallback attempts;
required-pin conflicts; tampered omission manifests; and output reintroduction
that unfiltered verification rejects. Verify bounded report handling and redaction
on every failure path. Add five explicit synthetic regressions: omission survives
`_selected`'s ordinary missing-target catch as a fatal distinct exception; RUNPATH
through `/opt/rocm` hits the same selector; omitted-file link count 2 fails the
pinned count-1 identity; nine-report-field/eight-identity-field mapping includes
separate GID/type checks; directory-as-file and file-as-directory selector swaps
both fail. Also assert unchanged public API signatures and rejection of any
omission override. Add unknown-label and path-form-label tests and reject
invalid mapped-root normalization. Tests use invented fixture names only: no
observed diagnostic name, encoded path or full report row is added to source,
logs, tracked files or review output. Existing coincidental fixture content does
not establish harmlessness or justify further disclosure. Synthetic fixture
success cannot establish actual runtime
or GPU/ABI validity.

Order: use the accepted diagnostic negative-evidence seal; carry every binding
criterion of the exact-source conditional design review into implementation
in a fresh agent/worktree under
a new Bead; actual Claude code review with tests; freeze a distinct immutable
preparation protocol and obtain protocol review; only then consider one new local
attempt under existing authorization. Preserve 600s main/10s cleanup, 2GiB AS,
32GiB source-byte, 3GiB per-file, 100000-entry, 512-byte relative-path,
32MiB manifest and 100GiB disk-floor limits, existing controller supervision,
credential/admission checks and cleanup evidence. No retry of consumed v1.
An eventual actual offline image/runtime fixture needs its own reviewed protocol;
no full-context, image, engine, GPU, model, ABI or scientific success is implied.

## Author validation

Documentation and ontology only; no packager behavior changed. Ontology validation
passed with 274 nodes / 379 edges. The pinned project CPU interpreter ran all
576 existing tests successfully in 39.700 seconds. These tests validate the
unchanged source baseline and ontology consistency, not the proposed omission
implementation. `git diff --check` passed. Actual Claude reviewed the prior
candidate; the second review accepts the amended design conditionally as recorded
below. No source changed, so that unchanged-baseline 576-test result remains
the applicable code check. Amendment validation passed: ontology 277 nodes /
383 edges, all 10 ontology tests (0.211s), and `git diff --check`.


## Conditional review and required-pin preflight

Actual Claude's design-only GO_WITH_CONDITIONS binds exactly to
`f943588916a8c3cb148f2493e31d1bc838a6a6df`. Raw review: 182051 bytes,
SHA256 `65dc236082c50e77d1e1a706e840d319f2a236783e9c4c609acf0dbbe5bb71f3`;
wrapper wall time 136.79093974101124 seconds. All nine conditions and the five
additional synthetic cases are incorporated above. This records the review,
not a new unconditional verdict on these amendments.

With explicit parent authorization, a bounded read of the **existing** host-seal
JSON (32422 bytes, SHA256
`07eaf908ce81e159342eefb956c03f6b1d045fd4e80eb73d6f28575c0b07ba0e`)
was compared privately against the two selectors. Pure string/component-prefix
comparison used both fixed root aliases, exact byte-path selectors and all 154
host-pin paths. It also checked the two lock-file paths at both source-worktree
bases used by `_pins` (four lexical paths). Result: **0 host-pin matches and 0
lock-path matches**. Only these aggregate counts were emitted. No pinned runtime
file or lock-file payload was read, no runtime metadata or symlink was inspected,
and no directory was walked. Both existing JSON inputs matched their pinned
hashes. This preflight removes the immediate required-pin conflict, but does not
prove future dependency closure, usability, dynamic loading or GPU/ABI validity.
Before a future protocol freeze, repeat this pure-data check against the exact
final worktree/source constants and keep its aggregate evidence. Any match stops
the omission design before code execution; do not drop a required pin.


## Final design handoff seal

The second actual Claude verdict is **GO_WITH_CONDITIONS, design only**, bound to
exact `2c51178916678c3784ced2857687adc6ad2a1dbc`: raw review 148930 bytes,
SHA256 `c429e489276f009073436ef706cc0f4b5e5a98ee2d95f09b4ea0b708703c0fa0`,
wrapper wall time 114.47589122498175 seconds. It verified incorporation of all
nine earlier conditions and five regressions. Its own bounded existing-record
preflight confirmed zero of 154 host pins and zero of four lock paths match;
25 host pins were under a selected root, so the counts were not an empty-domain
comparison. Its first, incorrect label-as-path scratch comparison was discarded;
the accepted check used the fixed label-to-root mapping and aggregate output.
No runtime tree was walked or payload read; no tests were rerun by that review.

All seven binding criteria are now requirements for the fresh builder and actual
code review: (1) fixed `_ROOTS` label mapping plus unknown/path-form label tests;
(2) non-`ValueError` fatal `OmittedInputError` with redacted top-level receipts;
(3) implement all nine prior conditions and five regressions, tracing every seam
including direct helpers; (4) repeat counts-only host-pin/lock preflight against
the **final** worktree `_ROOT` and constants before protocol freeze, stop on any
match without dropping pins; (5) unchanged caps/API, 600s/10s, 2GiB AS, null image
ID and false build execution, unfiltered destination verification and ordinary
unresolved-closure behavior; (6) retain the accepted diagnostic evidence source
bindings above; (7) disclose no observed names, encoded paths, report rows or
`str(exc)` through tests/logs/tracked artifacts/review output.

This final documentation seal incorporates those conditions and updated evidence
status; it does **not** claim its final wording was independently rereviewed.
Implementation is covered by existing user-local authorization and this
source-bound conditional design acceptance. Protocol freeze/review, one new
attempt admission and any runtime/image/GPU claims remain separate later gates.

The next increments are deliberately separate: first build and independently
review the narrow packager code with synthetic tests under implementation Bead
`rwsp-8mu.5.4.4.5.1`. Next design, implement and review a successor supervision
and preparation contract, including its separate frozen protocol review; the
changed source must not inherit the consumed preparation's old admission map.
Only after that freeze and admission may a sole new offline preparation attempt
run. A separate actual image fixture and its existing validation gates follow
only if preparation supplies adequate evidence. These are high-level sequencing
boundaries, not speculative executable contracts or permission to skip reviews.

Final documentation-seal validation: ontology 279 nodes / 386 edges and all 10
ontology tests pass; diff checks pass. Source remains unchanged from the already
validated baseline; no implementation or runtime work occurred in this Bead.
