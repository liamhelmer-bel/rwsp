# Phase 3: bounded local weight editing versus controls

Status: actual Claude design re-review GO at `4cfaa52`; deterministic independent data and parameters
are committed at `e06cdfa`. No Phase 3 model inference, training, selection or experiment has run. Beads `rwsp-8mu.4` and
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
is constrained three-label argmax at the first answer position, using the no-space
label IDs A=32, B=33, C=34. The three logits are promoted to FP32 for comparison;
record exact tie counts and break ties in A/B/C order. This is not unconstrained
greedy generation accuracy. This is a constrained
classification task, not unconstrained answer generation or a general math claim.
The base, edited and LoRA arms share exactly this scorer. The decoding-only arm
may choose between two preregistered semantically equivalent instruction templates
using reward only. It also tests a frozen grid of three-way label-logit bias
offsets, so a pure class-prior shift is a decoding control. Both templates and
all offsets are fixed before any scoring; no sampling or undisclosed prompt search.

A semantic group is the sorted pair of the two numerical sums, independent of
operand order, left/right reversal and alternative decompositions of each sum.
All representations of that pair belong to one split. Unequal groups contain
both orientations; equal groups contain two distinct generated inputs. Before
sampling, exclude any group that cannot supply two distinct inputs, including
the equality keys 20 and 98. Reject duplicate normalized inputs rather than
inflating the sample with repeated examples; this eligibility rule is frozen
with the generator, not repaired after seeing scores.
A fixed seeded generator stratifies on absolute sum difference: 0, 1–2, 3–9,
and 10–30, in equal group proportions. It chooses 16 reward groups, 16 held_out
groups and 64 final groups (two examples per group): respectively 4/4/4/4,
4/4/4/4 and 16/16/16/16 across those bins. Arithmetic labels are computed exactly. Group IDs, raw JSONL hashes,
normalized input hashes, counts and generator source hash are frozen and committed
before any target training or candidate selection. Existing `splits.build_manifest`
provides exact ID/input overlap checks. JSONL retains exactly its existing
`id`, `input`, `answer` fields, and split names are `reward`, `held_out`, `final`.
Group IDs and example-to-group membership live only in a new sidecar manifest
that checks semantic group disjointness. Individual sums and addend expressions
may recur across splits; report those overlap counts without pretending that pair
grouping removes all mathematical similarity. No public benchmark questions are copied. General
arithmetic and template knowledge may occur in pretraining; local split disjointness
does not remove that contamination risk.

The editor receives reward examples and reward-derived aggregates only. Selection
is a single preregistered trusted check after each arm has frozen one candidate.
Evaluate base and each frozen arm on all 16 held_out groups. Accept an arm only
if its group-all-correct count is at least the base count minus one group (6.25pp).
Reject means mark the arm `held_out_rejected` and retain the base only as an
explicit reporting fallback; no retraining, reselection or hyperparameter change.
An editor rejection or base fallback fails the scientific gate; controls are not
dropped when rejected and final reporting retains their frozen pre-rejection
candidates as well as fallback labels. Every scientific comparison uses each
control's frozen pre-rejection candidate, even when its held_out check rejects
it; fallback cannot weaken the control. Evaluate that candidate and the shared
unchanged base once on final, with both evaluations declared and charged; fallback
flags never select between final outcomes. Final is evaluated once,
after all arm selections and the selection report are committed. A failure after any final example is scored consumes the entire final split:
no partial aggregate or rerun, and successors exclude every group key in that
split. Only 77 eligible equal-sum keys exist in the current operand range, so repeated
experiments can exhaust that stratum; a new range is a new protocol. Its files and
answers never enter editor requests, training batches, patch bundles or feedback.
Trusted preflight may hash/validate all frozen data identities before the futility
check; futility forbids held_out/final model scoring or selection, not checksum reads.
The final latch precedes any final model scoring and follows a literal manifest-only
Git commit. That bounded callback commits only `docs/phase3/selection-v1.json`,
rejects unrelated staged changes, disables hooks for this fixed operation, verifies
the committed blob and revalidates executable/protocol source hashes. The original
code commit remains in provenance even though the manifest commit changes HEAD.
Do not print final content during implementation or tests. Trusted generated-data
construction may write it, but search and training APIs receive reward paths only.

## Human and machine interfaces

The human boundary accepts a free-text goal with a frozen protocol reference, for
example `python -m rwsp.search search --request "Improve short arithmetic comparisons within this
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
factors from the fixed grid {0.9, 0.925, 0.95, 0.975, 1.025, 1.05, 1.075, 1.1}. Trusted fixed compiler code applies a recipe to a cloned base,
casts to BF16 and calls existing `targets.validate_patch` and registry APIs. Drift,
changed bits and payload limits are checked after cast. The editor cannot name a
path, execute Python, choose imports, access model globals or rewrite verifier code.
A no-op is a rejected candidate; the unchanged checkpoint is always an explicitly
available reward-selection candidate; held_out rejection has a reporting fallback only. Compiler/validation rejections are charged search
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
| Decoding only | Original weights; reward-select fixed template and label-bias grid combination |
| Random edit | For every valid editor recipe, preserve tensor choice, column count and exact scale factors; randomize columns with a frozen seed |
| Analytic edit | Three fixed variants scaling highest reward-activation-magnitude columns; no gradient |
| Editor | At most three endpoint requests/recipes, reward feedback between attempts |
| Plain LoRA | Rank-4 ordinary low-rank adapters on the same two matrices; reward labels only; fixed AdamW settings/checkpoint opportunities; actual GPU training path |

The analytic formula, random generator, LoRA learning rate, steps/checkpoint schedule,
seed, batch order, allowed recipe vocabulary and templates are committed in the
comparison protocol before any arm runs. Proposed LoRA defaults are rank=4, alpha=4,
AdamW lr=0.001, weight_decay=0, seed=0, batch=2, with reward-scored checkpoints
after steps 1/2/4/8/16/32/64/128/256/512 when admitted by budget, stopping at
the sealed substantial cap of 32 epochs. This schedule and every hyperparameter
were committed before either training smoke; smoke losses cannot tune them. Smokes establish operational ability,
not hyperparameter search. If no editor recipe validates, no matched-random result
is invented: record the missing match and fail the scientific exit. Analytic telemetry uses reward activations
only; no ground-truth weight repair is supplied to the editor. Plain LoRA is an
ordinary gradient baseline, not surgeon training. It gets the entire same budget
cap; editor/model generation costs are not excluded to favor WSP. No arm is padded
to spend unused budget, and unused resources cannot be transferred between arms.

## Complete budget and comparison limits

Use a resource vector, not a false conversion of GPU work to target CPU seconds.
Per-adaptive-arm caps are proposed as 300 elapsed seconds, 1,200 charged CPU
seconds and 90 seconds of reservation of the same physical integrated GPU.
Both the editor and plain LoRA have actually usable GPU implementations: the
editor uses its existing endpoint; LoRA trains in a separate pinned ROCm runtime.
GPU phases are serial: no endpoint generation while target LoRA trains, and no
LoRA training while endpoint work remains. Idle model residency is stated separately
and treated symmetrically: both services may retain weights while synchronized/idle,
including common-CPU probes. GPU reservation spans the full live
GPU-work interval, including synchronization, pending work and cleanup, not merely
client wait or a forward-call timer. Unknown quiescence blocks the next GPU phase. Reward, held_out and final scoring all
use one common trusted CPU BF16 implementation, not GPU/CPU output comparisons.
The CPU LoRA fallback is portable engineering support, never a silent replacement
for the GPU baseline in a positive scientific comparison.

Before the comparison can be frozen, separate CPU and GPU one-step training smokes
must pass. No generation-throughput ratio is accepted as a bound on backward or
training compute. If GPU training fails, preserve that result before a successor
remedy; do not freeze a comparison that knowingly denies LoRA its GPU opportunity.
Quality claims are scoped to these fixed implementations under usable common
resource caps; they are not claims of equal realized FLOPs or optimal LoRA tuning.

Declare a prepared-service scope: before each adaptive arm clock begins its model
is resident and ready, with deterministic no-update reward-only warmup specified
in the protocol. LoRA preparation occurs immediately before its adaptive arm, after
editor adaptation, with a charged idle-service guard before GPU loading. This
ordering reduces simultaneous residency without changing the preparation opportunity. Record LoRA loading/transfer/warmup in a separate bounded
preparation ledger, alongside known editor configuration and historical startup
cost as unknown. The existing warm editor must not face a cold LoRA inside its
90-second allocation. Shared residency/preparation is not free in a deployment
claim; unknown historical startup precludes any general deployment-cost advantage.
A scoped quality comparison from prepared starting states remains possible.

Every endpoint interval is charged for the whole editor GPU allocation and a
conservative CPU upper bound of host logical CPU count times elapsed seconds,
including prefill, decode and wait. Record actual attributable service CPU deltas
if available, but do not replace that conservative charge with guessed utilization.
Trusted serial workers record process CPU and enforce remaining RLIMIT_CPU, with
integer-rounding/cleanup reserve; controller CPU is charged too. The endpoint
worker's total deadline is the minimum of 30 seconds, remaining GPU seconds,
remaining wall seconds and remaining CPU seconds divided by logical CPU count,
less explicit cleanup and mandatory-probe reserve. At 32 logical CPUs the 1,200
CPU-second ceiling permits at most 37.5 endpoint seconds before other costs; three
30-second calls are maxima, not an entitlement. Admit fewer or shorter calls when
necessary, and do not launch work that cannot fit. This conservative accounting cannot undercharge
WSP server CPU. `bounded_worker` alone enforces only wall/output limits; add actual
CPU enforcement and heartbeat in the Phase 3 resident supervisor. Workers may use
native threads but spawning subprocesses is rejected; no aggregate child-CPU claim is made.
Unused resources cannot be transferred between arms. No cost-advantage claim is
allowed from unknown energy, USD, utilization or startup figures.

A cost ledger records monotonic elapsed intervals, worker-process CPU including native threads, endpoint elapsed
and reservation, input/output token counts when reported, output bytes, encoding,
decoding, transfers, target loading, telemetry, every probe, training/backward,
selection and final evaluation. Failed/rejected calls and cleanup are charged.
Endpoint missing usage is missing, not zero. Conservatively charging the entire
GPU allocation and host CPU capacity is an upper bound, not a utilization measurement. Shared service
startup/model residency is stated separately as shared infrastructure and cannot
be called free in a general deployment cost claim. Common selection/final costs
are outside adaptive caps but charged equally per arm and included in total costs.
Report cost/quality points at fixed 60/180/300-second ceilings only when observed;
missing checkpoints stay missing. No interpolation manufactures a curve.

Endpoint calls have at most a 30-second total subprocess deadline, 256 maximum output
tokens, 4,096 prompt characters, 1 MiB response cap, thinking disabled and zero
retries. Target evaluation/training workers have at most 90 seconds per stage;
parents emit a stage heartbeat at most 30 seconds apart. Every stage reserves its
cleanup allowance inside the total deadline. Comparison total hard wall budget
is 2,400 seconds including preparation, adaptation and trusted checks; preparation
must reserve enough time for all mandatory arms. Stop first infrastructure failure,
write durable negative evidence, and create a successor experiment for any remedy.
Malformed completed editor replies are charged rejected attempts; they do not
silently receive retries. Client timeout is different: client termination does
not prove server cancellation. If bounded server quiescence cannot be established,
stop the comparison, mark remaining server cost unknown and preserve the negative
before continuing anything. Endpoint unreachable and protocol faults also stop.
No single call may block for an hour.

## Statistical gate

Primary quality is the fraction of semantic groups on which both variants are
correct, reporting numerator and denominator. Secondary outputs include per-example
accuracy, label confusion, paired differences and regressions. Across 64 final
groups, use exact one-sided paired discordance tests (binomial conditional on the
number of discordant groups), with Holm correction over five editor-versus-control
comparisons. Report paired group-bootstrap intervals (10,000 fixed-seed resamples)
as approximate uncertainty, without claiming that bootstrap coverage is exact.

An editor quality pass requires a real non-base validated replacement that passed
held_out. It must improve by at least 5 percentage points over each of plain LoRA,
matched random, decoding-only and unchanged weights, with each corresponding
Holm-corrected one-sided superiority p-value at most 0.05. All five tests use the
same explicit direction: editor group accuracy greater than control group accuracy;
the analytic comparison is included in the Holm family and reported, but only an
observed nonnegative difference is required against it (a descriptive regression
guard, not an inferential non-inferiority claim). No edit selected, editor held_out
rejection, missing mandatory control or incomplete final fails the scientific gate.
A base fallback can never become a WSP win because a control got worse.

Five percentage points is the effect floor, not the detectable effect. With 64
groups and five Holm tests, seven discordant wins and zero losses (10.94pp) give
p=1/128, whereas six wins and zero losses (9.375pp) cannot clear the first 0.01
threshold. Twelve wins and two losses (15.625pp) give p=106/16384. Report exact
conditional power limitations; effects near 5pp are not realistically detectable.

Before any adaptation or held_out/final access, evaluate the unchanged target on
reward only under the frozen comparison protocol. Continue only if 5 through 12
of 16 reward groups are fully correct, inclusive (31.25%–75%). Below/above the band,
record `task_uninformative` and stop without opening held_out/final. No difficulty
mix or threshold is tuned after seeing this reward score. This futility stop is
inconclusive, not a scientific rejection of WSP; changing task difficulty requires
a new experiment and fresh data discipline.

No task class, seed or effect threshold is added after observing results. Report
all five effects and tests, failed trials, rejected candidates and full costs.
Cost-advantage claims require defensible full-resource comparisons beyond the
prepared-service quality scope. Missing full-compute accounting means inconclusive
scientific exit, even if accuracy is higher. Any failed/inconclusive exit stops
for human direction before surgeon training.

## Training smoke and implementation boundaries

Before comparison, freeze separate one-step target-LoRA CPU and ROCm GPU smoke
protocols using two reward groups only, at most 120 seconds each, 8 GiB free-memory
floor for CPU and 32 GiB for GPU, no endpoint request, no held_out/final scoring
and no hyperparameter tuning. Check finite loss/gradients, nonzero finite FP32
adapter updates, exact unchanged base hashes and adapter save/restore. Scoring may
retain unmerged FP32 adapters under a separate baseline representation with exact
allowlisted A/B shapes, dtype, finiteness, byte limits and base hash checks; these
are data-only safetensors, never pickle or executable modules. Do not misroute FP32
adapters through the existing BF16 replacement ingress. If merged to BF16, validate actual changed bits and
reject no-op merges rather than calling them edits. Explicit use_cache=False avoids
in-place recurrent cache mutation during training; logits_to_keep=1 avoids full
sequence/vocabulary logits. A real backward pass through the pinned reference
linear-attention implementation is the operational feasibility gate. Source review
alone does not prove it works. If either smoke fails, record the negative before
changing the environment or consumed protocol. Both smokes precede comparison freeze.

Keep the accepted Phase 1/2 environment and sandbox source files unchanged. Create
separate `environments/phase3-cpu` and `environments/phase3-rocm` pinned uv projects
and local runtimes for target training, initially copying the respective dependency
versions and wheel hashes already exercised by Phase 1; add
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
