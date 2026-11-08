# Identification successor preparation

On 2026-11-08 UTC, the restored primary endpoint passed metadata checks for
all four released prompts. No completion request was sent. The source prompt
bytes, rendered UTF-8 hashes and counts of 104871, 104817, 104845 and 104845
tokens match the original selection exactly. The selection remains unchanged.
The recorded source revision is `4d09ba6d6a7e891dd8063974dfe81b3d78e3494f`.

The helper reused `editor_identity`, `request_json` and `local_base_url`. It sent
each exact decoded UTF-8 source prompt with system message `Answer the user's
request.`, thinking enabled and generation-prompt rendering enabled to
`/apply-template`; `/tokenize` received the returned text with `add_special=false`,
`parse_special=true`, `with_pieces=false`. It compared hashes and counts before
writing the new identity. It read no answer key. A mismatch would stop preparation
and record an error, leaving the original selection untouched.

The new identity records the intended `qwen3.8-27b-rocmfpx` alias, 262144 context,
template hash, executable hash and SHA256 of the actual complete command-line
bytes. Only allowlisted model, draft-model, alias and context flags are readable;
raw argv is neither printed nor stored. The original template and executable
hashes match. The two local GGUF byte hashes remain pinned in the protocol and
will be rehashed by runtime preflight; this metadata observation did not rehash
the large GGUF files or establish their upstream conversion lineage.

The exact successful metadata command was:

```sh
.venv/bin/python -m rwsp.identification_prepare experiments/20261108-identification-diagnostic-r2/protocol.toml --evidence docs/phase1/identification-preparation-r2.json
```

The first uncommitted metadata observation and its exact helper/runner source bytes
were preserved under `artifacts/phase1/identification-preparation-r2-initial`
before final validation hardening. The tracked initial manifest records their
hashes. The helper was then rerun against the final source bytes; all four checks
passed again. The final observation references source bytes preserved in commit
`c6e7e06`. Subsequent parsing-only hardening retains raw responses for malformed
choices/messages as well as accounting failures; it does not change those
metadata observations or their historical source hashes. Neither metadata
observation consumed a diagnostic attempt.

The evidence JSON records date, duration, helper/source hashes, protocol and
selection hashes, per-prompt comparisons and the new identity hash. The helper
refuses to overwrite evidence. Historical identity and protocol bytes are
preserved. The historical experiment is abandoned without execution; r2 is
planned and supersedes it.

Runtime preflight now checks all four actual source prompt hashes, distinct item
IDs, model identity and protocol context. Each worker receives the frozen prompt
token count and rejects response accounting that differs. Post-response
validation failures retain the full raw response, including usage and any
completion, in the structured error; invalid records are never graded and stop
remaining items. The equality between `/tokenize` counts and live completion
`usage.prompt_tokens` has not yet been tested with a completion: BOS or cache
accounting differences could fail the first attempt after prefill. The controller
accepts this conservative failure behavior, retained raw response and required
service-stop recovery within the bounded experiment; no extra tiny generation
is planned. Tokenizer metadata also requires nonnegative integer token IDs
and rejects booleans. The gold-free payload
test remains in place. Child provenance rechecks the pinned input manifest and
exact executable inputs before contacting the editor.

The successor retains four fresh conversations, greedy thinking, 4096 new tokens,
900 seconds per item and 3600 seconds total. It declares the existing trusted
client's 24-GiB address-space and 1-MiB output limits. Hashing, provenance checks
and request preparation consume the total budget: four worst-case 900-second
items cannot all finish. A response ending at the length cap may have no final
Game line and remains unmapped. These client controls do not bound server memory
or establish a server execution deadline.

Any failed worker carries `server_cancellation_unverified`; the diagnostic stops
without retry. Before restoring the primary service, the controller must stop
`qwen38-rocmfpx.service` and confirm an inactive state with `MainPID=0` when
cancellation is unverified. A disconnected client alone does not prove that
server generation ended. The builder does not change services.

No generation has run under either identification protocol. The four-item local
diagnostic uses a different editor/backend from the release and cannot clear
source replication or justify a general accuracy estimate. Runtime remains
paused for a committed checkpoint, actual independent Claude review and controller
GO. The proposed runtime command, only after those gates, is:

```sh
.venv/bin/python -m rwsp.identification experiments/20261108-identification-diagnostic-r2/protocol.toml --output artifacts/phase1/identification-diagnostic-r2
```
