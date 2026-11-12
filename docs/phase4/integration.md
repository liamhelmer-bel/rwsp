# Phase 4 implementation integration

This merge combines the separately reviewed private-devpts source
`be6f2ed13da4cd529162de2cc95fe1017084a941` and host ROCm source
`ef259e8bfee868afd77e1f26fc3116e7ead83a6e`. It makes no experiment or
readiness claim. Each frozen execution remains bound to its original source
commit, protocol, runtime and artifacts.

The training module retains the mutually exclusive `original`, `accounting`
and `devpts` selection API alongside the ROCm reward-only preparation and GPU
hooks. Code merged without manual changes. The only manual merge resolution
was an ontology append conflict: all nodes and edges from both accepted trees
were compared structurally and preserved exactly (214 nodes, 290 edges before
later evidence ingestion). All tracked protocols in each source tree were
compared byte for byte and remain unchanged.

Initial validation used the pinned Phase 3 CPU interpreter: 348 unit tests passed
in 22.246 seconds; ontology validation and `git diff --check` passed. No experiment,
service, engine, GPU import, network access or actual held-out/final row read was
performed for integration.

The ripwire quality delta against `be6f2ed` exits 2 with 21 gating findings:
14 unchanged dynamic test callbacks reported as newly dead after graph changes,
one near-duplicate pair of fake verifier implementations, and six short-horizon
churn entries on functions already changed in the reviewed ROCm branch. It also
reports the previously reviewed new ROCm symbol complexity/arity/callback debt
and a minor nine-line training-worker increase. These are retained findings,
not a zero-debt result; this merge introduces no further production-code edits.
The full test run exercises the dynamic callbacks. No tests or production code
were removed to suppress the report.

Final branch evidence and independent Claude integration review are recorded
separately; this note does not authorize a new execution at the merged source.

The accepted private-devpts evidence seal `3db9841970df80f5d76a39f55285bb96bb1cb14f`
was merged separately. Its completed experiment status and narrowed successor
decision are retained; its intentional deletion of the broad supersedes edge
is respected. The resulting graph has 221 nodes and 297 edges before final
ROCm evidence ingestion. All final-devpts nodes are exact and ROCm-only nodes
remain unchanged. See the [local readiness handoff](readiness-handoff.md) for
the validated CPU reference and the separate GPU/provider approval gaps. This
integration makes no numerical or frozen-protocol changes.

The exact ROCm negative-evidence head
`2d27ad871761b9f9e84f7ecd9480fba35b51b20b` is integrated without later v3
changes. The graph now has 225 nodes and 302 edges, preserving each branch's
intentional status/decision changes and edge deletion. All 37 protocols from
the accepted devpts head and 38 from the ROCm evidence head remain byte-identical.
Actual Claude accepted the ROCm negative evidence at its design-only descendant;
raw audit identity and scope are recorded in the readiness handoff. The audit
confirms failed/incomplete evidence, not a GPU pass. No runtime or numerical
code changed in these evidence merges. The previously reported inherited
quality findings remain, with no integration refactor to suppress them.

Final evidence-integrated validation: all 348 pinned CPU unit tests passed in
24.441 seconds; ontology validation and whitespace checks passed. No experiment,
engine, service, GPU import or protected split row was accessed for this work.
