# Narrow, omission-limited ROCm packaging proposal

Design candidate only, 2026-11-12; Bead `rwsp-8mu.5.4.4.5`.
Source baseline: `7e383f8b8cb5f44717e32bcaeb3b8a9dc6331386`.
No implementation, protocol, runtime traversal or execution is authorized by this document.
The actual diagnostic evidence audit is pending and must be accepted before execution.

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

`root` is the exact ASCII selected-root label; `path` is the exact filesystem-byte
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
private and is a bounded nofollow regular-file input, not a caller-configurable
exclusion file. Its parent directories, ownership, link count and stable identity
are admitted under reviewed private-evidence rules; no relaxed runtime policy is
needed to read it. Copy its bytes into memory once under the cap, hash and parse
those same bytes, and carry immutable decoded selectors through the attempt.
No report content or decoded name may enter tracebacks, logs or tracked files.

Each selected object must occur exactly once in each source inventory pass and
match the pinned recorded stat tuple, including object type. Missing/changed
selectors, a newly rejected input, encoding ambiguity, duplicate match, inaccessible
parent or budget exhaustion stops the attempt. The observed root-owned writable
directory is *not* admitted for traversal: only its parent's bounded enumeration
and nofollow stat identify the exact object; never open it or inspect descendants.
The file is likewise stat-only and never opened. Count the two observed omitted
objects against entry limits; do not invent a descendant count or byte total.
Inherited diagnostic coverage remains explicitly incomplete.

## One admission boundary, every path

Use one immutable selection object for both inclusion checks and omission
accounting. Recognize only the exact fixed selectors before the old name-policy
and directory-mode checks at those two objects. For every other input, execute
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
| `resolve_link`, `validate_links`, resolver `_selected` | Check every component and every expanded symlink target, including fixed cross-root aliases. A link into an omitted anchor/subtree is a fatal missing-input condition, never a copied dangling link or external fallback. |
| Resolver `_dependency`, `_inspect`, `_system`, `verify_external`, `_stage_external` | Check logical and canonical candidates before stat/open/readlink/ELF reads and after every permitted resolution step. An explicit search candidate blocked by omission is fatal; do not substitute a later system library. External aliases cannot reintroduce a selected-root omission. Fixed external directories and nofollow policy remain unchanged. |
| `_verify_sources` | Every final source rewalk uses the identical selection and verifies the same two omission records and stat tuples; never compare filtered initial inventory against an unfiltered final walk. |
| `_context_records`, `fs.verify_tree`, `verify_context` | Destination verification is deliberately **unfiltered**, with exact expected names and full rehashing: unexpected output must fail, not disappear behind the source omission filter. Independently reject any output path mapped to omitted root coordinates, including generated aliases/syslibs. Validate the fixed omission contract and manifest schema at re-verification. |

Paths outside known selected roots do not gain exemption; unknown alias mappings
fail conservatively. Path equality does not establish content independence:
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
image ID stays null and build execution remains false. Any unresolved static
non-core dependency is a failed preparation, even though the current implementation
can retain unresolved closure rows in a completed dry proposal. Existing base ABI
and dynamic-loading uncertainty remain separate blocked gates.

Future implementation tests use synthetic fixtures only: exact file and subtree
pruning with traps on forbidden open/scandir; unchanged sibling/name-policy
refusals; changed/missing/duplicate selectors and metadata; round-trip byte paths;
source mutation and final-rewalk omission accounting; direct helper bypasses;
symlink chains, cross-root aliases, hard links and dependency fallback attempts;
required-pin conflicts; tampered omission manifests; and output reintroduction
that unfiltered verification rejects. Verify bounded report handling and redaction
on every failure path. Synthetic fixture success cannot establish actual runtime
or GPU/ABI validity.

Order: accept the pending actual diagnostic evidence audit; obtain actual Claude
design review and incorporate findings; implement in a fresh agent/worktree under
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
implementation. `git diff --check` passed. Actual independent design review is
still pending.
