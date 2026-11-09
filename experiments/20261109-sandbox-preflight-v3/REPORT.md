# V3 trusted isolation preflight — planned

No v3 probe has run. The consumed v2 preflight failed before its Python
assertions; its protocol and negative evidence remain unchanged. The separate
fixed credential diagnostic completed, and executor source/binary inspection
supports the [capability-loss explanation](../../docs/phase2/service-capability-finding.md).

This successor preserves the dedicated non-root candidate, empty supplementary
groups, namespace and mount isolation, read-only root and device directory,
null stdin, NoNewPrivileges, RestrictSUIDSGID and resource/cleanup controls. Only
the fixed trusted root setup receives ambient CAP_SETUID; both launchers still
clear capabilities before their non-root programs execute.

The new fixed syscall denylist, native architecture and EPERM policy must appear
exactly in the manager's properties. The trusted monitor captures those
properties for its own UUID unit with bounded output/deadline and records its
own Seccomp mode. The candidate must independently assert filter mode 2 and zero
capabilities. Mode 2 or a denied syscall alone does not identify this policy;
missing or mismatched evidence fails closed. Native architecture is a configured
restriction, not an empirical compatibility-syscall escape test.

Freeze matching code, protocol and planned ontology before actual independent
Claude review. A root GO then permits one fixed trusted probe, with a new
exclusive output artifact, 15-second service limit, no retries and confirmed
whole-cgroup cleanup. No hostile fixture or model inference is included. Record
any failure before investigating or selecting another remedy. Phase 2 cannot
close until separate adversarial and whole-phase review gates pass.
