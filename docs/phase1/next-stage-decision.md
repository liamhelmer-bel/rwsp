# Proposed reference scope for the next stage

The proposal below was written before approval; see the dated approval addendum.
At proposal time, this was a reviewable proposal, not an approved plan change or an executable
experiment protocol. No run is authorized by this document. The existing
Phase 1 research gate remains in force.

The released sampled math result has not been reproduced. The local generic
calibrations measured 17.4086 tokens/s on CPU, 31.4626 on reference ROCm and
34.8868 with FLA. Each is one short generic attempt, with different generated
streams, commits and environments; none measures math quality or long-context
throughput. At the last rate, dividing the released 105,811,164 output tokens
by rate gives about 35 days. This is planning arithmetic, not a runtime forecast.
Convolution optimization, batching and other serving backends remain unmeasured.

The phase plan says: “A failed research gate or material replication gap stops
progression for human direction before Phase 2; it is not converted into a win
by narrowing the metric after the run.” The missing full replay and
per-problem reference outputs constitute such a gap. Operational compatibility
and unit tests cannot substitute for those outputs or establish a WSP benefit.

The proposed narrower next experiment is a consistency reference for building
the isolation layer, without any claim of source replication or quality gain:

- Use the first four already frozen seed-42 pilot IDs, without inspecting new
  outcomes: test/number_theory/417.json, test/algebra/224.json,
  test/algebra/1199.json and test/prealgebra/1298.json.
- Keep target revision 2fc06364715b967f1860aea9cf38778875588b17, dataset revision
  6e4ed1a2a79af7d8630a6b768ec859cb5af4d3be, exact released p50c tensor patch
  and existing manifests. The data are public consumed evaluation, not future
  reward, held-out selection or final data.
- One greedy completion per problem and arm: eight completions total. Keep
  thinking enabled and increase the output cap to the source's 32,768 tokens
  because most released retained first samples exceeded 2,048 tokens. This is
  source evidence, not a local truncation measurement. Freeze all decoding
  details and input/selection hashes in a new protocol before execution.
- Use the already reviewed CPU runner, BF16, four threads and fresh processes;
  do not silently transfer this oracle across GPU backends. No generated code
  or training runs.
- Maximum 262,144 generated tokens; at the measured short CPU rate this is
  about 4.2 generation hours, with long-context rate and overhead unknown.
  Proposed hard client budget: 3,600 seconds per completion and 28,800 seconds
  total including preparation. Eight worst-case calls cannot all fit after
  overhead. Unmeasured long-context slowdown may make the per-completion
  limit truncate answers even below the token cap. Retain missing data and stop
  on first failure, without retries.
- Preserve exact token IDs, raw responses, actual tensor bits and provenance.
  Only a fully completed result can become the frozen same-backend Phase 2
  consistency oracle. Truncation and repetition remain explicit; there is no
  source-score or significance acceptance criterion.

Human direction is needed to accept this narrower reference scope and local
time budget, with full replication explicitly deferred. After acceptance, freeze
the new protocol/selection and revised phase plan, obtain independent Claude
review, run the experiment, and assess its actual outcome before Phase 2.
An alternative is to retain the original replication gate and choose a suitable
compute/backend strategy. A paid run would separately require a concrete run
spec, current price estimate and specifically approved hard cost cap.

## Approval addendum — 2026-11-08

The user explicitly approved this proposal: “OK, approved, continue”. This accepts
the narrower four-problem CPU consistency reference and its local time budget,
with full source replication deferred. The successor protocol is
[the CPU consistency reference](../../experiments/20261108-cpu-consistency-reference/protocol.toml),
using [the first-four selection](cpu-reference-selection.json). Existing protocols,
negative results and dated review findings remain historical evidence.

Approval permits preparation and, after commitment and independent Claude review,
one eight-call attempt under that protocol. It does not establish a successful
reference or authorize advancement on an incomplete result. All eight calls must
return status ok and pass evidence review before Phase 2. A returned
finish_reason=length is an explicitly truncated engineering trace and is allowed;
timeout, resource failure or grader error leaves the oracle incomplete. There is
no math quality acceptance threshold. Exact BF16 tensor bits and token IDs apply
only to the same CPU backend, locked environment and decoding configuration.
Independent future reward/selection/final splits remain required before later
selection or training; this consumed public evaluation cannot supply them.
