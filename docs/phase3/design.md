# Phase 3: bounded local weight editing versus controls

Status: design draft for independent Claude review; no Phase 3 model execution,
training, data selection or experiment has taken place. Beads `rwsp-8mu.4` and
its children hold task state. This document specifies interfaces and proposed
experiments; only subsequently frozen, committed protocols authorize execution.

## Scope and evidence

Build one editor loop with a human-language CLI and transport-neutral internal
messages. Compare weight editing with unchanged weights, a decoding/prompt-only
control, matched random edits, a fixed analytic edit and plain target LoRA.
The target remains Qwen/Qwen3.5-0.8B revision
`2fc06364715b967f1860aea9cf38778875588b17`; the original checkpoint is never
artificially corrupted. Consumed MATH-500 inputs are excluded from all new splits.
The existing local Qwen editor endpoint is the initial text transport. No paid
services, surgeon SFT/GRPO, new model download or learned weight tokenizer is needed.

The accepted Phase 2 reference proves bounded snapshot consistency and containment,
not task quality. This phase measures actual model behavior on a new short-answer
task. Parametrically generated task data is synthetic; errors of the unchanged
checkpoint on it are naturally occurring checkpoint errors, not corrupt-then-repair
examples. Neither a tiny training smoke nor a synthetic linear verifier can pass
the scientific gate. A negative or inconclusive comparison is an acceptable result
and requires human direction before Phase 4 investment.

## Independent task and data

Use arithmetic comparison: compare two sums of two integers and answer exactly
one label: A for left greater, B for right greater, C for equality. All operands
are between 10 and 49. The short fixed chat template disables thinking. Scoring
is greedy argmax over exactly the three verified single-token label IDs at the
answer position, with stable label-order tie breaking. This is a constrained
classification task, not unconstrained answer generation or a general math claim.
The base, edited and LoRA arms share exactly this scorer. The decoding-only arm
may choose between two preregistered semantically equivalent instruction templates
using reward only; it does not use sampling or a learned prompt search.

A semantic group is the sorted pair of the two numerical sums, independent of
operand order, left/right reversal and alternative decompositions of each sum.
All representations of that pair belong to one split. Unequal groups contain
both orientations; equal groups contain two independently generated decompositions.
A fixed seeded, class-stratified generator chooses 16 reward groups, 16 selection
groups and 64 final groups (two examples per group). Group IDs, raw JSONL hashes,
normalized input hashes, counts and generator source hash are frozen and committed
before any target training or candidate selection. Existing `splits.build_manifest`
provides exact ID/input overlap checks; a new sidecar manifest additionally checks
semantic group disjointness. No public benchmark questions are copied. General
arithmetic and template knowledge may occur in pretraining; local split disjointness
does not remove that contamination risk.

The editor receives reward examples and reward-derived aggregates only. Selection
is a single preregistered trusted check after each arm has frozen one candidate;
it cannot trigger another search or hyperparameter choice. Final is evaluated once,
after all arm selections and the selection report are committed. Its files and
answers never enter editor requests, training batches, patch bundles or feedback.
Do not print final content during implementation or tests. Trusted generated-data
construction may write it, but search and training APIs receive reward paths only.

## Human and machine interfaces

The human boundary accepts a free-text goal with a frozen protocol reference, for
example `rwsp search --request "Improve short arithmetic comparisons within this
budget" --protocol <path> --output <new-directory>`. It describes the registered
task, requested action, current stage, remaining budget, candidate rejections and
results in ordinary language. It must say when a request is unsupported rather
than silently invent a task or expand a protocol. A model-assisted request parser
is optional; the first implementation retains the request verbatim and dispatches
the explicitly supplied registered protocol. This is a usable natural-language
request/report layer, not an assertion of unrestricted natural-language planning.

Internal versioned message fields are `kind`, `representation`, `target_sha256`,
`artifact_refs`, `payload` and `budget`. Artifact references include digest, byte
size, media type and representation version; paths are resolved only by the trusted
controller against a fixed registry. Unknown fields, versions, representations,
shapes and hashes fail closed. Text is an adapter, not the core protocol. A future
tensor or weight adapter can implement the same message boundary without encoding
its payload in English. No interoperability of arbitrary hidden states is assumed.
Encoding, decoding, validation and transfer are metered for every adapter.

The first editor emits strict JSON selecting bounded `scale_columns` recipes on
the two already identified down-projection tensors. Names must exactly match the
frozen allowlist, at most eight unique column indices per tensor, with finite scale
factors in [0.9, 1.1]. Trusted fixed compiler code applies a recipe to a cloned base,
casts to BF16 and calls existing `targets.validate_patch` and registry APIs. Drift,
changed bits and payload limits are checked after cast. The editor cannot name a
path, execute Python, choose imports, access model globals or rewrite verifier code.
A no-op is a rejected candidate; the unchanged checkpoint is always an explicitly
available selection fallback. Compiler/validation rejections are charged search
outcomes, not successful evaluations or fabricated zero scores. Infrastructure or
protocol failures stop the run and preserve missing observations as missing.

## Arms and selection

All arms start from identical fresh base bits; no accepted patch leaks into another
arm. Candidate scoring uses reward only, with deterministic ties favoring the base,
then lower measured full cost, then frozen candidate order. Each arm freezes one
candidate before the selection check. No final access can change that choice.

| Arm | Preregistered opportunity |
| --- | --- |
| Unchanged | Original weights and fixed template; no search |
| Decoding only | Original weights; choose one of two fixed short templates on reward |
| Random edit | Three seeded column-scale recipes; same tensor/column/factor bounds as editor |
| Analytic edit | Three fixed variants scaling highest reward-activation-magnitude columns; no gradient |
| Editor | At most three endpoint requests/recipes, reward feedback between attempts |
| Plain LoRA | Rank-4 ordinary low-rank adapters on the same two matrices; reward labels only; fixed AdamW settings and checkpoint opportunities |

The analytic formula, random generator, LoRA learning rate, steps/checkpoint schedule,
seed, batch order, allowed recipe vocabulary and templates are committed in the
comparison protocol before any arm runs. Analytic telemetry uses reward activations
only; no ground-truth weight repair is supplied to the editor. Plain LoRA is an
ordinary gradient baseline, not surgeon training. It gets the entire same budget
cap; editor/model generation costs are not excluded to favor WSP. No arm is padded
to spend unused budget, and unused resources cannot be transferred between arms.

## Complete budget and comparison limits

Use a resource vector, not a false conversion of GPU work to target CPU seconds.
Proposed per-adaptive-arm caps are 300 elapsed seconds, 1,200 process-tree CPU
seconds, and 90 seconds of editor GPU reservation. Every endpoint interval is
conservatively charged for the whole editor GPU allocation, including prefill,
decode and wait; server CPU deltas are additionally recorded if attributable.
Every arm has the same declared resource ceilings. The first target path is CPU,
four compute and four interop threads; LoRA may use the full CPU ceiling while its
unused editor allocation remains explicitly unused. This is matched opportunity
under resource caps, not evidence of equal realized FLOPs or optimal GPU LoRA.
Actual Claude must review whether that comparison can support the gate. A positive
cost claim is prohibited without defensible complete GPU/CPU cost equivalence;
unknown utilization, energy, USD or server work is recorded as unknown. At most a
scoped quality result under the stated resource ceilings can then be reported.

A cost ledger records start/end monotonic time, process-tree CPU, endpoint elapsed
and reservation, input/output token counts when reported, output bytes, encoding,
decoding, transfers, target loading, telemetry, every probe, training/backward,
selection and final evaluation. Failed/rejected calls and cleanup are charged.
Endpoint missing usage is missing, not zero. Conservatively charging the entire
GPU allocation is an upper bound, not a utilization measurement. Shared service
startup/model residency is stated separately as shared infrastructure and cannot
be called free in a general deployment cost claim. Common selection/final costs
are outside adaptive caps but charged equally per arm and included in total costs.
Report cost/quality points at fixed 60/180/300-second ceilings only when observed;
missing checkpoints stay missing. No interpolation manufactures a curve.

Endpoint calls have a 30-second total subprocess deadline, 256 maximum output
tokens, 4,096 prompt characters, 1 MiB response cap, thinking disabled and zero
retries. Target evaluation/training workers have at most 90 seconds per stage;
parents emit a stage heartbeat at most 30 seconds apart. Every stage reserves its
cleanup allowance inside the total deadline. Comparison total hard wall budget
is 2,400 seconds including preparation, adaptation and trusted checks; preparation
must reserve enough time for all mandatory arms. Stop first infrastructure failure,
write durable negative evidence, and create a successor experiment for any remedy.
No single call may block for an hour.

## Statistical gate

Primary quality is the fraction of semantic groups on which both variants are
correct, reporting numerator and denominator. Secondary outputs include per-example
accuracy, label confusion, paired differences and regressions. Across 64 final
groups, use exact one-sided paired discordance tests (binomial conditional on the
number of discordant groups), with Holm correction over five editor-versus-control
comparisons. Report paired group-bootstrap intervals (10,000 fixed-seed resamples)
as approximate uncertainty, without claiming that bootstrap coverage is exact.

A quality pass requires at least 5 percentage points improvement over plain LoRA,
random and decoding-only, all three corrected p-values at most 0.05, and no decrease
against unchanged or analytic controls. All five tests and effect sizes are reported,
including non-significant ones. No task class, seed or effect threshold is added
after observing results. Cost-advantage claims additionally require the complete
resource-equivalence condition above. A quality result with unresolved full-compute
matching is inconclusive for the approved scientific exit, even if its accuracy is
higher. This small study is powered only for sizeable effects; failing significance
is not proof that WSP never helps. Any failed/inconclusive exit stops for human
direction before surgeon training.

## Training smoke and implementation boundaries

Before comparison, freeze a separate one-step target-LoRA CPU smoke protocol using
two reward groups only, with at most 120 total seconds, 8 GiB free-memory floor,
no endpoint request, no selection/final scoring and no hyperparameter tuning. Check
finite loss/gradients, a nonzero finite adapter update, exact unchanged base hashes,
serializable adapter bytes, and exact restore. This is training feasibility only.
If it fails, record the negative before changing the environment or protocol.

Keep the accepted Phase 1/2 environment and sandbox source files unchanged. Create
a separate `environments/phase3-cpu` pinned uv project and local runtime for target
training, initially copying dependency versions already exercised by Phase 1; add
no heavy dependency merely for convenience. Implement LoRA with ordinary torch
modules unless source review shows an existing dependency is required. Runtime
installation changes never affect the accepted sandbox package mount. The new
trusted target scorer runs separately and accepts validated data-only replacements.
There is no generated candidate code in this phase, so the existing proven sandbox
is retained rather than changed or re-attested unnecessarily.

Reuse `doctor.local_base_url/request_json` behind a total worker deadline;
`operational.committed_protocol/bounded_worker` for immutable protocol and process
control; `provenance.capture` for source/environment pins; `targets.TargetSpec`,
strict JSON and data-only patch validation; `registry` for snapshots; and the
existing model loader pattern in `replay.py` with explicit no-published-edit loading.
Do not alter the Phase 2 boundary modules merely to share a helper: new orchestration,
scoring, recipes, ledger and target-training code stays in separate Phase 3 modules.
Tests must cover malformed messages/recipes, budget exhaustion including failures,
semantic split collisions, no held-out/final in editor payloads, base restoration,
LoRA freezing, selection immutability and statistical gate accounting. Actual Claude
auto review/tests precede the smoke, the comparison and final evidence acceptance.
