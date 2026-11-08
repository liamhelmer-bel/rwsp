# rwsp

A local lab for **weight-space programming (WSP)**: an LLM agent inspects a small target model's
weights, writes an analytic patch (no gradient descent), and an isolated verifier scores it.
The project goal is to learn whether this beats ordinary fine-tuning, and to be ready to
train a "weight surgeon" model on rented GPUs if it does.

**Status (2026-11-08): Phase 0 source audit and bounded doctor implemented; independent review pending. No model experiment
or training run has been performed.** Source-reported results remain distinct from local results.
See the [review and recommended changes](docs/superpowers/specs/2026-11-08-rwsp-review.md).
The [phase plan](docs/superpowers/specs/2026-11-08-rwsp-phase-plan.md) defines the fresh-agent
build and Claude auto review loop, deliverables and evidence gates for each phase.

## Read first

| File | What it is |
|---|---|
| [`docs/superpowers/specs/2026-11-08-rwsp-lab-design.md`](docs/superpowers/specs/2026-11-08-rwsp-lab-design.md) | Design, review of the source plan, phases and gates, and the "ready to rent GPUs" checklist |
| [`ontology/GUIDE.txt`](ontology/GUIDE.txt) and [`ontology/knowledge.toml`](ontology/knowledge.toml) | Typed record of claims, findings, constraints, experiments, runs and results |
| [`AGENTS.md`](AGENTS.md) | Rules for AI agents working here |
| [`docs/sources/gemini-wsp-conversation.md`](docs/sources/gemini-wsp-conversation.md) | The original conversation (unverified source material) |

## Phases

0. Audit primary sources, pin prerequisites and check local resources/endpoint
1. Replicate the paper's experiments locally
2. Build the environment: targets, pathologies, telemetry, sandbox, verifier, registry
3. Prompted orchestrator versus a plain LoRA baseline (the go/no-go for training)
4. Rental-ready packaging for SFT and GRPO
5. Deferred: weight tokenizer, context tiers, backbone self-edit

Tasks are tracked with Beads: `bd ready`, `bd show <id>`.

## Checks

```bash
python3 -m ontology.validate
python3 -m unittest discover -s tests
```

## Freeze evaluation splits

Prepare reward, held-out and final JSONL files under untracked `data/`. Each line has exactly
three nonempty string fields: `id`, `input`, `answer`. Use dataset-qualified stable IDs.
The trusted preparation process can freeze their byte hashes and check disjointness:

```bash
uv run python -m rwsp freeze-splits --reward data/reward.jsonl \
  --held-out data/held-out.jsonl --final data/final.jsonl \
  --manifest experiments/<experiment-id>/splits.json
uv run python -m rwsp verify-splits --reward data/reward.jsonl \
  --held-out data/held-out.jsonl --final data/final.jsonl \
  --manifest experiments/<experiment-id>/splits.json
```

Create the experiment directory first, then commit the manifest with the frozen protocol before
training. Creation refuses overwrite; verification detects changes. Exact input overlap is
checked after Unicode/line-ending/outer-whitespace normalization. Related problem families and
paraphrases still need dataset-level grouping. Keep final data inaccessible to the surgeon.

## Check the local execution path

```bash
uv run python -m rwsp doctor
uv run python -m rwsp doctor --smoke --timeout 30 --model qwen3.8-27b-rocmfpx
```

Doctor prints JSON operational observations and exits 0 on successful discovery/resources,
1 on endpoint/resource failure, or 2 for invalid arguments. `--smoke` adds one unscored chat
completion capped at 16 generated tokens; it needs nonempty content but does not grade it.
`--timeout` (0.1–60 seconds) is the total endpoint worker deadline, including discovery and
optional inference. Each response is capped at 1 MiB. Only HTTP loopback `/v1` bases are
accepted (`--base-url`); proxies and redirects are disabled. No credentials, environment values,
service controls or framework imports are used. `--disk-path` selects the filesystem to inspect.
Missing resource counters remain null with warnings and cause exit 1. Tool/device presence
is an indicator only; training backend support stays untested.

See the [Phase 0 record](docs/phase0/source-audit.md) and [evidence manifest](docs/phase0/manifest.json)
for source pins, classified claims, the live smoke snapshot and remaining Phase 1 prerequisites.
No scored experiment or training was performed. Freeze and commit protocols before scoring.
