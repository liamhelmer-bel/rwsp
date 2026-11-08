# Phase 0 source audit — 2026-11-08 UTC

This audit verifies what primary sources say. It does not independently reproduce their results.
The [phase plan](../superpowers/specs/2026-11-08-rwsp-phase-plan.md) supersedes the original design's
128K prompt, new MoE installation, and experiment-number assumptions. No scored experiment ran.
Source snapshots and operational evidence are listed by size and SHA-256 in [manifest.json](manifest.json);
bulk snapshots remain under ignored `artifacts/phase0/` and may be absent on another checkout.

The released repository is pinned to
[`4d09ba6d6a7e891dd8063974dfe81b3d78e3494f`](https://github.com/RikiyaT/lm_understand-logs/tree/4d09ba6d6a7e891dd8063974dfe81b3d78e3494f).
The [authors' post](https://rikiyat.github.io/blog/weight-space-programming/) is a research blog.
Neither its publication nor its released logs establish independent replication.

## Every existing Claim

| Ontology ID | Classification | Primary evidence and boundary |
|---|---|---|
| `claim-local-minatar-3of4` | Task attribution contradicted; local result, identity and timings unverified | [Exp1 README](https://github.com/RikiyaT/lm_understand-logs/blob/4d09ba6d6a7e891dd8063974dfe81b3d78e3494f/exp1_which_game/README.md) describes four custom 10×10 grid games, 17,253-weight MLPs, and GPT-6 Astra identifying all four. MinAtar belongs to Experiment 5. This does not disprove a private local 3/4 attempt, but no primary evidence for it was found. |
| `claim-qwen35-08b-math-edit` | Verified as source-reported; independently measured result absent | [Exp8 README](https://github.com/RikiyaT/lm_understand-logs/blob/4d09ba6d6a7e891dd8063974dfe81b3d78e3494f/exp8_math/README.md) reports MATH-500 7.9%→48.1%. [p50c manifest](https://github.com/RikiyaT/lm_understand-logs/blob/4d09ba6d6a7e891dd8063974dfe81b3d78e3494f/exp8_math/runs/p50c/edit/manifest.json) reports 130,188 changed BF16 entries in selected columns of two MLP matrices, with base/edited tensor hashes. Sampling, four answers per problem and a 32,768-token cap differ from greedy scoring. |
| `claim-model-names` | Partly verified; other candidates explicitly deferred/unknown | The pinned [Qwen3.5-0.8B card](https://huggingface.co/Qwen/Qwen3.5-0.8B/tree/2fc06364715b967f1860aea9cf38778875588b17) and [Qwen3.8-27B card](https://huggingface.co/Qwen/Qwen3.8-27B/tree/37561816e66b5b9153b1b64c10968c18c1e6f4a0) exist. The released README identifies its editor as `gpt-6-astra`; that verifies source usage, not current API access. Gemma 3 270M is a source follow-up and is not needed for the first replay. Qwen 3.6 35B-A3B, Kimi K3.1 Pro, DeepSeek-V4.1-Flash, Nemotron 3 Ultra and Gemma 4 remain unknown/deferred: none is a next-run dependency, and no availability, size, architecture, timing or licence claim is adopted. |
| `claim-timing-and-vram` | Unverified and not a prerequisite | The Exp1 release's recorded wall times concern a different editor. There is no primary measurement of the transcript's local 24–26 GB/45–65 minute claim here. Doctor's resource counters and tiny completion cannot validate those figures, long-context throughput, or training feasibility. |

## Minimum next-run prerequisites

**Raw-weight identification:** use the pinned Exp1 description and actor text, with a fresh local
conversation per preregistered item. Those source prompts are roughly 74K tokens under the source
editor's tokenizer; the local tokenizer's count, context fit, bounded budget and any subset must be
frozen before running. Do not force a 128K prompt. Keep the answer key outside editor inputs.
The local editor differs from the published one: this is an identification diagnostic, not an exact
replication. Source logs/data/networks use CC BY 4.0; author scripts use MIT. See the pinned
[LICENSE](https://github.com/RikiyaT/lm_understand-logs/blob/4d09ba6d6a7e891dd8063974dfe81b3d78e3494f/LICENSE).
No new editor weights are needed for this diagnostic.

**Published-patch replay:** target `Qwen/Qwen3.5-0.8B` at
`2fc06364715b967f1860aea9cf38778875588b17`, Apache-2.0, as explicitly named in pinned
[`apply_edit.py`](https://github.com/RikiyaT/lm_understand-logs/blob/4d09ba6d6a7e891dd8063974dfe81b3d78e3494f/exp8_math/code/apply_edit.py).
Its source-pinned p50c `edit.npz` plus `manifest.json`, and inspected `apply_edit.py`/`st_numpy.py`,
are the reconstruction inputs. Validate both base and rebuilt BF16 tensor hashes. The public
checkpoint includes vision components; the source used a text-only export with identical named
language tensors. A compatible text-only load/export, tokenizer/chat template and BF16 evaluation
path must be tested and pinned in Phase 1. No weights were downloaded in Phase 0.

The minimal replay dataset is `HuggingFaceH4/MATH-500`, `test`, revision
`6e4ed1a2a79af7d8630a6b768ec859cb5af4d3be`. Its pinned card links to OpenAI's PRM800K MATH
split and provides no explicit licence declaration. PRM800K and the original
[Hendrycks MATH repository](https://github.com/hendrycks/math/blob/main/LICENSE) publish MIT
licences; the derivative dataset's precise licence/provenance attribution remains to be recorded
before ingestion. Do not silently apply the release's CC BY licence to third-party benchmark data.
The source evaluator loads MATH-500 without a revision; Phase 1 must compare the pinned data's
IDs/answers to released records before claiming exact replay. Freeze converted byte/split hashes.
Other Exp8 benchmarks and practice datasets are deferred, outside this minimal replay.

**Environment:** Phase 0 uses Python 3.11+ standard library only (`pyproject.toml` has no runtime
dependencies). Reconstruction needs NumPy; target loading needs a compatible pinned PyTorch,
Transformers and safetensors stack. The source sampled evaluator uses vLLM; its grader names
math-verify 0.9.0, latex2sympy2_extended 1.11.0 and antlr4-python3-runtime 4.13.2. These are
requirements to resolve and lock in Phase 1, not packages installed or verified by this audit.
Source scripts refer to external `weightenv`/`mcqa` modules and placeholder paths; they cannot be
assumed to run unchanged. Build inspected adapters and identify these gaps before protocol freeze.
CPU/ROCm inference and exact source numerical equivalence remain untested. Perform bounded tiny
operational loads under a frozen resource spec before selecting an evaluation backend; a CPU
fallback is possible in code but has no established full-replay runtime budget yet.

**Current local editor identity:** `/proc/3401/cmdline` supplied only the model, draft, alias and
context flags for this observation; executable is the existing ROCmFP4 `llama-server`. Configs
were inspected by allowlisted lines; no `.env` or credential file was read. GGUF metadata claims
Qwen3.8-27B, `qwen35` architecture and Apache-2.0. Its referenced Hub model exists at
`37561816e66b5b9153b1b64c10968c18c1e6f4a0`; that does not establish the revision used by this
conversion. Conversion lineage, quantizer source revision and a verified upstream-to-GGUF link
remain unknown. For the local diagnostic use the exact local artifact hashes below and label the
editor as a local artifact of unverified conversion provenance; do not claim upstream-equivalent
weights. If the protocol requires authenticated upstream identity, resolve that gap first.

| Local file | Bytes | SHA-256 |
|---|---:|---|
| `Qwen3.8-27B-ROCmFP4-FAST.gguf` | 14,562,236,384 | `fb89c78d2be91cdb68eaaaa45b1270710bf34aa721dc1f0b9e3aa7b98d2e1da9` |
| `mtp-Qwen3.8-27B-Q4_0.gguf` | 1,680,271,648 | `051a1764cff8c4f3ee6ae8b00593a0364c7539c67fa50ffc58f3f96509fca38e` |

## Operational exit record

At `2026-11-08T06:45:41.877944+00:00`, `python3 -m rwsp doctor --smoke --timeout 30`
returned status `ok`, discovered `qwen3.8-27b-rocmfpx` and received nonempty content from one
unscored completion capped at 16 tokens. It does not grade the reply. The server stayed running;
no service, model, GPU allocation, dependency or context setting was changed.
The x86_64 host reported 32 logical CPUs, 134,153,601,024 bytes total RAM and
44,310,261,760 available; disk reported 212,291,866,624 bytes free. `/dev/kfd` and `/dev/dri`
exist; ROCm tools, uv, Docker and bubblewrap are on PATH. `nvidia-smi` and `llama-server` are
not on PATH, despite the running server using an absolute executable path. These are indicators,
not framework availability, device allocation, sandbox security, training capacity or performance.
Memory is shared and volatile; recheck immediately before any model load.

Phase 0 has a usable endpoint path and classified claims. Phase 1 prerequisites remain explicit:
resolve derivative data attribution, lock compatible model/grader dependencies, prepare source
adapters, smoke CPU/ROCm within budgets, then freeze/commit separate sampled replay and greedy
protocols plus data manifests before scoring. Public MATH-500 is consumed reference evaluation,
never future search reward, held-out selection or blind final data. Reserve independent future
splits and record possible pretraining contamination. No research gate has passed. Independent
Claude review and any required fixes precede Phase 0 closure.

## Validation handoff

`python3 -m unittest discover -s tests`: 28 tests pass, including discovery, real HTTP
failure/malformed/oversized/redirect responses, refused connections, proxy bypass, trickle/slow
wall-clock deadlines, bounded smoke shape, missing resources, CLI exit codes and compatibility
with split freeze/verify. `python3 -m ontology.validate`: 43 typed nodes and 51 edges valid.
`git diff --check` passes. Post-R1 `ripwire rwsp --quality-delta` exits 0 against
`e92dcea` with zero regressions and zero new-symbol findings. The earlier full implementation
check flagged the urllib redirect callback's required seven-argument signature and dynamic
dispatch; the redirect test exercises that callback.
Source snapshots are intentionally excluded from the scoped implementation quality check.
The independent reviewer owns final acceptance; these checks do not establish a scientific result.

The pre-R1 dirty review candidate repeated the same bounded unscored smoke at `2026-11-08T06:53:50.790313+00:00`
and returned `ok`. Both observations are retained separately. The manifest pins exact
implementation bytes for this second snapshot; the first predates refactoring and has no
contemporaneously captured code hash. Its baseline commit is an ancestor, not the doctor code.

Post-R1 robustness fixes reject malformed worker JSON/result status without echoing worker output,
and run the standalone worker with Python isolated mode, independent of caller directory and
PYTHONPATH. Regression tests cover malformed zero-exit workers and injected module/sitecustomize
files in a different caller directory. The total wall deadline still includes process startup;
no startup allowance was added because it would weaken the stated bound. A 0.1-second budget may
legitimately time out. Requiring classification in the general ontology validator is deferred:
all current Claims are classified, and this fix keeps the validator schema outside Phase 0 scope.

A separate post-R1 operational smoke at `2026-11-08T06:57:57.452296+00:00` returned `ok`;
`doctor-r2.json` and its exact code hashes are recorded separately from both earlier observations.
The model and service configuration were unchanged; this remains unscored operational evidence.

## Final Phase 0 acceptance

Final independent Claude auto review (Opus 5.5) passed with 28 tests and ontology validation.
See [review record](../reviews/2026-11-08-phase0.md). Dirty-code descriptions above refer to
capture time; the final implementation bytes equal commit `2bff5ea`. Phase 0 operational
readiness is accepted. Phase 1 scientific gates remain unpassed.
