# Agent Instructions

Project: **rwsp**, a local lab for weight-space programming (WSP) experiments. Read the
[design](docs/superpowers/specs/2026-11-08-rwsp-lab-design.md), the
[ontology guide](ontology/GUIDE.txt) and the [typed knowledge graph](ontology/knowledge.toml)
before changing the plan, the environment, an evaluation protocol or a training run. The ontology
records what is verified, what is only claimed, what was decided and why.

## Evidence rules

- Everything from `docs/sources/gemini-wsp-conversation.md` is **unverified** (paper numbers,
  model names, timings) until an ontology node says otherwise. Do not cite it as fact.
- Keep evidence classes separate: a claim, a design-review finding, an observation and a
  measured result are different things. The validator enforces which class may carry which
  evidence.
- Update the ontology when new verified evidence changes a conclusion, then run
  `python3 -m ontology.validate` and `python3 -m unittest discover -s tests`.
- Report failures and negative results as plainly as successes. If a gate fails, stop and record
  why before choosing what next.

## Experiment discipline

- Freeze the protocol (`experiments/<yyyymmdd>-<slug>/protocol.toml`) and commit it before
  running. Changing it afterwards means a new Experiment that supersedes the old one.
- Pin model and dataset revisions by hash, fix seeds, use greedy decoding for scoring.
- Reward, held-out and final splits are disjoint. Hash them and commit the hashes before any
  training. Never score or select on the final split.
- The surgeon (any model that writes weight patches) must never be able to write to the verifier,
  the held-out data or the scoring code. Generated patch code runs only in the sandbox
  subprocess, never via `exec()` in a trainer or orchestrator process.
- Always compare against the plain-LoRA baseline at equal compute before claiming WSP helps.
- Missing data stays missing. Do not replace it with zeros or fabricated values.

## Data, secrets and git

- Bulk outputs go in `data/`, `runs/`, `artifacts/` and `checkpoints/` (untracked). Track only
  manifests with paths, sizes, sha256, code commit, model revisions, seeds and hardware.
  Git is not a dataset backup.
- Never commit credentials, tokens, `.env` files, model weights or private keys.
- Private repository: `liamhelmer-bel/rwsp`. Agents may commit locally and push code to `origin`.

## Spending money

- Do not rent GPUs, start paid API jobs, or create cloud resources without the user's explicit
  approval for that specific run. Prepare the run spec, the dry-run cost estimate and the
  hard cost cap, then stop and ask. Tokens come from environment variables on the remote host
  only.

## Working conventions

- Local hardware is ROCm (integrated GPU) with unified memory shared with other work; check
  free memory before loading models. Code must also run on CPU and on CUDA (rented).
- Use Python 3.11+ and `uv`. Keep dependencies pinned. Add heavy dependencies only when a phase
  needs them.
- Use Semble search to locate implementations and navigate directly to the result.
- Use non-interactive flags for file operations (`cp -f`, `mv -f`, `rm -f`) so commands never
  wait for a prompt.
- Track durable tasks with Beads (`bd ready`, `bd show <id>`, `bd update <id> --claim`,
  `bd close <id>`). Do not keep markdown TODO lists.
- Issues live in the shared local Dolt server (database `rwsp`). There is no Dolt remote; do not
  run `bd dolt push`.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:1105d646 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->

<!-- BEGIN BEADS CODEX SETUP: generated by bd setup codex -->
## Beads Issue Tracker

Use Beads (`bd`) for durable task tracking in repositories that include it. Use the `beads` skill at `.agents/skills/beads/SKILL.md` (project install) or `~/.agents/skills/beads/SKILL.md` (global install) for Beads workflow guidance, then use the `bd` CLI for issue operations.

### Quick Reference

```bash
bd ready                # Find available work
bd show <id>            # View issue details
bd update <id> --claim  # Claim work
bd close <id>           # Complete work
bd prime                # Refresh Beads context
```

### Rules

- Use `bd` for all task tracking; do not create markdown TODO lists.
- Run `bd prime` when Beads context is missing or stale. Codex 0.129.0+ can load Beads context automatically through native hooks; use `/hooks` to inspect or toggle them.
- Keep persistent project memory in Beads via `bd remember`; do not create ad hoc memory files.

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.
<!-- END BEADS CODEX SETUP -->
