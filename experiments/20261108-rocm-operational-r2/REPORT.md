# R2 ROCm smoke: LLVM output failure

The single authorized R2 attempt ran from committed `f7a640aff28ab590364f79c4a21403e8c6ce79dc` and failed after5.026743411 seconds with exit1. Resource preflight observed121,312,944,128 available RAM bytes and189,563,920,384 free disk bytes, both above the frozen floors. The worker emitted no valid JSON. Captured stderr was:

```text
LLVM ERROR: IO failure on output stream: File too large
```

The child was configured with a1-MiB per-file RLIMIT_FSIZE. A compiler/cache output exceeding that limit is a plausible explanation, but the diagnostic does not identify a file or prove that attribution. This is an operational execution failure; it does not establish BF16 incompatibility. No partial child runtime/device gates survived. HIP initialization progress, BF16 matmul result, model allocation/forward progress, generated token count and allocation peaks are unavailable. No scored benchmark ran.

Service cleanup returned stop code5 and subsequently confirmed final state `inactive`. The attempt is consumed. No retry, backend/dtype change, further model execution or service change followed this failure. Conditional throughput-r2 is abandoned without execution because its smoke prerequisite did not pass. Original and R2 protocol bytes and earlier results remain unchanged.

The [tracked manifest](../../docs/phase1/rocm-operational-r2-manifest.json) records exact raw/summary/wrapper digests, historical source/lock/protocol hashes, parent versions, resource snapshot and cleanup result. Any remedy requires a new protocol and Experiment committed before another attempt. Full reference replay and quality gates remain unperformed.
