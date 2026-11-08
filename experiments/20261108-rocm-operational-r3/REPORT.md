# R3 ROCm smoke passed

One authorized attempt from committed `5e7f76bae7b5bc6bceea589a41037a43e377d7a6` passed the frozen generic BF16 operational gates in 12.481287979 total seconds. The exact protocol SHA, historical source/lock/input hashes, parent and GPU-child package versions, resources and raw artifact hashes are in [the tracked manifest](../../docs/phase1/rocm-operational-r3-manifest.json). Earlier failed attempts and protocols are preserved.

The 16x16 BF16 matmul was finite with maximum absolute error 0. Both selected target language tensors matched their CPU bit hashes after the GPU roundtrip. Target last-token logits were finite. The generic prompt used 16 tokens and generated 8 greedy tokens in 0.319118305 seconds (25.0691 tokens/second). This tiny timing is not sustained throughput or a long-context estimate, and no math answer was graded.

The child observed AMD Radeon Graphics `gfx1151`, HIP `7.2.53211`, host ROCm `7.2.4`, kernel `6.17.0-1033-oem` and 137,438,953,472 device-reported memory bytes. The unified-memory host snapshot separately reported 134,153,592,832 total and 121,222,803,456 available bytes; these are distinct counters. Effective UID was 1001 with render/video groups. Actual service cgroup memory.max was 17,179,869,184 and memory.swap.max 0. The torch allocator cap was 8,589,934,592 bytes. Observed peak device allocation/reservation was 1,887,738,880 / 1,967,128,576 bytes; peak host RSS was 2,860,015,616 bytes.

Captured stderr explicitly reports reference PyTorch fallbacks because `causal_conv1d` and `flash-linear-attention` are absent. This passed path does not establish optimized-kernel availability. Stderr also contains a generation_config argument deprecation warning. No dependency or code adjustment followed these warnings.

Service cleanup returned stop code 5 and then confirmed final state `inactive`; this is consistent with the completed transient unit no longer being available to stop. Stdout/stderr totals were 4,344 / 1,524 bytes, below the per-stream intervention threshold. The one attempt is consumed successfully. No retry or further runtime action was taken by the builder.

This establishes operational BF16 feasibility only for the pinned short generic workload. It does not clear source math replication, quality, long-context throughput or training gates. Conditional R3 forced-2048-token calibration remains planned, requiring this evidence commit, matching relevant source/environment/target hashes and a separate controller GO. No source, lock or frozen protocol changed while recording this result.
