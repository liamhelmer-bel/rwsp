# RWSP Lab — design

Status: approved in scope by the user on 2026-11-07 ("option B, get to the point where we can
rent GPUs for training"). Split-manifest preflight implemented; no model experiments run.
The [phase plan](2026-11-08-rwsp-phase-plan.md) is the current execution authority and supersedes
this document's original phase gates and candidate-model assumptions. The
[Phase 0 source audit](../../phase0/source-audit.md) records immutable source/model pins and
operational evidence. Read the [subsequent review](2026-11-08-rwsp-review.md) for rationale.
Historical claims below are retained only where labelled as such. Source of the idea:
`docs/sources/gemini-wsp-conversation.md` (a Gemini conversation; its facts are **unverified**
until an ontology node says otherwise).

## 1. Goal

Build a local "weight-space programming (WSP) lab":

1. an environment in which an LLM agent inspects a small target model's weights and patches
   them analytically (no gradient descent), with the patch scored by an isolated verifier;
2. a prompted multi-agent loop (prober, surgeon, verifier, meta-orchestrator) that runs on local
   hardware and is compared against a plain-LoRA baseline;
3. everything needed so that the next step, SFT/GRPO training of a surgeon model, can run on a
   rented GPU with one reviewed command, a hard cost cap and no manual setup.

Non-goals (deferred, tracked as `phase-5-deferred`): a learned "weight tokenizer", 1M-token
context tiers, training a 27B model, a model that edits its own backbone.

## 2. What the source gets right and wrong

The three ideas bundled in the source are very different in difficulty:

| Layer | Content | Feasibility here |
|---|---|---|
| A | Replicate the paper: read small nets, sandbox-edit a 0.8B model | Feasible |
| B | Train a "weight surgeon" with SFT + GRPO | Feasible with a small model; 27B needs rented GPUs |
| C | Recursive self-modifying orchestrator, weight tokenizer, memory tiers | Research-grade; out of scope |

Phase 0 classified all four original Claim nodes against primary sources; see the
[audit](../../phase0/source-audit.md). The release is pinned to
`4d09ba6d6a7e891dd8063974dfe81b3d78e3494f`. The reported math edit is Experiment 8,
not Experiment 3; identification uses custom grid games, not MinAtar. Source-reported numbers
are verified as reports, not independently reproduced. Deferred model candidates remain unknown.

Defects found by reading the source's training plan (all recorded as `Finding` nodes,
evidence `design_review_finding`, i.e. by inspection, not execution):

1. **KL penalty scale.** `F.kl_div(..., reduction="batchmean")` divides by batch size, not
   token count, so KL grows with sequence length and `tau=0.05` is meaningless. Use a per-token
   mean over non-padding positions. It also materializes full-vocabulary probabilities.
2. **Sparsity metric contradicts the SVD example.** The example patch reconstructs a whole
   tensor, so every entry changes. An L0 penalty then reads it as fully dense, while the
   paper-style "0.016% of weights" counts changed tensors/parameters differently. Define one
   metric (changed tensors, changed parameters, relative Frobenius drift) and report all three.
3. **Untrusted code in the trainer process.** `exec()` of model output plus a name-based AST
   denylist (bypassable with `getattr`, `importlib`, `exec`; false positives on harmless names).
   The patch runner must be a separate process with no network, a timeout and memory limit.
4. **Reward can be gamed through the evaluation set.** 64 GSM8K problems carry roughly
   ±6 points of sampling noise, and the same batch is both the reward and the report. Use
   disjoint reward / held-out / final splits, greedy decoding, fixed seeds, frozen before training.
5. **Synthetic "corrupt then repair" SFT data teaches inversion of its own corruption.** The
   teacher is shown the ground-truth patch before writing its reasoning (rationalization), and the
   telemetry script already does the diagnosis. Prefer naturally occurring defects and
   rejection-sampled trajectories from real search.
6. **No baseline.** The plan never asks whether WSP beats a plain LoRA fine-tune of the target
   on the same task for the same cost. This comparison decides whether layer C is worth anything.
7. **API mismatch.** `trl.GRPOTrainer` reward functions do not receive `target_model` or
   `val_eval_fn`; they must be closures or dataset columns.

## 3. Constraints

- The original early snapshot reporting no server is superseded by the dated Phase 0 audit:
  an existing ROCmFP4 Qwen alias responds to discovery and a tiny unscored completion. Memory
  remains shared and volatile; recheck before loading anything. Context metadata is not throughput.
- Local = ROCm or CPU, rented = CUDA; select and pin a compatible backend for each protocol.
- Current quantized inference does not prove training feasibility. Tiny target CPU/ROCm operational
  checks belong in Phase 1 before heavier runs; a new MoE and 27B training are not prerequisites.
- Renting GPUs is an outward-facing spend. It always needs explicit human approval per rental.
- The surgeon must never have write access to its verifier or held-out data.

## 4. Architecture

The human frontend accepts human-language instructions and presents understandable reports and
approval choices. This layer is separate from communication among LLMs: the user explicitly
permits weights, typed tensors and other efficient mechanisms instead of prose. Patch/verifier
interfaces validate typed artifacts regardless of transport; orchestration messages can refer to
those artifacts. Start with text as a measured baseline, then compare alternative communication
paths with complete encode/decode/transfer/compute accounting and unchanged data isolation.
Cross-model hidden-state compatibility must be demonstrated, not assumed. This requirement does
not defer all weight-space communication to Phase 5 and does not add a frontend build to Phase 0.

Package `rwsp/` (the implemented stdlib CLI uses this root layout) (created as each phase needs it, not before):

| Component | Purpose | Depends on |
|---|---|---|
| `targets` | Load and pin target models (HF revision hash), tensor-level read/patch API | — |
| `pathologies` | Inject and catalogue defects (natural ones preferred) with ground truth | targets |
| `telemetry` | Per-tensor norms, singular values, activation probes, as compact tables | targets |
| `sandbox` | Run a candidate `apply_weight_patch(model)` in an isolated subprocess | targets |
| `verifier` | Score a patch: task delta on held-out splits, per-token anchor KL, sparsity metrics | sandbox |
| `registry` | "Weight git": content-addressed safetensors deltas, lineage, revert | targets |
| `orchestrator` | Bounded roles with transport-neutral messages and artifact references; local text endpoint is the initial baseline | all above |
| `training` | Trajectory dataset builder, reward adapter (same code as `verifier`), SFT/GRPO entry points | verifier |
| `remote` | Provider-agnostic SSH runner: push spec + code, run in container, pull artifacts | training |

Data flow for one episode: orchestrator asks `telemetry` for evidence about a target, the surgeon
emits a patch, `sandbox` applies it to a scratch copy, `verifier` (separate process, held-out
data) returns scores, `registry` records accepted deltas, and the whole episode is written to
`runs/<id>/` (untracked) with a manifest committed under `experiments/`.

Experiment records: `experiments/<yyyymmdd>-<slug>/{protocol.toml, REPORT.md, manifest.json}` are
tracked (protocol frozen before the run; manifest lists artifact paths, sizes, sha256, code
commit, model revisions, seeds, hardware). Bulk outputs live in `data/` and `runs/`, which are
untracked; git is not a dataset backup.

## 5. Phases and gates

Each phase has a go/no-go gate. If a gate fails, stop and record why in the ontology before
deciding what next.

The [phase plan](2026-11-08-rwsp-phase-plan.md) defines current detailed gates:

0. **Source audit and operational preflight.** Classify Claims, pin essential sources/models/data,
   test bounded stdlib doctor and record resources/endpoint evidence. No mandatory 128K prompt.
1. **Frozen trusted replay and identification.** Distinct source-sampled and greedy protocols,
   preregistered budgets/tolerances/stopping rules and frozen reference outputs. A failed gate or
   material gap needs human direction before Phase 2. Public replay data is consumed evaluation.
2. **Environment.** Validate against Phase 1 references; prove fail-closed OS isolation, trusted
   tensor ingress, rejection of bad patches, fresh-process evaluation and rollback.
3. **Bounded search versus controls.** Complete accounting and preregistered comparisons with
   target-LoRA, random edits and decoding controls. Negative gate stops for human direction.
4. **Rental readiness.** Reviewed tiny local surgeon-training pipeline and pinned, secret-safe
   spec/estimate. Actual spend requires specific approval and provider-enforced billing expiry.
5. **Deferred research.** Scope approval only after a clear Phase 3 win.

These replace the original requirement to install a MoE and answer 128K tokens, the mistaken
Exp3 math-edit gate, and the original ordering that postponed trusted replay until Phase 2.

## 6. Definition of "ready to rent GPUs"

1. **Run spec.** `runs/<id>/spec.toml` fully determines a run: code commit, container digest,
   model and dataset revisions (hashes), seeds, eval-split hashes, wall-clock and USD caps.
2. **Reproducible image.** CUDA container built from a pinned `uv` lockfile; the same code runs
   locally on ROCm or CPU with a tiny model, smoke test under 10 minutes.
3. **Provider-agnostic runner.** `rwsp remote` uses plain SSH + docker on any Linux host with an
   NVIDIA GPU; no provider SDK lock-in. It pushes spec and code, runs, pulls artifacts, and writes
   a manifest with hashes.
4. **Cost guard.** Hard billing cap enforced by provider termination or external rental expiry, a dry run showing
   expected GPU-hours and USD, and a required human confirmation before any rental.
5. **Secrets.** Tokens come from remote environment variables only; never in the repo, spec or logs.
6. **Training bridge.** Trajectory JSONL with a versioned schema; reward function is the verifier
   code run through the sandbox; thin TRL (or verl) adapter; a 1-step GRPO smoke test passes
   locally on a tiny model.
7. **Ingestion.** `rwsp ingest runs/<id>` drafts `Run` and `Result` ontology nodes; the validator
   passes.
8. **Frozen evaluation.** Held-out and final splits and the scoring protocol are hashed and
   committed before any training run.

## 7. Ontology and agent workflow

`ontology/` follows the polytrader pattern: a typed graph (`knowledge.toml`), a validator
(`python -m ontology.validate`), and a dated narrative (`GUIDE.txt`). It is stricter in two ways:
each class may only carry specific evidence classes (a `Claim` from the transcript can never be
stored as a measured `Result`), and a `Result` must derive from an `Experiment` or `Run`.
`AGENTS.md` tells agents to read the ontology first and update it when verified evidence changes
a conclusion. Task tracking uses Beads (`bd`), one issue per phase plus follow-ups.

## 8. Risks and open questions

- Source claims may be partly or wholly wrong; phase 0 exists to find out cheaply.
- ROCm support for the integrated GPU in PyTorch/vLLM may be rough; CPU fallbacks and small
  targets keep phases 1–3 unblocked.
- Open: which GPU provider and what budget cap (needed only at phase 4; do not rent before then).
- Existing local editor is operational; its byte identity is pinned but conversion provenance remains
  unverified. No new MoE is required for the next identification diagnostic.
- Shared memory and CPU/ROCm training feasibility must be rechecked under each frozen resource budget.
