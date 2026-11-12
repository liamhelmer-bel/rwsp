# Accepted pure image planner implementation

This increment implements only the pure scope conditionally permitted by the
[design review](rocm-image-gate-design-review.json) and
[contract](rocm-image-planner-contract.md). Actual Claude gave pure-code GO for
the original candidate `45830a9faf843890a7f5b27fb94a92afcba5072b`, running 26
focused tests and ontology validation, plus one synthetic in-memory adversarial
probe; it did not run the full CPU suite. That probe identified the GNU-header
ambiguity corrected below. The original GO is source-bound and does not accept
later candidates. Raw review
evidence was 122,916 bytes, SHA256
`96d05b69f22701d96a07a332d17298e6babf1190c235bb7c497b5402b0ca81af`,
with wrapper duration 60.72277428902453 s.

Targeted actual Claude gave pure inert code GO for the GNU correction at
`f64c5f53029aeaf869372b2adb86c7a86d672e8e`, running 28 focused tests in 0.015 s,
ontology validation at 251 nodes/343 edges and in-memory error-reason probes.
It did not repeat the full CPU suite. Raw evidence was 76,632 bytes, SHA256
`9ff70fe55a648deed9d734ed03c5754cdec686c97f7434c45da1016e5eb8059b`,
with wrapper duration 54.00884192198282 s. Its suggested USTAR padding rejection,
explicit refusal-reason assertions and ontology spacing fixes are incorporated
in the final candidate. Both existing GO findings remain source-bound.

Final actual Claude gave **GO for the pure inert increment** at exact source
`f8084f7fc44a72fe692d50465f75adc68e8f828e`. It ran 29 focused tests in 0.015 s,
ontology validation at 252 nodes/344 edges and specific in-memory padding and
USTAR prefix probes, including a full 155-byte prefix. It did not repeat the
full suite, relying on the builder's 487-test report. Raw evidence was 65,143
bytes, SHA256 `0615a5bdcdbbad18f1e1e4a1f309b2d8145d4645a11fbdb3726ee94f5b789717`,
with wrapper duration 36.14275491901208 s. The
[review seal](rocm-image-planner-code-review.json) retains all three exact verdicts,
source commits, verified raw identities and coverage. This later documentation
seal changes no source or tests; the GO applies to the named code candidate.
All [B1–B10 operational gates](rocm-image-operational-gates.md) remain open.
No engine, service, runtime, model, network or GPU was used by this increment.
No protocol is frozen and no real image compatibility or scientific result is claimed.

`metadata_fixture_plan()` takes no arguments and returns fresh inert data. Its
execution, service and protocol flags remain false; unknown identities, commands
and protocol hashes remain null. The historical base reference is separately
labelled and never substituted for a verified config ID. There is no CLI,
environment reader, runner injection or process dispatch.

`alias_archive()` creates the exact proposed 10,240-byte, root-owned two-symlink
ustar fixture. `validate_alias_archive()` independently checks every field,
canonical checksum representation and all zero tail bytes. The accepted original
packager recipe remains untouched.

`parse_filesystem_export(stream)` consumes binary streams without extracting
anything. Reads are at most 1 MiB; regular payloads are discarded incrementally,
except that nine fixed protected paths receive streaming SHA256 hashes. Those
paths are `etc/passwd`, `etc/group`, `etc/os-release` and the six fixed sentinel
paths in the fixture. Hashing never follows host paths. Output retains lexical
metadata only. The contract's stream, member, name, file, extension, PAX and
metadata limits are enforced. Additional narrower limits are 256 path components
and 64 MiB aggregate extension payloads; live global PAX metadata is at most
64 KiB. All limits are private constants, not caller overrides.

Supported PAX fields are `path`, `linkpath`, `size`, `uid`, `gid`, `mtime`,
`atime`, `ctime`, `uname`, `gname` and `SCHILY.xattr.*`. Names, owners and xattrs
are bounded and validated but not retained or compared as fixture evidence.
Local PAX overrides GNU longname/longlink, which override global PAX and raw
fields. Duplicate PAX keys, stacked local headers, global redefinitions,
empty/deletion values, unknown fields, base-256 numbers, sparse forms and special
files refuse. GNU names require exactly one terminal NUL. USTAR requires exact
`ustar\0` magic plus `00` version and zero padding at offsets 500–511.
Old GNU requires exact `ustar ` magic plus
space/NUL version and an entirely zero extended region at offsets 345–511;
nonzero access/change times, sparse metadata and other extended GNU fields
refuse. That region is never read as a GNU path prefix. Bounded longname/link
records with those exact headers remain supported; full GNU extended metadata
is not supported. Only one leading `./`
and a directory's trailing slash are normalized; absolute, traversal, empty
components, control characters and whiteouts refuse. Link targets remain lexical
data; symlinks are never followed. Hardlink chains permit forward references but
reject cycles, missing/nonregular targets and inode metadata disagreement. A
protected hardlink targeting an unprotected, unhashed member refuses honestly.

`validate_fixture_metadata(base, result)` compares bounded parsed inventories.
Existing entries must remain exact, including protected content hashes. Existing
fixture leaves/subtrees and non-directory ancestors refuse. New ancestors,
sentinels and alias entries must match the fixed schema exactly, with no extra
paths. It proves only this metadata relation: unprotected contents, timestamps,
xattrs and engine semantics are outside its evidence. Passing fabricated input
dictionaries cannot establish real filesystem provenance.

`reduce_fixture_events(events)` accepts ordered synthetic evidence only. Success
requires the consumed attempt, fixed requested unit, ownership, clients, objects,
image identity, terminal evidence and independent absence proof. Hazards remain
sticky `cleanup_incomplete`; missing accounting remains null. Every outcome
keeps execution, mutation and retry authorization false. Event assertions are
test data, not proof that an engine produces them. Blocking stream reads also
remain cooperative and require a future independently reviewed outer watchdog.

Validation covers 29 synthetic tests, including a standard-library reader of the
canonical alias archive, checksum-preserving forbidden-field mutations, bounded
PAX/GNU/forward-hardlink forms, malformed archives, all principal resource caps,
exact fixture deltas and conservative lifecycle outcomes. Tests read no installed
runtime, real image, base filesystem or protected host data. GNU regression tests
use checksum-correct synthetic atime/prefix/version/padding mutations with
explicit refusal-reason assertions and do not invoke
GNU tar or claim independent proof of its semantics.

The original candidate passed all 484 repository tests in 34.973 s and 26 focused
tests in 0.015 s, with ontology validation at 250 typed nodes and 342 edges.
After the GNU-header correction, the pinned phase3 CPU interpreter passes all
486 tests in 36.534 s and 28 focused tests in 0.015 s. Ontology validation passes
at 251 typed nodes and 343 edges; `git diff --check` passes. Revision-only
production quality reports zero findings against the original candidate. These
are engineering checks, not a measured experiment result.

After USTAR padding hardening, all 487 CPU tests pass in 36.314 s and all 29
focused tests pass in 0.015 s. Ontology validation passes at 252 nodes/344 edges,
and diff checks pass. This final delta's production quality reports zero findings
against `f64c5f5`; the initial candidate's structural findings below remain visible.

Production `ripwire rwsp --quality-delta` reports no preexisting regressions and
no gating findings, with 20 visible new-symbol rows: 16 constructor/dynamic
dispatch or unwired pure API reachability findings, two state-wrapper duplication
groups, and two class-length findings. These are retained rather than suppressed;
pure entry points intentionally have no live callers. A repository-wide pass
also reports eight preexisting test `Fake.call` reachability regressions despite
those files being unchanged, plus new-symbol rows; this graph limitation is not
reported as a clean repository-wide quality verdict.
