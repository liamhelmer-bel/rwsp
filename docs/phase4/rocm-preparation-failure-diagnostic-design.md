# Privacy-safe preparation failure diagnostics

Design only, Bead `rwsp-8mu.5.4.4.5.2.4`, base `eb7a256`.
No source/test/protocol modification, installed input access, runtime or service
operation is authorized by this document. The next builder must use a fresh
worktree. Existing consumed worktrees, artifacts, latches and all frozen
protocols remain immutable. Implementation review and any distinct future
protocol/review/admission are separate gates; this design authorizes no retry.

The controller reports that the sole v2 preparation at
`909a3f9d316b5c40c893546246484713ddba621d` consumed its API latch,
started, then failed with an incomplete receipt and static ValueError category.
No context/manifest/package was reported. These are controller-supplied context,
awaiting the separate evidence seal, not newly measured evidence here. The
substage and causal input are unknown. No inference about a defective runtime,
omission policy, memory limit or individual file follows from that category.

## Existing boundary and smallest change

Reuse `rwsp/rocm_container_bundle.py`'s `prepare_runtime_context`, `_prepare`,
`_copy_context`, `_verify_sources`, `_redacted_failure`, `identity.write_exclusive`
and `fs.Budget`. Its incomplete receipt already bounds JSON to8192bytes, writes
exclusively, reserves cleanup time and redacts errors. Reuse
`rocm_prepare_environment.failure_category`'s trusted isinstance whitelist;
retain the two explicit omission categories and fatal omission behavior. Keep
the child entry's static stderr and FIFO redaction unchanged. Do not add logging,
tracebacks, a traversal, event history, IPC messages, framework, root selection,
callbacks or public arguments. The public API remains
`prepare_runtime_context(attempt_id)` with unchanged return/raise semantics.

Add one private per-call cursor holding a literal `stage` string. Thread it
explicitly only through `_prepare`, `_copy_context` and `_verify_sources` where
needed. No mutable module-global cursor, thread-local state, input-derived stage,
context manager or exception object retention. Set the stage immediately BEFORE
the corresponding operation; a failed operation leaves that value as the first
failure stage. Use one static label per operation group, never per observed
entry/root/path. A stage identifies an interval, not a proven causal check.
No special exceptions need to be added to filesystem/ELF/omission helpers.

## Exact new receipt fields and categories

Extend only `incomplete.json` with a mandatory nested object for NEW failures:

```json
{"diagnostic":{"version":1,"stage":"inventory","category":"ValueError"}}
```

Existing `status`, `error_type`, `reason` remain unchanged and error_type must
equal diagnostic.category. The JSON object above shows the additional field,
not a replacement for existing fields. Only exact keys version/stage/category
are allowed in diagnostic. Version is integer1 (bool rejected). Category is one
of `TimeoutError`, `PermissionError`, `FileNotFoundError`, `FileExistsError`,
`OSError`, `ValueError`, `MemoryError`, `KeyboardInterrupt`, `RuntimeError`,
`OmittedInputError`, `OmissionContractError`. Order subclass tests before OSError;
unknown exceptions, including SystemExit and hostile subclass names, map to
RuntimeError. Do not access str/repr/args/traceback/type(error).__name__, errno,
filenames or custom attributes. Omission classes are tested before the ordinary
whitelist and retain existing static reason/raise behavior.

The stage whitelist and exact insertion locations are:

| Stage | Operation entered |
|---|---|
| unknown | Initial value before instrumented try; no stage evidence |
| limits | get previous AS limit, get initial rusage, validate/set AS limit |
| omission | load and activate existing omission selection |
| source-before | initial source_commit in _prepare |
| inventory | five-root inventory comprehension in _copy_context |
| aliases | cross-root alias construction and validate_links loop |
| pins | _pins including host seal and lock pins |
| closure | resolver.closure |
| copy | context/runtime mkdir and selected-root copy_tree loop |
| interpreter | _interpreter(output) |
| supplemental-copy | aliases/syslibs mkdir, _stage_aliases and _stage_external |
| recipe | recipe encoding and exclusive Containerfile write |
| sources-after-copy | first _verify_sources call in _prepare |
| records | _context_records |
| verify-context | seal directories, first verify_tree |
| sources-before-manifest | next _verify_sources and source_commit comparison |
| manifest | assemble/encode/write manifest |
| verify-publication | post-manifest verify_tree, _verify_sources, lock pins, _verify_attempt |
| completion | terminal rusage/accounting and complete receipt encoding/publication |
| restore-limits | AS restoration if it is the FIRST failure |

`_verify_sources` must not overwrite its caller's stage; its repeated invocation
is already distinguished at call sites. The cursor receives only the above
literal values; validation has a bounded fallback to unknown for an unexpected
internal value. No allowlist is selected by caller/protocol/environment.
The minimum useful distinction is inventory/aliases/pins/closure before context
creation; later groups prevent the same ambiguity recurring during copying.
These labels disclose only fixed source control flow, with no per-entry count,
root iteration index, path hash, basename, rejected name, ELF symbol, payload,
stat tuple, mode, identity or timing added to the diagnostic.

## Failure and completion semantics

_admit remains outside the diagnostic publication boundary: pre-admission and
partial-admission failures must not create a second attempt directory or start
another reporting traversal. They may lack an incomplete receipt; the caller
retains static failure only and stage is unknown to it. After successful _admit,
move getrlimit/getrusage into the instrumented guarded lifecycle so those
failures get `limits` if reporting remains possible. No original exception object
is stored in the cursor/receipt. Freeze first stage/category as trusted strings
before failure publication or cleanup. Missing completion remains authoritative.

The builder must handle AS restoration without masking a first failure:
restore only when the prior limit was obtained and the limit was changed;
a restoration failure after an earlier failure preserves that first diagnostic.
If restoration itself is the first failure, report restore-limits and do not
publish completion. Restore limits BEFORE complete.json publication (and before
its accounting sample, which now includes restoration); successful return still
requires complete publication. An incomplete publication failure must never
replace first diagnostics with a publication error or claim success. No retries,
overwrite or alternate reporting channel. Best-effort bounded incomplete receipt
publication follows the existing private nofollow exclusive writer and cleanup
budget; missing/truncated receipts remain missing/invalid. This does not promise
a receipt on SIGKILL, interpreter death, AS exhaustion, disk full or deadline.
No exception context/raw traceback may escape the existing redacted boundary;
raise the redacted replacement outside the original exception handler from None.

This is a narrowly justified lifecycle adjustment, not a resource-policy change.
Keep existing main and cleanup limits, no extra deadline window, and account
for diagnostics in the existing operation scope. AS restoration and all writes
must respect the existing outer deadline rather than create a fresh cleanup
extension. No aggregate CPU/IO claim: controller and service counters overlap;
API self-only accounting keeps exclusions explicit (final serialization/fsync
excluded), and changed restoration inclusion must be declared in the receipt
scope text and future protocol. Failure diagnostic contains no new counters.

## Controller consumption boundary

Extend `_run` only to populate `api_failure_diagnostic` after service termination
and confirmed owned-process cleanup, within the existing outer cleanup deadline.
Use one bounded8192byte read of the literal incomplete.json through existing
private/nofollow provenance helpers and strict JSON. No directory walk, context
reopening, manifest or private payload read. Require consumed+started existence,
complete absent, incomplete present from the already-bound OUTPUT directory;
verify regular private ownership/mode via existing p.private before reading.
Do not invoke success-only `_api_receipts` or validate a nonexistent manifest.
No new path argument and no change to service success/cleanup determination.

Controller field is exactly
`{"state":"available","stage":"inventory","category":"ValueError"}`
or `{"state":"unknown","stage":null,"category":null}`. For availability,
validate the ENTIRE incomplete receipt: exact existing keys plus diagnostic,
status incomplete, trusted error_type, one of its existing static reasons with
omission consistency, exact diagnostic keys/version/enums, category equality.
Any old receipt without diagnostic, missing/read failure, oversized/duplicate-key
or malformed JSON, inconsistent latch/completion states, unexpected key/value,
cleanup not confirmed or exhausted budget yields unknown. Preserve old api_states
and the controller's own error independently. A parsed API diagnostic does not
prove ownership of a causal input or replace service/cleanup outcome. Do not
serialize the original receipt or reader error in controller output. Metadata cap
accounting includes the small added field; max8192receipt cap stays unchanged.

No legacy receipt/protocol is rewritten. New production source intentionally
invalidates old frozen source hashes; fresh implementation/test review and a
new frozen protocol, exact complete source pins and admission are required for
any future run. No automatic successor, target inspection or current rerun.

## Synthetic verification required of the fresh builder

Use temporary synthetic roots, literal fixtures and existing private binding
patch seams only. No installed roots, historical private evidence, models,
service manager, GPU, network, engine or real preparation invocation.

1. Exercise real `prepare_runtime_context` -> `_prepare` -> `_copy_context`
   with tiny synthetic directory trees and a bounded fixture omission selection;
   replace only external fixed pins/roots/admission with existing synthetic seams.
   Inject a ValueError at actual fs.inventory and resolver.closure calls; assert
   the REAL exclusive incomplete receipt records inventory vs closure, complete
   absent, static stderr/exception output, no extra traversal and no retry.
   Patching `_prepare` to throw is insufficient for this regression.
2. Cover each table boundary by injected helper failure at its first operation;
   repeated _verify_sources failures must retain caller-specific stage. Assert
   all labels are reachable except unknown fallback, with successful path
   producing unchanged complete schema and no diagnostic/incomplete receipt.
3. Malicious exceptions with names/str/repr/args containing sentinel private
   paths and side-effecting str/repr; nested causes; omission failures; subclass
   precedence; MemoryError/KeyboardInterrupt/SystemExit; ensure none of those
   sentinels/formatters reach receipt/controller/stdout/stderr. Test diagnostic
   exact types/keysets and bounded invalid-stage fallback.
4. Lifecycle failures: getrlimit/rusage before set, set failure, omission activation
   and exit, first restoration failure, restoration after earlier failure,
   incomplete encoding/write failure, complete write failure, cleanup timeout,
   cap exhaustion. Preserve first failure, no successful marker on restoration
   failure and no exception-context leak. Keep old fatal omission assertions.
5. Call the real controller `_run` on synthetic private receipt files with mocked
   service/client process boundaries (no systemctl). Assert nonzero service exit
   still yields available API diagnostic after cleanup, without manifest reads;
   malformed/old/missing/oversized/symlink/nonprivate/duplicate-key receipt,
   complete+incomplete and cleanup-incomplete become unknown. Keep controller
   own failure and samples intact. Inject bounded reader errors without echo.
6. Run existing bundle/omission/preparation/controller legacy regression tests
   unchanged, real TOML fixed-contract representability/admission checks and
   ontology validation/full CPU synthetic suite. New tests must observe actual
   integration receipts, not just a cursor serializer. Exact future code review
   assesses every structural quality finding individually; no blanket pass.

These tests can establish stage propagation, privacy, caps and failure semantics
without a future runtime inventory. They cannot identify the v2 cause, prove
installed runtime closure/permissions/resources, build a package or establish
B1–B10, training feasibility, WSP improvement or phase success. Such observations
remain absent. No paid work or internet experiment is part of this design.
