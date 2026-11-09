# Dedicated sandbox account provisioning

The committed installer `5fb695c` was independently reviewed in actual Claude
auto mode (`claude-opus-5-5`, `is_error=false`) with GO before application.
Review artifact `artifacts/reviews/phase2-account-installer-claude.json`, SHA256
`262a0ab034c16684e39bdb748c2d1354cb4111038a64e40989627d35697b15c1`.

The one application verified exact committed installer bytes, ran with a minimal
environment, and returned **exit 1**: `Dedicated account has sudo privileges`.
This is a failed provisioning acceptance gate, not a verified usable account.
The script may have created the fixed account/group before failing; no account
was deleted or changed afterward. This negative record was committed before
investigation. No sandbox, generated code or model was launched.

Raw operational record: `artifacts/phase2/account-provisioning.json`,
291 bytes, SHA256 `6f40936ac96142e9ce93ee7a7b0cf8f7956ce7c8f5ccd0875d0922a375356aa4`.
Installer SHA256 `462dd91647ff5d14c3a3fa1a5acb10d5afb97744c85b62c56dacac1190d5b3e8`.
Negative evidence is committed before selecting a remedy.

Read-only investigation then found that this sudo build returns exit0 while
printing the explicit C-locale denial: `User rwsp-sandbox is not allowed to run
sudo on belthanior.` The original exit-code-only check was a false positive.
The revised installer at `6592416` accepts only that exact denial and rejects
grants, extra diagnostics and indeterminate output. It changes no sudo policy.

Actual Claude auto re-review (`claude-opus-5-5`, `is_error=false`) returned GO
before the second application. Artifact
`artifacts/reviews/phase2-account-installer-v2-claude.json`, SHA256
`55f230d4b202708fb5cefe6e65682687696ccba940bea799b35dfb173ade5a37`.
At2026-11-09T06:22:56Z root verified the exact committed installer bytes and
applied it once with the minimal environment. Existing account creation was
skipped; verification returned exit0, empty stderr and the expected identity
confirmation. UID975/GID975 is locked, nologin, and has no shared groups or sudo
permission. This is account setup evidence, not proof of sandbox containment.
Raw record `artifacts/phase2/account-provisioning-v2.json`,481bytes, SHA256
`9984c420e540960058504e9b3576c6520e5d1b951553c94a075cd178d8f610a1`.
Installer SHA256
`d7b8898caf8de5eb98ea0462893bed4448200274375f2f23c6bd6d9e0709a491`.
The original negative artifact remains unchanged.
