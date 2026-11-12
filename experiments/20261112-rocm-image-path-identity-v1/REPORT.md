# Sole passive binary identity observation

The one frozen attempt completed at execution commit `9e5413cc43f01b28a1c4f2fe6fe90f0690637e92`. The external admission receipt and exclusive consumed latch exist. No retry or further target access occurred.

| Fixed path | Bytes observed | SHA256 |
| --- | ---: | --- |
| `/opt/podman5/bin/podman` | 46220176 | `89825bd632546a9b70a7fdaed4ca929c5cfe405616ea1a0e8e0e1df491127b9c` |
| `/opt/podman5/bin/crun` | 4032416 | `470318b2163fef4e93a09feb28da0157fba05144d444a08d71d6ba268739990c` |

Both fixed files passed the ELF magic, same-FD byte-count/hash, before/after file and ancestor metadata, name binding, ownership and write-bit checks. The adapter recorded 6 target opens, 24 target stats, 50,252,592 bytes and 2 EOF sentinels within the frozen caps. This counts target-adapter calls, not all process calls. No payload was retained.

First failure is null; subsequent failures, target-close failures and process-cleanup failures are empty. Worker and controller exited zero with EOF. Controller and outer accepted Clients supervision independently confirmed owned-process absence after PID/start-time tracking and reaping. Earlier recorded zombie states are historical observations before final absence verification. Completion follows these receipts, not exit status alone. Immediate stdlib-only postcheck passed at the unchanged clean execution HEAD, full 147-file source map, protocol and review identities, before tracked evidence writes.

Controller wall was 0.5673533960 s and self CPU 0.337093 s. Worker wall was 0.1715363540 s and self CPU 0.178181 s; worker wait4 CPU was 0.187256 s. Separate outer prelaunch was 0.1392546810 s, launch/cleanup 0.7203010800 s and postcheck 0.0186077770 s. These scopes overlap and are not summed: aggregate CPU remains null. Initial stdlib imports and final receipt serialization/write are excluded as specified in the manifest. Controller 10+5 s, outer prelaunch45 s, outer launch20 s and postcheck30 s remain separate checked budgets; there is no total-host15 s claim or hostile-kernel-I/O preemption claim.

The hashes establish only the bytes observed. They establish no version, provenance, ABI, engine compatibility, B1–B10 readiness, sandbox property, atomic snapshot or root/same-UID writer immunity. Atime may change. Neither binary was executed. No engine, config, store, namespace, service, network, model, dataset or GPU action occurred. Model/dataset/seed/baseline fields are inapplicable, not fabricated zeros. No scientific or phase success follows.

Prior wrong-interpreter validation remains a recorded invocation failure; corrected pinned CPU validation passed before freezing. The dispatch correction is an operational preparation refusal, not an accepted-source defect. Prior code-review timeout and scoped reviews remain unchanged. The accepted isolated source retains each of the 14 individually accepted quality tradeoffs; this is not a global quality pass. Main source-union integration is still pending. Artifact paths, sizes, SHA256, scripts, exact argv, reviews and accounting scopes are in `docs/phase4/rocm-image-identity-run-manifest.json`; bulk receipts and raw reviews remain untracked. Later evidence audit is separate from the completed attempt.
