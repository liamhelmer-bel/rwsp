# RWSP phased implementation plan

This is the implementation strategy for the lab, incorporating the
[review](2026-11-08-rwsp-review.md). Task state, detailed assignments, dependencies and evidence
live in Beads under `rwsp-8mu`; this document is not a second task tracker.

The user requested autonomous phase builds on 2026-11-08 UTC: create each phase's child beads
when that phase starts, use a fresh builder subagent for each phase, and use Claude Code with
`--permission-mode auto` to review and test each completed phase. Incorporate findings and
repeat review before advancing. Direct user work is being tracked in the repository's `rwsp`
database; it is not a shared-queue pickup.

## Execution and review contract

Each phase starts from the last reviewed commit in an isolated worktree. The controller reads
the phase's Beads design, creates concrete child tasks and acceptance criteria, and gives a
fresh builder the worktree and task IDs. Builders receive repository rules and evidence context,
but do not inherit previous builders' working conversations. The controller owns issue closure,
integration and pushing.

The builder implements and runs meaningful tests. Claude then independently reads the complete
phase diff and runs tests in auto permission mode. It reports blocking findings, improvements,
commands and outcomes. The builder addresses findings, records any justified rebuttal, and
Claude reviews the changed result again. Store review transcripts as untracked artifacts and
commit a concise review record with reviewer identity, reviewed commit/diff hashes, findings,
dispositions and checks. Tests alone never establish a scientific result or pass a research gate. Every phase updates the
ontology before review. Review independence means a fresh Codex builder and the actual separate
Claude model recorded in the review evidence, not two roles in the same builder context.

Protocols, split hashes, seeds, immutable upstream/model/data revisions, metrics, resource budgets
and stopping rules must be committed before experiments. No protocol is rewritten after results.
Preserve unavailable data as unavailable. Generated code remains untrusted even when produced by
a strong model. Local training and model swaps are authorized; paid jobs and rentals still need
approval for the specific run. The existing Qwen service may be stopped to free resources.

## Human interface and machine communication requirement

The user clarified on 2026-11-08 UTC: the frontend must provide a human-language interface,
while orchestration among LLMs is not restricted to English or any human language. Agent
communication may use weights, structured tensors, artifact references or another efficient
mechanism. This is a user requirement, separate from evidence that any proposed mechanism works.

Keep the human-facing input, approvals and reports separate from the pluggable machine
communication boundary. Phase 2 patch/tensor interfaces must accept validated typed artifacts
without requiring prose. Phase 3 messages and artifact references should be transport-neutral;
text is an initial baseline, not a permanent architectural constraint. Alternative communication
mechanisms fit bounded Phase 3 experiments when justified. Measure full encoding, decoding,
transfer, generation and compute costs, compare against the text baseline at equal budget, and
preserve validation, trusted verifier ownership and held-out/final isolation. Do not assume hidden
states from arbitrary models are interoperable. Learned weight tokenizers, unbounded backbone
self-editing and other speculative training remain Phase 5 research; weight-space communication
as a whole is not deferred to Phase 5. Phase 0 records this requirement without expanding its code.

## Phase 0 — source audit and local execution preflight (`rwsp-8mu.1`)

Establish what the sources actually claim, which artifacts the next experiment needs, and what
can run locally. Classify every existing Claim node, retaining source-reported and independently
measured evidence as distinct. Pin the upstream repository and identify the minimum model and
data prerequisites. Deferred model candidates need an explicit unknown/deferred classification,
not exhaustive downloads. Inspect the running endpoint, CPU/RAM/disk and available backends.
Add a small, dependency-free doctor command with bounded local requests and honest failure
reporting. Keep operational snapshots separate from performance results.

Exit: claims classified with sources/reasons, actual prerequisites identified, preflight tested,
and local endpoint/resource observations recorded. Arbitrary 128K context and installing a new
MoE are no longer prerequisites. Missing essentials or an unusable local path are recorded before
choosing a remedy. Claude reviews and tests the implementation before phase closure.

## Phase 1 — frozen trusted replay and identification (`rwsp-8mu.2`)

Prepare source-pinned adapters, data manifests and protocols (`rwsp-8sw`). Run the small raw-weight
identification diagnostic through the local endpoint, recording the difference in editor model.
Replay the published Experiment 8 patch through trusted, inspected code. The exact sampled
source protocol and the project's greedy evaluation are separate experiments. Pin local editor GGUF
bytes, configuration identity and known provenance limits before identification. Phase 0
[records exact local artifact hashes](../../phase0/source-audit.md); the alias does not authenticate
conversion lineage. Smoke tiny CPU/ROCm target inference under a frozen operational resource
spec before selecting dependencies/backend; Phase 0 does not install a training stack. Include a
decoding-only control, truncation/repetition metrics, denominators and paired uncertainty.
Start small with preregistered resource/time limits, numerical/statistical tolerances and stopping
rules; do not label a subset test a full replication. Freeze per-problem baseline and patch
reference outputs and their hashes before the Phase 2 consistency check. The source-pinned runner
is the reference oracle, with its numerical, grading and adapter limitations stated. MATH-500
replay is public, consumed evaluation; never reuse it as later search reward, selection held-out
or blind final data. Reserve independent future task splits and commit their manifests before
selection/training. Record possible pretraining contamination even for disjoint local files.
Until the sandbox exists, no model-generated Python runs in this phase.

Exit: committed protocols and manifests, tested runners, and an honestly scoped reproduced
reference result or a documented gap. A failed research gate or material replication gap stops progression for human direction before Phase 2;
it is not converted into a win by narrowing the metric after the run. Claude independently
reviews/tests the code and checks the report's evidence before phase closure.

### Approved scope refinement — 2026-11-08

The user approved the [next-stage decision](../../phase1/next-stage-decision.md)
(“OK, approved, continue”): full source replication is deferred while a separate
[four-problem CPU consistency reference](../../../experiments/20261108-cpu-consistency-reference/protocol.toml)
is prepared. This is explicit human direction on the documented gap, not a
research pass. Freeze the first four existing seed-42 IDs, exact inputs and CPU
constants before the attempt; independent Claude review and commitment precede
execution. Eight greedy BF16 calls use thinking, 32768 output tokens, four CPU
threads, 3600 seconds per call and 28800 seconds total including preparation;
stop first failure, no retries. Budget scheduling and cleanup limitations are
stated in the protocol.

Under this historical refinement, Phase 2 remained blocked until all eight calls returned status ok and their evidence
is independently reviewed. Returned token-length-capped outputs are allowed only
as explicitly truncated engineering traces; timeout, resource or grader errors
are incomplete. No quality criterion or source-replication claim applies. The
oracle requires exact tensor bits and zero token-ID disagreement on the same CPU
backend, locked environment and decoding settings; it makes no cross-backend
promise. All Phase 2 isolation/security requirements remain. Independent future
reward/selection/final manifests are tracked in rwsp-8mu.4.1 and must precede
selection/training; this public consumed evaluation cannot serve those roles.

### Approved construction and prefix-reference refinement — 2026-11-09 UTC

The long CPU reference failed its first baseline call; its negative evidence remains immutable. The user approved the [reviewed engineering-gate revision](../../phase2/proposed-engineering-gate.md) with “approved, proceed”. This supersedes the restriction on beginning Phase 2 construction. Build independent target/typed ingress, registry, isolation and verifier components now; keep reference-dependent integration at final acceptance. No generated Python before a proven fail-closed OS boundary, and no phase-complete claim before security and exact reference checks.

The separate reference is ungraded: first four frozen problems, one greedy base/patch prefix each, 256 tokens per call, 120 seconds per call and 1200 seconds total including preparation; stop first failure, no retries. Preserve the same pinned CPU BF16 environment, fallback kernels, four compute/interop threads, thinking/template/presence settings, raw tokens, tensor bits and provenance. Returned stop/EOS or capped prefixes are valid partial thinking traces; timeout is failure. Commit new protocol/Experiment and obtain actual Claude pre-run review. No accuracy/quality/replication claim. Full source replication and independent future selection/training data requirements remain deferred/unwaived respectively.

## Phase 2 — isolated environment and trusted verifier (`rwsp-8mu.3`)

Build target/tensor access, compact telemetry, a restricted typed patch interface independent of
prose and communication transport, fail-closed OS
isolation, trusted scoring and a content-addressed registry with rollback. Validate tensor names,
shapes, dtype, finite values and size before evaluation. Reject agent pickle. Restrict mounts,
credentials, network and resources before enabling generated Python. Report actual changed
tensors/elements, drift and masked per-token KL in a named direction. Search uses reward data;
held-out selection is preregistered and final evaluation stays outside the search loop.

Exit: agreement with the accepted frozen 256-token per-problem baseline/patch prefix oracle,
with exact BF16 tensor hashes and zero token-ID disagreement on the same pinned CPU backend, and successful rejection of nonfinite, no-op, destructive,
forbidden-access and resource-abuse cases; fresh-process evaluations and rollback tests pass.
Claude reviews the security boundary, runs adversarial tests and verifies fixes before closure.

## Phase 3 — bounded search versus controls (`rwsp-8mu.4`)

Build one editor loop first with transport-neutral messages/artifact references and a text
communication baseline, with explicit budgets and complete generation/probe/retry/evaluation
accounting. Compare unchanged weights, decoding changes, matched random edits, analytic edits and
plain LoRA of the target. Validate a tiny CPU/ROCm training path before scaling. Use grouped,
disjoint reward/selection/final sets; keep synthetic repairs separate from natural defects.
Keep target-LoRA training in this phase distinct from training the surgeon with SFT/GRPO in
Phase 4. Preregister the cost ledger units (wall/device seconds, tokens, energy or USD when
actually known), minimum effect, uncertainty and multiplicity rules. Report every control and
require the claimed gain to survive random-edit and decoding-only comparisons too. Add multiple
role prompts only as budget-matched ablations. Report cost/quality curves and
regressions with uncertainty, including failed trials.

Exit: a preregistered cost or quality advantage over LoRA in at least one task class. Otherwise
record the negative result and request a direction decision before investing in surgeon training.
Claude reviews/tests the code, accounting and evidence, with fixes reviewed before closure.

## Phase 4 — rental-ready training packaging (`rwsp-8mu.5`)

### Approved engineering-only gate waiver — 2026-11-11

After the bounded reasoning readiness attempt produced no valid final answers, the user chose A: proceed with Phase 4 local training and packaging while explicitly waiving the unmet Phase 3 gate. This permits the [Phase 4 engineering design](../../phase4/design.md) and separately frozen synthetic smoke. All Phase 3 negative/ceiling results and stops remain unchanged; there is no scientific pass, WSP advantage, Phase 5 authorization or paid-run approval. The final human decision still requires a concrete provider, rate, hard cap, verified provider termination/expiry and approval for that specific immutable run spec.

Build a versioned trajectory format, thin SFT/GRPO adapters using the same verifier, pinned
environments, reproducible containers, SSH orchestration, artifact ingestion and cost estimation.
Run a tiny local end-to-end training check including one GRPO step. Aim for a container CPU
smoke under ten minutes; record failure or unmeasured runtime honestly. Ingestion only drafts
Run/Result ontology nodes for trusted review; never silently promotes artifacts into results.
Run specs and container logs must exclude credentials, tokens and environment secrets. Pin code, image, model,
dataset and splits in each run spec. A real USD cap requires approved provider termination or
external rental expiry; stopping a process is insufficient. Missing prices remain missing.

Exit: reviewed local end-to-end checks, restored artifacts verified by hash, and a concrete dry-run
spec and estimate. Stop before spending: the user supplies/approves provider, rate, hard cap and
the specific run. Claude reviews/tests all code and verifies corrections before phase closure.

## Phase 5 — deferred research (`rwsp-8mu.6`)

Weight representations, context paging, adapter routing and self-editing remain outside the
current build through rental readiness. After clear Phase 3 evidence, present a bounded research
hypothesis, ablations and budget. Human scope approval is needed before beginning this phase;
its child beads are intentionally not created in advance. Any approved research phase gets a
fresh builder and the same independent Claude review/test loop.
