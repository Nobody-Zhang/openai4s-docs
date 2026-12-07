---
title: Remote compute
description: Current Partial/Prototype support boundary for general remote jobs and purpose-built SSH scientific services.
canonical: true
last_verified: 2026-12-07
verification: code-and-tests
implementation_status: Partial/Prototype
status: current
audience: [operators, contributors, users]
verified_commit: d12ab264e
owner: OpenAI4S maintainers
---

# Remote compute

Remote compute is **Partial/Prototype**. OpenAI4S contains real transport, provider, registry, approval, SSH service, and durable job-record code, but it is not a scheduler and no cloud GPU provider has been named production-grade. Validate every provider and remote wrapper against the exact deployment before relying on it for scientific results.

There are two distinct APIs:

| API | Purpose | Current status |
|---|---|---|
| `host.compute` | General command/job dispatch to `ssh:<alias>` or `byoc:<id>` | **Prototype**: durable job records and bounded harvest, caller-driven polling, provider-specific gaps |
| `host.fold` / `host.score_mutations` | Synchronous purpose-built scientific wrappers selected from a verified SSH capability registry | **Partial**: real no-fabrication path, but deployment-specific provisioning and validation |

Do not describe one path as an implementation of the other. `host.fold` does not submit through `host.compute`, and a generic `host.compute` job does not inherit the folding service's result validation.

## `host.compute`: general job dispatch

The worker-facing [compute SDK](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/sdk/compute.py) sends `compute_*` Host RPC calls to a session's [ComputeManager](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/compute/manager.py). Provider families are named:

- `ssh:<alias>` for an SSH name already configured for the daemon account;
- `byoc:<id>` for a provider discovered from `skills/remote-compute-<id>/provider.json` plus `provider.py`.

The repository bundles the SSH recipe and two BYOC providers:

- `byoc:nvidia` supports provider-defined Docker/NIM modes, subject to local Docker/GPU or managed-service prerequisites and credentials.
- `byoc:modal` runs each handle in a Modal Sandbox on the operator's own Modal account. It needs the `modal` Python package in the daemon's interpreter and a `MODAL_TOKEN_ID`/`MODAL_TOKEN_SECRET` pair. **It has not been run against the live Modal service**; its tests drive it offline against a stand-in `modal` package.

Existence in the catalog is not evidence that those external prerequisites work. `host.compute` has no `slurm:` provider; Slurm batch scheduling is a separate team-server surface (`openai4s cluster`).

A representative API shape is:

```python
compute = host.compute.create(
    "byoc:nvidia",
    provider_params={"nvidia": {"mode": "hosted"}},
)
job = compute.submit_job(
    intent="run a validated inference script",
    command="bash run_inference.sh",
    inputs=[{"src": "run_inference.sh"}, {"src": "input.json"}],
    outputs=["out/*"],
    timeout_seconds=900,
)

status = job.result()
```

Approval coverage is narrower than the SDK surface. `compute_submit` is
approval-gated. Status, result polling, cancellation, and provider close do not
request a second approval, and the legacy direct SSH/SCP helpers do not enter
the Tool permission gate. All remain risk-bearing external operations and are
audited or routed through Host-side code, but that is not equivalent to
approval. An agent-supplied `ssh:<alias>` must name a host registered in
OpenAI4S or present in the daemon account's `~/.ssh/config`. Keep submission
targets narrow and restrict the daemon account's SSH identity.

### Job states and durability

Terminal states are mutually exclusive: `succeeded` requires both a read exit
code of 0 and every declared output harvested and hashed; `failed` covers a
non-zero exit or outputs that could not be accounted for
(`termination_reason: outputs_unverified`); `timed_out`, `cancelled`, and
`unknown` complete the set. `unknown` means the outcome could not be
established, not that the job failed; reconcile it against the remote before
resubmitting.

Each job is recorded in SQLite (`compute_jobs`, with a sequenced
`compute_job_events` stream) before the submit is attempted, and the provider
receipt is stored on acknowledgement. A restart rehydrates live jobs, which
can still be polled, harvested, and cancelled; `host.compute.reconcile()`
reports them and `host.compute.job_history(job_id)` returns the event stream.
Nothing is resubmitted automatically. Pass `idempotency_key` to `submit_job`
so a retry of the same logical work is refused as `duplicate_request` instead
of becoming a second remote job.

Harvest is bounded: the returned archive is rejected as a whole on path
traversal, absolute paths, link or device members, or a decompression bomb.
Every harvest records `{path, size, sha256}` per file. `timeout_seconds` is
enforced on the remote with `timeout(1)` or `gtimeout`; a host with neither
refuses the submit.

### Current prototype limits

- There is no background poller. `job.result()` is what probes the remote and harvests once the work is terminal; a job nobody polls is never harvested.
- The SSH transport refuses declared `inputs`; upload them explicitly before submit. It harvests the job's work directory through the same bounded archive extractor as BYOC; files over about 100 MB, and outputs declared with remote residency, stay on the remote and are reported in `left_on_remote_files`.
- Durable records make a job reachable after a restart; they do not make OpenAI4S a scheduler, retry policy, or cost controller.
- The BYOC path has provider-specific staging and harvest behavior, but it is not an adversarial-provider boundary. Enable only reviewed provider code and trusted output sources.
- Provider discovery proves that metadata and a Python shim exist. It does not probe live credentials, capacity, images, endpoint compatibility, scientific model versions, or output correctness.
- Default tests use fakes and remain offline. Docker, GPU, SSH, external API, and large-output behavior require opt-in live validation.
- Local Gateway `/compute/jobs` is a separate host-side job surface and is not the `host.compute` provider sandbox.

Record the provider, remote work directory/sandbox identity, command revision, input hashes, and expected outputs before launching expensive work. A Workbench Stop button or kernel loss is not a remote scheduler cancellation; explicitly cancel or clean up the provider resource.

## BYOC credential boundary

The host reads only secret environment names declared by a provider's `provider.json` and sends their values to the helper over stdin/fd 3, not as the job process environment. The helper applies baseline secret-name/prefix scrubbing before importing provider code and provider-declared prefix scrubbing before reading the credential.

This is a name-based heuristic. A secret stored under an unrecognized variable name can remain visible at provider import time. Provider modules are executable trusted extensions, not data-only manifests. See [Security architecture](security.md#remote-compute-boundaries).

The helper itself is started with an exact allowlist of the daemon's environment rather than a copy of it. `OPENAI4S_COMPUTE_CONFINEMENT` (`auto` by default, or `enforce`/`off`) wraps the helper in a Seatbelt profile on macOS or bubblewrap on Linux where a boundary can be established. That boundary is a filesystem one: the real home directory is replaced and writes are confined to the job's stage directory. Network isolation is not enabled, because the helper calls the provider's API. `auto` runs unconfined where no boundary is available and reports it; `enforce` refuses `byoc:*` operations instead. Read the manager's confinement status rather than assuming the helper was confined.

The built-in NVIDIA provider declares `NGC_API_KEY` and `NVIDIA_API_KEY`; the Modal provider declares `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`. Each can also be saved in **Settings → Compute** through the credentials broker; a value in the daemon's environment wins. Do not place these values in source, job commands, provider parameters, logs, or artifacts.

## `host.fold` and `host.score_mutations`

These services use the [remote capability registry](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/compute/registry.py) and run a registered wrapper directly over SSH through [RemoteScienceService](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/host/remote_science.py).

### `host.fold`

`host.fold(sequence, ...)` accepts one protein sequence, caps it at 1,200 residues, and invokes a registered `fold` script. The expected wrapper returns a structured manifest and base64-encoded PDB, with optional confidence and provenance blocks. The current contract is single-sequence and does not claim an MSA workflow.

### `host.score_mutations`

`host.score_mutations(sequence, ...)` accepts a protein sequence up to 1,024 residues and invokes a registered `score_mutations` wrapper. The expected result contains a structured summary and encoded CSV score table.

Both calls accept only the 20 canonical amino-acid letters, normalizing case and whitespace. Empty input, FASTA headers, and other residues (including X, U, and O) fail before SSH, naming the 1-based position without echoing the sequence. A non-zero SSH exit status is a failure even when output markers are present, and the structured payload is validated before success is recorded.

### No-fabrication contract

Both services return a single-key `{"error": ...}` result when no capable host exists, SSH fails, the wrapper times out, or required structured output is absent/unparseable. They do not replace missing results with random coordinates, heuristic scores, or fabricated model output.

This contract proves absence of intentional fallback fabrication in the Host service. It does not independently validate that a remote wrapper ran the claimed model, used the claimed weights, or produced scientifically valid output.

## Host and capability registration

Settings can register an SSH alias that already exists in the daemon account's `~/.ssh/config`. OpenAI4S stores host metadata and capability records in `remote_compute.json`; private keys and ssh-agent credentials remain outside the registry.

`host.register_remote_capability(...)` verifies a structured `path_exists` or `executable_exists` probe over SSH before recording a capability. A successful probe means the path or binary was present at that moment. It is not:

- a cryptographic attestation of wrapper contents;
- a model-weight/version verification;
- a scientific golden test;
- an ongoing health check;
- authorization for unrestricted use of the remote account.

The built-in `REMOTE_GPU_PROVISIONER` is an LLM-driven specialist that inspects a host, runs approved shell steps, and registers only after a probe succeeds. It is not a deterministic installer, and successful delegation must not be equated with a supported, reproducible production service. Operators should provision wrappers through reviewed infrastructure, pin versions and hashes, run known-answer tests, and then register the verified path.

## Provenance and result handling

The purpose-built services can attach a remote environment/provenance JSON block supplied by the wrapper to the producing Cell's Artifact environment snapshot. Missing or malformed remote provenance is non-fatal. Treat it as remote-supplied metadata, not attestation.

For any remote path, capture at least:

- provider/SSH alias and remote directory or sandbox identity;
- command/wrapper revision and model/weight identifier;
- input Artifact version IDs and content hashes;
- container/environment lock information;
- start/end time, exit status, stdout/stderr tail, and output hashes;
- explicit confirmation that expected output files exist and parse;
- remote retention and cleanup decision.

Promote results to versioned Artifacts only after validation. Harvested files under `hpc/` are ordinary instance data and must be covered by backup/retention policy.

## Configuration

| Setting | Purpose |
|---|---|
| `~/.ssh/config` and ssh-agent/key files | SSH aliases and authentication; external to OpenAI4S backup unless separately captured |
| `OPENAI4S_INSTALL_ID` | Optional stable BYOC owner tag; otherwise kept in `<data_dir>/install-id` |
| `OPENAI4S_COMPUTE_CONFINEMENT` | BYOC helper confinement: `auto` (default), `enforce`, or `off` |
| `NVIDIA_API_KEY` / `NGC_API_KEY` | Built-in NVIDIA provider credentials (or Settings → Compute) |
| `MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET` | Modal provider credentials (or Settings → Compute) |
| `OPENAI4S_FOLD_SSH` | Compatibility seed for an initial folding SSH host when the registry is empty |
| `OPENAI4S_FOLD_SCRIPT` | Compatibility/default fold wrapper path |
| `OPENAI4S_FOLD_JOBS_DIR` | Remote folding work root |
| `OPENAI4S_ESM_JOBS_DIR` | Remote mutation-scoring work root |

Configuration does not make the capability live. Probe SSH non-interactively as the daemon account, test the exact wrapper with known inputs, verify result parsing, and exercise cancellation/cleanup.

## Readiness checklist

Before using remote compute for important work:

1. Use a dedicated remote account and least-privilege SSH key.
2. Review provider and wrapper code; pin images, dependencies, model weights, and hashes.
3. Verify network destinations and credential forwarding.
4. Run a small known-answer job and compare output to an independent expectation.
5. Test timeout, non-zero exit, malformed output, lost SSH connection, cancellation, and daemon restart.
6. Confirm which inputs/outputs are transferred automatically for the selected provider; do not generalize from another provider family.
7. Record remote cleanup and cost ownership.
8. Keep a manual recovery path using the recorded remote identifier; durable job records survive a restart, but `unknown` outcomes still need a human to reconcile them.

Until these checks pass for a specific deployment, report remote compute as unavailable or experimental rather than implying that the presence of a UI card or Skill guarantees execution.
