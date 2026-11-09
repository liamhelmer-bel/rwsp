# Fixed trusted sandbox preflight v2 — failed

The single controller-authorized attempt at code `f025ca9d64e4897b63873940fbb2e56a9a881c69`
returned exit1 and accepted=false. Candidate and monitor privilege drops each
reported `setpriv: setresuid failed: Operation not permitted`. The fixed probe
never reached its Python assertions; no hostile code or model ran. Trusted
monitor evidence was absent, so acceptance failed closed. The controller observed
2GiB memory/no swap/32PIDs/100% CPU limits and confirmed the unit inactive with
an empty/absent cgroup. Those observations do not establish containment.

Raw record: artifacts/phase2/sandbox-preflight-v2.json,3846bytes,
SHA256e744f30a73c4e17265eecdb8622125323cc8a2d1cbf1fc99d626b8fbce985010.
See docs/phase2/sandbox-preflight-v2-manifest.json for protocol/code pins.
The raw initial interruption sentinel remains in its error field despite the
completed negative result; stderr/status/accepted/cleanup establish the actual
outcome. Preserve it unchanged. No retry: this Experiment is consumed. Record
this negative evidence before investigation and any superseding protocol.
