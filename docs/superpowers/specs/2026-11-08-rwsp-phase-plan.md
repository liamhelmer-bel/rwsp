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
dispositions and checks. Tests alone never establish a scientific result or pass a research gate.

Protocols, split hashes, seeds, immutable upstream/model/data revisions, metrics, resource budgets
and stopping rules must be committed before experiments. No protocol is rewritten after results.
Preserve unavailable data as unavailable. Generated code remains untrusted even when produced by
a strong model. Local training and model swaps are authorized; paid jobs and rentals still need
approval for the specific run. The existing Qwen service may be stopped to free resources.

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
source protocol and the project's greedy evaluation are separate experiments. Include a
decoding-only control, truncation/repetition metrics, denominators and paired uncertainty.
Start small with preregistered resource/time limits; do not label a subset test a full replication.
Until the sandbox exists, no model-generated Python runs in this phase.

Exit: committed protocols and manifests, tested runners, and an honestly scoped reproduced
reference result or a documented gap. A failed research gate stops progression for a decision;
it is not converted into a win by narrowing the metric after the run. Claude independently
reviews/tests the code and checks the report's evidence before phase closure.

## Phase 2 — isolated environment and trusted verifier (`rwsp-8mu.3`)

Build target/tensor access, compact telemetry, a restricted patch interface, fail-closed OS
isolation, trusted scoring and a content-addressed registry with rollback. Validate tensor names,
shapes, dtype, finite values and size before evaluation. Reject agent pickle. Restrict mounts,
credentials, network and resources before enabling generated Python. Report actual changed
tensors/elements, drift and masked per-token KL in a named direction. Search uses reward data;
held-out selection is preregistered and final evaluation stays outside the search loop.

Exit: reference-patch consistency and successful rejection of nonfinite, no-op, destructive,
forbidden-access and resource-abuse cases; fresh-process evaluations and rollback tests pass.
Claude reviews the security boundary, runs adversarial tests and verifies fixes before closure.

## Phase 3 — bounded search versus controls (`rwsp-8mu.4`)

Build one editor loop first, with explicit budgets and complete generation/probe/retry/evaluation
accounting. Compare unchanged weights, decoding changes, matched random edits, analytic edits and
plain LoRA of the target. Validate a tiny CPU/ROCm training path before scaling. Use grouped,
disjoint reward/selection/final sets; keep synthetic repairs separate from natural defects.
Add multiple role prompts only as budget-matched ablations. Report cost/quality curves and
regressions with uncertainty, including failed trials.

Exit: a preregistered cost or quality advantage over LoRA in at least one task class. Otherwise
record the negative result and request a direction decision before investing in surgeon training.
Claude reviews/tests the code, accounting and evidence, with fixes reviewed before closure.

## Phase 4 — rental-ready training packaging (`rwsp-8mu.5`)

Build a versioned trajectory format, thin SFT/GRPO adapters using the same verifier, pinned
environments, reproducible containers, SSH orchestration, artifact ingestion and cost estimation.
Run a tiny local end-to-end training check including one GRPO step. Pin code, image, model,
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
