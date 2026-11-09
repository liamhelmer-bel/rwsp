# V3 trusted isolation preflight — failed

One approved attempt at `b208dc114c12c780d7d6d0973eb09b44665e1c6e` returned exit1 and accepted=false. Bubblewrap reported `bwrap: --disable-userns requires --unshare-user`. Candidate Python assertions did not run; no hostile fixture or model ran. No retry. Preserve this consumed protocol and raw record unchanged. This negative is committed before investigation or remedy.

The trusted monitor completed and its evidence passed exact manager syscall-policy validation. It observed Seccomp2, all-zero five capability sets, uid1001/gid1004/empty supplementary groups, and NoNewPrivs1. This is monitor evidence only: candidate seccomp_active remains false and containment is not accepted. The main launcher reached bubblewrap, unlike the v2 UID-transition failure; the precise cause and successor are not determined by this report.

The controller observed 2GiB memory/no swap/32PID/100%CPU limits, no controller errors, and confirmed inactive service with empty/absent cgroup. Raw `artifacts/phase2/sandbox-preflight-v3.json`, 8236 bytes, SHA256 `7868aef39703d47648721115112a6daf47b6e054d7bc26021ec067a484e23639`. See [manifest](../../docs/phase2/sandbox-preflight-v3-manifest.json) and [actual pre-run review](../../docs/reviews/2026-11-09-phase2-v3-prerun.md).
