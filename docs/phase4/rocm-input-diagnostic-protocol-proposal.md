# Metadata-only input diagnostic protocol proposal

Historical draft at source candidate `9688ebd2b43ea17db11e1fb39a4508c2da01076e`.
Bead `rwsp-8mu.5.4.4.4.2`. At that draft stage no protocol was frozen, no
attempt was consumed and no installed runtime root was inspected. Code GO and
a separately committed protocol plus protocol GO were required. The accepted
successor and freeze status are recorded next. This proposal does not retry
the consumed preparation attempt or change its input policy.

## Accepted successor and protocol freeze

The original draft below records the inspection at the earlier candidate.
Actual Claude accepted corrected source `5785e42b978da472794278650285e266595e575c`;
seal commit `f2d68f603abbc0ca38c9c929c9ce3d4df7b20ae0` retains its complete
141-file source map. The corrected TOML contract omits `image_id`; JSON receipts
retain null. The distinct planned protocol is now frozen at
`experiments/20261112-rocm-input-diagnostic-v1/protocol.toml`, with raw SHA256
`4efc4e0e7b094071cd6f864dc4a343d3c7ac136d64727aa046e23649f42042f8`
and 30,820 bytes. Its source map and literal parent/worker argv were checked
against the accepted seal and source builders without executing those argv.

The planned Experiment and protocol are committed together. Actual Claude
protocol GO and an external receipt bound to the eventual clean execution HEAD
remain necessary before the sole attempt. No admission, runtime inspection,
bootstrap, external receipt or consumed latch was produced by this freeze.
The protocol explicitly discloses that interpreter size/hash are historical
pins, not fresh measurements; neither interpreter bytes nor its standard
library were verified during preparation. Protocol review must accept this
limitation explicitly. The failed preparation attempt remains consumed and its
unknown original offending path remains unknown.

## Freeze blocker found by reading source

At this candidate, `rocm_input_contract.fixed_protocol()` contains
`image_id: None`. Admission parses TOML and requires canonical JSON equality of
its `diagnostic` table with that complete map. TOML has no null value, so no TOML
protocol can satisfy this candidate. This is an inspection finding, not an
executed admission failure. Do not create a workaround protocol. A reviewed code
successor must use a TOML-representable fixed contract, for example omitting the
image field from that table while retaining `image_id: null` in JSON receipts.
The final protocol must be generated from the accepted successor, never edited
to make an already consumed attempt pass.

## Literal scope and resources

The execution checkout is
`/home/openclaw/repos/rwsp-phase4-rocm-input-diagnostic-protocol`; the attempt is
`20261112-local-rocm-input-diagnostic-v1`. Its future protocol path is
`experiments/20261112-rocm-input-diagnostic-v1/protocol.toml`; its only attempt
output directory is
`runs/rocm-input-diagnostic-20261112-local-rocm-input-diagnostic-v1/`.
No arbitrary root, command, budget, output location or environment option exists.

The `diagnostic` table must equal the accepted code's `fixed_protocol()` map,
with the reviewed TOML-null correction. The candidate fixes these values:

| Bound or identity | Value |
| --- | --- |
| UID / GID | 1001 / 1004 |
| Inherited supplementary groups | `[1002, 1004, 1005]` |
| Main deadline / shared cleanup-publication reserve | 60 s / 10 s |
| Address space, each process | 536870912 bytes |
| Parent / worker hard CPU | 80 s / 60 s |
| Hard file size / core size | 16777216 bytes / 0 |
| Worker report / stderr | 8388608 bytes / 1048576 bytes |
| Combined pipe capture | 9437184 bytes, at most 8192 bytes read crossing |
| Persistent evidence reservation | 33554432 bytes, at most 16777216 per file |
| Entries / root-relative depth / path / rows | 100000 / 64 / 512 filesystem bytes / 8192 |
| Process scan | At most 4096 PIDs, otherwise fail closed |
| Retry / runtime payload reads / readlink / GPU / internet | All false |

The five literal directory roots and labels are the fixed contract's `ROOTS`:
versioned CPython, ROCm venv, CPU venv, `/opt/rocm-7.2.4` and
`/opt/amdgpu/lib/x86_64-linux-gnu`. Their two aliases are not traversed. Names and
nofollow stat tuples are private evidence. Safe rejected-name directories still
continue; unsafe, changed, inaccessible or capped subtrees mean incomplete
coverage. A complete report may contain rejected-name rows; it is not a safe-to-
copy verdict. File contents and lexical symlink targets are never collected.

The configured account groups `[4,27,44,993,1004]` are historical context only.
The exact inherited set is checked before consumption; no credential mutation is
allowed. Lack of video/render groups is an observation, not a device sandbox.
The trusted fixed worker never forks or invokes tools; there is no hostile-code
sandbox, cgroup memory limit, page-cache bound or atomic filesystem snapshot.

## Exact future seals and byte conventions

Do not confuse a review's raw JSONL identity with the seal file identity.
`reviews` must have exactly the three keys below. Values are SHA256 of the raw
bytes of the corresponding JSON seal file, each read under a 256 KiB bound:

| TOML key | Fixed seal location | Required parsed field |
| --- | --- | --- |
| `code` | `docs/phase4/rocm-input-diagnostic-code-review.json` in this checkout | `status == "GO"`; `source_sha256` equals the complete `sources` map |
| `design` | `docs/phase4/rocm-input-diagnostic-design-review-v2.json` in this checkout | `verdict == "GO_WITH_CONDITIONS"` |
| `negative` | `/home/openclaw/repos/rwsp-phase4-rocm-preparation-protocol/docs/phase4/rocm-preparation-evidence-review-final.json` | `status == "GO"` |

Each source entry is `sources.<quoted repository path>` with exactly `sha256`
and `size_bytes`. Cover every file under `rwsp/` and `tests/`, excluding only
`__pycache__` directories; no missing, extra or linked source is admissible.
The candidate enforces at most 1024 entries and 1 MiB per source file. Review and
protocol TOML reads are each bounded by 256 KiB. Source-map hashes use
`canonical_json(map)`: sorted keys, compact separators, `allow_nan=False`, UTF-8,
no added newline. The code seal carries the map itself, not that digest.

The later protocol-review seal has fixed path
`docs/phase4/rocm-input-diagnostic-protocol-review.json`. Its parsed fields must
include `status == "GO"` and `protocol_sha256` equal to SHA256 of the raw frozen
TOML bytes. Additional exact review evidence belongs in the seal, including the
reviewed freeze commit and raw JSONL path/size/SHA256. The protocol must not pin
this future seal's hash: that would create a circular dependency. The external
admission pins its canonical parsed value after the seal exists.

The exclusive external receipt at
`runs/rocm-input-diagnostic-root-v1-admission.json` must supply these required
parsed values:

| Field | Meaning |
| --- | --- |
| `tracked_clean` | Boolean true, externally checked before execution |
| `execution_head` | Actual execution checkout HEAD, distinct from code-review and freeze commits |
| `protocol_sha256` | SHA256 of raw immutable protocol bytes |
| `source_sha256` | SHA256 of canonical complete source map |
| `protocol_review_sha256` | SHA256 of canonical parsed protocol-review seal; not its raw file hash |

Record the actual code-review commit, freeze commit, protocol-review commit and
execution HEAD separately. Code and tests do not change between code acceptance
and execution. Protocol, review seals, ontology and prose are outside the source
map; adding them does not create a source hash cycle. The external receipt is
untracked, so it can name the already committed execution HEAD without a commit
self-reference. A trusted parent must prove clean tracked status; the controller
reads Git identity locally and does not independently implement Git cleanliness.

## Bootstrap and provenance limits

Freeze both exact argv arrays returned by the accepted `bootstrap(False)` and
`bootstrap(True)`, along with the literal environment used for the parent launch.
The interpreter path is the contract's versioned
`/home/openclaw/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11`.
Use isolated `-I -B -S`; the bootstrap sets RLIMITs and umask0077 before project
imports and redirects bytecode reads to the absent attempt-local prefix.
The accepted Clients helper supplies the worker's fixed environment.

The candidate checks the interpreter path and flags but does not rehash its
payload or stdlib. Historical preparation records pin a 21609352-byte executable
with SHA256 `6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e`.
That is historical evidence, not a fresh interpreter byte verification for this
run. It must be explicitly accepted as a limitation in code/protocol review or
addressed by separately reviewed provenance work. This proposal did not hash,
stat or resolve that installed path. Metadata alone would not prove byte identity.

The candidate wall clock starts in the bootstrap after its initial stdlib imports;
initial interpreter/stdlib startup is excluded. The parent limits are inherited
by worker startup, then the worker lowers CPU to60 before project imports. The
parent's deadline controls the effective main window even though the worker has
its own internal clock. Cleanup and publication share the same final10 seconds.
Parent CPU/blocks cover process start through final receipt preparation, excluding
its serialization/write tail; worker report and wait4 scopes remain separate.
Do not sum overlapping counters or turn unavailable accounting into zero.

## Freeze and release ordering

After final code GO, merge its exact sealed source successor into this checkout.
Check that prerequisite seals still match and that source coverage is complete.
Create the distinct TOML protocol and a planned ontology Experiment, explicitly
marking model/dataset revisions, seeds, decoding, splits and LoRA baseline not
applicable. Engineering metrics are coverage, rejection categories, wall/CPU,
process absence and evidence sizes; dollar cap0, GPU0 and internet0. Commit the
protocol and planned node before any runtime enumeration.

Have actual Claude review those frozen bytes and exact bootstrap/admission
contract without running inventory. Seal GO against raw protocol SHA256. Before
release, externally recheck clean execution HEAD, exact reviewed source, raw
protocol/seal hashes, absence of the attempt directory and external receipt, and
source-only metadata bounds. No group mutation or runtime probe is used to make
admission pass. Write the exclusive external receipt, then invoke the exact
reviewed bootstrap once. Preserve the consumed directory and all partial output
on any error. A preconsumption refusal is also recorded; it does not authorize an
automatic retry. No action is released by this draft.

Accepted output is canonical `report.json` plus bounded controller/client
receipts with actual PID/start binding, both pipe EOF states, exact worker-only
history, and independent confirmed absence. A malformed report, timeout,
privilege mismatch, unexpected child, held pipe or publication failure fails
closed. A resource/signal failure may prevent a final receipt; missing evidence
is failure, never success. Review the resulting evidence independently before
considering any exact allow/exclusion proposal. Names alone establish neither
secret content nor harmlessness, and never authorize copying a secret.

## Proposal validation

Ontology validation passed at269 nodes/371 edges and `git diff --check` passed.
A fresh-checkout CPU synthetic suite failed: 571 tests in38.242s,21 errors, all
new diagnostic fixtures attempting `runs/tmp...` before the ignored parent exists.
The failure log remains `/tmp/rwsp-input-diagnostic-protocol-proposal-tests.log`.
It was recorded in Beads and sent to the builder before further action. Creating
only the ignored test-output parent allowed the same unchanged-source suite to
pass571 tests in40.726s; its log remains
`/tmp/rwsp-input-diagnostic-protocol-proposal-tests-v2.log`. This is a fixture
setup correction, not a runtime diagnostic or proof that a frozen protocol can
pass. The code successor must make its tests work in a fresh checkout. No further
suite runs are needed against this superseded candidate.
