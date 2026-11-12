# Narrow packaging implementation candidate

Bead `rwsp-8mu.5.4.4.5.1`, 2026-11-12. This source candidate implements the
nine initial and seven amended binding conditions in
[the design](rocm-narrow-packaging-design.md). Actual Claude code review is pending;
this document is not a new review verdict, protocol or execution authorization.
The exact reviewed design source is `2c51178916678c3784ced2857687adc6ad2a1dbc`;
final clarification seal `37b11cbb5f0a4d6a789d85afcee9cafe895ae0a7` was not
independently rereviewed. Accepted incomplete diagnostic evidence and its
ancestors were merged before implementation at `b604b8c24`.

## Scope and private admission

`rocm_context_omission.load(budget)` reads only the module-constant private
report, nofollow through every parent component. The report must be a regular
UID1001/GID1004/mode0600/single-link file of exactly 2135 bytes. It reads that
many bytes once, checks EOF with one extra-byte read, checks stable full metadata
and hashes/parses the same bytes. Parse, filesystem and contract failures use
fixed errors. Selector construction preserves exact filesystem bytes. Report
labels map exclusively through `_ROOTS`; unknown/path-form labels or invalid
root mappings fail. There is no environment/CLI/policy-argument override.
The implementation agent did **not** read the actual report or any installed
runtime input. All execution here used synthetic fixtures only.

`activate` establishes one non-reentrant ContextVar scope around `_prepare`,
and another around completed-context reverification. The immutable `_Selection`
contains immutable anchors and fixed alias pairs. Scope tokens and descriptor
registrations reset in `finally` paths. Each inventory has a separately scoped
source pass with its own omission-match set; missing, duplicate or changed
anchors fail before that pass succeeds. Helper calls inside this trusted scope
cannot substitute an inventory to evade omission checks. Unknown raw descriptors
are rejected before source reads. Calls to the generic filesystem helpers outside
this scope retain their existing generic behavior; they are not preparation APIs
and cannot publish a completed context. Public APIs retain exactly one
`attempt_id` argument. No policy override reaches either API.

The manifest is version 2 and records report hash/size, selector version/digests,
actions, root labels and stat-only nine-field identities. It records two observed
omitted anchors, zero omitted payload bytes charged, unknown descendant count
and bytes as null, and incomplete diagnostic coverage. Names and encoded names
are absent. The source commit and existing input pins bind the packager; the
future successor controller must externally bind clean HEAD, its full source
map and frozen protocol, then hash the completion manifest. The future protocol
hash cannot be embedded in source before that protocol exists; no new internal
protocol getter or caller override was added. A final-worktree, counts-only
154-host-pin/four-lock-path preflight remains mandatory before protocol freeze.
No required pin may be removed if a conflict is found.

## Implementation trace

| Design seam | Implementation and synthetic evidence |
|---|---|
| `fs.inventory`, `_walk`, `Budget.entry` | `_source_names` invokes stat-pinned `prune` before ordinary path/directory admission; `omitted_entry` increments only the entry count. `source_pass` requires exact-once matches on every successful walk. Traps prohibit omitted opens; sibling refusal, changed/missing/duplicate, full metadata and byte-roundtrip tests apply. |
| `_copy_context`, `copy_tree`, `copy_file`, `regular_fd`, `hash_fd` | Source namespace guards run independently of caller inventory. Registered nofollow descriptors carry absolute coordinates; stat identity rejects an included hard link to the known omitted file before open/read. Direct copy/regular/ELF/raw-hash tests prohibit payload reads. |
| `_pins`, `_interpreter`, `_cross_aliases`, `_lock_pins` | Every required source/resolved interpreter/lock path is guarded before reading. Fixed host seal still requires 154 pins, and all six interpreter aliases remain required. Synthetic conflicts are fatal rather than skipped. |
| `resolve_link`, `validate_links`, `_selected` | Component resolution and expanded targets check the selection. Fixed root, system and interpreter aliases normalize lexically without `realpath`. Cross-root transitions re-enter inventoried selection; unknown required mappings fail fixed, and cycles are bounded. `OmittedInputError` derives from RuntimeError, not ValueError, so the ordinary missing-inventory catch cannot swallow it. |
| `_dependency`, `_inspect`, `_system`, `verify_external`, `_stage_external` | Logical candidates, expanded link targets and actual stat identity are checked before payload access. Explicit omission candidates cannot fall back to a later system directory. Ordinary unresolved dependencies still produce the existing unresolved rows and blocked build-plan gate. Tests cover RUNPATH via `/opt/rocm`, cross-root and unknown mappings, cycles and external verification. |
| `_verify_sources` | Every source rewalk automatically uses the same immutable selection, independent per-pass match accounting and all nine pinned fields. Synthetic source mutation and final-rewalk tests fail completion. |
| `_context_records`, `verify_tree`, `verify_context` | Output coordinates and expanded output links are independently checked against omitted source coordinates. Destination inventory remains unfiltered; unexpected paths cannot disappear. Reverification validates the exact versioned omission contract. Synthetic reintroduction and manifest tampering fail. |
| Fatal receipt and context cleanup | Omission failures publish only fixed categories/reasons and exit with a redacted SystemExit message, without traceback/exception text. Context tokens reset after success and failure. Existing consumed-attempt/no-retry and completion-marker rules remain. |

Five specifically requested regressions are explicit test methods: fatal omission
surviving `_selected`'s ValueError catch; `/opt/rocm` RUNPATH; count-two omitted
file versus pinned single link; explicit report9/identity8 mapping with separate
GID/full-type checks; and both file/directory selector swaps. Reader tests include
wrong UID/GID/mode/nlink, symlink parents/leaves, changed identity, length/hash/
EOF/read bounds and schema tampering. Tests use invented names exclusively.

All caps remain unchanged: 600s main, 10s cleanup, 2GiB AS, 32GiB included source
bytes, 3GiB per included file, 100000 entries, 512B relative paths, 32MiB manifest,
100GiB disk floor. No controller, credential, cleanup or frozen protocol source
was edited. Image ID remains null and build execution false. This is namespace
exclusion plus known omitted-file identity, not proof against physical aliases
into the unknown subtree or an atomic snapshot. Runtime necessity, full closure,
ABI/GPU functionality, a useful context and scientific efficacy remain untested.

## Candidate validation

The final pinned CPU unittest run passed **606 tests in 38.232s**. Ontology
validation passed with 285 nodes and 393 edges, and `git diff --check` passed.
The validation receipt records source and ignored-log hashes; this is author
validation, with independent actual Claude code review still pending.

Ripwire quality delta against integration HEAD `faa4763d6` returned exit 0,
with gating=0, 44 findings, three minor preexisting regressions and 41 new-symbol
findings (none acknowledged or suppressed). The minor changes are dependency
resolver complexity16→17, resolution-record LOC68→70 and existing test-class
LOC121→122. New non-dead-code findings are anchor-decoder complexity16, a
47-token duplication between synthetic metadata mutation fixtures and the
335-line omission test class. Other new findings are structural dead-code
flags on unittest-discovered methods and dynamically invoked constructors.
These findings remain visible for independent review. The walk contract check
reported unchanged arity4, one caller and zero incompatible callers.

An initial ontology validation rejected an unsupported `implements` predicate;
it was replaced with the valid `supports` edge and validation then passed.
Earlier intermediate tests and quality runs were superseded by the final run.
No frozen protocol was copied or modified to claim validation.

For public preparation and reverification failures, fixed trusted mappings
preserve meaningful ValueError, TimeoutError and filesystem error classes;
unknown failures become a fixed RuntimeError. Omission remains separately
fatal. Exception chaining is suppressed. Synthetic sentinel tests inspect both
the failure receipt and rendered public traceback, including context reset.

## Import fix after incomplete independent review

Root's actual Claude v1 review timed out after 300.02387520699995s with exit124
and no final verdict. Its raw output was retained by root: 586959 bytes, SHA256
`2e3c40533f17a667418cea714056c56c736ee2eb59a177223e427cfe53a63385`,
wrapper `/tmp/rwsp-narrow-packaging-code-v1-wrapper.json`. This is not review
approval. A partial focused invocation exposed the new test module's flat
fixture import: package invocation raised ModuleNotFoundError. The import now
uses `from tests import test_rocm_context as fixtures`, with test classes
deriving from `fixtures.ContextCase`. No production source byte changed from
`6955e7d719cd571418242f4b3931ed8e94bfdb18`.

The corrected package invocation passed 58 tests in 4.730s. The full discovery rerun passed 606 tests in 42.135s; its hashes are recorded
in the validation receipt. Root will
perform focused actual Claude audit shards; independent review remains pending.

## Scoped actual review and practical fixes

Actual Claude Part A and Part B each returned a **scoped GO** for exact
`66b063fe2111ece9819a2d4975bdcf7ee78d7744`. Part A tested30cases in1.17s;
Part B tested58cases in4.464s, both validating285nodes/393edges. Neither is a
whole-feature approval. Raw sizes, SHA256, wrapper timings and exact result text
are preserved in `rocm-narrow-packaging-code-review-v2.json`. The following
source revisions are not covered by either GO and await targeted actual review.

A1: inventory now keys its source pass by the same canonical descriptor path
that was opened, and `source_pass` also normalizes its input. Exact stat-pinned
anchors prune first; every surviving child namespace is then guarded before
lstat/directory admission/open/recursive scandir. Synthetic noncanonical alias
inventory still prunes successfully, while a parent walk traps every attempted
open or scandir of the omitted directory.

A2: known device/inode guarding now covers both file and directory anchors.
Directory components in absolute and parent-relative opens are checked before
open and again on the resulting descriptor; traversal checks the descriptor
before recursion. A synthetic stat substitution represents a directory alias
without mounts or host access. This covers the known directory identity only;
physical aliases to unknown descendants and mutation races remain limitations.

A3: lexical alias normalization applies up to128 fixed rewrites, normalizes each
result and rejects repeated paths or an exhausted bound. Synthetic two-hop,
cycle and indefinitely expanding alias fixtures fail closed as appropriate.
There is no OS symlink resolution added to the normalizer.

B1: required host-seal pin paths must equal their normalized form. A changed
spelling is fatal before candidate selection or content reads; no required pin
is skipped or reinterpreted. Locks and the seal path use the same exact-spelling
requirement. Synthetic154-pin and lock-alias conflicts prove this stop. Root's
final-worktree, existing-records-only preflight must count154pins/four lock-path
variants, **zero normalization changes**, and zero omission conflicts before
protocol freeze; any change or conflict stops. This builder did not perform it.

B2: public safe exceptions are constructed inside the catch and raised after
leaving it (and, for preparation, after resource-limit restoration). Their
`__context__` and `__cause__` are null; original sensitive objects are not
attached. Static class mapping, fixed receipt strings and rendered-traceback
redaction remain tested in preparation and reverification. The successor child
process still needs its own fixed nonzero/no-traceback process boundary.

B3: ordinary missing inventory targets and unsupported search components keep
their prior unresolved rows. An active-scope cross-root symlink landing outside
every inventoried root now fails with `OmissionContractError`, rather than
returning None and continuing a search. This explicit fail-closed difference
may prevent future preparation; no runtime compatibility is claimed and no
unfrozen preflight walk was performed. B4: future trusted admission still binds
source HEAD/full source/protocol and completion manifest externally; the local
verifier does not independently admit the current source commit or scope.
B5: `_dependency` computes `_paths` once; host lock-path variants are likewise
computed once outside the154-pin loop.

The full synthetic suite passed611tests in41.314s. Subsequent test-only callback
deduplication and grouping left production bytes unchanged; the final package
invocation passed63tests in4.626s. No extra full rerun was needed for those
fixture-only edits. Validation receipts pin the source, tests and log bytes.

Quality evidence is intentionally retained at both floors. At revision66b063,
initial root delta exited2 with12gating findings; after callback deduplication
and grouping it exited2 with8gating findings, all short-horizon review-driven
churn (six source symbols and two test symbols). They are retained and not
acknowledged, suppressed or undone. Root scope also indexed an ignored review
summary JSON as new verbosity: that is an out-of-code artifact, preserved intact.
Separate actual source/test scopes (`ripwire rwsp --quality-delta` and
`ripwire tests --quality-delta`) both exit0/gating0 at revision66b063: source
has1minor finding, tests have1minor plus9new structural dead-code flags.

For the original task floor, a disposable detached worktree at`faa4763d6` held
copies of final `rwsp/` and `tests/` only and ran those same separate scoped
commands against its actual git HEAD. It was then removed. No baseline/ack was
written. Source delta exits0 with7findings (2minor,5new); test delta exits0
with47findings (1minor,46new). New production findings include anchor decoder
complexity16 and selection LOC63; retained test debt includes47-token synthetic
metadata-mutation duplication and test-class LOC340. Scoped structural passes
do not erase the separately reported root-scope churn failure.

## Final code review evidence seal

Actual Claude returned a **whole-code incremental GO** for exact
`1e46d8442487fa1bb73ceef9e5b2852e6eb9e901` against66b063. This carries the two
scoped reviews forward and accepts the A/B fixes in the source delta. The final
receipt preserves metadata and result text: raw299474B, SHA256
`979bad475236f17bf82253afd2ef598c2a9528962b242412b0304f0556e40fcb`,
wrapper272.09359131997917s. The reviewer independently passed63focused tests
in3.880s,611full tests in39.9s and ontology286nodes/394edges, checked all18
validation-file pins, found a clean tree and made no edits. Earlier timeout and
scoped GOs remain preserved. This later metadata seal is not itself independently
rereviewed; all source, tests and protocols stay byte-identical to reviewed1e46.

Root explicitly accepts the eight ROOT-scope review-driven churn findings as a
hardening tradeoff, while retaining the failed gate and exact pinned findings.
This is not a global quality pass. Root also accepts that unsupported cross-root
resolution may now stop preparation; that is a bounded negative possibility,
not permission to widen policy or conduct an unfrozen runtime walk.

All six final-review conditions remain explicit: final-worktree existing-records
preflight must find154hostpins/four lock-path variants with zero normalization
changes and zero omission conflicts or stop; fatal cross-root behavior is
accepted as above; successor child needs a fixed nonzero/no-traceback boundary;
trusted external admission must bind source HEAD/full source/protocol/manifest;
the eight quality findings are explicitly accepted as above; review receipt and
ontology now record this GO. Preflight and successor/protocol work remain
separate prerequisites. The GO is not protocol, runtime, preparation or
scientific approval. Unknown physical aliases/descendants, threads/new-context
propagation, atomicity, ELF/ABI/GPU behavior and scientific readiness remain
unverified. No runtime input or actual report was accessed for this seal.
