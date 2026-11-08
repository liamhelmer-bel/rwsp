# RWSP Lab — design

Status: approved in scope by the user on 2026-11-07 ("option B, get to the point where we can
rent GPUs for training"). Split-manifest preflight implemented; no model experiments run.
Read the [subsequent review](2026-11-08-rwsp-review.md) for source corrections, current hardware
observations and recommended protocol changes before using the original gates below. Source of the idea:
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

Verified so far (2026-11-08): the cited repo `RikiyaT/lm_understand-logs` exists (about 1.1k
stars, last push 2026-10-29). Not verified: the paper's numbers, every model name and version in
the transcript, and every timing. They are recorded as `Claim` nodes with evidence
`source_claim_unverified`.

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

- Local machine (observed 2026-11-08): Ryzen AI Max+ 395 / Radeon 8060S, 124 GiB unified memory
  of which about 40 GiB was free (other work was using ~84 GiB), 200 GB free disk, ROCm tooling,
  no NVIDIA GPU, `ollama` with only an embedding model installed, no `llama-server`.
- Local = ROCm, rented = CUDA, so code must be device-agnostic and dependency-pinned.
- Training a 27B model locally is not realistic. Local orchestrator candidates are MoE models with
  about 3B active parameters; targets are 0.8B or smaller.
- Renting GPUs is an outward-facing spend. It always needs explicit human approval per rental.
- The surgeon must never have write access to its verifier or held-out data.

## 4. Architecture

Planned package `src/rwsp/` (created as each phase needs it, not before):

| Component | Purpose | Depends on |
|---|---|---|
| `targets` | Load and pin target models (HF revision hash), tensor-level read/patch API | — |
| `pathologies` | Inject and catalogue defects (natural ones preferred) with ground truth | targets |
| `telemetry` | Per-tensor norms, singular values, activation probes, as compact tables | targets |
| `sandbox` | Run a candidate `apply_weight_patch(model)` in an isolated subprocess | targets |
| `verifier` | Score a patch: task delta on held-out splits, per-token anchor KL, sparsity metrics | sandbox |
| `registry` | "Weight git": content-addressed safetensors deltas, lineage, revert | targets |
| `orchestrator` | Prober / surgeon / verifier / meta roles over an OpenAI-compatible local endpoint | all above |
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

0. **Verify and prepare.** Read the paper and repo; check each `Claim` against it; free memory;
   build a ROCm `llama.cpp` (or use ollama) and serve a local MoE with a 64–128K context.
   *Gate:* claims classified (verified / contradicted / unverifiable); a local model answers a
   128K-token prompt.
1. **Replicate.** Run the repo's exp1 (which game, raw weights) and a small exp3-style sandbox
   edit on the 0.8B target with a local agent. *Gate:* at least one result reproduced within
   stated noise, or a documented reason the gap is too large.
2. **Environment.** `targets`, `pathologies`, `telemetry`, `sandbox`, `verifier`, `registry` with
   tests. *Gate:* the verifier reproduces the paper's reported delta from the paper's own patch,
   and rejects deliberately bad patches (NaN, no-op, KL blow-up, forbidden process access).
3. **Prompted orchestrator vs baseline.** Role loop with no training, compared with plain LoRA on
   the same tasks, equal compute budget. *Gate:* WSP wins on cost or quality for at least one task
   class; otherwise stop before spending on training.
4. **Rental-ready.** See section 6. *Gate:* every checklist item passes on local hardware with a
   tiny model, and a dry run prints the GPU-hours and USD it would use.
5. **Deferred.** Weight tokenizer, context tiers, backbone self-edit. Revisit only on a clear
   phase-3 win.

## 6. Definition of "ready to rent GPUs"

1. **Run spec.** `runs/<id>/spec.toml` fully determines a run: code commit, container digest,
   model and dataset revisions (hashes), seeds, eval-split hashes, wall-clock and USD caps.
2. **Reproducible image.** CUDA container built from a pinned `uv` lockfile; the same code runs
   locally on ROCm or CPU with a tiny model, smoke test under 10 minutes.
3. **Provider-agnostic runner.** `rwsp remote` uses plain SSH + docker on any Linux host with an
   NVIDIA GPU; no provider SDK lock-in. It pushes spec and code, runs, pulls artifacts, and writes
   a manifest with hashes.
4. **Cost guard.** Hard cap enforced on the remote host (self-terminating), a dry run showing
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
- Open: which local MoE orchestrator model to serve (none installed yet); chosen in phase 0 after
  checking model availability and licence.
- Open: memory currently used by other processes (~84 GiB) limits context length until freed.
