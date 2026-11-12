# Installed-runtime diagnostic: completed, incomplete coverage

The sole attempt at execution HEAD `7e383f8b8cb5f44717e32bcaeb3b8a9dc6331386` exited 1 with controller status `incomplete` and no internal exception. The consumed latch remains in place. This is a negative operational result; it neither prepares an executable context nor establishes full installed-runtime coverage.

The frozen 30,820-byte protocol has SHA256 `4efc4e0e7b094071cd6f864dc4a343d3c7ac136d64727aa046e23649f42042f8`, committed with the planned Experiment at `86fcd89695674920d9e9a068e6b5f313d62adb41`. Actual Claude code and protocol reviews preceded execution. The external admission receipt binds clean execution HEAD, the 141-file reviewed source map and launch-argv digest. Packaging verified all 141 Git source blobs against that map. The launch helper was not itself pinned before execution; its manifest hash is explicitly retrospective. Interpreter provenance remains the historical pin accepted by protocol review, without fresh interpreter or standard-library byte verification.

## Observations

The report encountered 78,366 entries and recorded two rows: one `name_policy` rejection and one `unsafe_directory`, with one coverage gap and no cap stop. The name rejection was a regular file in the `cpython` root with a `.pem` suffix (mode 0644, UID 1001, GID 1004, 272,441 bytes). The unsafe directory was in the `rocm` root (mode 0775, UID 0, GID 0, 4,096 bytes): the group-write bit independently violates the directory policy. That subtree was pruned. Ownership and mode are separate predicates; root ownership does not remove the group-write violation.

No discovered name or encoded name is included in this report or the tracked manifest. The private raw report retains the original rows at mode 0600. Its explicit flags say file contents and link targets were not read. A suffix rejection does not identify file contents or establish harmlessness. Neither later observation establishes which path caused the earlier preparation-v1 exception. The diagnostic did not capture that original exception's offending path.

All five root before/after stat tuples matched within the diagnostic. The report explicitly has `atomic_snapshot=false`; matching tuples do not exclude observational races or establish byte identity. Visiting five roots does not cure the pruned-subtree coverage gap.

## Accounting and cleanup

Controller wall time was 0.8718158349511214 seconds and controller CPU 0.557851 seconds. Worker self wall time was 0.5206435269792564 seconds and self CPU 0.525891 seconds. The separate wait4 worker CPU observation was 0.534322 seconds; parent wait wall time was 0.5729898000136018 seconds. These scopes are not summed. Controller wall begins after initial standard-library imports; CPU/blocks cover process start through receipt preparation, excluding final receipt serialization/write. Review and launcher preparation costs are outside these counters. Controller block counters were 0 input and 32 output; these are blocks, not bytes, and zero input blocks does not prove absence of reads.

Worker PID 943744 was recorded under external parent/controller PID 943553. Worker exit status was 1; both streams reached EOF (2,135 stdout bytes, zero stderr). Worker and controller cleanup records both confirm absence with empty error and cleanup-wait lists; the worker was reaped separately via wait4. This is evidence under the accepted bounded lifecycle model, not a new host-wide process probe. No cleanup exception was reported. The latch is consumed and `retry=false`; raw evidence and latches were preserved.

## Evidence handling and limits

During packaging, an output filter mistakenly excluded `path_b64` rather than the actual `path_base64` field. Two existing encoded names appeared in internal tool output. No decoded names or file payloads were emitted, and neither encoded value was tracked. Subsequent summaries use a verified explicit known-key allowlist rather than a blacklist. This deviation is recorded separately from the diagnostic result and did not authorize additional runtime access.

The manifest hashes the four existing attempt outputs, external admission receipt, source map and review evidence. Packaging reads only existing evidence and Git blobs: no new inventory, content or link-target access, model/data/GPU work, engine/service operation, bootstrap, admission or retry. No model/dataset revisions, seeds, baseline or scoring apply to this metadata-only operational diagnostic. No training, efficacy, ABI, GPU, image/context or rental-readiness claim follows. The previous preparation remains consumed and incomplete. Any new attempt or policy change requires a separate frozen protocol; this result does not authorize one.

Actual Claude evidence audit is pending for this report candidate. Code/protocol acceptance is not evidence-report acceptance.
