# Fixed service-credential diagnostic — planned

Bead: `rwsp-8mu.3.6`. The single v2 preflight failed before either the candidate
or monitor reached Python: both `setpriv` processes reported `setresuid` EPERM.
The negative record and consumed v2 protocol remain unchanged. The cause is
unresolved; no containment pass, hostile fixture or model execution occurred.

Read-only investigation found no applicable service prefix drop-ins or active
manager security defaults. The garbage-collected unit's current default property
values are not historical launch evidence. Journal records identify PID1, not the
failed child credentials. Installed util-linux `2.39.3-9ubuntu6.6` disassembly
shows effective-capability reactivation before `setresuid` and bounding-set
removal afterward, ruling out an early bounding-set removal explanation.
These observations do not establish the failed child's actual capability sets.

The new frozen protocol runs exactly `/usr/bin/setpriv --dump --dump --dump`
under the existing v2 root service properties and read-only aliases, omitting the
known-failing ExecStopPost drop. The controller reuses the existing command
renderer, validates its full main-command suffix and monitor property, removes
those two pieces, and inserts only the fixed dump. No arbitrary command/runtime
is accepted. No root Python, identity transition, candidate code, model inference,
network probe or account/service configuration change is part of the diagnostic.

The budget is one attempt, 15 seconds wall, 5 CPU seconds, 2 GiB RAM, no swap,
32 PIDs, 100% CPU quota and bounded 24 MiB captured output. The controller reserves
an exclusive output artifact before preparation, checks committed protocol and
source provenance using the project venv, hashes the privileged executables,
captures the credential dump, and stops/confirms the whole cgroup inactive and
empty or absent. Missing monitor evidence is expected. Parsed credential fields
and raw stdout/stderr are retained, including negative results. The completed
record replaces its interrupted sentinel. `accepted` and
`containment_attestation` always remain false, even after successful collection.

Before execution: commit matching source, protocol and ontology; obtain actual
Claude auto pre-run GO; then apply the root controller's authorized GO for this
single diagnostic. No execution is authorized by a test pass alone. A negative
result must be recorded before any remedy or new protocol. Root performs the
launch after this preparation/review checkpoint; this document is not a result.

Actual pre-run review accepted checkpoint `412f353`; see
[review and scoped root GO](../reviews/2026-11-09-phase2.md). The exact output is
`artifacts/phase2/service-credential-diagnostic.json`, checked absent before GO.
One attempt total, not one per alternate output path. The dump describes only
main-process credentials at dump time, not the omitted monitor or a later UID
transition. Early interruption may lack source/protocol provenance; it consumes
the attempt and remains incomplete. Fast completion may yield no observed cgroup
limits; declared caps must not be reported as measurements. No launch occurred
as part of preparation or independent review.

## Completed single observation

Root's authorized `4ae8fb2` attempt completed with cleanup confirmed. The dump
reports SETUID absent from effective/permitted sets but present bounding, all
IDs root, no_new_privs1 and unconfined AppArmor. Actual cgroup caps were observed.
This does not establish service entry credentials or cause: dump implementation
must be inspected before interpreting its capability output. See the
[report](../../experiments/20261109-service-credential-diagnostic/REPORT.md) and
[manifest](service-credential-diagnostic-manifest.json). No containment pass.
