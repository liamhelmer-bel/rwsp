# V4 trusted isolation preflight — failed

Single actual-Claude/root-approved attempt at `b34512509d3e9f9b170fb53fdbfad71ef5a7b139` returned exit1, accepted=false, seccomp_active=false. Bubblewrap reached candidate Python. The fixed probe stopped at candidate.py line39 environment-key allowlist assertion. Exact stderr is preserved in raw; no unexpected key names or values were recorded, so their identity and cause remain unknown. No hostile fixture/model ran. The empirical syscall record is null; it is not accepted evidence of a denied call.

Trusted monitor statusok and exact manager syscall policy verified. Controller observed2GiB/no swap/32PID/100%CPU limits, no controller errors, confirmed inactive service and empty/absent cgroup. These observations do not establish containment.

Raw `artifacts/phase2/sandbox-preflight-v4.json`,8886bytes,SHA256 `45b5525be5fa86a7078baee5aa7481b61c3633b1546dd8d9aef1b5393a44bfd9`; [manifest](../../docs/phase2/sandbox-preflight-v4-manifest.json), [actual review](../../docs/reviews/2026-11-09-phase2-v4-prerun.md). Consumed protocol is immutable, no retry. Negative committed before investigating environment source or remedy.
