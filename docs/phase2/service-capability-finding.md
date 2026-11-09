# Why the fixed root launcher lost CAP_SETUID

The [credential diagnostic](service-credential-diagnostic.md) completed under the
unchanged v2 service properties. Its dump showed root real/effective/saved IDs,
NoNewPrivileges=1, and CAP_SETUID present in the bounding set but absent from both
permitted and effective sets. CAP_SYS_ADMIN and CAP_SETPCAP were inheritable.
This is a measured observation of the diagnostic process, not containment proof.

Inspection of [systemd v255's executor source](https://github.com/systemd/systemd/blob/v255/src/core/exec-invoke.c#L4428-L4501)
provides a matching mechanism. With an explicit user and a seccomp policy that
allows dropping privileges, the executor preserves setup privileges. It then
removes CAP_SETUID unless that capability was requested in the ambient mask,
while retaining CAP_SYS_ADMIN and CAP_SETPCAP. The installed
`systemd-executor` (255.4-1ubuntu8.18) has the same branch: offsets 0x16f85 and
0x16f8e test the setup flag and ambient bit 0x80; 0x16f97/0x16f9c drop capability
7 when absent, followed by retention of capabilities 21 and 8. Installed
`setpriv` dispatches dump mode before its mutation path; the
[upstream dump branch](https://github.com/util-linux/util-linux/blob/v2.39.3/sys-utils/setpriv.c#L904-L909)
likewise returns before capability or identity changes.

The diagnostic, source and installed binary therefore support the inference that
systemd's setup path explains the earlier setresuid permission failure. They do
not independently observe the failed v2 process at its UID-transition syscall.

The approved successor retains explicit User=root, NoNewPrivileges and
RestrictSUIDSGID and requests AmbientCapabilities=CAP_SETUID solely for the fixed
trusted `setpriv` setup. Both main and monitor launchers still clear ambient,
inheritable and bounding capabilities before executing their non-root programs.
The candidate probe must verify zero effective, permitted, bounding and ambient
capabilities. A new frozen v3 protocol and actual independent review precede any
attempt; this finding does not authorize hostile execution or establish that the
remedy works. The failed v2 protocol and its raw artifact remain unchanged.
