# Tiny surgeon training smoke v1 — 2026-11-12 UTC

The single frozen CPU host attempt passed the tiny synthetic numerical/update/restore checks: one SFT update, one genuine sampled GRPO update, 16 fresh-process verifier rewards and exact model/patch/base restoration. The offline CPU image built successfully, but the separate container replay failed in the OCI runtime before Python started. Container training is unmeasured, and independent full-controller accounting is unmet. This experiment is finished; Phase 4 is not complete and rental readiness is not established.

Executed code was clean commit `ac57a7d9bb56e467c1b3af38df3a39c06bd79924`. The [protocol](protocol.toml), model initialization and synthetic split manifests were committed before optimization. The [evidence manifest](manifest.json) records raw paths, byte sizes, hashes, runtime identities, seeds and missing inputs. The earlier Phase 3 stops and negative results are unchanged. The user authorized this engineering work despite that unmet scientific gate; no WSP advantage, accuracy/generalization benefit, pretrained surgeon capability or Phase 5 authorization follows.

## Review before execution

Actual Claude auto reviewed the design at `cbab9904170a489db0e64b4aa196600cecfcfe6d`, then reviewed code at `ac57a7d9bb56e467c1b3af38df3a39c06bd79924` and returned GO for one frozen host attempt with no blockers. The code review independently passed 303 unit tests, ontology validation (185 nodes, 247 edges), diff checks and checks that targets, verifier, registry and sandbox were unchanged. Its first plain `uv run pytest` used the wrong Python interpreter and failed to import the package; the specified pinned CPU interpreter passed. These review/test observations are separate from the experiment.

| Review | Raw bytes | Raw SHA256 | Wrapper wall seconds |
| --- | ---: | --- | ---: |
| Design | 133157 | `513b88b58b6cd223faf756e6932c7e396f2979b462cdb55dbabc87530039acbd` | 68.169776878 |
| Code | 234231 | `7e57e92f3d499d6fd019e023ae792dc9d26f26a1057a453d153fb1f95c5785ca` | 103.47675429598894 |

The finished code review summary is 7942 bytes, SHA256 `da221776ef58f349f11bbd51d08a894863cbcffc6d4b5cf6c2bdf29d8b3b3b3d`. Review wrappers, unit testing, implementation and packaging costs are outside the training timer. Their wall times are not GPU throughput or total project cost.

## Host attempt

The recorded provenance start timestamp is `2026-11-12T07:09:22.751779+00:00` and ledger finish timestamp is `2026-11-12T07:09:38.105943+00:00`. Runtime was Python 3.11.15, torch 2.10.0+cpu and safetensors 0.8.0 on Linux x86_64 with glibc 2.39. CPU FP32 training used one torch thread and one interop thread. The policy had 523 parameters, initialized by the committed declarative manifest; it was not pretrained. Only synthetic reward rows were read at runtime. No held-out/final scoring, data downloads, generated Python, model tools, remote launch or paid training occurred.

| Check or resource | Observed |
| --- | ---: |
| Producer-reported wall, excluding final check | 15.355997387960088 s |
| Producer-reported reaped-tree CPU, incomplete total | 22.766792 s |
| Verifier descendant CPU decomposition | 17.790281999999998 s |
| Peak child RSS | 293048 KiB |
| SFT updates / loss / gradient norm | 1 / 1.1177759170532227 / 0.8402596727114082 |
| GRPO updates / loss / gradient norm | 1 / 0.0 / 0.6258491733331223 |
| Initial / post-update reference KL | 0.0 / 1.716631231829524e-6 |
| Trusted verifier calls / distinct recorded PIDs | 16 / 16 |
| Changed parameter tensors, SFT / GRPO | 7 of 7 / 7 of 7 |
| Model / candidate patch / base restore | Exact / exact / exact |
| Greedy action IDs after training | `[2, 2, 2, 2]` |
| Remaining recorded descendants | None |
| Raw artifact files / bytes, excluding artifact manifest | 17 / 83207 |

The zero scalar GRPO loss is consistent with the zero-mean group advantages at initial ratio one and reference KL zero. It does not imply a zero gradient: the recorded gradient norm was nonzero and all seven parameter tensors changed. Post-update KL is evaluated against the frozen old logits; the separately frozen old and reference models were verified to have identical parameter bits and remain unchanged. Thus this is the reference KL for this implementation, not evidence of a distinct reference-policy effect. The final greedy outputs remain action 2 even though the authored SFT targets and smaller-drift reward prefer action 0. No policy-quality improvement was required or demonstrated.

The two sampled groups used contexts `[0,1,2]` and `[1,2,3]`, actions `[0,2,2,2,1,0,0,0]` and `[2,1,2,2,2,1,0,0]`, and population reward standard deviations 0.0017115179176364621 and 0.006272309738307398. Both exceeded the preregistered zero-variance stop threshold; there was no resampling. Each reward was exactly minus the existing verifier's masked KL(base || candidate), with two unmasked anchors and one changed target entry. This is a deliberately simple output-drift objective, not a correctness or repair score.

All 17 host artifact size/hash entries were checked independently. Direct safetensors header/range hashing reproduces the seven parameter hashes in each saved SFT/GRPO ledger record; each stage differs from the preceding stage in all seven tensors. These integrity checks complement the executed exact-restore assertions; matching hashes alone would not authenticate an arbitrary producer's claims.

Accounting uses Linux cumulative reaped-tree CPU once; the per-verifier CPU values are a decomposition and are not added again. The producer ledger reports `accounting_complete=true`, no conservative fallback charge and no surviving recorded descendants. Independent audit found that `_finish` takes its CPU snapshot, then reads the worker result and takes its wall snapshot, then runs the final source-integrity check, including git subprocesses. That final check is outside both reported resource totals; CPU work between the CPU and wall snapshots is also outside the CPU total. The ledger exclusion names only final ledger/artifact-manifest serialization and understates the actual excluded work. Final source-check overhead and intervening CPU overhead remain unknown, not zero. The independent full-controller accounting criterion is therefore **unmet**, despite the producer flag. No result is relabelled as a fully accounted engineering pass. Worker stdout/stderr were empty; their bound is the controller's 50-ms total-artifact polling rather than a hard per-stream quota. Worker native-library thread settings are one. The unchanged verifier launcher declares OMP/MKL=4 and verifier torch resets to one; its NumPy/OpenBLAS thread count remains unmeasured.

Python/torch/safetensors file hashes are recorded in `runtime.json`; they were not compared against preregistered binary pins. Host runtime drift protection used the exact version strings and the committed CPU dependency-lock hash. Do not recast the recorded binary hashes as pre-run enforced binary pins.

## Offline packaging and stopped container replay

The first preparation call failed before copying because the `artifacts` parent directory was absent (0.0003860429860651493 wall seconds, 0.00038199999999999866 CPU seconds). After creating that directory, preparation succeeded in 6.121951328997966 wall seconds and 3.688561 CPU seconds. This was dependency packaging preparation, not a training retry. The runtime manifest records 27257 file/link entries and explicitly omits the unused standalone-Python pip subtree containing its vendored public CA bundle. Trusted uv-cache hardlinks were copied into independent files with stable source-identity checks; artifact hardlink rejection was unchanged. Source was frozen from clean `ac57a7d` before evidence edits, with `.git` absent and only reward rows packaged.

The offline build completed with exit 0 in 13.200280650984496 wall seconds and 15.929977999999998 reaped client CPU seconds. Engine/service CPU was not measured. The immutable resulting image ID is `sha256:f7311c497ab54e9f1e1177cfff20ba03caa1ed6b4c68fba7fb0088d910f8f56d`. The base image and complete context manifest hashes are recorded in the evidence manifest. A successful image build is not a successful training run or proof of portability.

The single separate container launch started at `2026-11-12T07:11:03.342684+00:00`, exited 126 after 0.8651542669977061 wall seconds and 0.6441220000000001 reaped client CPU seconds, without timing out. It used modern Podman/crun, no network/pull, a read-only root/source, nonroot user mapping, dropped capabilities, no new privileges, one CPU, 8 GiB memory and 128 PIDs. The OCI runtime failed while writing `/proc/sys/net/ipv4/ping_group_range`: invalid argument, with an indication that IDs were not mapped in the user namespace. Python did not start, and no inner latch, training output or ledger was created. The outer wrapper added `--cidfile` only for timeout cleanup; the recorded full invocation uses the `sha256:`-prefixed form of the inspected immutable image ID. Root's post-launch process check found no remaining container. Engine/service CPU and inner training resource usage remain unknown.

This container branch stopped without retry. Its training status is unmeasured, with a measured launch failure. The host pass cannot substitute for a container result. Any subsequent launch fix/replay must use a distinct superseding experiment/protocol and preserve this failure.

## Remaining readiness gaps

The local interfaces provide strict trajectories, typed rewards, safe snapshots, immutable transfer plans, null-aware estimates and validated draft ontology ingestion. Actual SSH execution is disabled; provider termination verification is not implemented. Draft ingestion does not mutate the authoritative graph and does not promote producer metrics merely because artifact hashes match.

Phase 4 validation of ROCm/CUDA locks, images, compatibility checks and training measurements remains missing. Existing environment files do not establish this experiment's backend readiness. Remote throughput, provider, resource, hourly price, hard cap and independently verified billing termination remain missing. Paid launch stays blocked even if a boolean approval or claimed cap is supplied. No plain-LoRA comparison, unseen-task evaluation or WSP efficacy experiment was performed. The engineering experiment is finished with host numerical/update/restore success, an unmet independent accounting criterion and container launch failure; Phase 4 acceptance and scientific gates remain unmet pending separately reviewed work and evidence review.

The validated [CPU dry-run specification](run-spec.json) pins the executed source, protocol, manifests, split identities, seeds, CPU lock and locally inspected immutable image ID (the `image_digest` field is the local image/config identity, not a published registry manifest). CLI estimate and approval-plan JSON outputs are hashed in the evidence manifest. Requested device time is 600/3600 hours; USD remains null because no hourly rate is supplied. This is an audit/dry-run artifact, not authorization to repeat this consumed protocol or evidence that the failed container image is launch-ready.

A vendor-specific launch requires the operator's provider/resource choice, intended CPU/CUDA/ROCm backend and matching driver/hardware constraints, rate and hard cap. Those concrete choices determine backend-specific locks/images and an independently verified billing-termination adapter; matching per-run human approval remains necessary before spending. Existing approval for local experiments is not being requested again. Local engineering follow-ups use distinct reviewed protocols rather than retrying this stopped container branch.

The human CLI also produced `runs/phase4-packaging/ingest-draft.json`, hashed in the evidence manifest. It verified artifact integrity and combined-graph validity, returned `draft_only=true`, `requires_trusted_review=true` and `authoritative_graph_modified=false`. Its producer-reported accounting flag is an unreviewed claim; the independent accounting rejection above takes precedence. This draft was not copied into the knowledge graph. The authoritative Run/Result entries were separately written with the audited limitations.

Evidence-only validation passed all 303 unit tests with the pinned CPU interpreter (17.823 seconds), ontology validation (190 nodes, 253 edges), diff whitespace checks and independent rehashing of all 38 evidence file identities. The frozen protocol hash was unchanged. No training or container launch was performed while preparing this report.

## Finished evidence review

Actual Claude auto reviewed evidence commit `9a4e51dfb9e4a6801b6a744b94518f482e81180c` and returned GO for evidence/reporting with no evidence blockers. It independently checked all 38 then-listed file identities, reward arithmetic, sampled group advantages, saved tensor byte hashes, source chronology and the preserved accounting/container failures using saved artifacts only. This GO does not accept Phase 4 readiness, portability or scientific claims. Its ontology command failed to resolve the module from its invocation context; it did not independently validate the graph.

The finished raw review is 176813 bytes, SHA256 `4fb5249748bc9c20a46c7c2409e9304db603f23f5839d224b3a8dbcd6c2ec9ca`; its finalized summary is 7824 bytes, SHA256 `2e24a44abb9af0c60e0b6a66eea20353eca39996e8289389df75685e2dfe7724`. The wrapper completed with exit 0, `is_error=false`, in 85.64388216799125 seconds. Both files were hashed after wrapper completion and added to the evidence manifest.

`stage.json` is an intermediate checkpoint that still reports 15 completed calls and `verifier_pending`. It was not rewritten after the last call. The canonical completed worker result, verifier evidence and 16 trajectory rows establish the 16-call result; the stale raw checkpoint is preserved unchanged. The run-spec's `billing.paid=true` deliberately models a proposed future paid job to exercise fail-closed planning with missing billing inputs. It does not describe money spent on this local run, and launch remains denied.

After this reporting-only seal, the author ran ontology validation from this worktree with the pinned CPU interpreter: 191 nodes and 254 edges passed. This is author validation, not a reviewer result. No code, protocol or tests changed; the prior 303-test result remains applicable.
