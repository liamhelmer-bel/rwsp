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
