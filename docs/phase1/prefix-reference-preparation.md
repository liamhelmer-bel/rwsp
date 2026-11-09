# Ungraded CPU prefix reference preparation

The user approved the [engineering-gate revision](../phase2/proposed-engineering-gate.md)
on 2026-11-09 UTC: “approved, proceed”. The
[new protocol](../../experiments/20261109-cpu-prefix-reference/protocol.toml)
responds to the [failed long reference](../../experiments/20261108-cpu-consistency-reference/REPORT.md).
That failure and its protocol remain unchanged. One authorized prefix attempt
subsequently returned 8/8 valid length-capped prefixes from committed 7af0eee;
see the [result report](../../experiments/20261109-cpu-prefix-reference/REPORT.md)
and [manifest](cpu-prefix-reference-manifest.json). Actual independent Claude post-run review accepted these exact eight stored
traces as the same-CPU ungraded engineering reference; see the
[review record](../reviews/2026-11-08-phase1.md). Phase2 exact-repeat and security
checks remain outstanding; this is not a quality or completed-answer result.

The new `rwsp.prefix` orchestration reuses the existing trusted
`rwsp.replay.completion(job)` in a fresh bounded child for every call. This keeps
exact target loading, sparse patch reconstruction, live BF16 hash checks,
reference fallback kernels, template, thinking, EOS and presence behavior.
The parent uses only selected problem IDs/text; gold never enters child jobs.
It invokes no math grader or paired/bootstrap summarizer. Eight calls use the
original frozen first four IDs, base then patch, 256 tokens, 120 seconds per call
and 1200 seconds including preparation, stopping on first failure without retry.
All fixed CPU constants are checked before input/model execution. Resource
floors, the 24GiB address-space and 1MiB output caps remain.

The new parent writes `raw-prefixes.jsonl` and flushes each child record before
validating IDs/count, terminal EOS or full 256 length, EOS-enabled behavior and
expected live tensor hashes. It writes validated `prefixes.jsonl` separately.
A failed worker's partial response remains ungraded. Preflight/other exceptions
produce a structured failure in `summary.json`; previously persisted records
remain. A global deadline prevents further launches; existing worker deadlines
and cleanup have the scheduling/cleanup limitation stated in the protocol,
not a strict global OS deadline. These are trusted resource controls, not Phase2
hostile-code isolation.

Phase2 consumes records keyed by `(id,arm,sample)` from an independently reviewed
complete attempt, pinning the full file and source/input/environment manifests.
The comparison fields are exact `token_ids` and `live_tensor_sha256`; also retain
`finish_reason`, lengths, seed and `prompt_text_sha256` (SHA256 of UTF8 problem,
newline and source instruction before template rendering). Reconstruct the job
using frozen dataset text, seed `1000*index`, protocol generation settings and
captured runtime. Use the unchanged `replay.completion` child interface for the
same-backend comparison. A returned EOS can be shorter than 256; a capped prefix
is explicitly partial thinking. Text, repetition, accuracy and statistical effect
are not comparison acceptance criteria. Timeouts/missing records cannot be an
oracle; no cross-backend or math-quality claim follows. Independent Phase2
construction is authorized; final exact-reference and isolation tests remain.

After commitment, independent Claude pre-run review and controller GO:

```sh
.venv/bin/python -m rwsp.prefix experiments/20261109-cpu-prefix-reference/protocol.toml --output artifacts/phase1/cpu-prefix-reference
```

Focused mocked tests cover complete EOS/cap prefixes, retained timeout and
first-failure stopping, raw-before-validation, malformed token/tensor rejection,
resource/global-budget stops, prior record retention on later exceptions, and
stripped gold. Grader imports are disabled during orchestration tests, proving
that this path can run without them. No model, endpoint or GPU is used by tests.

The scoped quality check reports an 89-normalized-token resemblance between
`persist_prefix` and the historical `persist_and_grade`: both flush raw evidence
before converting a downstream error into a failed record. The new helper keeps
this safety ordering explicit and reduces orchestration complexity. It is kept
separate because prefix validation has no grading contract, and extracting a
shared callback abstraction would change the reviewed historical replay module
for this small addition. This intentional duplication requires review; no old
runtime semantics were changed to silence the metric.
