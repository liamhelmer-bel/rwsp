# Ungraded CPU prefix reference — eight prefixes returned

The single authorized attempt returned all eight valid engineering prefixes in
226.38406266599486 seconds, with zero missing and no failure. Every record ended
at the 256-token cap, so all eight are **partial thinking traces**, not completed
math answers. No math grading, accuracy, quality comparison or bootstrap was
performed. Actual independent Claude post-run review accepted these exact eight
stored traces as the ungraded same-CPU engineering reference; see the
[review record](../../docs/reviews/2026-11-08-phase1.md). Phase2 exact-repeat and
security checks remain outstanding. The review authorizes no additional run.

The [protocol](protocol.toml) and [selection](../../docs/phase1/cpu-reference-selection.json)
were committed and independently reviewed before execution. Actual run source:
`7af0eeee7e613c0e35ecb435be16fbe744f5067c`; summary UTC:
`2026-11-09T06:09:03.595662+00:00`. The controller attests exit 0 and final
wrapper output; the subprocess exit code itself is not recorded in stored bytes. The [manifest](../../docs/phase1/cpu-prefix-reference-manifest.json)
pins all five artifact files and all 21 captured code/input/selection/protocol/lock
hashes against exact historical git objects. Raw and validated JSONL are identical;
no raw prefix text is reproduced in this report.

| Problem | Arm | Prompt tokens | Generated tokens | Generation seconds | Call wall seconds |
| --- | --- | ---: | ---: | ---: | ---: |
| test/number_theory/417.json | base | 45 | 256 | 20.045897 | 27.133951 |
| test/number_theory/417.json | patch | 45 | 256 | 20.064636 | 26.855852 |
| test/algebra/224.json | base | 59 | 256 | 24.037765 | 32.723797 |
| test/algebra/224.json | patch | 59 | 256 | 18.852503 | 27.204541 |
| test/algebra/1199.json | base | 90 | 256 | 21.690812 | 30.410926 |
| test/algebra/1199.json | patch | 90 | 256 | 19.429442 | 26.660174 |
| test/prealgebra/1298.json | base | 51 | 256 | 19.165327 | 27.817654 |
| test/prealgebra/1298.json | patch | 51 | 256 | 17.645199 | 25.191479 |

Total output was 2048 tokens; summed generation time 160.9315803960053 seconds.
Each call remained within its 120-second worker bound and 110-second generation
allowance; the total including preparation stayed within 1200 seconds. Peak
worker RSS was 2378104832 bytes. All per-call resource snapshots are preserved.
The local repetitive-end detector was false and repeated-fourgram position
share 0.0 in every prefix. This short-prefix diagnostic does not contradict the
repetitive ending of the earlier long call or predict later token behavior.

Every base and patch record's live BF16 hashes exactly match the original or
rebuilt hashes corroborated by the independently reviewed patch-integrity
manifest. EOS was enabled, not suppressed. Tokens and counts satisfy the frozen
contract, with common seeds 0/1000/2000/3000 for paired arms. The source-pinned
CPU generation/template/presence/fallback path was reused without changing
historical runtime semantics. There was no GPU benchmark or backend change.

The protocol source_revision identifies the upstream published repository
(`4d09ba6d6a7e891dd8063974dfe81b3d78e3494f`), while the code_commit above
identifies local executable run source. Phase2 must retain captured Transformers
5.22.2 and the same locked environment and generation path. Raw diagnostics
retain the GenerationConfig/explicit-argument deprecation and reference
causal-convolution/gated-delta fallback warnings. These warnings were observed
and reviewed; no library or fallback change is implied or authorized.

Phase2 comparison uses `(id,arm,sample)` plus exact `token_ids` and
`live_tensor_sha256`, under the same pinned CPU environment, generation
configuration and input/template. The manifest provides canonical token-list
hashes in addition to full raw file pins; it does not replace the stored IDs.
No extra repeat was authorized here: Phase2's reference comparison itself must
test repeatability. Other backends, full answers, later contexts and quality are
outside this reference. Independent construction is already approved; final
exact-reference and fail-closed isolation acceptance remain unpassed.

The [failed long CPU reference](../20261108-cpu-consistency-reference/REPORT.md)
remains a separate immutable negative result. This experiment responds to that
failure under an explicitly approved engineering-gate revision; it neither
retries nor clears its long-answer gate. Full source replication remains deferred,
and consumed public MATH500 remains excluded from future reward, selection and
blind-final use. Independent future task manifests remain required before
selection/training. No retry or further model run was selected by this report.
