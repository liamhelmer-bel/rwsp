# Phase2 first preflight review and revisions

Actual Claude auto review of checkpoint8ac61ea returned **NO-GO** before any isolation attempt. Raw review: `artifacts/reviews/phase2-construction-prerun-claude.json`, SHA256`8ae16fad59f0462b36a1998b3c118ff7f0562c0a50d1f3a2d3e459df4bfb5426`. Review findings are code/design inspection, not a measured isolation result.

The candidate used the controller's passwordless-sudo account; a dedicated locked nologin975 account/group replaces it. Fixed root setpriv launch drops to975 before bwrap; the separate trusted monitor drops to controller1001 before Python. Systemd creates read-only runtime/package/bundle aliases so candidate975 needs no host-home traversal or privileged per-run chgrp. Bundle files remain under a private controller parent. Provisioning acceptance is tracked separately in account-provisioning.md; its first negative outcome is preserved.

Potential locked-proc mount conflicts are removed by dropping ProtectKernelTunables/Modules. stdin is `/dev/null`. The probe checks real/effective/saved IDs, empty supplementary groups, effective/permitted/bounding/ambient capabilities, NoNewPrivs, core limits, explicit root and device-directory write denial, root read-only mount options, absent host paths and network/PID namespaces. Host mount-namespace ID comparison is only corroboration of concrete filesystem assertions.

The root filesystem and minimal device directory are explicitly remounted read-only; only the64MiB /tmp scratch permits ordinary file creation. A fixed trusted ExecStopPost monitor captures service result/exit status and cgroup memory/PID/CPU counters before unit garbage collection, into an exclusive controller-only file never mounted to candidate. Its source hash, exact UUID/cgroup and observed limits are checked after whole-cgroup cleanup. Kill/wait errors retain stdout/stderr/cleanup/limit diagnostics and fail closed. Preflight evidence records source/lock/runtime provenance and committed executable inputs; failures keep protocol, boundary and commit identities.

Parser exponent overflow/deep recursion, lineage target/checkpoint consistency and verifier returned-input identity have also been tightened with synthetic checks. No sandbox, hostile fixture or real target-model forward has run. The original committed preflight protocol remains immutable and unexecuted. New v2 protocol/Experiment explicitly supersedes it. A fresh actual Claude review of the combined revisions and a controller GO are required before the sole v2 preflight attempt.

Second actual Claude review atb3154aa returned NO-GO: the local cpu.stat contains
`core_sched.force_idle_usec`, rejected by the monitor parser; rejected monitor
diagnostics were also dropped. No probe was attempted. The code-only correction
accepts bounded dotted lowercase counter keys while retaining duplicate/numeric
checks, preserves rejected bounded monitor records and binds local parsing/cleanup
dependencies into the boundary digest. V2 policy values are unchanged; a matching
fix commit still requires actual narrow Claude GO before its single attempt.
