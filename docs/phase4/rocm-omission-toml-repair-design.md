# TOML-safe omission admission repair design

Design only, 2026-11-12. Baseline is negative-record commit
41585e079f8336d5b7365f40729cb4cbe39c81a6, accepted CODE
4bfb2ba7191e60739caf668cf54472fbeefd863d. No source/test/protocol change,
new protocol, planned Experiment, runtime operation or attempt consumption is
part of this phase. The v2 attempt remains UNCONSUMED; consumed v1 is immutable.

The prefreeze stop is real: `rocm_prepare_provenance.admission` parses TOML then
forwards omissions unchanged into `rocm_prepare_completion.omission_contract`,
which requires two present keys whose values are None. TOML cannot encode null.
`AdmissionTests.arrange_admission` replaces the entire parser; its real TOML
assertion covers preparation only. All 654 passing CPU tests missed this boundary.
The negative record and its counts-only 154-pin/four-lock preflight remain valid;
this design does not reread the diagnostic report or host inputs.

## Fixed wire representation and boundary

Use the existing protocol `omissions` table and its exact existing key set. In
TOML only, encode exactly these two fields as strings:

```toml
[omissions]
descendant_count = "unknown"
descendant_bytes = "unknown"
```

This snippet is explanatory, not a complete protocol or an artifact to freeze.
Every other field, including omission version 1, diagnostic coverage incomplete,
fixed report SHA/2135-byte length, two observed omitted entries, zero charged
payload bytes and both ordered selectors/stat-only identities, stays unchanged.
No alternate sentinel spelling, flags, nullable compatibility mode or optional
field is accepted. Unknown is neither an absent value, a measured zero nor False.

Add one pure decoder in `rwsp/rocm_prepare_completion.py`, tentatively named
`decode_protocol_omissions(value)`. Require a dict with exactly the runtime
omission key set; explicitly require `type(value[field]) is str` and equality
to `"unknown"` for BOTH descendant fields. Copy the outer object, replace only
those two fields with None, call the unchanged `omission_contract` on that copy,
and return it. Do not mutate the parsed protocol, relax `omission_contract`,
coerce other values or accept in-memory None as wire input. The exact-key check
may share a private constant with the existing validator to avoid duplicating
schema, but cannot weaken validation or grow a public configuration surface.
The current canonical JSON constants check already distinguishes int, bool,
float and string for fixed constants; preserve it and strict integer stat checks.

At the single existing call site in `rocm_prepare_provenance.admission`, decode
`protocol['omissions']` after the existing source/review checks and return only
the decoded object as admission omissions. The protocol identity continues to
hash the original TOML bytes. Both controller and child independently run this
same admission path. No runtime consumer sees sentinel strings. Existing
`omission_contract`, completion comparison and manifest schema version 2 keep
their exact JSON/null contract; the runtime packager still reports unknown
counts and bytes as JSON null, never fabricated zero. There is no change to
report parsing, selector matching, private bindings, fixed paths/argv, APIs,
source admission, ownership/mode policy, budget or latch ordering.

## Required implementation and regression evidence

The fresh builder should change only the boundary and its tests, then refresh
source/review manifests as separately reviewed metadata. Extend the existing
AdmissionTests fixture to supply a COMPLETE real TOML document containing
preparation, source_manifest, reviews, evidence_seals and omissions including the
nested array-of-tables selectors and integer identity arrays. Use a bounded
literal test document or a small test-only stdlib writer for this known tree;
no new dependency or production serializer/framework. Assert the complete
expected parsed tree equals actual `tomllib.loads` output, not just preparation.
The real payload supplied to actual `admission` must be those same serialized
bytes. Do not patch tomllib.loads, decoder, omission_contract, admission,
source_files, review checks or other validation under test. Mock fixed file I/O
and identity/account boundaries only; use existing temporary source fixtures
for real hashing. Tests must never open actual fixed host/review/report/runtime
paths, invoke services or inventory runtime inputs.

Run actual controller entry flow with only unrelated bootstrap/host prerequisites
stubbed and a latch spy that terminates immediately on entry: valid full TOML
must reach the latch exactly once, with decoded exact-null omissions. No service,
child, real latch or artifact creation may follow. Feed each invalid document
through real parsing and actual admission/controller flow; latch must remain
uncalled. Test missing table, each missing field, extra table field, wrong
sentinel including "null", "None", uppercase/empty strings, integers including
zero, float, bool, arrays and tables, plus one-field-only conversion. Unquoted
null/None/nil and duplicate keys must fail parsing. A direct decoder test must
also reject Python None (unrepresentable wire value), and assert its input stays
unchanged. Mutate other constants, selector extra/missing keys/order/digests and
stat bool/float/string types to prove existing strict validation survives.

Carry the valid decoded admission into actual completion validation with a
synthetic schema-2 manifest, serialize to real JSON and parse it back. Assert
both descendant fields remain present and `is None`, all other omission values
and schema remain exact, and sentinel-bearing/zero/False/missing runtime fields
are rejected against admitted nulls. Preserve existing strict completion/source
HEAD binding, legacy refusal and caps tests. No model, dataset, GPU or actual
runtime access is permitted in these regressions.

## Source sealing and next gates

After implementation, regenerate the full source inventory for all 150 current
rwsp/tests files (or explicitly account for any reviewed addition), including
SHA256, size, git blob and mode; keep the 65536-byte admission caps. Do not drop
pins, normalize aliases, broaden omission policy, chmod paths or alter frozen
protocols. Source constants continue to contain fixed paths, not future seal or
protocol hashes. Fix all checked raw review paths BEFORE the candidate source
commit; actual independent code review must bind that exact commit and full
source map. Only then write the code-GO seal with reviewed source pins and actual
raw SHA/size; seal/ontology-only commits may follow with identical source bytes.
Refresh the existing accepted inventory and fixed code review receipt at their
existing paths; the later protocol pins their new hashes/sizes and all fixed raw
review identities. Retain old review evidence and consumed/frozen records.
No source-hash cycles or post-GO source/path changes are allowed. If fixed review
path handling cannot preserve old evidence, stop for a scoped design resolution.

The future protocol task remains blocked on this design and a fresh code child.
Root dispatches implementation only after accepting the actual design review;
this author does not implement it. Then root accepts independently reviewed code
and integration, repeats final fixed-worktree counts-only pin conflict preflight
as needed for the updated source, and performs a separate full serialization,
protocol review/freeze before first v2 consumption. v2 can use reviewed updated
source and protocol because its first freeze never occurred. All 42 frozen
protocols and old consumed v1 remain byte-for-byte unchanged. No protocol or
runtime GO follows from this design review.

## Binding independent-review amendments

Actual Claude review of aa19a4d26d9cb0108382b93bff572db0ff37cf21 returned
GO_WITH_CONDITIONS, design only. Its conditions bind the builder as follows:

1. The NEW supervisor code review must use a fresh non-existing raw filename
   fixed in source before its candidate commit. Concretely reserve
   `/home/openclaw/repos/rwsp-phase4-rocm-omission-toml-repair-builder/runs/reviews/rocm-omission-toml-repair-code-accepted.jsonl`
   as the successor supervisor raw-review location. Fix this sole changed
   `RAW_REVIEWS['supervisor']` constant before code review, preferably have the
   wrapper write directly there; never overwrite any earlier raw. This is the
   sole required raw-evidence path refresh; all operational paths/argv remain
   unchanged. Existing unchanged packager, diagnostic and original design
   reviews retain their prior paths/hashes as carried evidence. New repair
   design review evidence is additional tracked receipt metadata, not a
   replacement for the original design seal required by existing admission.
   If another NEW checked raw review becomes necessary, its own fresh path must
   likewise be fixed before the reviewed source candidate. No path change may
   occur after code GO. Hash every prior checked raw and verify unchanged before
   freeze; never print its contents or private names. Preserve original final
   and accepted raws, including old supervisor accepted raw, independently.
2. Existing inventory and code receipt old bytes are recoverable from named
   commit 41585e079f8336d5b7365f40729cb4cbe39c81a6 (and original acceptance
   history) before updating those tracked working-tree files. Old frozen
   protocols and their original source worktrees must never resolve against
   replacements: only the unfrozen v2 successor checkout is updated. If any
   consumed/frozen admission depends on a mutable replacement, stop rather
   than weakening it. Record old/new inventory and receipt identities in the
   repair seal; retain the previous code-GO record via named git history.
3. Exact candidate/fullsource review and path-only acyclic sealing are mandatory;
   after source GO only evidence/ontology/documentation metadata changes may
   follow, with identical reviewed source bytes.
4. Add explicit decoder non-mutation and unchanged selectors assertions; shallow
   copy is permitted. The runtime validator stays unchanged.
5. Only fixed I/O, identity/account boundaries and the latch spy are stubbed in
   the new integration regression; no critical validator/parser mocks. Preserve
   the source-union cap and full inventory requirements. Existing unrelated
   controller bootstrap prerequisites may be stubbed solely to reach admission;
   no service/runtime effects are permitted.

These are binding review conditions, not permission to implement in this phase.

Actual targeted Claude review at exact
3c21cc629e0d9801d914c6280f8aa725d42b99b3 returned GO DESIGN ONLY, closing all
five conditions. The review receipt retains actual raw identities and final
results. Its builder notes remain binding: preserve the new raw at the reserved
location until v2 admission/consumption; do not append this repair review to the
original design seal whose last status is checked; code receipt reviewed_commit
must equal the exact source candidate. No proposed regression is implemented.
The logical implementation child rwsp-8mu.5.4.4.5.2.3.1 is explicitly blocked on
this design; protocol .5.2.2 is additionally blocked on that child. Root alone
accepts/closes this design and dispatches a fresh builder. Later, after code GO,
root may authorize fast-forwarding the existing unfrozen successor protocol
checkout from the negative record; no retry, latch removal or attempt reset.
Final receipt/ontology wording is metadata and is not claimed independently
rereviewed. Source/test bytes and all 42 protocols remain unchanged.
