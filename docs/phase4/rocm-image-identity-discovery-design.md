# Separate offline image identity discovery

Actual Claude **GO_WITH_CONDITIONS** for passive P only at exact
`c7875b02b24d8ce46e2b5cda195c71c3cbc80cd4`; [source-bound seal](rocm-image-identity-design-review.json).
The seven literal implementation conditions below are binding. These later
clarifications are not a new reviewed source or unconditional approval. Based on accepted main
`e93d843`. Design Bead `rwsp-8mu.5.4.4.3.2` is complete; fresh implementation
is tracked by `rwsp-8mu.5.4.4.3.2.2`. The review permits a fresh passive P implementation candidate
under its conditions; this document freezes no protocol or execution approval. It changes neither the accepted pure planner nor any prior attempt.

The [operational contract](rocm-image-operational-gates.md) and actual
[design verdict](rocm-image-gate-design-review.json) remain binding: engine and
service implementation require an exact reviewed B1–B5 contract; the metadata
fixture additionally requires B6–B10 and its own code/protocol GO. The
[pure-code seal](rocm-image-planner-code-review.json) accepts source
`f8084f7fc44a72fe692d50465f75adc68e8f828e` only for inert work. Its false execution
flags never become an admission interface.

## What accepted records establish

These are historical pins or design requirements, not fresh host observations.
Only tracked records were read for this proposal; no retained diagnostic report,
discovered name, engine executable, installed runtime or source-store database
was read. No service, sudo, GPU, model, data or network probe was performed.

| Item | Accepted reference | Limit of the evidence |
|---|---|---|
| Selected engine/runtime paths | `/opt/podman5/bin/podman`, `/opt/podman5/bin/crun`; [build design](rocm-image-build-gate-design.md) | Paths only; current bytes, modes, owners, versions and resolution are unknown |
| Base reference | `localhost/heterodyne-agent@sha256:8d75b6c8177bf4ac840f5a9fefa6010f2527ae981922722c2b45517462405dc1` | Classification of the digest and its config/diffID relationship are unknown |
| Prior CPU image/config ID | `sha256:f7311c497ab54e9f1e1177cfff20ba03caa1ed6b4c68fba7fb0088d910f8f56d` | Distinct built CPU image; never substitute it for the base |
| Prior CPU packaging manifest | [tracked manifest](../../experiments/20261111-surgeon-training-smoke-v1/manifest.json): runtime manifest SHA256 `795aefc1d61f5915770113f3f1e80f0255bc7d0f40b143678fd1c06be6f25b84`, build record SHA256 `2624a2742bf7be9021a85e14622d880794cc91f4624b44eb8435f99f044b5c09` | Pins retained evidence; not authorization to reopen its bulk payload or inspect the live store |
| Rootless identity | openclaw UID1001, claws GID1004; B1 | Existing subordinate ranges and helper paths/hashes/modes still need evidence; single-ID mapping in earlier CPU work is not the selected image-building contract |
| Launcher mechanics | [supervisor design seal](rocm-supervisor-design-review.json), reviewed `8974f3228ffa156d84aa1543bea394d27e60ee84`, raw SHA256 `31f926a5ab648ca57a84975873238e3f07041a9927e8e18cee0c9920adad1e4b` | Historical systemd255/sudo-policy/group observation; does not prove current policy or engine isolation |
| Local engine documentation | [manual attribution correction](devpts-review.md): known `/usr/share/man/man1/podman-run.1.gz`, SHA256 `4e909edb66981770629b86452b2a46ad472b676ccd7b328a0e5817e817e6ab59`, belongs to distro4.9.3 | Selected binary is separate5.x, without a matching installed manual in that record. No evidence here proves its config, helper or source-store semantics |

The accepted packaging and ROCm preparation records do not supply an exact
selected-engine helper/config/store contract. Known documentation is not a
license to infer default paths or flags. No new broad documentation search or
binary `--help`/`--version` execution is needed to establish that this proof is
missing. An unreviewed saved inspect result would not discharge it either.

## Stage separation and the present stop

| Stage | Permitted future work after its own approvals | Hard boundary |
|---|---|---|
| P: passive known-path identity | One fixed nonforking worker hashes the two exact engine/runtime files below through validated read-only descriptors | No retained binary bytes, execution, symlink target, directory enumeration, engine or store access |
| I: identity/config/helper contract | New separately reviewed contract using accepted P evidence to fix bounded exact paths, bytes-to-hash and permitted nonsecret config fields | No automatic continuation from P; unknown paths or symlink resolution require explicit review before access |
| E: source-store/base identity | New exact B1–B5 contract, code GO and separate frozen sole attempt establish nonmutating source access and OCI identity | No engine call, including help, info, inspect or save, until nonmutating namespace/store behavior and ownership are established |
| F: metadata fixture | New B1–B10-complete code/protocol review after accepted identity evidence | No fixture freeze, load/create/export/build or context derivation follows from P/I/E |

P is deliberately the only concrete discovery increment proposed for the next
implementation review. It supplies SHA256 identities for the selected binary bytes, enabling later
matching documentation/source review, while helper/config/store identities
remain absent. It does not close B1–B5. The local records do not support an exact nonmutating E
command today. Therefore the decision is **one PASSIVE identity attempt, then stop**.
Do not implement an engine adapter whose commands are completed after seeing P.
No stage may widen the scope of a consumed protocol or continue automatically.

## P: fixed passive identity contract for review

Candidate attempt identity: `20261112-rocm-image-path-identity-v1`. Candidate
execution worktree:
`/home/openclaw/repos/rwsp-phase4-rocm-image-path-identity-v1`.
Its fixed evidence directory would be
`runs/rocm-image-path-identity-20261112-rocm-image-path-identity-v1` under that
worktree. These are proposed future paths; none is created by this design.

The entire target allowlist, in order, is:

1. `/opt/podman5/bin/podman`
2. `/opt/podman5/bin/crun`

No PATH lookup, alternate binary, symlink resolution, directory enumeration or
helper/config/store search is allowed. Open `/` once as a read-only directory
with O_DIRECTORY/O_NOFOLLOW/O_CLOEXEC. Traverse only the literal components
`opt`, `podman5`, `bin` using descriptor-relative open with those same flags;
retain the ancestor descriptors through each target operation. Never reopen a
constructed absolute target path. Open the literal final component relative to
its validated parent with O_RDONLY/O_NOFOLLOW/O_NONBLOCK/O_CLOEXEC. Immediately
fstat the resulting descriptor and refuse anything except a regular file before
reading any bytes; O_NONBLOCK prevents a substituted FIFO from blocking open.
No writable descriptor, mmap, loader, ELF execution, readlink or xattr/capability
query is permitted. Missing/inaccessible/symlink/nonregular input refuses.

Observe ancestor and target type, device, inode, uid, gid, permission/special
mode bits, nlink, size, mtime_ns and ctime_ns. Do not invent expected installed
owners/modes. Proposed admission policy for actual design review: each ancestor
must be a directory, each target a regular file, owners must be root or the
trusted worker UID1001, and group/other write bits must be absent. These are
proposed trust predicates, not measured metadata; exact installed ownership is
retained as observation. A different policy needs explicit design review before
freeze, never a fallback chosen after a rejection. An unsafe/unreviewed ownership
predicate refuses before target bytes are read. This policy trusts the operator
UID; it cannot exclude a privileged or same-UID concurrent writer.

Pre-read fstat size must be positive and at most128 MiB per file; cumulative
accepted sizes and actual bytes read must not exceed256 MiB. Read at most64 KiB
per call, with a deadline check before/after every open/stat/read. The first read
is exactly four bytes and must equal ELF magic `7f 45 4c 46`; short/other magic
refuses without hashing the remainder. Feed those same four bytes and subsequent
bounded reads into SHA256 on that same descriptor, without seek/reopen or payload
retention. Consume exactly the pre-read size, then request at most one byte to
prove EOF. That sentinel can bring total read requests to256 MiB plus two bytes;
any returned sentinel byte refuses, is never retained and is not accepted input.
No subprocess parses the ELF, and no version is inferred from magic or hash.

After hashing, require the target fstat tuple equal its pre-read tuple and every
retained ancestor tuple unchanged. Use nofollow descriptor-relative stat of each
literal child name to confirm its device/inode/type still matches the opened
object; never use the returned name to redirect access. Compare the full target
name tuple to the final descriptor tuple. Any changed identity, byte-count/size
mismatch, deadline/cap overflow or path-to-descriptor disagreement makes P
INCOMPLETE and stops without fallback. Close all descriptors on every exit.
Retain only fixed target index, digest, accepted byte count and bounded
pre/post metadata/ancestry evidence; never log or save binary bytes or decoded
strings. A failed/incomplete hash has no accepted digest. These checks detect
specified drift but do not prove an atomic snapshot or exclude undetectable
concurrent modification. Reads may cause kernel access-time updates; the design
claims no explicit file/store writes, not a bit-identical filesystem snapshot.

Run only as inherited nonroot UID1001/GID1004 with the exact historical group
set `[1002, 1004, 1005]` from
`rwsp/rocm_input_contract.py`; mismatch refuses, without changing groups. No sudo,
service, engine, shell, external stat client or subprocess from the worker.
Use one dedicated controller and one fixed trusted worker. Reuse the accepted
`rocm_prepare_clients.Clients` bounded capture/observer/EOF/descendant accounting
and diagnostic bootstrap/admission patterns, with a separate literal contract.
Do not reuse the installed-runtime inventory worker or its root set. Preserve
legacy clients and every frozen source pin; code changes need independent review.
No public path, command, budget, environment or callable-runner injection.

The fixed worker bootstrap/argv, historical interpreter identity and disclosed
unverified stdlib provenance must be copied from the accepted diagnostic
contract into the new code candidate and independently reviewed, rather than
invented in a protocol later. No fresh interpreter hash/stat is authorized now.
An admission adapter must use a TOML-representable fixed map (no TOML null);
JSON evidence can retain null for unavailable identities. All field sets,
canonicalization and exact expected values are closed in reviewed code before
freeze; there are no default-derived paths.

Proposed P ceilings are 10 seconds main plus 5 seconds cleanup (15 total),
512 MiB hard address space for controller and worker, 15 CPU seconds controller
and 5 CPU seconds worker, zero core, 1 MiB per-file output limit, 64 KiB each captured stdout/stderr and 1 MiB total retained
metadata including receipts. At most two target rows and one worker launch;
only the four fixed ancestor directories and two fixed final components may be
opened or examined, with at most six target-adapter opens and32 target-adapter
stat/fstat calls. Close each
target descriptor before changing targets; close retained ancestors at final
exit. The byte caps are maxima, not a claim that
hashing that much data fits the hard10-second main deadline. All admission, reads and serialization must fit the main
deadline; cleanup starts on completion or failure, nested in the fixed total.
Reuse existing bounded 4096-PID/depth64 descendant accounting only for the
controller's own ancestry, never as host discovery. Failure to obtain final EOF,
reap or trusted absence by the deadline is cleanup-incomplete. No root service
exists to clean, and no external process is signaled by UID or name.

Synthetic tests must cover a symlink at every component, nonregular/FIFO leaf,
unsafe owner/write-bit policy, descriptor/name replacement, changed pre/post
metadata, short/non-ELF magic, truncation/growth/EOF sentinel, per-file/aggregate
caps, deadline/stream cap, missing EOF/reap and partial receipt failures. Assert
only synthetic fixtures are opened, and no binary bytes reach evidence/errors.

Before P: actual design GO, reviewed committed implementation and these synthetic
negative tests, then a committed immutable protocol and planned Experiment,
then actual protocol GO and an exclusive external0600 admission receipt binding
the actual clean execution HEAD, exact source-blob manifest, raw protocol hash,
canonical parsed review-seal hash and fixed argv digest. Recheck clean HEAD and
source before/after; reject existing evidence/admission/latch. Consume a distinct
exclusive latch before the first target or ancestor open/stat/read, including
calls in an admission path. Never use a target precheck outside that consumed
attempt.
Code/protocol review seals must remain outside any source-map self-reference.
No frozen protocol or Experiment is created in this design task.

A bounded exclusive receipt records first failure and all subsequently observed
cleanup failures separately, target rows attempted/not attempted, cap/EOF states,
controller wall/self CPU and reaped-worker CPU with explicit scopes. Missing
counters remain null with reasons; overlapping values are not summed. Failure to
write a final receipt leaves the latch/partial evidence and an incomplete outcome.
Success means two bounded descriptor-bound SHA256 identities with stable checked
metadata and complete owned-client cleanup. It establishes the observed bytes
only, not trusted provenance or selected-version behavior. It does not establish
helper existence, namespace ownership,
source-store identity, base config or compatibility. Preserve every refusal;
no retry, alternate path or dynamic increase of a cap. Independent evidence review
and ontology recording precede any separately designed I.

## Required later B1–B5 contract; none is discharged by P

B1 retains normal rootless mapping with existing subordinate-ID assignments and
existing hash-pinned setuid newuidmap/newgidmap. I must pin exact helper paths,
bytes, owner/mode/capabilities and account/range evidence using an explicitly
reviewed nonsecret allowlist. They are unknown today. Never chmod/chown/install a
helper or edit account/subid files. E's trusted engine ancestry must have
NoNewPrivileges disabled so existing setuid mapping can work. A later nonroot
diagnostic container still requires cap-drop ALL and no-new-privileges. No
single-UID flattening, rootful or privileged fallback.

B2 reuses the root system-manager ownership and bounded client mechanisms in
`rocm_prepare_service.py`/`rocm_prepare_clients.py`, not their fixed preparation
contract. Its TasksMax1/NNPyes/2GiB/**600+10** profile is unsuitable for image
work. The image budget is **600 seconds main plus60 cleanup, 660 total**;
8GiB memory/swap0/tasks512/CPUQuota400% remain the existing image proposal.
The complete launch and effective-property contract, fixed discovery-specific
unit (distinct from the fixture unit), exact nonroot credentials, Delegate=yes,
NNP=no engine ancestry, private environment/cgroupfs profile and all per-command
allocations must be written and reviewed before E. No guessed flag or inherited
default is an executable plan. Reuse the already enumerated preparation
stop/kill/reset-failed command shapes only after a fresh literal
unit/Description/InvocationID/start/cgroup ownership check before every mutation.
Retain counters before destruction; independently prove empty owned cgroup and
absence of every owned client/helper session. Bound sudo pty output and root
systemctl descendants; killing sudo is insufficient. Ambiguity preserves foreign
state and makes cleanup incomplete. Missing rights refuse; no sudoers/template
installation. P has no service launcher or root-manager cleanup path.

B3 requires the precise source engine config/root/runroot/namespace identity,
proof of which locks and state transitions even read clients perform, and how
all client/helper/pause lifetimes are owned. UID1001 alone is not ownership.
Do not open the live store database, copy it, enter an existing namespace, join
or kill a shared pause process, or use a read command to discover whether it
mutates. A source client needing unowned shared namespace/runtime state refuses.
Neither old CPU success nor private destination state proves safe source access.
If matching primary documentation/source and observed I identity cannot justify
an exact nonmutating access path, E stays blocked; it is not an experiment to
find a fallback. No `unshare`, store migration, tag change, maintenance or `--rm`.

B4 requires verified selected-engine controls for private0700 graphroot, runroot,
XDG_RUNTIME_DIR, HOME/config/cache/data, engine tmpdir and TMPDIR, fixed containers,
storage and registry configs, no credential/proxy/hook/plugin/network inheritance,
registry search/remapping disabled and refusing short names. Pin exact supported
schema/controls, cgroupfs delegation and private pause placement before argv is
written. Do not guess config filenames, environment-variable support or default
store locations. All pause/conmon/mapping/client identities must be within the
captured owned cgroup; include start-time evidence and final absence independent
of image inventory. An unowned helper refuses without killing or modifying it.

B5 requires evidence of schema/OS/architecture/rootfs
type, **config digest and ordered uncompressed rootfs diffIDs**, with cryptographic
relationships to any later OCI archive/manifest. The historical8d75 reference
remains unclassified, not a config digest. A later private save/load uses only
oci-archive and must compare equal config digest plus equal ordered diffIDs;
recompression/manifest differences are separately recorded. FROM uses verified
loaded config/image ID, never a floating tag or historical reference substitution.
No save/load is part of P or I. A bounded search of accepted CPU packaging
records (`packaging.md` and the training/devpts evidence manifests) found the
base reference and prior image ID, but no pinned base OCI archive/config/diffIDs.
This is a scoped gap, not proof no artifact exists. If another accepted manifest
pins a suitable archive, prefer a new frozen offline archive-identity parse over
engine access. Neither opening nor parsing archive payload is authorized now.
Existing final-filesystem tar parsing is not an OCI-layout/config validator: reuse its bounded parsing primitives only where
semantically applicable, and review a small pure digest/strict-JSON validator if
needed. No new generic engine/discovery framework follows from this design.

## Review disposition sought

Accept or reject the narrow P design and its explicit stop. Before implementation,
settle its literal bootstrap and exact evidence schema
in the reviewed code contract. Before any I freeze, settle the closed helper,
config and documentation allowlist from observed identity without credential or
store payload reads. E still needs the complete exact B1–B5 contract described
above; absence of selected-version nonmutating source-store proof remains a
blocking decision, not a value to fill by probing. B6–B10 remain fixture gates.
No acceptance here proves static ABI, imports, GPU readiness, training efficacy,
scientific gates or rental readiness. Existing Qwen and all 42 historical
protocols remain unchanged. Separate code audits are continuing; no new phase
pass follows from this design.

The identity revision supersedes the metadata-only proposal at `5cebd14`; no
extra metadata-only attempt is implemented or frozen.

Validation for this documentation seal: ontology valid (281 nodes,387 edges);
10 ontology unit tests pass; `git diff --check` passes. Source-scoped
`ripwire rwsp --quality-delta` reports zero regressions. The whole-worktree
scan exits0 but reports one new verbosity row in the untracked raw-review summary
under `runs/reviews/`; no production source changed and that artifact is preserved.
No full training suite was rerun.

## Binding actual Claude review conditions

The following seven conditions are retained verbatim from the source-bound
review of `c7875b0`. They apply before code GO or protocol freeze.

1. **Test seam without injection.** The negative tests need to fake things like root ownership on synthetic fixtures. Do that only through a private, module-internal seam. The production entry point must take no target, root, policy, budget or callable argument. A test must assert that the literal two-target tuple and the ownership predicate can't be overridden from argv, environment or protocol.
2. **Prove which files were opened.** "Only synthetic fixtures are opened" must be checked by recording every `os.open`/`openat`/`fstatat`/`stat` call in the worker. The tests assert the exact call sequence and that the counts stay within 6 opens and 32 stats. Add a negative test where a 7th open or 33rd stat refuses.
3. **Short reads.** Loop on short reads until the size from the pre-read `fstat` is reached, with `EINTR` retries bounded by the deadline. A zero-byte read before that size means truncated and incomplete. Any byte returned by the EOF sentinel means grew and refuses. Each case needs its own test, plus a test that a 4-byte file with valid ELF magic and nothing else is handled as the code defines.
4. **Ownership policy fixed before freeze.** The admission predicate (root or UID1001 owner, no group/other write bits, on all 4 directories and both files) is written literally in the reviewed code. The setuid/setgid/sticky bits and `nlink` are recorded as observations only, unless review explicitly makes them refusals. There's no fallback after a refusal. Tests cover: a directory owned by another UID, a group-writable directory, an other-writable target, and a refusal that happens before any target byte is read.
5. **Swap tests per component.** Replace each of `opt`, `podman5`, `bin` and the final file, by rename or symlink, between open and the post-check. Each must give INCOMPLETE with no accepted digest. A FIFO, socket or directory as the final file must refuse without blocking.
6. **Clean evidence.** Evidence and errors carry only fixed target indexes, enum-coded reasons, digests and numeric metadata. No exception text, paths beyond the fixed allowlist, or file bytes. Test this by planting a marker byte string in the synthetic payload and asserting it appears nowhere in the evidence or receipt.
7. **Ontology wording.** Before or with the code change, add the superseded commit `5cebd14` to the superseded node's provenance. Its current source is the live doc, which no longer contains that design. This is a wording fix, not a blocker for P itself.

Counter-boundary clarification for implementation and actual code review: the
6-open/32-stat ceilings apply to the target-observation adapter, including all
ancestor and file operations. They are not a claim about total Python-process
filesystem syscalls. Bootstrap, import, source admission and exclusive receipt
I/O have separate fixed allowlists/caps and accounting, and cannot call the
target adapter before the consumed latch. Private tests record every target
adapter operation and assert its exact order plus absence of any other host
target access; a7th target open or33rd target stat refuses before its syscall.
Actual code review must trace this boundary and the independently bounded
admission paths. Preserve `Clients` default API and legacy behavior; later
full-source-union integration requires its own independent review.
