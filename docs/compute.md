---
title: Remote compute
description: Current Partial/Prototype support boundary for general remote jobs and purpose-built SSH scientific services.
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
implementation_status: Partial/Prototype
status: current
audience: [operators, contributors, users]
verified_commit: b8ae8e966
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

- `byoc:nvidia` runs jobs in a Docker container and has two modes. With `hosted` (the default) the job calls NVIDIA's managed service, which needs `NVIDIA_API_KEY`. With `self_hosted` the container is a NIM server on a local GPU and the job runs beside it; this needs the NVIDIA Container Toolkit, a NIM image named in `image`, and `NGC_API_KEY`. In such a job `OPENAI4S_NIM_URL` is `http://localhost:8000`, and the job does not get `NVIDIA_API_KEY`. The mode belongs to the container, and the jobs of all handles share that one, so close the handle before you switch to the other mode.
- `byoc:modal` runs jobs in a Modal Sandbox on the operator's own Modal account. It needs the `modal` Python package in the daemon's interpreter and a `MODAL_TOKEN_ID`/`MODAL_TOKEN_SECRET` pair. **It has not been run against the live Modal service**; its tests drive it offline against a stand-in `modal` package.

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

A job that has ended is in exactly one of four states. `succeeded` requires
both a read exit code of 0 and every declared output harvested and hashed.
`failed` covers a non-zero exit, outputs that could not be accounted for
(`termination_reason: outputs_unverified`), a submit that certainly started
nothing (`submit_rejected`), and a job that is gone and left no exit code
(`no_exit_code`, so its outcome is not known). `timed_out` means that the job
reached its own `timeout_seconds`, or that its sandbox was near the end of its
lifetime (`sandbox_deadline`). `cancelled` means that a cancel was confirmed,
that the handle was closed while the job was running (`handle_closed`), or
that the job's sandbox was destroyed to stop another job in it
(`sandbox_destroyed`).

`unknown` means the outcome could not be established, not that the job failed.
The job stays open, keeps its concurrency slot, and may still be running or
billing. Reconcile it against the remote before resubmitting; a blind retry
can repeat work that is already done.

Each job is recorded in SQLite (`compute_jobs`, with a sequenced
`compute_job_events` stream) before the submit is attempted, and the provider
receipt is stored on acknowledgement. A restart rehydrates live jobs, which
can still be polled, harvested, and cancelled; `host.compute.reconcile()`
reports them and `host.compute.job_history(job_id)` returns the event stream.
Nothing is resubmitted automatically. Pass `idempotency_key` to `submit_job`
so a retry of the same logical work is refused as `duplicate_request` instead
of becoming a second remote job.

A job belongs to the session whose workspace it was submitted from. When the
data directory moves, leave a symbolic link to the new place at the old one;
otherwise the jobs recorded under the old path are kept, but not listed or
loaded. Deleting a session, a branch, or a project does not stop its jobs, so
the deletion is refused with `409 remote_jobs_running` while one may still be
running there. The Workbench then asks a second time; a script repeats the
request with `?leave_remote_jobs=1`.

Harvest is bounded: the returned archive is rejected as a whole on path
traversal, absolute paths, link or device members, or a decompression bomb.
Every harvest records `{path, size, sha256}` per file.

### Job directories

An `ssh:*` job works in `~/.openai4s-jobs/<job_id>/` on the host. The files that
keep track of it, such as its exit code, are in
`~/.openai4s-jobs/.state/<job_id>/`. Nothing deletes these two directories; once
the job is over and you have its files, you can.

The jobs that an agent submits to a `byoc:*` provider share one sandbox,
whichever handle they came from. Each job starts in a directory of its own,
`/work/<job_id>`: its inputs are in there, and only its `out/` folder and its
logs are collected. Use relative paths such as `input.csv` and `out/result.csv`,
not `/work/input.csv` or `/work/out/result.csv`. What later jobs should find, such
as an environment or model weights, goes beside these directories, for example
into `/work/cache`, and stays as long as the sandbox does.

A job can be submitted while the one before it still runs. Both then share the
GPU, the memory, and whatever is installed there. When a job is over, the next
submit removes its directory, unless there may be work in it that has not
arrived; `hint` in the answer of `.result()` then names the directory and says
how to get at the files.

### Time limits

`timeout_seconds` is the limit of the job itself. The remote enforces it with
`timeout(1)` or `gtimeout`; a host with neither refuses a submit that sets it. A
job that reaches it is `timed_out`, with exit code 124, or 137 if it had to be
killed.
Without a value, a `byoc:*` job may run for 14,400 seconds and an `ssh:*` job
has no limit.

`timeout` in `provider_params[<id>]` is the lifetime of the sandbox, a different
clock. Its last ten minutes are kept for collecting files: a job that still runs
then is stopped and recorded as `timed_out` with `sandbox_deadline`. It needs a
longer lifetime, not a longer `timeout_seconds`. A declared lifetime has to
leave the job at least one minute beside those ten, or its `timeout_seconds` if
that is shorter. The next job in the same sandbox gets only the time that is
left. If that is too little, the submit destroys the sandbox and creates a new
one; while a job in the old one has not been collected, it is refused with
`reuse_window_exhausted` instead.

Without a declared lifetime the second clock is off. A Modal Sandbox then lives
one hour and takes files that were not collected with it, so always declare
`timeout` for `byoc:modal`, up to 86,400 seconds.

### Refresh, cancel, and close

The record of a job says `running` until something contacts the remote. In a
Cell, `job.result()` does that. In the Workbench, the refresh button on the
job's row does it, under Remote compute in the Action Timeline: it polls the job
once and harvests it if it has ended. If the host does not answer, the state
stays as it was and the row says so.

An `ssh:*` job of which the host shows neither a process nor an exit code stays
open as well, because it may have finished its work. `job.result()` then answers
`unknown`, while the record goes on saying `running`, notes that the outcome is
not known, and names the directory of the job's files on the host. Look there
before you submit the job again. Only a cancel or `close` ends the record and
frees its slot.

`cancel` and `close` first ask whether the job had already ended. If it had, it
is not cancelled: its files are harvested and its own outcome is recorded. A
stop counts only once the remote has confirmed it. Until then the job stays open
and may still be running and billing.

- On `ssh:*`, a stop ends every process of the job, with SIGTERM and, ten
  seconds later, SIGKILL. A process that detached itself from the job, such as a
  daemon or a container, is not found. If one host name leads to several login
  nodes, only the machine that started the job can stop it; on another one, the
  answer names the job's machine and the job stays open.
- On `byoc:*`, a cancel destroys the sandbox. Jobs in it that had finished are
  harvested first, and the others end with it. The next submit creates a new
  sandbox.

If a sandbox was stopped with everything still in it, as a container is when
Docker is restarted, a poll answers `unknown` and its jobs stay open. Start it
again with `docker start` and refresh: a job that had finished is then
harvested. Only a cancel gives such jobs up, and it destroys the sandbox with
their files. If their records did not yet say that the sandbox was stopped, the
first cancel only reports it and ends nothing.

The jobs of a sandbox that the provider does not know stay open in the same way,
and a cancel ends them on record only. The sandbox may have been removed. Or the
provider is asked with other credentials than those that created it, or `docker`
leads to another Docker by now, and then the sandbox may still be running and
billing: go back to the former credentials or to the former Docker, and refresh.

Close every handle when its work is done, but not while a job of another handle
still runs in the same sandbox: a close destroys the sandbox, and the jobs still
running in it end with it. A sandbox that nobody closed goes on and may bill: on
Modal until its lifetime ends, a container until somebody removes it. A sub-agent
rents a sandbox of its own, so it has to close its own handle.

An `ssh:*` job is sent only once its host has answered, so a failure before that
has started nothing. If the connection is lost later, the job is `unknown`,
because it may be running there; poll it before you submit it again.

### Current prototype limits

- There is no background poller. `job.result()`, a refresh in the Workbench, and a cancel or `close` are what probe the remote and harvest work that is over; a job that nobody asks about is never harvested.
- The SSH transport refuses declared `inputs`; upload them explicitly before submit. It harvests the job's work directory through the same bounded archive extractor as BYOC; files over about 100 MB, and outputs declared with remote residency, stay on the remote and are reported in `left_on_remote_files`.
- Durable records make a job reachable after a restart; they do not make OpenAI4S a scheduler, retry policy, or cost controller.
- The BYOC path has provider-specific staging and harvest behavior, but it is not an adversarial-provider boundary. Enable only reviewed provider code and trusted output sources.
- Provider discovery proves that metadata and a Python shim exist. It does not probe live credentials, capacity, images, endpoint compatibility, scientific model versions, or output correctness.
- Default tests use fakes and remain offline. Docker, GPU, SSH, external API, and large-output behavior require opt-in live validation.
- Local Gateway `/compute/jobs` is a separate host-side job surface and is not the `host.compute` provider sandbox.

Record the provider, remote work directory/sandbox identity, command revision, input hashes, and expected outputs before launching expensive work. A Workbench Stop button or kernel loss is not a remote scheduler cancellation; explicitly cancel or clean up the provider resource. A Cell or sub-agent that has been stopped can submit no more jobs.

## BYOC credential boundary

The host reads only secret environment names declared by a provider's `provider.json` and sends their values to the helper over stdin/fd 3, not as the job process environment. The helper applies baseline secret-name/prefix scrubbing before importing provider code and provider-declared prefix scrubbing before reading the credential.

This is a name-based heuristic. A secret stored under an unrecognized variable name can remain visible at provider import time. Provider modules are executable trusted extensions, not data-only manifests. See [Security architecture](security.md#remote-compute-boundaries).

The helper itself is started with an exact allowlist of the daemon's environment rather than a copy of it. `OPENAI4S_COMPUTE_CONFINEMENT` (`auto` by default, or `enforce`/`off`) wraps the helper in a Seatbelt profile on macOS or bubblewrap on Linux where a boundary can be established. That boundary is a filesystem one: the real home directory is replaced and writes are confined to the job's stage directory. On macOS the keychain services are denied as well. Network isolation is not enabled, because the helper calls the provider's API. `auto` runs unconfined where no boundary is available and reports it; `enforce` refuses `byoc:*` operations instead. Read the manager's confinement status rather than assuming the helper was confined.

Docker can mount the home directory for whoever talks to it, so the boundary closes that way too. On Linux the default socket of Docker is hidden, and the NVIDIA provider needs a `DOCKER_HOST` that it can still reach, in practice over TCP. On macOS only the built-in NVIDIA provider can reach Docker; another provider needs a Docker that listens on TCP. There, the NVIDIA provider is told where the `docker` command is and which Docker context is in use, and gets no password or key with it. So the logins stored in Docker are not used to pull an image, and a Docker that is reached over ssh or asks for a client certificate cannot be used. If that is the current context, start the daemon with `DOCKER_CONTEXT` set to another one.

The packed inputs and outputs of a `byoc:*` job pass through the daemon's temporary directory, so `TMPDIR` decides which disk needs room for them.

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

The purpose-built services can attach a remote environment/provenance JSON block supplied by the wrapper to the producing Cell's Artifact environment snapshot. It goes into the snapshots of the files that the calling Cell wrote, and into no others. In a background Cell, or while another Cell is running, only a file that the Cell opened itself or wrote through `host` gets it. The files of a background Cell that a sub-agent started get none. Missing or malformed remote provenance is non-fatal. Treat it as remote-supplied metadata, not attestation.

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
| `TMPDIR` | The daemon's temporary directory, which the packed inputs and outputs of `byoc:*` jobs pass through |
| `DOCKER_CONTEXT` | Docker context for the NVIDIA provider when the current one cannot be used |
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
