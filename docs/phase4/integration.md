# Phase 4 implementation integration

This merge combines the separately reviewed private-devpts source
`be6f2ed13da4cd529162de2cc95fe1017084a941` and host ROCm source
`ef259e8bfee868afd77e1f26fc3116e7ead83a6e`. It makes no experiment or
readiness claim. Each frozen execution remains bound to its original source
commit, protocol, runtime and artifacts.

The training module retains the mutually exclusive `original`, `accounting`
and `devpts` selection API alongside the ROCm reward-only preparation and GPU
hooks. Code merged without manual changes. The only manual merge resolution
was an ontology append conflict: all nodes and edges from both accepted trees
were compared structurally and preserved exactly (214 nodes, 290 edges before
later evidence ingestion). All tracked protocols in each source tree were
compared byte for byte and remain unchanged.

Initial validation used the pinned Phase 3 CPU interpreter: 348 unit tests passed
in 22.246 seconds; ontology validation and `git diff --check` passed. No experiment,
service, engine, GPU import, network access or actual held-out/final row read was
performed for integration.

The ripwire quality delta against `be6f2ed` exits 2 with 21 gating findings:
14 unchanged dynamic test callbacks reported as newly dead after graph changes,
one near-duplicate pair of fake verifier implementations, and six short-horizon
churn entries on functions already changed in the reviewed ROCm branch. It also
reports the previously reviewed new ROCm symbol complexity/arity/callback debt
and a minor nine-line training-worker increase. These are retained findings,
not a zero-debt result; this merge introduces no further production-code edits.
The full test run exercises the dynamic callbacks. No tests or production code
were removed to suppress the report.

Final branch evidence and independent Claude integration review are recorded
separately; this note does not authorize a new execution at the merged source.

The accepted private-devpts evidence seal `3db9841970df80f5d76a39f55285bb96bb1cb14f`
was merged separately. Its completed experiment status and narrowed successor
decision are retained; its intentional deletion of the broad supersedes edge
is respected. The resulting graph has 221 nodes and 297 edges before final
ROCm evidence ingestion. All final-devpts nodes are exact and ROCm-only nodes
remain unchanged. See the [local readiness handoff](readiness-handoff.md) for
the validated CPU reference and the separate GPU/provider approval gaps. This
integration makes no numerical or frozen-protocol changes.

The exact ROCm negative-evidence head
`2d27ad871761b9f9e84f7ecd9480fba35b51b20b` is integrated without later v3
changes. The graph now has 225 nodes and 302 edges, preserving each branch's
intentional status/decision changes and edge deletion. All 37 protocols from
the accepted devpts head and 38 from the ROCm evidence head remain byte-identical.
Actual Claude accepted the ROCm negative evidence at its design-only descendant;
raw audit identity and scope are recorded in the readiness handoff. The audit
confirms failed/incomplete evidence, not a GPU pass. No runtime or numerical
code changed in these evidence merges. The previously reported inherited
quality findings remain, with no integration refactor to suppress them.

Final evidence-integrated validation: all 348 pinned CPU unit tests passed in
24.441 seconds; ontology validation and whitespace checks passed. No experiment,
engine, service, GPU import or protected split row was accessed for this work.

Actual Claude independently returned **GO to merge this engineering milestone**
at clean `5ee1ac94c162cc647ba1840786e54ee35e3854d8`, with no blockers.
The [review metadata and final text](integration-review.json) record raw
364,787 bytes, SHA256
`415ead7d7e2513348040b2ff9c2d518e35c4ffae0b128702c151e46be9c99fc4`,
wrapper wall 192.70748447999358 seconds, 348 passing pinned CPU tests in
21.08 seconds and ontology 225/302 before this seal. The reviewer checked
protocol preservation, automatic code merge, ontology union and CPU reference
spec, relying on the prior accepted artifact audits. This is milestone merge
acceptance only; the 21 inherited quality findings remain open, as do broader
Phase 4, GPU, rental and scientific gates. ROCm evidence metadata and its
experiment-label refinement remain for the later ROCm-owned seal.

The already-reviewed ROCm hook adds `inner_verifier_launcher_threads` to CPU
accounting records and rewords the OpenBLAS note at the merged source. These
record fields differ from accepted `be6f2ed` evidence; numerical behavior is
unchanged. The accepted CPU evidence belongs to its exact executed source.
Every new experiment requires a new frozen protocol, source identity and
review; neither this merge nor its acceptance authorizes a replay.

Seal validation: ontology is valid with 226 typed nodes and 304 edges; all 348
pinned CPU tests passed in 22.181 seconds and whitespace checks passed. Existing
ontology entries are unchanged; only the review finding and its two evaluation
edges were appended. Runtime, tests and frozen protocols are unchanged.

## Accepted local host ROCm v3 integration

This successor merge starts from published milestone `f86a046` and integrates
exact accepted ROCm seal `102f8916b481a6e36c5abcf8f1f53faaa9c31a4f`.
Execution remains bound to `1571ed4ee31a1c58d83de50e46f989625157d8fe`, not the
merged source. The accepted v3 evidence establishes local host HIP engineering
only. Its implementation changes trusted worker file-size and lifecycle
accounting/cleanup behavior; the numerical fixture is unchanged. No manual
production or test edits were made in integration. The only ontology conflict
was an append conflict; the structural union preserves all accepted entries,
with the ROCm branch's intentional completed v2 `measured_local` label retained.
Devpts remains completed `measured_local`, its broad supersedes edge stays
removed, and the accepted earlier corrected CPU host remains accepted.

The resulting graph has 235 typed nodes and 317 edges. All 39 protocols in each
accepted parent remain byte-identical (40 protocols in the merged tree).
Existing v2 negative report/manifest and frozen protocols are preserved. The
accepted CPU reference spec is unchanged and remains a consumed CPU reference,
not a future GPU run spec. GPU-container, CUDA, full runtime/driver-memory
sealing, remote adapter/provider billing termination, rental and scientific
gates remain open. Remote transport design is separate and is not merged here.

Production-scoped `ripwire rwsp --quality-delta`, against premerge main
`f86a046`, exits 0: no gating regressions and one inherited minor complexity
increase in `_removed_cgroup_absence` (19 to 21), already present in reviewed
v3 source. No baseline or suppression was changed. The 21 findings from the
earlier broad integration scan remain historical inherited findings; this
production-scoped result does not erase them. Independent actual Claude review
of this integration delta is accepted; the seal is recorded below.

Validation for this v3 integration: all 370 pinned CPU tests passed in 22.506
seconds; ontology 235/317 and whitespace checks passed. V2 negative report and
manifest match the accepted negative-evidence head exactly; the three
main-specific devpts implementation/test files remain byte-identical to main.
The CPU reference spec, estimate and denied approval report reproduce exactly.
No experiment, engine, service, GPU import, network or actual protected split
row was accessed for this integration.

Actual Claude returned **GO with no blockers** for v3 integration at clean
`c9a9aae6c67f5c53c8b58bbb0c3d45ce05174852`. The separate
[ROCm integration review record](rocm-integration-review.json) preserves the
exact final text and raw identity: 115,571 bytes, SHA256
`44191bf049b62b05dcc4b8c07867113c9aae40b7d05c4fac08f8829f9b50256e`,
wrapper wall 84.02070146100596 seconds. The reviewer reconstructed the automatic
source/test merge, verified ontology union and preserved protocols/evidence,
and passed 370 pinned CPU tests in 22.130 seconds with ontology 235/317.
The production quality result and prior raw artifact audits were not rerun by
this reviewer. The earlier [integration audit](integration-review.json) is
unchanged. Acceptance covers the combined CPU and local host ROCm engineering
milestone only, with the 21 historical quality findings retained. The merged
source has not itself been experimentally executed; all experiments remain
bound to their accepted execution source. Phase 4, transport, GPU-container,
CUDA, rental and scientific gates are not completed by this acceptance.

V3 integration seal validation: all 370 pinned CPU tests passed in 21.432
seconds, ontology validates with 236 typed nodes and 319 edges, and whitespace
checks pass. Existing ontology entries and the earlier integration audit remain
unchanged. This seal changes only review metadata, documentation and its new
Finding/evaluation edges; runtime, tests and frozen protocols are unchanged.

## Offline context and transport integration increment

Bead `rwsp-8mu.5.11` starts from published main `3fbe660`. The accepted offline
ROCm packager seal `7c693cd2299fa424764c0c8427afa724e7475181` is merged first;
its exact source acceptance is `42a9a426ea9578f910b3bf3803dcf4a7b1dc498c`.
This adds reviewed context-preparation code and synthetic tests, not an actual
runtime copy, build, image or GPU result. The ontology append conflict was
resolved as the main-preserving structural union (241 nodes, 327 edges before
transport ingestion). All 40 protocols from main and 39 from the packager
parent remain byte-identical. No manual source or test edit was needed.

The separate supervisor design is not part of this increment. Existing
CPU/host-ROCm execution evidence, source identities, negative v2 result and
consumed CPU reference stay unchanged. Trusted-runtime context budgets do not
widen CPU packaging, remote transport or artifact ingress limits. Conditional
packager-design requirements and unresolved alias/base ABI/dynamic/kernel/driver
build gates remain explicit. Independent actual Claude delta review accepted this code-only milestone;
the seal is below. No real preparation,
copy, build, engine, service, network, provider or experiment was invoked.

The accepted transport seal `0911ebbbe66261a78af5a777e4cf0ef98ce4228b`
(code reviewed at `dd04d83f699ec3a4ec309fc4a27c9e7668dae9fd`) is now merged.
Again only ontology append placement conflicted: newer main entries and all
branch-specific findings are retained, yielding 246 nodes and 333 edges.
All 40 main protocols and each accepted parent's 39 protocols remain
byte-identical. Production and test files were merged without manual edits.
Both initial and revised transport reviews remain in their separate seal;
previous integration reviews and positive/negative execution evidence remain
unchanged. Real connections and public execution remain denied. Transport
acceptance is fake-local stage/collect only, with no provider, installed
receiver provenance, execution opcode or remote billing/termination proof.
The separate supervisor proposal is excluded.

Validation at the coherent combined milestone: all 458 pinned CPU tests pass
in 34.639 seconds; ontology and whitespace validation pass. No actual runtime
copy, preparation, build, image, GPU import, experiment, protected row, network
connection, engine or service was used. The consumed CPU reference remains
unchanged. Independent actual Claude integration review is accepted for this code-only
milestone; it does not complete Phase 4 or establish rental readiness.

A production-only quality comparison was run in a detached scratch worktree
with HEAD at premerge main `3fbe660`, copying only the merged tracked `rwsp/`
files. No baseline or suppression was changed. `ripwire rwsp --quality-delta`
returns exit 2 with 32 rows: 29 new-symbol rows inherited from the independently
reviewed branches and three apparent preexisting-worse rows. The latter are
name-resolution collisions: `_selected` is newly introduced in
`rocm_context_resolve.py`, and `collect` is newly introduced in
`remote_transport.py`; neither path existed at the base. They do not change
those existing same-named functions. The 29 rows include complexity, helper
arity, constructor/public-entry dead-code reports, short-write duplication,
cleanup/error handling and class-body verbosity. These remain visible review
inputs and are not a zero-debt result. No unsolicited refactor of accepted
code was made. The earlier 21 historical findings remain recorded separately.

Actual Claude returned **GO with no blockers** at clean
`a51d61cc3673e04a2c5888d93d0850404b8787d0`, based on `3fbe660`.
The [separate integration review](transport-packager-integration-review.json)
preserves the exact verdict and raw identity: 196,034 bytes, SHA256
`12e6f10ccf774092a1f7a7b0f1ffb83254f7117cdd7477fcfc993a168a7f4644`,
wrapper wall 79.1152089870302 seconds. The reviewer passed all 458 pinned CPU
tests in 35.949 seconds, ontology 246/333, and base-to-HEAD whitespace checks.
All 13 changed production/test files match their accepted parents exactly;
every other production/test file equals base. All 40 protocols, execution
evidence and schema remain preserved. Review confirmed the quality name
collisions and disclosed inherited rows; no refactor was required.

Review coverage remains limited: neither component code reviewer wrote new
adversarial tests, and the integration reviewer did not audit individual test
assertions. Real-scale packager I/O, manifest and address-space limits may
refuse; alias ownership/modes, base ABI, UID/GID, dynamic loading, kernel and
driver remain unresolved. Transport deadlines remain cooperative, collection
assumes a private parent with no same-user concurrent writer, and receiver
identity has no independent installation provenance. Actual runtime copying,
building, GPU-container validation, provider billing/termination and real
connections remain untested. The supervisor is excluded. Bead `.5.11` stays
open for separately reviewed supervisor and preparation work; Phase 4 and
scientific gates remain open. This seal changes metadata, documentation and
one design-review Finding only, with no runtime, test or protocol changes.

## Preparation supervisor, negative evidence and pure image planner integration

This subsequent increment starts at main `13cb242` and merges accepted preparation
seal `6f6d3a6b63b44eb7949d714aa9dff22a302ccfca` and pure planner seal
`5b63c06adb41f9b7cc35a1e7090b4d7511671c94`. It now includes the supervisor
that the preceding milestone excluded. Its fixed worktree/unit/attempt literals
remain historical execution bindings, not a new launcher for this integration.
The sole preparation attempt failed the input policy before runtime copying;
cleanup is confirmed, the rejected input remains unknown, and its consumed
latches and partial evidence are preserved. No complete context or image exists.
Both actual Claude evidence GO records accept this negative result only.

All existing production files remain base-identical. The thirteen added
production files match the respective accepted parent bytes exactly. All 41
combined frozen protocols preserve their parents' bytes; each parent has 40.
The ontology is an exact union of 263 nodes and 363 edges, with every common
node body identical and every parent edge retained. Earlier negative evidence,
including host ROCm v2, remains unchanged. The pure image planner has no engine
runner or operational enablement; B1–B10 remain open.

Combined testing exposed two fixture assumptions. The first fresh full run
failed 31 tests because the ignored `runs/` parent did not exist for 26 supervisor
fixtures and five strict Clients setups encountered preexisting children. A
fresh rerun with the parent created still failed the five Clients setups. A
test-only diagnostic observed exactly two adopted zombie children; the remote
transport orphan adversaries killed their fixture PIDs but assumed the host
reaper would collect them. Earlier suite work can make the runner a subreaper.
The correction waits at most one second for only each known fixture PID after
its existing kill; a nonchild is left to its owning reaper. It neither ignores
startup children nor weakens production ownership/absence checks. Supervisor
fixtures now create their ignored output parent themselves. These are the only
two test files that differ from accepted source parents.

After those corrections, a fresh combined run passed all 534 CPU tests in
39.000 seconds; ontology validation passes. The three failed validation runs
and final success remain separately manifested, rather than replacing failures.
The [integration manifest](preparation-planner-integration.json) records exact
source identities, protocol comparisons, logs, quality results and limitations.
No actual preparation retry, runtime walk, model/data/GPU/service/engine/network
experiment occurred. No source or protocol at the consumed attempt changed.

Production quality against main reports 34 visible rows: 31 inherited new-symbol
rows and three reported existing-symbol gates whose flat symbol names refer to
added files (`task_absence`, and the `effective`/`verify_sources` clone/reuse
pair). Existing production bytes are unchanged. The two test corrections produce
three additional gates against merge `8a00f0b`: two short-horizon churn rows and
class-body verbosity 333 to 349 lines for the bounded orphan cleanup. These are
explicit review tradeoffs, not a clean-quality claim; nothing is suppressed.
The full whitespace check also retains the frozen preparation protocol's blank
line at EOF as an inherited exception. All other whitespace checks pass.

Actual Claude integration audit returned **GO** at exact candidate
`153b8282a34d9949e364e5e67c7dc993c3e58280`, including both test-only
corrections. The [review seal](preparation-planner-integration-review.json)
preserves the exact verdict, raw 131379 bytes, SHA256
`9cde45619524f012660b420cd4afc89be9196739ac1bb9beb67441e26f00f09b`,
and wrapper wall 78.558775004989 seconds. The reviewer passed 69 focused tests
in 3.593 seconds and ontology 263/363, independently checked all 41 protocols,
production source identities, parent node/edge preservation and six validation
logs. It did not repeat the full 534-test suite. Acceptance permits landing this
source milestone only; it does not authorize a diagnostic, preparation retry
or image operation. The seal adds one review Finding, yielding 264 nodes and
365 edges, without changing source, tests or protocols. Phase 4, real image/ABI, CUDA/provider billing and
scientific gates remain open; this milestone does not establish rental readiness.
