# ROCm smoke: resource preflight failed

The single authorized attempt at committed `1fd609d6530b8264c437ce414e95515a1ef73e07` stopped before service launch. The frozen 32-GiB available-memory floor required 34,359,738,368 bytes; the snapshot measured 23,748,452,352 bytes (22.12 GiB). Free disk was 189,995,331,584 bytes, above the 40-GiB floor. The runner returned exit status 1 and `resource_failure` in 0.847435539 seconds. This consumed the one attempt, as preregistered.

No HIP initialization, device BF16 matmul, CPU/GPU tensor roundtrip, target load, forward pass, generation or scoring happened. Device identity, allocator peaks and token counts are unavailable, not zero. This is an external resource-contention failure and provides no evidence for or against BF16 model compatibility.

A subsequent read-only systemd check found the dedicated smoke unit `LoadState=not-found`, `ActiveState=inactive`, `SubState=dead`. The Qwen editor remained inactive. No service had been launched, so service cleanup was unnecessary. No unrelated process was terminated or changed.

The original protocol bytes remain unchanged. The conditional ROCm throughput experiment is abandoned without execution because its prerequisite did not pass. No retry, backend or dtype change, throughput, scored pilot or identification run is authorized by this result. Full reference replication remains unperformed; the earlier CPU calibration is a separate measured result.

Exact raw artifact hashes, historical runnable source/environment/protocol hashes, parent runtime versions, hardware/resource snapshot and attempt accounting are in [the tracked manifest](../../docs/phase1/rocm-operational-manifest.json). Bulk raw records remain ignored under `artifacts/phase1/rocm-operational/` and `artifacts/phase1/rocm-operational-runner.json`.
