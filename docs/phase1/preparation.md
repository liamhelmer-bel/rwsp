# Phase 1 preparation

The frozen operational protocol selects CPU BF16, four threads, one eight-token unscored
completion, a ten-minute total subprocess deadline and 24 GiB virtual address-space cap.
At preparation the machine had about 82 GiB available RAM and 196 GiB free disk. These
are volatile observations; the runner must check at least 32 GiB RAM and 20 GiB disk
immediately before loading. The existing editor service can remain available.

`uv sync --extra replay --python 3.11 --locked` installs the pinned CPU environment.
PyTorch 2.10.0+cpu, Transformers 5.22.2 and the Qwen3_5ForConditionalGeneration class
import successfully. NumPy 2.3.5 retains Python 3.11 support. The exact dependency graph
and wheel hashes are in uv.lock. This CPU environment makes no ROCm/CUDA availability
claim; their distinct wheel stacks require separate operational protocols before use.
No model has been loaded or forwarded at this preparation checkpoint.

`inputs.json` hashes the downloaded public target, tokenizer/template, MATH-500, pinned
upstream patch and inspected source files. Target weights/tokenizer use Apache-2.0;
upstream scripts use MIT and released logs/networks use CC BY 4.0. MATH-500's card
attributes the 500-problem selection to OpenAI PRM800K; the original Hendrycks MATH
and PRM800K repositories publish MIT licences. The derivative card has no explicit
licence declaration: its attribution is retained, and no new licence is inferred.
Public benchmark ingestion is solely consumed reference evaluation; it is not future
reward, selection or blind final data. No future split data exists yet; Phase 1 will
not invent empty or synthetic future manifests.

Released Exp8 uses external weightenv/mcqa modules and vLLM. Local trusted adapters
must replace that harness explicitly. CPU Transformers is a numerical/backend change;
source-matched parameter settings alone cannot establish exact source replay. Released
p50c reconstruction is sparse BF16 index replacement, checked against both original and rebuilt hashes by actual independent Claude
tensor-only review; exact review artifact hashes are in `patch-integrity-manifest.json`.
Live model parameter checks remain mandatory before any future evaluation. No generated code runs. Local identification uses the exact published
Exp1 prompts and a different editor, with unknown GGUF conversion lineage as recorded
in Phase 0; it is an extension diagnostic. Answer keys stay outside messages.

Operational smoke must be committed before execution. Scoring protocols are a later
checkpoint selected using actual operational throughput. A finite bounded pilot must
remain labelled a pilot; the full source claim requires 500 problems × four sampled
answers × both weight arms at the original 32,768-token limit. Resource/backend gaps
must be reported and stop Phase 2 progression for human direction.

Pinned MATH-500 has exactly the same 500 unique IDs as both released p50c and
unedited per-problem records. The release retains 200 first-sample answer keys per
arm; every retained answer equals the pinned dataset answer. The other 300 keys
are unavailable in those released evaluation artifacts, so complete historical
answer equality is unverified. `dataset-comparison.json` records those denominators.

## Operational result and replay limits

The authorized attempt at committed `0b897ba` passed: load 0.423 seconds, finite
last-token logits, eight greedy tokens and the preceding probe in 0.697 seconds,
peak RSS 2,178,420,736 bytes. The full historical source/protocol/input/lock hashes
are in `operational-manifest.json`; later hardening does not retroactively apply.
The unscored smoke is not sustained throughput. Its rough 11.5 tokens/second is
only an illustrative planning denominator, and includes a separate forward probe.

Released shard score files contain 61,736,869 baseline tokens over 2,000 answers
(mean 30,868; 1,860 cap-truncated), and 44,074,295 patched tokens (mean 22,037;
661 cap-truncated). Their combined 105,811,164 tokens would take about 107 days
at that tiny-smoke rate; the maximum 131,072,000-token allowance about 132 days.
Actual long-context CPU rate is unmeasured and could differ substantially. No
price or energy estimate is invented. `/dev/kfd` and the existing ROCm llama-server
show an accelerated inference path exists, but the installed target environment is
CPU-only. A ROCm/vLLM stack and source numerical equivalence are unverified; no
second heavy stack was installed. The full published replay is not scheduled.

The two frozen pilot candidates use exactly the same deterministic seed-42
16-item selection, 2,048 new tokens, 120 seconds per completion and 3,600 seconds
per experiment. Sampled uses four answers per arm; greedy uses one. These caps
may stop before all items finish, especially given the released long answers.
First error/timeout stops each protocol; all unattempted answers remain missing.
Only complete pilots receive problem-clustered paired estimates. Neither outcome
clears full replication or authorizes Phase 2. The unchanged sampled/greedy arms
form the decoding-only control if both complete. No model-written Python runs.

Source text-only config and generation config are pinned. Every public `text_config`
field matches the source text-only config except source architecture/version metadata
and a redundant top-level partial_rotary_factor=0.25 (present within both rope
parameter objects). Source generation config sets eos=248044 and use_cache=true;
the public checkpoint has no generation_config.json. Pilot generation explicitly
sets EOS IDs [248046, 248044] and pad=248044, use_cache=true, repetition_penalty=1, num_beams=1, thinking=true,
and the protocol's sampling/presence settings; no HF generation defaults are imported
from an unpinned file. Loading the full multimodal class is still a backend/config
scope difference; identical language tensor names do not establish identical generation.
Per-completion seeds and Transformers RNG also differ from vLLM's stream.

Copied source answer extraction retains its boxed-before-fbox precedence. The grader
uses pinned math-verify strict boxed equivalence; no claim is made for the source's
secondary lenient/original-equivalence scores. Grader exceptions stop evaluation
rather than silently becoming wrong answers. Repetition is an explicitly local last-200
word fourgram metric; unavailable mcqa parity is not claimed. Patch reconstruction
must verify both original and edited tensor hashes before any benchmark generation.

The local diagnostic freezes all four published prompts (104,817–104,871 local
input tokens), live server identity/template/executable/allowlisted flags and exact
GGUF/MTP hashes. It allows 4,096 output tokens and 900 seconds per item. The answer
key is excluded from worker jobs and messages. A client timeout does not prove
server cancellation: the diagnostic stops and the controller must stop the authorized
Qwen service if cancellation is uncertain. No unrelated process may be stopped.

Future runners refuse dirty relevant code/lock/manifests/selections/protocols, validate
installed library versions against uv.lock, record exact executable-source hashes,
use a minimal environment, and recheck source/input hashes inside children. Artifact
files are made read-only before replay. This is trusted-code operational hardening,
not Phase 2 hostile-code isolation or proof against a malicious concurrent local writer.


Independent implementation review at `44b5780` rejected both unused pilot
candidates: their 120-second completion / 3,600-second total budgets cannot support
all planned answers, and a 2,048-token cap is expected to produce a severe accuracy
floor (only 2/200 released unedited and 8/200 patched first samples finish within it).
Neither candidate has run. They remain historical, withdrawn protocols and must be
superseded after calibration, rather than edited in place. A separate target-only,
generic-prompt 2,048-token throughput protocol is prepared with a 600-second outer
limit. It deliberately suppresses EOS; this is unscored and cannot establish math
quality or full long-context speed. Future pilot budgets must use at least 1.5 times
its measured completion time and fit all planned answers within the total budget.

Review fixes preserve structured errors and partial timeout JSON even on nonzero
child exit, save raw completion records before grading, and stop explicitly on a
grader exception. Tokenizer end-of-turn EOS 248046 and source generation EOS 248044
are both stopping tokens, matching the source vLLM union. All installed distributions
must match the lock; only installer-only pip/setuptools/wheel extras are allowed and
recorded, and project `.venv` is required. Target directory entries must exactly match
the pinned manifest (HF downloader `.cache` metadata alone is excluded); an added
generation config is refused. Actual loaded base/edited tensor bits are checked after
loading/copy. The next identification identity freeze must include a full raw command
line SHA-256 without exposing its text, and failed endpoint calls explicitly mark
server cancellation as unverified. No new run has occurred during these corrections.


The one authorized forced-length CPU calibration passed at `f59cfee`: 35 input
and exactly 2,048 new tokens, 117.643 seconds in generation (17.4086 tokens/second),
122.149 seconds total wall time, peak RSS 3,808,653,312 bytes. Before the run,
57,170,649,088 RAM bytes and 200,958,087,168 disk bytes were available. Complete raw
output/token IDs, exact historical source and dependency hashes, all 37 runtime
package versions and resources are retained in `throughput-manifest.json`. This
consumed its one authorized attempt; no retry occurred. EOS suppression makes this
a calibration only. At this rate the released token volume projects to 70.35 days,
maximum allowance to 87.14 days; sampled math and long-context rates remain unknown.
Future 2,048-token engineering probes need at least a 190-second completion budget
including real overhead, and a total budget that fits every planned answer. The
2,048-token accuracy floor prevents treating those probes as quality replication.
A separate local acceleration investigation is in progress before deciding the full
compute gap. No replacement CPU protocol, scored replay or identification has run.

Future runners validate frozen thread/address-space/output/token constants against
the fixed implementation before loading. This hardening does not alter the completed
calibration protocol or its recorded code. Old abandoned pilot protocols now fail
these checks and remain unusable; replacement protocols require new frozen fields.
The historical identification protocol also awaits new identity metadata and its
replacement protocol after the controller restarts the editor service.
