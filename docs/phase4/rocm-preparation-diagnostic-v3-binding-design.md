# Fixed v3 preparation diagnostic binding

Design only, Bead `rwsp-8mu.5.4.4.5.2.6`, based on accepted main
`8a15c8e`. This proposes no implementation, frozen protocol, target read, service
action or runtime release. Preserve all consumed attempts, original worktrees,
source protocols, evidence and existing literal values. V2 remains a failed
incomplete attempt with unknown stage/cause and no package. Accepted diagnostic
CODE `e642d3d` / seal `c3d252e` adds twenty static stages and eleven static
categories and a bounded post-cleanup read; it does not diagnose that old failure.

## Minimal source change

Add `rwsp/rocm_prepare_diagnostic_v3_contract.py`, one literal contract copied
structurally from `rocm_prepare_narrow_contract.py`. Do not build a registry,
factory, configurable profile, inherited contract or general policy framework.
Add `_DIAGNOSTIC_V3` in `rocm_prepare_binding.py` using the existing `_Binding`
and freeze construction. Preserve `_SUCCESSOR` construction and every old literal
value, including its ROOT/ATTEMPT/UNIT. Extend `_ALLOWED` to exactly `(_SUCCESSOR, _DIAGNOSTIC_V3)`: only identity
of these code-defined objects passes shared `_run`/`_main` guards before side
effects. Equal copies/arbitrary objects fail. The old object keeps only its old
fixed authority, never the new ROOT/attempt. No runtime string/path/env/protocol,
CLI or caller argument selects a binding; imports themselves perform no I/O.

Add only `rocm_context_prepare_diagnostic_v3.run()` and
`rocm_context_prepare_diagnostic_v3_child.main()`, zero-argument fixed stubs that
check their own exact module location, then call shared `_run(_DIAGNOSTIC_V3)`
and `_main(_DIAGNOSTIC_V3)` respectively, with existing static failure redaction.
Leave existing narrow-v2 stubs unchanged: their fixed own-module-location
checks reject invocation from new v3 ROOT before shared work. Original legacy
entries keep refusing. Existing consumed-latch and source admission checks stay
additional protections. Tests prove old stubs reject from v3 checkout before
shared `_run`/`_main` or I/O. Never modify original consumed worktrees. Preserve
old tables, payloads and compatibility; old stubs gain no v3 authority/fallback.

Shared controller/child/provenance/IPC/service/client algorithms remain shared.
Only literal binding construction imports the new contract. Fixed stubs import
the binding object, never the contract. Retain AST import-boundary checks, deep
immutability, source/module-origin checks and all current fail-closed behavior.

The public APIs `prepare_runtime_context(attempt_id)` and
`verify_context(attempt_id)` stay unchanged. In `rocm_container_bundle`, `_ROOT`
is already derived from the imported module's parent; source admission and
child origin checks bind it to the v3 ROOT. No new path/argv/profile injection,
packager binding parameter or production setter is needed. Its diagnostic
publication `provenance.exclusive(_SUCCESSOR, attempt / 'incomplete.json', ...)`
remains unchanged: inspection of `exclusive` shows it accesses **only c.UID**,
which remains literal1001 in both contracts. Path is supplied by the packager's
already-admitted attempt, not c.ROOT/EVIDENCE/OUTPUT; exclusive uses no `_require`.
Its nofollow private parent writer, regular-file/UID/nlink/mode validation and
0400-to0600 owner-write relaxation stay unchanged. Test this actual path with
v3 synthetic fixtures; this UID-only use does not depend on `_ALLOWED` membership.
A future expansion of exclusive's binding dependencies would need fresh review.

## Exact literal v3 identity

| Field | Value |
|---|---|
| ROOT | `/home/openclaw/repos/rwsp-phase4-rocm-context-diagnostic-v3` |
| ATTEMPT | `20261112-local-rocm-context-narrow-v3` |
| UNIT | `rwsp-phase4-rocm-context-narrow-preparation-v3.service` |
| CGROUP | `/system.slice/rwsp-phase4-rocm-context-narrow-preparation-v3.service` |
| DESCRIPTION | `rwsp local ROCm context preparation 20261112-local-rocm-context-narrow-v3` |
| EVIDENCE | ROOT / `runs/rocm-context-preparation-20261112-local-rocm-context-narrow-v3` |
| OUTPUT | ROOT / `artifacts/rocm-context-20261112-local-rocm-context-narrow-v3` |
| PROTOCOL | ROOT / `experiments/20261112-rocm-context-narrow-preparation-v3/protocol.toml` |
| ACCEPTED | ROOT / `docs/phase4/rocm-diagnostic-v3-accepted-source-manifest.json` |
| REVIEW | ROOT / `docs/phase4/rocm-diagnostic-v3-code-review.json` |

All other literal values, order and derivation match the accepted narrow-v2
contract, except new fixed stub names in separately spelled controller/child
payloads. Preserve exact CPython3.11.15 path and interpreter pin, `-I -B -S`,
stdlib-before-ROOT `sys.path.append`, absent EVIDENCE/bytecode-disabled prefix,
clean HOME/LANG/PATH environment, `sudo -n systemd-run --system` and fixed
show/stop/kill/reset argv naming only UNIT. No payload `.replace()` generation.
Fixed UID1001/GID1004/groups `[4,27,44,993,1004]`; main600/cleanup10seconds,
controller outer absolute610 cap; payload32GiB/file3GiB/100000entries/path512bytes,
manifest32MiB, free disk100GiB, service AS/RAM2GiB, TasksMax1, swap0,
NoNewPrivileges=yes, PrivateDevices=yes/closed, PrivateNetwork=yes/AF_UNIX.
Only WorkingDirectory/Description property values and unit arguments differ.
Retain controller AS256MiB/CPU30/core0 and all existing deadlines/log/meta caps.
No engine/image/build/model/dataset/GPU/network/worker/paid work. Context recipe
metadata is not authority to build. Preserve current omission-limited coverage,
zero anchor payload charge and unknown descendant totals; no success inference.

## Acyclic acceptance chain and fixed raw locations

Fix these paths in new contract RAW_REVIEWS before the CODE candidate commit:
retain packager, diagnostic and historical design raw paths byte-for-byte from
old contract; replace supervisor with
`/home/openclaw/repos/rwsp-phase4-rocm-context-diagnostic-v3/runs/reviews/rocm-diagnostic-v3-code-accepted.jsonl`.
Keep EVIDENCE_SEALS keys and existing packager/design/diagnostic filenames,
rebased under new ROOT, unchanged in meaning. The new design acceptance is an
additional prerequisite checked by reviewers, not a new generic seal parser.
The new supervisor review must explicitly compose this design, diagnostic
CODE/seal, omission policy and any concurrently accepted metadata-builder source.
A review wrapper can produce raw elsewhere then copy exact accepted raw bytes
exclusively to that predeclared location. No source edit after CODE GO to change
raw names, manifests or seal paths. All actual supplemental/NO_GO review raw
records remain preserved; the fixed supervisor raw must be the actual final
accepted review, not a synthesized concatenation. Protocol-review raw is external
and is not a code-manifest dependency.

After final composed source CODE candidate is committed, enumerate the complete
actual tracked `rwsp/` and `tests/` union (currently157files; concurrent builder
expects ten more, plus v3 changes). Pin every path/size/SHA256/git blob/mode in
new ACCEPTED. No stale150-file inventory, partial delta or inferred final count.
Preserve all existing files. Source manifest exact file-set/symlink/native-extra,
per-file1MiB/1024entry checks and absent bytecode prefix remain enforced. New
supervisor seal's source_files must equal the *entire* admitted manifest map and
reviewed_commit must name exact accepted composed source. The fixed code only
contains paths, not its own acceptance hash. Later new frozen protocol pins
manifest, supervisor seal, raw reviews and existing evidence seals by exact
size/SHA; no self-commit/hash cycle. Both manifest and supervisor seal must fit
existing65536byte reads; each raw must fit2MiB. Stop and revise if they do not;
never silently raise caps. Preserve old accepted manifests/review seals.

Before CODE acceptance, construct a complete synthetic future protocol string,
parse the whole actual TOML with tomllib, and run actual `p.admission` end to end
on a private temporary fixture with valid complete source/review/raw/seal files,
real SHA/size/blob/mode/source-file enumeration and actual source commit identity.
Only bind private fixture paths/UID/GID through existing unittest.mock seams;
do not mock read, `_code_review`, `source_files`, `_evidence_reviews`, omission
decoder or admission. No service/client launch. Keep both TOML descendant fields
literal string `unknown`; assert decoded None and every other omission field
exact. Reject omitted/wrong sentinels, old copied preparation tables, stale maps,
changed source/raw/seal bytes, unexpected importable files and non-GO receipts.
Fixture protocol is temporary test data, never a tracked frozen protocol.

Future protocol preparation separately repeats existing-records-only154runtime
pin/four-lock normalization and omission-intersection preflight; no new runtime
inventory, payload or private report-row reads. Zero intersection is required;
no observed names, encoded names, report rows or new causal attribution in public
records. This design does not execute that preflight or claim current pins pass.

## Synthetic CODE gates and later authority

Builder must prove exact independently authored v3 argv/properties/bootstrap,
location refusal, zero-argument entries, rejected equal/arbitrary bindings,
immutable old tables, unchanged old entries and AST boundary. Prove fixed old
entries cannot access v3 paths, and fixed new entries cannot access old paths. Test shared controller/child integration
on private fixtures at existing process seams, no systemctl or real installed
runtime. Prove single API call after verified release, v3 OUTPUT agreement,
real exclusive diagnostic publication with preserved fixedUID1001 semantics,
and bounded available/unknown post-cleanup reader behavior. Keep accepted
inventory/closure distinction, twenty-stage/eleven-category redaction, first
failure, limits/cleanup, failure receipt caps, fatal omissions and missing data
regressions. No new integration framework or redundant serializer-only tests.
Run focused binding/diagnostic/admission regressions, full pinned CPU synthetic
suite and ontology validation; preserve all44old frozen protocols and existing
ontology nodes/edges. Record each quality finding and scoped disposition honestly.

Actual independent Claude DESIGN GO and root acceptance precede a fresh CODE
builder. Actual composed source CODE GO precedes a distinct protocol freeze,
actual protocol/driver GO, and exact root release for one future attempt. No
automatic execution, retry/reset/delete/partial reuse or original worktree
mutation follows any design/code acceptance. Missing review, source pins,
representability or admission fails closed before latch creation. No B1-B10,
scientific/WSP/training, package, ABI, GPU or phase-readiness success is claimed.
