# Candidate source intake after embedded metadata

Design only, 2026-11-12. No network, selected host paths, directory metadata,
engine, store or source archive was read for this design. Base is accepted main
`aa6eb83`. The sole passive metadata attempt's observations were reported by the
controller to this designer; actual Claude evidence audit has returned GO on candidate `d138d61`; root
integration and the final evidence seal remain pending.
This document does not convert that report into a measured Result.

The report identifies candidate Podman main version `v5.8.8`, Go `go1.26.4`, and
VCS revision `ee099ca84b6c99376cefa765c84bf2082628e336`, modified=false; selected
Buildah `v1.43.4` and runtime-spec `v1.2.1`. Storage/common versions and all
selected checksums are missing. Crun had no supported build-info section.
Embedded metadata is forgeable. None of these values authenticates source,
proves reproducible build identity or gives runtime/config/store semantics.
Only the observed binary hashes identify the selected bytes.

## Choice and smallest useful next step

Prepare a **source-only candidate intake**, followed by static source review.
Before proceeding, the human can either supply an exact existing offline source
archive/tree path and its origin, or approve the specific network intake below.
We have no evidence that matching sources are absent locally. An operator path
avoids internet ingestion and falls under the standing local-experiment
approval, while retaining code, frozen protocol and review requirements.

An optional bounded listing of already-known `/opt/podman5` could discover a
source archive or useful documentation. It is not selected as a prerequisite:
installation layout need not include source; a negative listing cannot prove
absence elsewhere, and a directory name cannot prove a source revision. A future
local-only discovery would need its own exact listing depth/entry/name-byte/time
caps, privacy rules and frozen sole attempt before any actual path read. Do not
turn this suggestion into permission to inspect directories now. User-supplied
exact paths or the finite intake below are more direct than another broad
filesystem discovery framework.

We request no new model, service, GPU, training, engine or store operation.
Selected distro Podman 4.9.3 documentation cannot settle selected-binary 5.8.8
behavior. B1/B3/B4 source questions and all other operational gates remain open.

## Concrete network approval packet

Proposed action: one HTTPS retrieval of candidate Podman source for literal
revision `ee099ca84b6c99376cefa765c84bf2082628e336`, plus bounded provider commit
metadata, into a new exclusive local attempt. Cost cap **USD 0**, no paid API,
credentials or account use. The user explicitly requires human approval when an
experiment combines internet data and tool use; this action does both. This
proposal requests that approval and does not perform the action.

Candidate upstream repository is `https://github.com/containers/podman` based
on the known project/module identity. The endpoint's current availability and
association with this revision have **not been verified** here. No claim is made
that the revision exists publicly or that upstream source matches the binary.
The proposed literal retrieval URLs are:

- `https://api.github.com/repos/containers/podman/commits/ee099ca84b6c99376cefa765c84bf2082628e336`
- `https://codeload.github.com/containers/podman/tar.gz/ee099ca84b6c99376cefa765c84bf2082628e336`

Only these two literal HTTPS URLs are allowed; no query parameters, credentials,
redirect following, retries, pagination, recursive dependency fetching, external
links, git transports, alternate hosts or fallback tags. TLS verification must
remain enabled. HTTP non-200, unexpected redirect, missing/changed commit SHA,
unsupported content/encoding or any cap overflow fails the attempt. No automatic
recovery or cap increase. URLs in source files are data and never fetched.

Fresh candidate identity: `20261112-rocm-podman-source-intake-v1`, with future
worktree `/home/openclaw/repos/rwsp-phase4-rocm-podman-source-intake-v1` and
`experiments/20261112-rocm-podman-source-intake-v1/protocol.toml`. These are
proposed future paths, not newly probed host locations. Freeze exact paths,
source/interpreter/review pins, role paths and output schema before any request.
Check exclusive identity and source admission, then consume its sole latch.
No script or template in this document is an executable release recipe.

Finite per-attempt limits:

| Resource | Hard acceptance/retention limit |
|---|---|
| Requests | Exactly one commit request then at most one archive request |
| Commit response | 1 MiB decoded body, bounded reader with one-byte overflow sentinel |
| Archive response | 128 MiB compressed body, one-byte overflow sentinel |
| Network allocation | 30 s commit, 120 s archive, both within total main deadline |
| Main wall budget | 180 s including admission, requests, parse and publication |
| Owned cleanup | 10 s additional; 190 s outer release/cleanup budget |
| Output/disk growth | 160 MiB retained response/artifact ceiling; no extraction |
| Free disk admission | 2 GiB free before exclusive output creation |
| Process resources | 1 CPU; 1 GiB address-space/cgroup memory; no GPU |
| Archive logical data | 1 GiB cumulative declared AND actually decoded member bytes |
| Archive entries | 100,000 headers; path 4096 bytes; no recursive archive unpack |
| One member | 16 MiB declared AND actually decoded content |
| Public diagnostics | Static enum/status, selected public fields, counts, sizes and hashes |

Receipt/report bytes count toward retained disk. Partial response is bounded,
quarantined and never accepted as source. Count HTTP-decoded body bytes; request
identity encoding and reject unexpected HTTP content-encoding. Compressed tar
members use separately bounded gzip/tar parsing; reject concatenated/trailing
gzip/tar content, sparse/PAX size surprises, malformed lengths and unsupported
extensions. Parser time is inside the main deadline. Resource ceilings and
outer process ownership must be enforced by reviewed implementation; a mere
socket timeout or declared Content-Length is insufficient. No whole-host wall
hard guarantee is claimed for uninterruptible OS I/O; inability to prove owned
process absence makes cleanup incomplete and source unavailable.

Use inert bytes only. No filesystem extraction, checkout, git init/fetch,
submodules, LFS, dependency resolution, build, import, install, hooks, tests,
shell/source commands, engine commands or downloaded program execution.
The trusted local acquisition/parser code may be tested with synthetic fixtures
before release; downloaded test code is never run. Archive links are records,
not followed. Reject absolute/parent traversal/NUL paths and ambiguous duplicate
canonical names. Archive bytes and raw provider JSON stay in ignored `artifacts/`
or `runs/`, with a tracked manifest containing sizes, SHA256, literal request
URLs, bounded HTTP status metadata, code commit, interpreter and protocol pins,
credential-free transport description, timestamps and separately scoped budgets.
Do not publish raw HTTP headers or arbitrary source strings.

## Verification and actual meaning

Commit JSON must contain the exact requested SHA and a structurally valid root
tree identifier; reject missing/wrong types and excessive nesting/field counts
under explicit parser limits fixed by code review. Hash both complete response
bodies and retain them. The provider response associates a candidate repository
and commit with the downloaded URL under TLS. SHA256 pins local received bytes
for later reproducibility; it is **not** an independently authenticated upstream
signature or a Git-tree reconstruction. Archive top-directory naming is only a
structure check. A successful attempt establishes bounded retrieval of candidate
source, not cryptographic Git commit/tree verification, signed-release identity
or matching compilation of the selected binary. Do not label provider claims
`source_claim_verified` beyond exactly what was checked, and do not silently
upgrade them to binary provenance.

Static source review can nevertheless answer conditional questions: “if this
candidate source corresponds to the selected build, what controls rootless helper
selection, namespace reuse and private configuration?” A build may contain local
patches despite modified=false, optional build tags and link substitutions.
Crun and missing storage/common revisions remain unknown. Embedded dependency
versions do not authenticate a downloaded dependency graph.

## Subsequent static review scope

After evidence acceptance, a fresh task reads a small bounded source allowlist
from the immutable archive, with each selected member hashed and source locations
recorded. Never execute archive code or instructions in comments. First map the
candidate's own dependency/vendor declarations, rootless initialization and
configuration selection. Determine whether enough source is present for:

- B1: helper lookup/subid mapping and effect of inherited NoNewPrivileges;
- B3: source-store initialization, read-lock paths, namespace/pause reuse and
  possible writes before nominal save/inspect;
- B4: supported configuration selectors, private runtime/config roots, hooks,
  credential discovery, pause/helper placement and rootless cgroupfs behavior.

Report exact conditional source findings and unresolved imports/build options.
If required transitive source is absent, record missing; a new bounded source
request may be proposed. Do not recursively fetch dependencies as part of this
attempt. Human supplied offline sources require analogous bounded source
admission and provenance limitations; no untrusted Git hooks/config are invoked.

B1/B3/B4 close only when a complete exact selected-engine contract is reviewed
and relevant identity/config/helper observations are separately frozen and
accepted. B2 delegated launcher, B5 base config/diffIDs and B6–B10 remain their
own gates. No image build, ABI/GPU/sandbox/scientific/WSP/Phase5 or rental-readiness
conclusion follows from source intake.

## Review and human handoff

This design requires actual Claude auto DESIGN review and root acceptance. If
network intake is chosen, obtain explicit human approval **before the network
run**. Standing local authorization permits acquisition code and synthetic-only
tests to be prepared before that answer. Create code and synthetic tests in
a fresh phase/Bead, obtain actual Claude CODE GO; only then freeze a new planned
Experiment and source/review/interpreter manifest, obtain actual Claude protocol
GO and root release for its sole attempt. Failure consumes the identity; record
it plainly with no retry/reset. A successful receipt requires actual Claude
EVIDENCE audit before source findings are promoted. Existing consumed attempts,
all historical protocols, models and source trees remain untouched.

Reviewable human choice: “Approve the two-URL, USD0, source-only candidate intake
above, or provide an exact existing offline source archive/tree path and origin.”
The approval boundary comes from the user's explicit internet-data-plus-tool-use
rule, not from a new inferred restriction on ordinary authorized local work.


## Binding review dispositions

Actual Claude auto DESIGN GO on `6fbdccf` found no blockers. Before future CODE
and protocol GO, implement and test the following small review suggestions:

1. A codeload archive may use a leading PAX global header carrying commit
   metadata. Freeze and synthetically test one tightly bounded leading-header
   grammar (maximum 4096 data bytes), supported keys and exact expected commit
   value. Do not broadly enable arbitrary PAX paths/size/sparse extensions.
   Unknown/malformed metadata refuses; absence or a supported parsed header must
   never be mistaken for cryptographic Git commit/tree verification.
2. Freeze literal request header values: `User-Agent: rwsp-source-intake-v1`,
   `Accept: application/vnd.github+json` for commit metadata,
   `Accept: application/octet-stream` for the archive, and
   `Accept-Encoding: identity` for both. Freeze transport-owned Host/TLS handling
   and bounded header parser; prohibit inherited authentication/proxy credentials
   and ambient request customization. No claim these endpoints presently accept
   these headers was checked.
3. Bounded HTTP reading must support a missing Content-Length/chunked response,
   with strict transfer framing and body-byte accounting. Test missing/lying
   lengths and cap overflow. Treat 403 and 429 as static `http_non_200` failure,
   with numeric status retained; no retry or fallback.

The final post-review wording clarifies that human approval gates network
execution rather than authorized local implementation/synthetic tests. This
clarification and these explicit implementation dispositions are author changes
following the reviewed immutable candidate, not a second independent review.
