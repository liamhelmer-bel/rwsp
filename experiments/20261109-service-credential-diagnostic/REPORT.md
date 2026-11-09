# Service credential diagnostic — completed observation

Root executed the sole authorized attempt from
`4ae8fb285d50ef450886166c322155bb8bc16398`. Root reports CLI exit0 and tool wall
0.12 seconds; those are controller attestations, not fields in the raw artifact.
The stored record says `status=ok`, `complete=true`, `accepted=false`,
`containment_attestation=false`. No retry, UID transition, bwrap, monitor,
candidate or model execution occurred.

The fixed setpriv dump reports all UID/GID fields zero, supplementary groups
`[none]`, no_new_privs1, Securebits `[none]`, AppArmor `unconfined`, no ambient
capabilities. SETUID is absent from effective and permitted capability lists and
present in the bounding set. SETGID and SETPCAP are present in effective and
permitted sets; inheritable capabilities are setpcap,sys_admin. This describes
what dump mode printed, not necessarily credentials at program entry or at a
later attempted UID transition. Whether dump mode changes capabilities must be
checked before assigning a cause to v2's EPERM.

Unlike the pre-run possibility of a very fast missed sample, this attempt did
capture actual cgroup values: memory.max2147483648, memory.swap.max0, pids.max32,
cpu.max`100000 100000`. Cleanup confirms inactive unit and empty/absent cgroup;
controller_errors is empty and stderr empty. Missing monitor is expected. These
measurements and successful collection do not establish containment.

Raw: `artifacts/phase2/service-credential-diagnostic.json`,7926bytes,
SHA256 `04952a4913d28a4f199a3e4c7c3613f5acf086d7ba42cb382c627538d45b5c0a`.
Protocol/source/executable pins are stored with the raw evidence; tracked manifest
is `docs/phase2/service-credential-diagnostic-manifest.json`. Preserve the v2
negative and this consumed diagnostic unchanged. Record this observation before
investigating the dump implementation or choosing a remedy.
