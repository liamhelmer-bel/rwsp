# Successor preparation stopped before protocol freeze

The final fixed worktree metadata preflight passed: all 154 accepted host-seal
records and all four lock-path variants have zero normalization changes and zero
omission conflicts. No pin was dropped. The exact accepted bounded reader admitted
the fixed 2135-byte diagnostic report. Only existing metadata and lexical path
strings were used; no runtime input inventory, stat, readlink or payload operation
occurred. The manifest records seal and counts-artifact sizes and SHA256.

Protocol construction then found a blocking source contract mismatch in accepted
CODE `4bfb2ba7191e60739caf668cf54472fbeefd863d`.
`rwsp/rocm_prepare_provenance.py` uses `tomllib.loads` and directly forwards
`protocol['omissions']` to `omission_contract`. That exact contract requires both
`descendant_count` and `descendant_bytes` to be Python `None` and requires their
keys. TOML has no null value, so a valid TOML protocol cannot satisfy this
admission. Omitting keys, quoted null strings and other scalar substitutes fail
the existing exact-key/canonical-JSON checks. Unquoted null/None/nil are rejected
by the real parser. The accepted in-memory omission object passes validation;
this does not supply a serializable protocol.

The current synthetic admission fixture mocks `tomllib.loads`. Its test named
`test_valid_independent_admission_and_real_toml_contract` roundtrips only the flat
preparation table through the real parser, leaving this full-protocol boundary
uncovered. This is a code-inspection finding, not a measured experiment failure.

Stop honored before creating the new protocol or any planned Experiment/Run.
No controller, child, service, privileged command, runtime inventory, build,
engine, GPU, model, dataset, network experiment or paid job was invoked. The v2
attempt remains unconsumed; consumed v1 remains unchanged. All accepted source
and test bytes, all 42 frozen protocols and prior ontology nodes/edges remain
unchanged. There is no protocol or runtime GO. A separately reviewed successor
code change and complete real-TOML admission regression are needed before any
new freeze; this record does not authorize or implement that change.

Validation: ontology 297 nodes / 413 edges passes. The pinned CPU interpreter
passed all 654 tests in 42.072 seconds. Those tests remain insufficient to catch
the full TOML boundary described above. All 150 source pins and 42 frozen
protocols match; all prior 295 nodes and 411 edges are preserved. Metadata-only
ripwire quality delta has zero regressions/gates; diff check passes.
