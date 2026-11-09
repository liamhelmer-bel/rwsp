# V4 trusted isolation preflight — planned

No v4 attempt has run. This successor follows the recorded and committed v3 negative at `0d8fda4`; the v3 protocol and raw artifact remain unchanged. The installed bubblewrap manual identifies explicit `--unshare-user` as the required companion to `--disable-userns`. The v4 launcher adds it while preserving all earlier controls.

The fixed trusted script also invokes native `keyctl(-1,0,0,0,0)` once using stdlib ctypes. This invalid command does no key operation. It requires concrete return `-1` and errno `EPERM`, which the controller independently checks alongside exact manager policy and both Seccomp2 observations. A default unsupported-option response, missing syscall, other errno, unexpected success, unknown architecture or non-64-bit ABI fails closed. Unit tests mock the syscall; they are not runtime denial evidence. See [source and design finding](../../docs/phase2/sandbox-v4-remedy.md).

The protocol permits one trusted attempt only, under the unchanged 15-second wall/5-second CPU/2GiB/no-swap/32-PID limits. Reserve the new exclusive output `artifacts/phase2/sandbox-preflight-v4.json` before preparation. Commit matching implementation, protocol and ontology; actual Claude pre-run GO and separate root GO must precede launch. Stop and record any negative before a successor. No hostile fixtures, model load, training or host configuration changes are authorized by this experiment.

Passing would establish only this engineering preflight. One sampled native syscall plus verified configured policy does not empirically exercise all thirteen denied calls, alternate ABIs or every possible escape. EPERM by itself does not uniquely identify the denying mechanism. Whole-cgroup cleanup and exact limits remain mandatory.
