# Phase 4 design review and implementation boundary

Actual Claude auto reviewed design commit `cbab9904170a489db0e64b4aa196600cecfcfe6d` and returned GO with no blockers. The finished wrapper exited 0, `is_error=false`, in 68.169776878 seconds. This is design review evidence, not an experiment result.

| Evidence | Bytes | SHA256 |
| --- | ---: | --- |
| `runs/reviews/phase4-design-v1.jsonl` | 133157 | `513b88b58b6cd223faf756e6932c7e396f2979b462cdb55dbabc87530039acbd` |
| `runs/reviews/phase4-design-v1-summary.json` | 7890 | `acaef4951a3c45ed44ac75fb35206bcb0dd1454ba168891b5a4f69d74406878e` |

The code implements explicit verifier status/kind/base/payload/target/anchor/changed-entry checks, finite nonnegative KL, two valid anchor positions and cleanup confirmation. The existing verifier is unchanged. Preparation refuses differing existing split bytes; experiment runtime reads only reward rows. Tests use alternate model initialization, tokens, rewards and fake evidence; they do not execute the frozen seed-11 optimizer fixture.

The controller adopts orphan descendants, tracks verifier processes even when they create separate sessions, kills by process birth identity and reaps owned descendants. Linux cumulative reaped-tree resource usage charges worker and waited-for verifier CPU once; per-call child CPU is a decomposition rather than an extra charge. Missing completed worker accounting incurs a conservative 600-second charge and marks accounting incomplete. Admission measurements may conservatively double-count a live child; final measurements do not. Worker OMP/MKL threads are 1; the existing verifier launcher declares 4 while verifier torch uses 1.

Offline container execution verifies a host-frozen source bundle instead of mounting `.git`; it requires a successful complete host ledger and uses a distinct latch and output. CPU container construction and execution remain unmeasured until actually performed. ROCm, CUDA, remote throughput and provider billing bounds remain unmeasured or unimplemented. No remote or paid execution is enabled.

The frozen host attempt remains reserved for root after actual Claude auto code GO at the final committed implementation. Scientific gates, WSP advantage and pretrained surgeon capability remain unestablished.

Implementation validation before the frozen attempt: the pinned CPU interpreter passed 303 unit tests in 17.292 seconds, including alternate-fixture gradient checks and separate-session descendant cleanup. Ontology validation passed with 185 nodes and 247 edges; `git diff --check` passed. `ripwire rwsp --quality-delta --no-cache` exited 0 with no complexity or verbosity regressions after decomposing runtime checks, rollouts, restore and lifecycle seams. Remaining static findings are explicit multi-input loss/draft APIs, proposed dry-run public interfaces, torch methods reached dynamically, and expected already-exited/already-reaped process exceptions; cleanup still reports any surviving identities. The warm scan retained stale spans after edits, so the recorded final check used a cold parse. No existing sandbox or verifier source changed.

Human interface examples are `python -m rwsp phase4 plan`, `estimate`, `validate`, `prepare`, `run` and `ingest`; append `--json` for typed output. `plan` explains missing launch inputs in prose. `ingest` emits a validated draft and explicitly requires trusted review; it cannot modify the authoritative graph or authenticate producer claims merely from matching artifact hashes.

Before worker import, OMP, MKL, OpenBLAS, NumExpr, BLIS and Accelerate thread environment variables are fixed to one. The unchanged verifier launcher propagates OMP/MKL=4 but does not propagate OpenBLAS settings; verifier torch explicitly uses one thread. NumPy/native-library verifier thread counts remain unmeasured rather than asserted to be one. Container PID allowance accommodates library import threads without changing the one-core CPU or 8-GiB memory bounds.

Runtime preparation regression coverage includes explicit omission of the unused pip subtree containing its public CA bundle, rejection of other secret-like files, and streaming snapshots of trusted uv cache hardlinks into independent files. Source stability is checked before and after copying; global artifact hardlink rejection remains unchanged. Actual runtime preparation and image construction remain unmeasured pending code review.
