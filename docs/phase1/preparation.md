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
p50c reconstruction is sparse BF16 index replacement, checked against both original
and rebuilt hashes. No generated code runs. Local identification uses the exact published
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
