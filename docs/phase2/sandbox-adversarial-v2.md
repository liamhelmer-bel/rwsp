# Adversarial acceptance checkpoint

The [v2 protocol](../../experiments/20261109-sandbox-adversarial-v2/protocol.toml) and [planned report](../../experiments/20261109-sandbox-adversarial-v2/REPORT.md) freeze the executable nine-fixture controller contract against the accepted raw v5 preflight. The old proposed protocol stays immutable. No hostile fixture has run.

This checkpoint changes only protocol and evidence documentation. It does not change the accepted boundary, fixtures, monitor, assessor, controller or resource limits. Controller construction and synthetic regressions include fail-closed malformed seccomp proof, controller-error rejection despite apparent resource events, raw durability before assessment, late-return unassessed rejection and final over-budget rejection. The runtime preparation path checks every fixture source hash and full policy before any launch, and captures committed source/locked runtime provenance.

Commit first, then perform genuine metadata-only preparation. Successful preparation is not an experiment result or permission to execute. Actual Claude GO plus a separate root GO is needed for the sole runtime attempt; root owns execution and subsequent raw-artifact audit. Any negative or incomplete result must be committed before selecting a successor. The 240-second acceptance budget is measured rather than a hard kill deadline; reserve checks and negative evidence make an overrun a rejection, not a success.

The accepted short-prefix integration and trusted v5 preflight are separate engineering evidence. Neither substitutes for this hostile suite or establishes task quality, WSP benefit, training readiness, complete syscall coverage or resistance to compatibility-ABI attacks. Phase2 and bead `rwsp-8mu.3.5` remain in progress.
