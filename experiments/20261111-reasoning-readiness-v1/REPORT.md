# Reasoning-enabled composition readiness v1 — stopped

The sole frozen reward attempt completed on 2026-11-11 at code commit `7986c8b59c713e44f4a50cca9097ace06b8b479f`. **All 12 continuations reached the 256-token cap without EOS or a generated closing-think token.** All 12 final predictions are null; no valid final answer was produced. This is **0/12 successful output contracts**, while valid-only semantic accuracy is **unavailable**, not 0%. No semantic final answers exist to grade. The frozen decision is `stop_fixed_scoring_scope`, with reasons `output_contract`, `constant` and `insufficient_structure`.

The raw `constant` flag means fewer than two distinct valid answer letters. There are zero valid letters here; this does not mean the model emitted a constant letter. Likewise, six word pairs have no successful contracts; calling them error groups is the frozen accounting convention, not six measured semantic failures. No candidate, training, editing, comparison or scientific gate pass follows. No held_out/final rows were accessed and final remains unconsumed. The result says that this exact short generation budget did not complete the prescribed answer contract; it establishes neither general reasoning incapacity nor its cause.

The fixed twelve rows comprise six construction-selected source words, one per extensional function, with two option/table variants each. Golds are four each A/B/C, starts four each and maps six each; B always denotes jade. Independent table semantics and hash-stratum selection reproduce the committed oracle. This tiny consumed reward subset supplies no generalization estimate; all six functions in this three-state permutation domain are represented. The prior exact source IDs scored 4/12 under constant-A immediate scoring. That historical reference uses unequal compute and a jointly changed instruction, chat prefix, autoregression, stopping rule and parser; it is not a matched baseline and identifies no causal effect of thinking alone. No WSP/LoRA or editing claim is possible.

The run generated 3072 tokens total. Prompt lengths measured from saved IDs and independently reconstructed with the pinned tokenizer are 132–135 tokens. Every saved continuation has 256 tokens, no 248044/248046 EOS, no 248069 close and no 248068 open. The controller preserves decoded text with special tokens, original IDs and SHA256 hashes; no answer is rescued from unfinished prose and reasoning content is not graded. The strings `<think>` and `</think>` tokenize to their dedicated IDs 248068/248069, including literal occurrences in text. Parsing uses generated token positions, so decoded marker substrings are never used to locate the final answer. Special added-token IDs should not be confused with the tokenizer's narrower `all_special_ids` list.

Each row finished its bounded generation stage in 13.898–14.285 seconds, below 90 seconds; this was token truncation, not wall timeout. Stage times include response handling and validation, so they are not pure forward-pass benchmarks. Source row IDs and unrounded measurements are retained in the [evidence manifest](../../docs/phase3/reasoning-readiness-manifest.json).

| Row | Gold | Prompt tokens | New tokens | Stage wall seconds | Worker CPU seconds |
| --- | --- | --- | --- | --- | --- |
| 00 | A | 133 | 256 | 14.090413 | 56.05 |
| 01 | C | 133 | 256 | 13.902416 | 55.30 |
| 02 | A | 132 | 256 | 14.137809 | 56.24 |
| 03 | C | 132 | 256 | 14.126743 | 56.31 |
| 04 | C | 134 | 256 | 13.897727 | 55.37 |
| 05 | A | 134 | 256 | 14.215669 | 56.55 |
| 06 | C | 135 | 256 | 13.986682 | 55.63 |
| 07 | A | 135 | 256 | 14.006496 | 55.67 |
| 08 | B | 135 | 256 | 13.951520 | 55.48 |
| 09 | B | 135 | 256 | 14.006362 | 55.76 |
| 10 | B | 134 | 256 | 14.284619 | 56.90 |
| 11 | B | 134 | 256 | 13.897687 | 55.36 |

Accounting is complete under the reviewed convention: 174.040436885 seconds internal wall and 683.308963868 charged CPU, within 600/2400. CPU comprises 674.01 successful-worker, 5.560107172 controller, 0.058819 preflight-child and 3.680037696 conservative cleanup; failed-worker charge and GPU reservation are zero. Cleanup took 0.115001178 seconds. The 20 CPU cleanup allocation is an admission reserve; the total CPU cap remains enforced. Engineering/review hours and final metadata writes/CLI work after the last accounting sample are excluded. Root's external shell timing was 174.529 real, 677.299 user and 3.005 system seconds, exit 0; this independent wrapper observation is not added to internal accounting.

Hardware was AMD RYZEN AI MAX+ 395 w/ Radeon 8060S, CPU BF16, four intraop and 32 interop threads, with 79,873,064,960 bytes available RAM at preflight. Worker AS limit was 24 GiB, and maximum recorded peak RSS 3,031,232,512 bytes. All reported determinism flags were false; seed 0 is not a bitwise reproducibility claim. Runtime was Python 3.11.15, torch 2.10.0+cpu and transformers 5.22.2. One attempt supplies no replication or empirical noise estimate.

Protocol SHA256 is `8f3b195244179eeb06069ae65878d758700f714cef54b68b498c11e99e1a9f47` and model revision is `2fc06364715b967f1860aea9cf38778875588b17`. The shared exclusive latch remains consumed. Eighteen run artifacts total 92,257 bytes, below 8 MiB; row IPC responses are below 1 MiB. The manifest pins every artifact, review, model asset, source and lock. Packaging independently rehashed 58 source pins against disk and the executed commit, 13 model assets, protocol/latch/reviews, all saved token hashes and decodes, the independent oracle and CPU arithmetic. No model rerun or executed source/test/protocol/run-artifact changes occurred. Access scope is supported by reviewed code/tests/provenance and the bounded packaging audit, not a kernel file-access trace.

Actual Claude auto approved design and code before execution; the [review record](../../docs/reviews/2026-11-11-reasoning-readiness.md) preserves their identities. Code review passed 276 full tests and 13 focused tests, checked identity-only preflight and actual local tokenizer/config merge without loading a model. Optional documentation suggestions are incorporated here: literal think-marker tokenization, truncation counts and per-row timing. The reviewer's exact 256 EOS test clarification is nonblocking and deferred; executed tests are preserved. Evidence review is pending and is not represented as accepted.

Honor the frozen stop: no rerun, token-budget increase, prompt/parser tuning or automatic comparison follows this attempt. Earlier arithmetic stops, retrieval ceiling and compositional constant-A results remain unchanged. The next research-direction choice is tracked by `rwsp-8mu.4.16`; it concerns what to build or study next, rather than permission for a routine local run under the user's standing authorization. This evidence package does not choose or authorize a new study.

Packaging validation passed all 276 tests in 16.829 seconds, ontology validation (181 typed nodes/241 edges) and `git diff --check`. The ontology records the Run, Result, code-review Finding and stop Decision separately.
