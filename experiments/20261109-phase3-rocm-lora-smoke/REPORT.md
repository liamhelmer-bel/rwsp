# ROCM LoRA operational smoke v1

Passed once at `a673ff079e30c2dbe1b23a0df514e429d8b07823` under the unchanged committed protocol, with root as sole executor after actual Claude review and exact GO. One step used two reward groups. All four checks passed: finite gradients/loss, nonzero adapter update, unchanged frozen base parameter checksum, and safe adapter roundtrip.

Total wall time: 12.738634629 seconds. Charged CPU: 13.449433771 seconds. Active-work GPU reservation: 11.835939282 seconds. Accounting unknown: false. Charged CPU includes conservative cleanup reservation and is not pure measured training CPU. CPU and ROCm losses are not a quality comparison.

Runtime: Python 3.11.15, Transformers 5.22.2, torch `2.10.0+rocm7.2.4.lw.git3d3aa833`. Model Qwen/Qwen3.5-0.8B revision `2fc06364715b967f1860aea9cf38778875588b17`; seed zero. Exact runtime, inputs, source hashes, raw sizes/hashes and adapter identity are in [the evidence manifest](../../docs/phase3/training-smokes-manifest.json). Installed package contents are version/lock checked, not fully content hashed.

No endpoint generation, held_out or final scoring occurred. No hyperparameter, data, statistical or source change was made from the smoke results. This establishes one-step feasibility only; there is no WSP quality or cost-advantage claim, uncertainty estimate, or equal-compute quality baseline from this operational check. The single attempt is consumed and cannot be rerun under this protocol.

Root stopped the system editor service (old PID 674783), observed inactive/dead PID zero and no `/dev/kfd` clients, then ran the smoke. Afterwards the GPU worker handles were gone; root restored the service active/running as PID 1203674. Stop/restore manifests are pinned in the shared evidence manifest. Process activation is not an endpoint readiness test. No endpoint query was made.
