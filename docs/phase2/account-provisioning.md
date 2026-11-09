# Dedicated sandbox account provisioning

The committed installer `5fb695c` was independently reviewed in actual Claude
auto mode (`claude-opus-5-5`, `is_error=false`) with GO before application.
Review artifact `artifacts/reviews/phase2-account-installer-claude.json`, SHA256
`262a0ab034c16684e39bdb748c2d1354cb4111038a64e40989627d35697b15c1`.

The one application verified exact committed installer bytes, ran with a minimal
environment, and returned **exit 1**: `Dedicated account has sudo privileges`.
This is a failed provisioning acceptance gate, not a verified usable account.
The script may have created the fixed account/group before failing; no account
was deleted or changed afterward. The meaning of the sudo policy check has not
yet been investigated. No sandbox, generated code or model was launched.

Raw operational record: `artifacts/phase2/account-provisioning.json`,
291 bytes, SHA256 `6f40936ac96142e9ce93ee7a7b0cf8f7956ce7c8f5ccd0875d0922a375356aa4`.
Installer SHA256 `462dd91647ff5d14c3a3fa1a5acb10d5afb97744c85b62c56dacac1190d5b3e8`.
Negative evidence is committed before selecting a remedy.
