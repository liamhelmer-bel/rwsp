# rwsp

A local lab for **weight-space programming (WSP)**: an LLM agent inspects a small target model's
weights, writes an analytic patch (no gradient descent), and an isolated verifier scores it.
The project goal is to learn whether this beats ordinary fine-tuning, and to be ready to
train a "weight surgeon" model on rented GPUs if it does.

**Status (2026-11-08): design and ontology only. No experiment code has been written or run.**
Everything the idea rests on came from a Gemini conversation and is unverified until phase 0.

## Read first

| File | What it is |
|---|---|
| [`docs/superpowers/specs/2026-11-08-rwsp-lab-design.md`](docs/superpowers/specs/2026-11-08-rwsp-lab-design.md) | Design, review of the source plan, phases and gates, and the "ready to rent GPUs" checklist |
| [`ontology/GUIDE.txt`](ontology/GUIDE.txt) and [`ontology/knowledge.toml`](ontology/knowledge.toml) | Typed record of claims, findings, constraints, experiments, runs and results |
| [`AGENTS.md`](AGENTS.md) | Rules for AI agents working here |
| [`docs/sources/gemini-wsp-conversation.md`](docs/sources/gemini-wsp-conversation.md) | The original conversation (unverified source material) |

## Phases

0. Verify the claims, free memory, serve a local long-context model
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
