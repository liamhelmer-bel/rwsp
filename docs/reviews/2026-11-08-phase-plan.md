# Phase plan independent review

Reviewed plan commit: `6aa37cf`. Reviewer: Claude Code, `--permission-mode auto`,
model `claude-sonnet-5-5`, a separate model and fresh session from the Codex controller/builders.
The reviewer was restricted to reading and shell checks; no task queue or file edits.

Raw review: `artifacts/reviews/phase-plan-claude.json` (untracked), SHA256
`a2451fa540f065cf0ff6925eb164758e37ab06ecf5e9596be0013da5c3f4581b`.
The raw JSON records model usage and actual commands/results. The reviewer ran ontology
validation (40 nodes, 48 edges) and all 16 unit tests successfully. No scientific experiment ran.

Findings accepted for Phase 0 reconciliation:

- Freeze Phase 1 per-problem reference output hashes and consistency tolerances before Phase 2.
- Treat the public replay benchmark as consumed evaluation, never future search data or blind final.
- Preregister replication tolerance and stopping rule; a failed research gate needs human direction.
- Pin actual editor artifact bytes as well as target/data/code; an endpoint alias is insufficient.
- Define comparison cost units, minimum effects and multiplicity; report all controls.
- Distinguish target LoRA validation from surgeon SFT/GRPO validation.
- Include ontology ingestion, secret-safe specs and bounded container smoke in rental readiness.
- Update ontology at each phase exit and record actual independent reviewer identity.

The suggested CPU and ROCm target loading in Phase 0 is deferred to Phase 1's bounded prerequisite
smoke. Backend inventory alone is not proof of replay feasibility; loading both backends is not
necessary to establish one usable local path. No experiment claims or approvals follow from this
review. The Phase 0 code and revised plan will receive a separate complete review before closure.
