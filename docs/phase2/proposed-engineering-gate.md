# Proposed separation of construction and reference acceptance

Status: approved by the user on 2026-11-09 UTC: “approved, proceed”. Independent Phase 2 construction and the bounded prefix reference are authorized; protocol commitment and actual Claude pre-run review remain required before model runs.

The CPU reference timed out on its first baseline call: 26,483 generated tokens in 3590.05 generation seconds, no EOS, repetitive ending. Zero of eight valid traces exist; the patch arm was not attempted. The negative result is committed at 87ed8a9. Full source replication and math-quality claims remain deferred.

The previous plan made a long-answer reference a prerequisite for every Phase 2 implementation task. That is overly broad. Proposed change: permit independent Phase 2 construction now, while retaining exact reference agreement as a final acceptance gate. Do not enable model-generated Python until the OS boundary is proven fail-closed. Do not claim Phase 2 complete without all security checks and the accepted reference comparison.

Use a separate engineering reference with the same four already-selected problems, exact target/data/patch pins, BF16 CPU backend, four threads, thinking and greedy decoding. Generate at most 256 tokens per arm/problem (2048 total), up to 120 seconds per call and 1200 seconds total including preparation; one attempt, stop first failure, no retries. EOS is optional: a returned capped prefix is an explicitly partial reasoning trace, never a completed math answer. Preserve exact token IDs, tensor bits, raw output and provenance. Require 8/8 valid returned prefixes and zero same-backend token-ID disagreement in Phase 2. Freeze a new executable protocol and ontology experiment before execution, then obtain actual Claude pre-run review. Existing protocols/results stay immutable.

Implementation order proposed by the fresh Phase 2 builder:

1. Typed patch ingress: bounded JSON metadata and safetensors, exact base identity, approved names/shapes/BF16 replacement tensors, finite-value and size checks; reject pickle, no-op candidates and incompatible payloads.
2. Registry and rollback: immutable content-addressed patches, lineage, hash-verified restoration; unchanged baseline evaluation remains distinct from no-op candidate rejection.
3. OS sandbox: explicit read-only runtime/model mounts, private writable scratch, isolated network/PID/mount namespaces, empty environment and cgroup limits; refuse execution when isolation is unavailable. Existing worker timeouts are resource controls, not a hostile-code boundary.
4. Trusted verifier: fresh process, verifier and evaluation data inaccessible to surgeon, changed-tensor/entry counts, relative Frobenius drift, masked mean KL(base || candidate) on frozen anchors with chunked computation.
5. Adversarial/integration tests: malformed/oversized tensors, wrong bases, NaN/Inf, shape/dtype mismatch, forbidden file/network access, symlinks, process escape, resource abuse, cleanup and rollback; finish with exact reference comparison.

Construction uses synthetic fixtures. MATH-500 remains consumed reference evaluation, never future search reward, selection or blind final data. Independent future data manifests remain required before selection/training. Human-language frontend and transport-neutral machine artifacts remain requirements.

This proposal requires direction because the currently committed phase plan explicitly blocks Phase 2 implementation after an incomplete reference. It does not require another hour-long inference call to prepare or review the architecture.

Independent Claude review accepted this as a proposal, with these incorporated requirements: no math grading, accuracy or bootstrap metrics for thinking prefixes; only token IDs, tensor identity, lengths, termination, repetition and resource/provenance telemetry. Returned stop/EOS or length-capped prefixes are valid, timeouts are failures. Preserve the same pinned CPU packages, reference fallback kernels, chat template, 4 compute/interop threads and presence penalty 1.5. The new Experiment links to the failed result as a response; it must not hide or rewrite that negative result. No optional extra repeat is included in the proposed eight calls; Phase 2 reference comparison itself tests repeatability.

Escape/abuse fixtures run only inside the constructed fail-closed sandbox. KL construction checks use synthetic anchors; independent real data requires its own frozen manifest. Any real-model construction smoke gets a committed bounded protocol first. On approval, amend both Phase 2 entry and exit criteria and add an ontology Decision before implementation. The prefix run requires a small ungraded path rather than silently grading partial thinking with the existing math runner.

## Approval record — 2026-11-09 UTC

The user approved this reviewed revision with “approved, proceed”. This supersedes the earlier implementation-entry restriction, while preserving failed experiment evidence and all final exact-reference/security gates. Full replication remains deferred. The controller will create phase child beads, use the fresh Phase 2 builder, and obtain actual Claude auto reviews and rechecks of fixes. No further human confirmation is needed for construction or the specified local prefix attempt.
