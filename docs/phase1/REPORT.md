# Phase 1 evidence and remaining reference gap

Phase 1 established pinned trusted replay adapters and a local target execution
path. The published math improvement has **not been reproduced**. Full sampled
and greedy math evaluation, decoding-only quality comparison and complete
per-problem answer references remain unmeasured. The user approved a narrower four-problem CPU engineering reference, but its
2026-11-09 UTC attempt failed on the first call. A separately approved ungraded 256-token prefix attempt subsequently returned
all eight traces, now accepted by actual independent Claude post-run review
as the same-CPU engineering reference. Phase2 repeat/security acceptance remains
outstanding. Operational success does not establish research replication.

The local identification diagnostic also failed its bounded completion gate:
its first item timed out after 900 seconds, with zero of four items completed
and the remaining three unattempted. The nonstreaming request returned no answer
or usage; accuracy and charged token counts are unavailable, not zero. Total
runner time was 931.052 seconds. The controller stopped the primary service,
verified inactive/dead with MainPID zero, then restored it active/running with
the intended alias. A separate bounded restoration journal corroborates systemd
start and model loading/listening under the restored PID. No retry ran. The [diagnostic report](../../experiments/20261108-identification-diagnostic-r2/REPORT.md)
and [manifest](identification-diagnostic-r2-manifest.json) retain exact evidence.

Server logs show approximately 708.13 seconds of prefill for 104867 progress
counter tokens; frozen tokenizer metadata counted 104871. No response arrived,
so these server counters cannot establish API usage equality, charged output or
a completed identification answer. The local diagnostic uses a different editor
from the release and establishes no source-editor replication.

The immutable source revision is
`4d09ba6d6a7e891dd8063974dfe81b3d78e3494f`, target revision
`2fc06364715b967f1860aea9cf38778875588b17`, and MATH-500 revision
`6e4ed1a2a79af7d8630a6b768ec859cb5af4d3be`.
[Input manifests](inputs.json), the [source audit](../phase0/source-audit.md) and
[preparation record](preparation.md) preserve attribution and configuration gaps.

Independent Claude tensor-only reconstruction matched both original and rebuilt
BF16 hashes for the two released p50c matrices and all 130,188 changed entries.
This verifies released patch reconstruction, not an accuracy improvement. The
[patch integrity manifest](patch-integrity-manifest.json) records exact tensor
hashes and review attestations. All 500 problem IDs match the pinned dataset in
both released arms; all 200 retained first-sample answer keys per arm match.
The other 300 historical keys per arm remain unavailable and unverified, as
recorded in the [dataset comparison](dataset-comparison.json).

Each run used a committed protocol and a separate authorized attempt. Historical
protocols and failures were preserved rather than rewritten:

| Operational check | Observed outcome | Evidence |
| --- | --- | --- |
| CPU BF16 eight-token smoke | Finite logits and successful generation | [Manifest](operational-manifest.json) |
| First ROCm smoke | Available-memory preflight failed before service or HIP initialization | [Report](../../experiments/20261108-rocm-operational/REPORT.md) |
| ROCm r2 smoke | Native LLVM output failure; no partial device gates survived | [Report](../../experiments/20261108-rocm-operational-r2/REPORT.md) |
| ROCm r3 smoke | BF16 matmul, exact target tensor roundtrip, finite logits and eight tokens passed | [Report](../../experiments/20261108-rocm-operational-r3/REPORT.md) |
| FLA smoke | Direct dispatched kernels and twelve nonzero output/state numerical checks passed, including cached and partial-chunk paths | [Report](../../experiments/20261108-rocm-fla-operational/REPORT.md) |

The first ROCm failure was resource contention, not evidence against BF16 support.
After user-authorized Semble termination recovered memory, r2 failed with
`LLVM ERROR: IO failure on output stream: File too large`. Its 1-MiB child file
limit is a plausible cause, not a proven attribution to a specific file or stage.
A separately frozen r3 increased the GPU child file cap, monitored parent output
and retained flushed gate markers. Dedicated service cleanup was verified. These
are trusted operational controls; hostile generated-code isolation remains Phase 2.

Three separate generic calibrations forced exactly 2,048 output tokens with EOS
suppression. None scored math or used benchmark/answer-key data:

| Backend | Generation seconds | Tokens/second | Evidence |
| --- | ---: | ---: | --- |
| CPU BF16, four threads | 117.643229 | 17.408567 | [Manifest](throughput-manifest.json) |
| Reference ROCm | 65.093212 | 31.462574 | [Report](../../experiments/20261108-rocm-throughput-r3/REPORT.md) |
| ROCm with FLA | 58.704208 | 34.886767 | [Report](../../experiments/20261108-rocm-fla-throughput/REPORT.md) |

Each backend has one short attempt, different generated streams, commits and
runtime environments/memory limits. Forced output included repetitive reasoning;
these timings do not measure useful reasoning, math quality, long-context speed
or variability. FLA's observed rate was 1.1088 times reference ROCm and 2.0040
times CPU. Causal convolution still used the reference implementation. FLA gate
time including cold JIT was 56.979 seconds in smoke and 2.247 seconds with retained
cache in calibration; synchronized generation timing excludes these gates while
full wall time includes them. The observed cache size is not a hard quota.

The released math token volume is 105,811,164. Dividing it by the short FLA rate
gives about 35 days; the maximum 131,072,000-token allowance at the FLA rate gives
about 43.5 days.
This is planning arithmetic with no batching, unknown long-context behavior and
omitted overhead, not a forecast. No full replay or further optimization is
scheduled by this report. The withdrawn 2,048-token pilots remain unrun: their
budgets were inadequate and most released answers exceeded that cap.

The trusted runners retain raw responses, verify tensor/input/source provenance,
separate source-sampled and greedy protocols, and account for grading failures,
missing answers, truncation, repetition and paired uncertainty. Unit tests do not
substitute for unrun experiments. Source text-only versus public full-checkpoint
loading, Transformers versus vLLM/RNG behavior and grading-scope differences
remain explicit limitations. MATH-500 is consumed public evaluation and cannot
become future reward, selection or blind-final data. No future task split data or
hashes were fabricated; they must be committed before selection or training.

The [independent review record](../reviews/2026-11-08-phase1.md) records actual
Claude Opus 5.5 auto-mode findings, corrections and rechecks. The full local test
suite uses the pinned CPU replay environment and requires neither ignored model
artifacts nor an active endpoint/GPU. The [next-stage proposal](next-stage-decision.md)
was explicitly approved by the user (see its dated addendum), deferring full
replication. That approval did not turn an incomplete attempt into a reference.

The [approved CPU reference attempt](../../experiments/20261108-cpu-consistency-reference/REPORT.md)
failed negatively on 2026-11-09 UTC: the first base generation returned a timeout
after 3590.051 generation seconds, with 26,483 tokens retained and no EOS.
Total runner time was 3596.558 seconds. Zero of eight valid traces completed;
seven calls were unattempted, and all eight valid oracle entries remain missing.
The raw timeout output was retained without grading; accuracy and paired effects
are unavailable, not zero. Local repetition was flagged (fourgram position share
1.0). Tensor-only reconstruction and live base hashes passed, but there was no
patch-arm completion in that long-reference attempt. The [attempt manifest](cpu-consistency-reference-manifest.json)
preserves exact raw files and historical code/input provenance. No retry or
remedy was selected by this report. Independent read-only Phase 2 design does
not require waiting on inference; implementing or claiming its consistency gate
still requires a reviewed reference decision. Full replication remains deferred.

The [ungraded prefix successor](../../experiments/20261109-cpu-prefix-reference/REPORT.md)
returned 8/8 valid length-capped prefixes in 226.384 seconds from 7af0eee on
2026-11-09 UTC, with zero missing or failure. All 2048 generated tokens and exact
live BF16 hashes are pinned in the [manifest](cpu-prefix-reference-manifest.json).
These are partial thinking traces; no math grader, accuracy or bootstrap was
used. All 21 historical code/input/lock/selection/protocol hashes were verified.
The completion gate passed, and the [independent post-run review](../reviews/2026-11-08-phase1.md)
accepted these exact eight stored traces. Phase2's exact-repeat/isolation acceptance
remains outstanding. This supplies an accepted short-prefix
engineering reference without clearing the earlier long-call failure or full
replication gap. No further run or retry was selected by this report.
