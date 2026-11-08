# RWSP review and first implementation

The lab is worth building as a falsifiable experiment. The transcript does not establish that
training a weight surgeon is useful, or that recursive self-editing will work. Start with one
target, one editor, a trusted evaluator, and a reproducible comparison.

## Source audit

Primary sources inspected on 2026-11-08 UTC:

- [Authors' research post](https://rikiyat.github.io/blog/weight-space-programming/): the work
  is presented as a blog post. Weight identification uses custom grid games, whereas the
  network-writing experiment uses MinAtar. Those tasks should not be conflated.
- [Released repository README](https://github.com/RikiyaT/lm_understand-logs/blob/main/README.md):
  the math edit is `exp8_math`; `exp3_language` concerns language identification. The release
  excludes earlier prompt trials. Reported runs therefore do not establish a success rate
  over all attempts. A local editor run would be an extension of the published experiment,
  not a replication of its editor model.
- [Experiment 8 protocol and results map](https://github.com/RikiyaT/lm_understand-logs/blob/main/exp8_math/README.md):
  reports 7.9% to 48.1% MATH-500 using sampled decoding, multiple samples per problem, and
  a 32,768-token generation cap. The final edit changes selected columns in two MLP matrices.
  This verifies what the source reports; it does not independently reproduce the result.

The transcript's local-model identification scores, timings, memory requirements, and complete
candidate model list remain unverified. The running server proves a local artifact is available;
its alias alone does not authenticate upstream identity, licence, revision or fine-tuning support.

## Changes I recommend

1. **Separate replication from our own evaluation.** Replaying the published patch needs its
   original decoding, grading, precision and token limits. A greedy run gets a separate frozen
   protocol. Include a decoding-only control and repetition/truncation metrics to distinguish
   repair of looping from broader task learning. Do not require equality with a sampled score
   under greedy decoding. Use paired per-problem comparisons and cluster uncertainty by
   problem when there are multiple samples.
2. **Protect evaluation from adaptive selection.** Reward data is available during search.
   Held-out data selects checkpoints only at preregistered checkpoints; its scores never go
   back into surgeon prompts or training rewards. The final split is opened once for the
   frozen comparison, with no further patch selection. Separate checkpoint selection and
   blind reporting if the number of searches makes the held-out estimate optimistic. Keep
   related problems, target checkpoints and corruption families together across splits.
3. **Start with a single editor.** Multiple roles can be prompts in one bounded loop. Compare
   them later as an ablation. Do not make 128K context or a new MoE model prerequisites for a
   tiny weight-edit test; size context to the actual prompt and measure throughput first.
4. **Treat isolation as an OS boundary.** A subprocess under the same user can still read
   host data and modify files. Before executing generated Python, require namespace/container
   isolation, no network, no credentials or host home mounts, read-only input weights, a
   bounded output directory, and CPU/memory/process/time/output limits. If isolation cannot
   be established, refuse execution. Load only validated tensor data in the trusted evaluator;
   never deserialize agent-supplied pickle. A structured patch language can be the initial
   restricted interface, with Python enabled only after the sandbox passes adversarial tests.
5. **Use simple controls and complete costs.** Compare unchanged weights, decoding changes,
   random edits with matched size, deterministic spectral edits, and LoRA. Charge editor
   generation, probes, target evaluation, retries and patch search to WSP. Record wall time,
   device time, token budgets and hardware; active MoE parameter count alone is not a cost
   estimate or total-memory estimate. Report a cost/quality curve, not one handpicked win.
6. **Keep the two training problems distinct.** LoRA of the target is the baseline; training
   the surgeon is a later investment. The current quantized inference server does not prove
   that local 27B training is supported, but there is also no basis yet for declaring all
   local adapter training impossible. First measure a tiny local training path, then decide
   what actually needs rented hardware. Synthetic repairs are useful plumbing tests; hold out
   corruption families and do not call their inversion evidence of natural-defect diagnosis.
7. **Use constraints before shaping rewards.** Invalid/nonfinite edits and regressions should
   fail acceptance. Do not let formatting bonuses make a damaging patch profitable. Calibrate
   KL tolerances on controls; report its direction, mask and normalization. KL on a small
   anchor set is a measured proxy, not a guarantee of preserved capability. Define sparsity
   by observed changes after casting to the target dtype, not by names returned by the agent.
8. **Make rental caps enforce billing termination.** Killing a training process leaves the
   rented GPU bill running. A provider-neutral SSH runner needs an approved provider-specific
   teardown mechanism or an externally enforced rental expiry before calling its USD cap hard.

These recommendations are incorporated in the phase plan; no experiment gate has been claimed as passed.
The subsequent [phase plan](2026-11-08-rwsp-phase-plan.md) supersedes the original ordering. In particular, the published-patch
replay belongs in early replication, before investing in a trained surgeon.

## Observed local setup

At review time, `/v1/models` on `127.0.0.1:8000` responded with alias
`qwen3.8-27b-rocmfpx`, 27,320,697,856 parameters and configured/training context 262,144.
The process uses `/home/models/rocmfpx/build-strix-rocmfp4/bin/llama-server` with a ROCmFP4
GGUF and an MTP draft model. Service definition: `/home/models/qwen38-rocmfpx.service`.
The stop helper is `/home/models/stop-qwen.sh`. System RAM: 124 GiB total, about 41 GiB
available; the server's resident memory was about 26.5 GiB. Resident memory excludes some
GPU allocations and is not a full training budget. Memory and endpoint checks are operational
observations, not experiment results. The service was left running. The user authorizes stopping
this instance when a local model or training workload needs the resources.

## First implementation

`rwsp.splits` is a dependency-free trusted preflight. The CLI accepts three JSONL files, each
with exactly `id`, `input`, `answer` as nonempty strings. It rejects repeated IDs and inputs
within or across splits; input comparison normalizes NFC Unicode, line endings and outer
whitespace while preserving internal indentation. It records byte hashes, sizes and counts
without copying questions, answers or machine-specific paths into the manifest. Verification
recomputes the manifest, so answer changes and ordering changes also fail. Creation refuses to
overwrite a manifest.

This detects exact/normalized duplicates only. It cannot discover paraphrases, shared latent
templates, leaked pretraining examples or checkpoint-family overlap. Dataset adapters must
enforce those grouping rules. This tool neither freezes a protocol in git nor enforces surgeon
access controls; run it only from the trusted preparation/evaluation process.

The Python package starts at `rwsp/` so the standard-library test command and `uv run python -m
rwsp` work without a build backend. No model dependencies are installed at this stage.
