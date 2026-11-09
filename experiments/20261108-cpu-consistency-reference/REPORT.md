# CPU consistency reference — completion gate failed

The one authorized attempt stopped after the first base call timed out. It
produced **zero of eight valid reference traces**. The remaining seven calls,
including every patch-arm call, were not attempted. The summary's missing count
of eight counts unavailable valid completions; it does not mean eight workers
ran. Accuracy, paired difference and uncertainty are unavailable, not zero.
No grading was performed on the timeout output, and no retry ran.

The frozen [protocol](protocol.toml) was dated 2026-11-08. The actual attempt ran
from commit `c75f5e63229c1bc885d1da0cb2dd03721f5e8ae3` and its summary records
`2026-11-09T02:56:13.405166+00:00` (UTC). The local date remained November 8.
The [manifest](../../docs/phase1/cpu-consistency-reference-manifest.json) pins all
six raw/wrapper files and all twenty captured source/input/lock/protocol hashes
against their exact historical git objects. Existing frozen protocol, selection
and negative evidence are unchanged.

The first problem was `test/number_theory/417.json`, base arm, seed zero:

| Measurement | Observed value |
| --- | ---: |
| Prompt tokens | 45 |
| Generated tokens retained | 26,483 |
| Generation seconds | 3590.050935448002 |
| Call wall seconds | 3593.5960430289997 |
| Total runner seconds including preparation | 3596.557582657995 |
| Worker return code | 1 |
| Valid completions / expected | 0 / 8 |
| Peak worker RSS bytes | 4,029,284,352 |

Generation reached its 3590-second max-time setting before EOS or the 32,768-token
cap. It returned status `timeout` and finish reason `timeout`; this was a retained
partial generation, not a successful length-capped trace and not the parent's
3600-second worker kill. Token IDs and text are retained in raw/completion JSONL;
raw text is not reproduced here. The local repetition detector marked
`repetitive_end=true`, with repeated-fourgram position share 1.0. That is a local
sequence diagnostic, not a proof about answer correctness or all source runs.

Pre-generation tensor-only patch reconstruction passed. Both edited BF16 hashes
match the previously independently reviewed patch-integrity manifest, and both
live base tensor hashes match its original hashes. This corroborates tensor
integrity, not a completed patch-arm inference or math-quality result.

Worker diagnostics show the CPU reference PyTorch fallback path for causal convolution and gated-delta recurrence, with flash-linear-attention absent. These fallback kernels define this backend; installing an optimized implementation would require a separately pinned protocol. Their contribution to elapsed time was not isolated by profiling.

The observed generation rate was about 7.3768 tokens/s for this one failed
long math call; it is not a general throughput forecast. The controller verified
that the parent and worker PIDs were absent after exit and the primary Qwen
service remained active.

The approved stopping rule was followed: stop at first failure, no automatic
retry or budget/backend change. The eight-hour total allowance was not consumed
because the per-call completion gate failed first. The one-hour call bound was
a maximum time allowance, not a predicted useful completion time. There is no
frozen eight-trace oracle for the Phase 2 exact-token consistency check. Full
source replication remains deferred. Read-only Phase 2 design can proceed
independently; this result does not authorize bypassing implementation gates.
Any remedy or successor run must be chosen after this negative evidence is
recorded and reviewed, using a new frozen protocol where required.
