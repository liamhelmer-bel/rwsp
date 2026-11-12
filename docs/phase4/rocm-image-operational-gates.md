# Operational gates before a ROCm image fixture

These dispositions incorporate actual Claude blockers B1–B10. They are design
requirements, not a second review or proof that the blockers are closed. The
[pure planner](rocm-image-planner-contract.md) may be implemented first. Service
and engine implementation remain NO GO pending an exact reviewed B1–B5 contract;
fixture freeze remains NO GO pending B1–B10 and actual protocol review. No probes
were performed to fill unknowns. ABI, dynamic imports and GPU execution remain
later gates and do not block pure work.

## B1. Rootless mapping choice

Choose the normal rootless engine helper profile: openclaw UID1001/claws GID1004,
existing subordinate-ID ranges and installed hash-pinned newuidmap/newgidmap.
The trusted engine ancestry must not set NoNewPrivileges; preserve helper setuid
operation without changing any helper, account or host configuration. Never load
a multi-owner image through single-UID ownership flattening. A future diagnostic
container still requires nonroot/cap-drop ALL/no-new-privileges. No rootful or
privileged fallback is available. Exact helper paths/bytes/modes and the selected
engine's mapping/config behavior are not yet pinned: this remains an operational
implementation blocker, not authorization to discover a fallback during a build.

## B2. Root system-manager launcher and ownership

The launcher prefix is the argv vector
`/usr/bin/sudo -n /usr/bin/systemd-run --no-ask-password --service-type=exec --unit=rwsp-phase4-rocm-image-metadata-v1.service`.
Append only individually enumerated fixed properties for User=openclaw,
Group=claws, Delegate=yes, KillMode=control-group, SendSIGKILL=yes, retained
terminal unit, hard resource limits, exact working directory/private environment
and the trusted engine supervisor command. Never use a user-manager unit,
`--collect`, shell evaluation or an automatically renamed unit. Every effective
property must be verified before release. The complete suffix/command is pending;
the prefix is not an executable launch plan.

Existing host `NOPASSWD: ALL` and `Defaults use_pty` were recorded by actual
Claude's accepted preparation-supervisor design review at
`8974f3228ffa156d84aa1543bea394d27e60ee84`, raw SHA256
`31f926a5ab648ca57a84975873238e3f07041a9927e8e18cee0c9920adad1e4b`
([seal at ea6abfb](https://github.com/liamhelmer-bel/rwsp/blob/ea6abfbf41108eff4c86e50f65b9cdcdee5cfb9b/docs/phase4/rocm-supervisor-design-review.json)).
This is a historical review observation, not a new sudo policy check. Use the
existing authorization; install no sudoers rule or unit template. Missing rights
refuse. Read-only systemctl show runs without sudo. Owned mutations use fixed
`/usr/bin/sudo -n /usr/bin/systemctl --no-ask-password` plus exactly stop, kill
or reset-failed on the literal unit after fresh InvocationID/cgroup checks.
Signal/kill-whom flags and deadline allocation must be enumerated before B2 closes.
Bound pty output and track descendants; killing sudo alone cannot prove its root
systemctl child gone. An unkillable or ambiguous client forces incomplete cleanup.

## B3. Read-only access to the existing image store

The source is openclaw's existing local store, as used by accepted CPU packaging,
not a guessed default rootful store. Its exact engine config, root/runroot and
namespace identity must be pinned from existing evidence or a separately reviewed
frozen discovery; they are presently unknown. Image save may take ordinary read
locks. Lock waits are bounded within the attempt; never bypass locks, copy a live
database, run maintenance, change tags, remove images/containers or use `--rm`.
No command contacts a registry or changes Qwen. Source-store read clients and
helpers need their own ownership/cgroup accounting; never claim a shared pause
process is owned merely because its uid is1001. If source-store access would
mutate/reuse shared namespace state in an unowned way, refuse. The exact source
save/inspect command and nonmutating namespace behavior remain unproven B3 gates.

## B4. Entirely private engine state and helper lifetime

The destination profile has exclusive 0700 directories for graphroot, runroot,
XDG_RUNTIME_DIR, HOME/XDG config/cache/data, engine tmpdir and TMPDIR. It has
private fixed containers, storage and registry configuration files, selected
through the selected engine's verified controls for CONTAINERS_CONF,
CONTAINERS_STORAGE_CONF and CONTAINERS_REGISTRIES_CONF. Registry search/remapping
is disabled and short-name handling refuses; no inherited hooks/plugins or
credential search are allowed. Merely setting an unsupported variable is not
configuration isolation. Select cgroupfs management inside the delegated owned
unit, with no dependence on an unowned systemd user bus.

Every pause process, conmon, mapping helper and engine client must be created
within the captured unit cgroup and private namespace. Require explicit pause
identity/start-time evidence and final absence independently of image/container
inventory. Do not join an existing user namespace through shared runtime/tmp/pause
state. Refuse any helper observed outside the owned cgroup. A root helper or
engine object with ambiguous ownership is preserved and cleanup is incomplete.
Selected-engine support for exact globals/config schema, hook disabling, private
pause placement and rootless cgroupfs delegation still needs primary local
documentation or separately frozen observations. No guessed flags become argv.

## B5. OCI base identity across save/load

Use local `oci-archive`, never docker-archive. Pin and hash the archive as measured
output and verify the loaded base by **equal config digest and equal ordered
uncompressed rootfs diffIDs**; schema/os/architecture/rootfs type must also match.
Recompressed layer or manifest digest differences are recorded and are not
mistaken for config identity. Private FROM uses the verified loaded image/config
ID, never a floating tag or the original name@digest.

Existing records call `8d75…` a base digest but do not establish here whether it
is a repository/manifest/config digest. The exact config digest and ordered
diffIDs are not known in this proposal. B5 cannot close by relabeling that hash.
A separately frozen, reviewed read-only identity-discovery stage may establish
them before the metadata-fixture protocol; it has its own consumed identity and
report. No unfrozen inspection is permitted. The pure planner retains nulls.

## B6. VFS amplification, time projection and disk watcher

Do not treat the 64 GiB archive ceiling as a feasible 600-second payload. Before
any storage mutation, use independently justified base-size upper bound S,
layer count L and archive-size bound A to project at least
`(L + 12) * S + 2 * A + 2 GiB` peak additional bytes. This conservative proposal
covers per-layer VFS expansion, six COPYs, ADD, two inspection rootfs copies and
archive overhead; an implementation must explain each term and add any missing
storage. A CLI Size field is not automatically a verified logical upper bound.
Missing size/layer evidence or an unjustified bound refuses. Record the estimate
and its evidence/assumptions before mutation.

Admission requires projected bytes plus a 100 GiB retained free-space floor,
and at least the existing 200 GiB initial minimum. Projected I/O plus fixed
overhead must fit 600 seconds under a frozen justified throughput assumption;
the method/assumption is not yet established, so no feasible-time claim is made.
Stream both final-filesystem exports directly into the bounded parser, without
retained rootfs tar files. Sample actual filesystem free bytes at least once per
second and before each mutation; crossing100 GiB initiates owned stop. Record
low-water marks and possible between-sample overshoot. These are watchdogs, not
hard disk quotas. Do not silently raise time/disk caps when VFS is impractical.

## B7. Never-started inspection containers

Create only a uniquely named/labeled, privately stored stopped object from its
verified config ID, with no pull, network, mounts/volumes, hooks or host paths,
and an explicit inert literal command `/__rwsp_never_execute__`. It is never
started, even if export fails. Refuse nonempty base ONBUILD or VOLUME metadata;
there is no ambiguity about omitted volume content. Record CID before export and
verify image/config association and owned labels. Exact create/export argv,
including supported no-hook/no-image-volume controls, remains unverified rather
than guessed. It must be written and reviewed before freeze, within global caps.

## B8. Fixture tree/alias order and metadata

Six synthetic COPY trees precede the alias ADD, using the six fixed runtime
destinations from accepted `rwsp/rocm_container_bundle.py` (`_ROOTS` and `_recipe`,
source at accepted42a9a426ea9578f910b3bf3803dcf4a7b1dc498c), in this exact order:

| Synthetic relative source (trailing slash) | Absolute destination (trailing slash) |
|---|---|
| `fixture/cpython/` | `/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/` |
| `fixture/rocm-venv/` | `/home/openclaw/repos/rwsp-phase3/environments/phase3-rocm/.venv/` |
| `fixture/cpu-venv/` | `/home/openclaw/repos/rwsp-phase3/environments/phase3-cpu/.venv/` |
| `fixture/rocm/` | `/opt/rocm-7.2.4/` |
| `fixture/amdgpu/` | `/opt/amdgpu/lib/x86_64-linux-gnu/` |
| `fixture/syslibs/` | `/opt/rwsp-syslibs/` |

Each row emits exactly `COPY <source> <destination>` followed by LF, with one
space separator and no flags, quoting or interpolation. Follow all six lines
with exactly `ADD fixture-aliases.tar /` plus LF; its bytes are the canonical
10,240-byte archive. The first line remains a typed unresolved FROM slot until
B5 and is never emitted as an executable recipe with a guessed identifier.

Each synthetic tree has one regular
`rwsp-metadata-sentinel` containing exactly ASCII `rwsp metadata fixture v1\n`,
mode0444; tree directories are0555. There is no runtime payload. No COPY/ADD
chown/chmod flag is allowed. The successor expects new regular entries uid0/gid0,
and retains their fixed modes. Existing destination subtrees and alias leaves
must be absent before build; existing ancestors must be ordinary directories.

The exact union of missing ancestor paths is calculated only from those six
literal destinations, then compared to the inspected base. Newly implicit
ancestors must be uid0/gid0/mode0755; explicit copied tree directories must be
uid0/gid0/mode0555. Any differing engine default fails the frozen fixture.
Existing ancestors' metadata stays exact. By ADD time both alias parents must
already exist from the tree COPYs; only the two symlink leaves may be created,
uid0/gid0 with exact targets. The byte compiler must preserve these exact six source names/COPY lines,
all file bytes/modes and the local tar ADD bytes and hash the complete generated
fixture manifest before freeze.
The FROM config-ID slot remains unresolved until B5. Original 1001:1004 ownership
is not claimed for this new fixture; later full-image ownership needs its own
review and nonroot readability proof.

## B9. Recipe and build-option closure

Forbid COPY --from, --link, all chown/chmod variants, remote/named build contexts,
URL/git ADD, ADD --checksum, ARG/build-args, heredocs, parser directives including
`# syntax=`, SHELL, HEALTHCHECK, VOLUME, ONBUILD and RUN. Require empty base ONBUILD
and VOLUME lists. Refuse .containerignore/.dockerignore or unmanifested context
entries; no ignore-file semantics may hide bytes. No squash, shared cache/from-cache
or shared-store layers are used; fixed layers=false and private store only.
No inherited hooks or plugin can execute an alternate build path. Only the tiny
fixture can establish that local .tar ADD extracts symlinks rather than copying
an archive file; planner validation is not that evidence.

## B10. Commit order and complete protocol

Before **any** engine inspection/export/load/create/build, commit the reviewed
code and an immutable protocol plus planned Experiment. Exclusively consume the
attempt before those actions. Pin all independently available source blobs,
fixture/archive bytes and hashes, interpreter/engine/runtime/helper/config/subuid
hashes, actual base config identity, exact commands/properties and review seals.
Engine-only observations such as current size, user/env, triggers and layer count
get fail-closed rules in advance; no expected values learned through an unfrozen
peek. If identity evidence is unavailable, use B5's separately frozen discovery,
then a new metadata-fixture freeze; never edit a frozen file with observations.

The fixture protocol fixes600 seconds main plus60 cleanup (660 total), exact
per-command allocations inside that total, 4 MiB each stdout/stderr,32 MiB total
metadata and all parser/storage/watchdog caps. Complete launch/stop/reset/object
cleanup argv and remaining-time allocation are pending; no command may extend
the outer budget. Bind clean execution HEAD without a self-referential commit
hash: freeze source-blob manifest first, record the actual containing clean HEAD
in exclusive external admission, and recheck before/after. Hash and commit every
fixture file generated by the pure compiler before execution. No freeze follows
from this conditional design seal or from pure planner tests.
