# Actual Claude Phase 3 design review

Reviewed commit: `3e2056706e557ac0b4e86cb7240fd62b30e8a771`.
Reviewer: actual Claude Code, `--permission-mode auto --effort medium`, model
`claude-opus-5-5`; JSON `is_error=false`, verdict **CONDITIONAL GO** for scaffolding.
Raw artifact: `artifacts/reviews/phase3-design-claude.json`, 10,246 bytes,
SHA256 `2509112383a5f68e3f9cc97431794006eb6e1cefe864397fd11a61cc6316d59f`.
The reviewer read the complete design/reuse seams, checked target/tokenizer metadata,
validated ontology (126 nodes/170 edges) and ran 160 unit tests. No model, endpoint,
data generation, training, fixtures or sandbox was executed.

The revised design addresses four blocking findings:

- **B1, base fallback can win:** require a real non-base validated editor artifact,
  held_out acceptance, and at least 5pp corrected one-sided superiority against
  unchanged as well as LoRA/random/decoding. No-edit fallback cannot pass.
- **B2, undefined selection check:** fixed `held_out` 16-group guard accepts at no
  more than one fewer fully correct group than base; rejection only flags/falls
  back for reporting, never reselects. Editor rejection fails the exit. Preserve
  all control outcomes, comparing against frozen pre-rejection controls rather
  than weakening them via fallback. Existing split JSONL fields and sidecar group membership
  are specified explicitly.
- **B3, unequal usable compute:** give plain LoRA an actual separate ROCm training
  path and require its independently frozen one-step smoke before comparison freeze.
  Both arms can use the same physical GPU cap, in strict serialized phases with
  verified quiescence and common CPU scoring. Both begin prepared/resident, with
  separate setup ledger and unknown historical editor startup disclosed. No general
  deployment-cost advantage is claimed. Endpoint CPU is conservatively charged at
  whole-host logical capacity, so missing server utilization never becomes zero.
- **B4, task headroom/power:** freeze equal proportions of sum-difference bins
  0/1–2/3–9/10–30; reward-only unchanged futility band is 5–12 of 16 fully correct
  groups inclusive. Report the realistic approximately 11pp or larger detectable
  effects under the five-test Holm family. No post-outcome difficulty tuning.

Useful lower-severity suggestions incorporated: match random recipes to actual
editor tensor/count/factors; add fixed reward-fitted label-bias decoding control;
call the score constrained three-label first-position argmax; pin no-space IDs
32/33/34, compare promoted FP32 logits and record ties; quantized scale-factor grid;
FP32 LoRA adapters and explicit BF16 no-op checks if merged; mark partial-final
failure as consumed and report no partial aggregate; disclose individual-sum/addend
overlap; enforce/charge CPU separately because existing bounded_worker only bounds
wall/output; label Phase 3 as design in progress, not a measured run.

Two reviewer suggestions were not adopted without qualification:

- The proposed use of a roughly 1.8–2x measured generation speed ratio as a bound
  on training compute is unjustified. Forward generation does not bound backward,
  initialization, optimizer or target/editor hardware work. Actual usable GPU LoRA
  and a separate smoke replace that inference; no such multiplier enters a protocol.
- A client timeout is not merely a failed attempt if the server might continue
  generation. A completed malformed response is charged/rejected, but unknown server
  cancellation/quiescence stops comparison and leaves cost unknown. This prevents
  unaccounted overlap with LoRA or another arm.

Root independently requested explicit CPU linear-attention backward validation,
cache-free training, last-token-only logits, complete startup/residency accounting
and no manufactured positive result. Root also identified equality keys without
two distinct inputs: the generator excludes them before sampling and rejects
duplicate normalized inputs. Those are design decisions/source inspection,
not new measured evidence. Revised design remains subject to actual Claude diff-only
re-review before implementation proceeds. No human approval is required for these
routine fixes within the already approved direct-work scope.

Actual Claude diff-only re-review at `4cfaa52ea4d091be8537fa72fdabfa4ed591d8f3`
returned **GO to implement**, `is_error=false`, model `claude-opus-5-5`.
Raw artifact `artifacts/reviews/phase3-design-recheck-claude.json`, 8,010 bytes,
SHA256 `cccb27c0a957130f692c27f4d7f6ed0e7d4ac3ccd6dc26c4e60b6994f0520d4f`.
It revalidated 127 nodes/171 edges and 160 tests. C1 requires geometric LoRA
checkpoints until budget exhaustion or a substantial fixed epoch cap; sealed
parameters now fix steps 1,2,4,...,512 (32 epochs at batch two). No losses or model
outcomes informed those choices. The common scorer pins FP32 adapter arithmetic
with its BF16 cast, actual host CPU count is 32, and final reports include unchanged
accuracy per difficulty bin. Code and pre-run review are still required.
