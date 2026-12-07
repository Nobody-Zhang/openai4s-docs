---
title: Implementation status
description: Code-verified maturity labels for OpenAI4S core, Web, recovery, rendering, Skills, Jupyter, security, deployment, and remote compute.
canonical: true
last_verified: 2026-12-07
verification: code-and-tests
status: current
audience: [contributors, operators, users]
verified_commit: d12ab264e
owner: OpenAI4S maintainers
---

# Implementation status

This page describes the source tree as implemented, not the intended architecture. A label applies only to the stated scope; **Implemented** does not mean Internet-safe, multi-tenant, scientifically validated for every dataset, or live-tested against every external provider.

## Labels

| Label | Meaning |
|---|---|
| **Implemented** | Wired into the relevant product path and covered by offline contract tests for the stated scope |
| **Partial** | A useful end-to-end path exists, but important formats, lifecycle cases, product controls, or guarantees remain limited |
| **Prototype** | Executable early integration that requires expert supervision and deployment-specific validation; not a production support claim |
| **Planned** | Named in the public architecture but not available as a working end-to-end product path |
| **Historical** | Retained for compatibility or reference and not the preferred current surface |

## Core runtime

| Area | Status | Implemented scope and boundary |
|---|---|---|
| Provider-neutral outer loop | **Implemented** | Routes one ordered native-tool batch, a sole Engine-owned `finalize_response`, one complete Python/R Cell, or no action. A Cell can also arrive as the Engine-owned `run_cell` call, which, like `finalize_response`, is not a registry Tool. Native calls take priority and terminal state is ledger-backed. |
| Native JSON control tools | **Implemented** | Named `Tool` classes, provider-wire normalization, permission/resource metadata, ordered results, bounded parallel read-only waves, and one registry composition root are wired. |
| Python Code-as-Action kernel | **Implemented** | Lazy persistent subprocess, stdout/stderr capture, accurate Cell line mapping, resource accounting, synchronous mid-Cell Host RPC, cancellation, and generation identity. |
| R analysis kernel | **Implemented** | Lazy independent persistent R worker using the shared frame/result protocol and fd-separated I/O. R is analysis-only and intentionally has no mid-Cell Host RPC or `host.submit_output`. |
| Kernel execution coordination | **Implemented** | Web Agent, optional user REPL, lifecycle, branch, and recovery mutations share exact FIFO ownership/leases; cancellation is scoped to an execution owner. |
| Action Ledger and completion | **Implemented** | Provider declarations, canonical tool results, attempts, terminal events, structured completion, and deterministic Web fallback messages are durable. Plain prose and max-turn exhaustion are not silently treated as completion. |
| Context compaction and raw archive | **Implemented** | Token-threshold compaction preserves atomic tool groups and archives compacted raw slices to the data directory. |
| Host capability envelope | **Implemented** | Permissions, audit/replay, activity events, file policy, untrusted-result screening, and service routing are shared by native tools and Python Host RPC where applicable. |
| Object-level provenance | **Partial** | Python worker tagging covers supported file reads, selected JSON/scalar/indexing operations, and Artifact write edges. It is Python-only and instrumentation cannot capture every third-party transformation, native object, copy, or manual file path. Cell/file/Artifact provenance remains available when object tags are absent. |
| Standalone one-shot CLI | **Implemented** | `openai4s run` composes the shared engine and lazy kernel without the Web daemon. It does not provide persistent Web-session lifecycle. |
| Agentic RL environment | **Implemented** | `openai4s/rl` lets an external trainer drive the real engine through reset, observe, step, finish, and release, in process or over newline-delimited JSON (`python -m openai4s.rl.serve`). Each rollout is recorded as a versioned Science Trajectory and exported as JSON, JSONL, or ATIF with a byte hash. Rewards and costs are separate append-only records; an interrupted rollout is reported as `recovery_required` and is not replayed. No trainer, loss, optimizer, or reward model ships with it. |

## Web workbench and persistence

| Area | Status | Implemented scope and boundary |
|---|---|---|
| Gateway and Web UI | **Implemented** | Standard-library HTTP/WebSocket Gateway, projects/sessions, streaming turns, permissions, plans, artifacts, Notebook trace, Customize surfaces, and safe session projections. The default UI is the Preact/TypeScript workbench built from `frontend/`; `OPENAI4S_WEBUI=legacy` serves the earlier `app.js` UI, which receives no new features. By default it runs as a local/trusted-host single-user workbench; opt-in team mode is listed below. It is not a public Internet service. |
| HTTP/WebSocket contract | **Implemented** | REST and the WebSocket live only under `/api/v1`; any other `/api/*` path returns 404. Errors share one envelope (`error`, `code`, `status`, `request_id`), lists use keyset pagination, and the WebSocket resumes from a cursor that is valid within one daemon run. Routes are documented manually in [Web API](../webapp-api.md); the route inventory and captured response shapes are frozen in the source repository and exercised by contract tests. There is no OpenAPI spec, and success payloads remain route-specific. |
| Action Timeline | **Implemented** | Redacted paginated REST projection and UI cards for native calls, Cells, mutations, delegation, and finalization are wired. Permission waits retain their separate interactive card rather than becoming raw Timeline arguments. |
| Versioned Artifacts | **Implemented** | Cell/control-tool file capture, append-oriented version rows, best-effort immutable snapshot binding, append-only restore, metadata, annotations, ZIP downloads, environment snapshots, and version-bound renderer descriptors are wired. A version is restore-grade immutable only when its snapshot copy and binding succeeded; object-level lineage completeness remains Partial. |
| Live Notebook trace | **Implemented** | Immutable Python/R Cell source, output, errors, figures, files, retry revisions, runtime segments, and exact ownership are projected. Direct protocol-only submission Cells are hidden from the live/read-only Notebook but remain in audit records. |
| Notebook developer REPL | **Implemented** | Explicit `OPENAI4S_NOTEBOOK_REPL=1` enables multiline Python/R input through the same FIFO queue. It is off by default and user Cells bypass the agent code classifier. |
| Branches, checkpoints, Revert/Undo | **Partial** | Content-addressed workspace snapshots, branch fork/activate, preview/apply/undo, Artifact/policy/environment and structured plan/review/memory state are wired. Cursor checkpoints are best-effort; legacy checkpoints can lack side-state; arbitrary in-memory variables are not checkpoint snapshots. The UI forks from a Cell or from a stored user message that carries an exact cursor checkpoint; that branch opens view-only and is not activated, and records without a proven mapping return 409. |
| Kernel Recovery Journal | **Partial** | Status/actions, build-first candidate workers, bootstrap manifests, frozen Python Skill sidecars, CAS/Artifact checks, replay-safety checks, and atomic publish are implemented. Without an explicit verified recipe/symbol coverage, prior namespace state remains Partial rather than guessed. |
| Portable Session export/import | **Implemented** | Deterministic hashed package, path/size/secret validation, identity remapping, downgraded authority, and ended/view-only quarantine are wired. Import never resumes a live namespace and is not an instance backup. |
| Variable Inspector | **Implemented** | Manual bounded idle-only Python/R inspection avoids custom repr/active bindings and never starts a worker. Fingerprints are samples, not namespace serialization. |
| Scientific renderer registry | **Partial** | Version-bound safe descriptors and UI paths exist for 3D molecules, 2D chemistry, genome records, sequence/MSA, tables, images, PDF, sandboxed HTML, LaTeX, Markdown, and text. Several advertised extensions/capabilities exceed the bounded local parsers (for example binary columnar tables and full chemistry/genome tooling), so catalog presence is not full format support. |
| Python/R Notebook export | **Implemented** | Deterministic per-language `.ipynb` and a stable two-language ZIP bundle are available; the UI links the bundle while language-specific selection remains API-level. |
| Model discovery | **Implemented** | Local discovery probes a fixed loopback-only catalog with proxies/redirects disabled and returns suggestions. First-run setup can also list the model ids a configured endpoint serves, sending the key only to that endpoint with redirects and proxy variables disabled. Unknown models remain conservative until explicitly configured. |
| Project folders and local history | **Implemented** | A project can link a local source folder that the agent reads through bounded, read-only project tools; files are imported into the session workspace, not mounted. A linked project keeps deduplicated local history under `<project>/.openai4s/`. That history is a secondary copy of the database and can lag an abrupt exit; relinking it elsewhere allows read-only inspection, not a live kernel or permissions. |
| Read-only session sharing | **Implemented** | Off by default. `openai4s share` publishes an immutable snapshot of one session through an outbound WSS tunnel to a relay the operator runs (`openai4s relay serve`); the daemon never binds a public port, and the relay reaches only the read-only snapshot. The link is the credential and the relay sees plaintext. Memories, permission state, keys, and the live kernel are not published, and residual secrets fail the publish closed. |
| Team mode (multi-user) | **Partial** | Off by default (`OPENAI4S_TEAM_MODE=1`). Adds accounts with an admin role, sign-in at `/login`, project membership and visibility, quotas, and an optional shared file area. Cells are confined to their owner's workspace by Seatbelt or bubblewrap and are refused when that boundary cannot be established; team-mode Cells have no network. It is not a same-UID host sandbox, and the bind address remains the boundary: use an SSH tunnel or a TLS reverse proxy. Interactive cluster sessions are refused until a backend provides per-allocation isolation. |
| Auto Mode | **Partial** | Result review, repair, and approval-reviewer stages are implemented as independent rollout flags that are off by default. The `autonomous` preset normalizes to `auto_fix` plus `auto_review` within a bounded budget and never weakens another safety layer. The workbench shows a read-only status, budget, and audit surface; the editor is not built, so the UI does not change the selection. |

## Skills and extensions

| Area | Status | Implemented scope and boundary |
|---|---|---|
| Skill loader and progressive disclosure | **Implemented** | Bundled/user roots, frontmatter, enablement, search/load, compile-checked Python sidecars, origin separation, and Store-generation-safe capability lookup are wired. |
| Bundled Skill catalog | **Partial** | The current tree bundles **614 Skills**: 53 curated OpenAI4S Skill directories plus the 561 recipes of the pinned, MIT-licensed GPTomics/bioSkills collection, which is searched on demand rather than listed in every prompt. Catalog loading is implemented; many scientific Skills require external models, packages, data services, GPUs, or SSH and are not live-validated by the default offline suite. Count the source tree for each release rather than copying older counts. |
| User Skill lifecycle | **Implemented** | User-space confinement, bundled-name precedence, immutable versions, `draft`/`personal` and Web `user` origins, project overlays, and rollback are wired. User content remains executable extension code. |
| Dynamic control tools | **Partial** | Session/project/global manifests, schema/policy checks, persistence, hash binding, and rollback exist. Model-authored implementations are tested and invoked in fresh isolated Python processes under an enforced OS sandbox, and definition fails closed when that sandbox is unavailable. This remains a scoped dynamic-tool system, not a general plugin ABI or hot-unload mechanism. |
| MCP client | **Partial** | Reusable JSON-RPC client over stdio (the default) or, per connector, the MCP Streamable HTTP transport, plus a bundled example server, support tools/resources/prompts. Sampling, server-initiated requests, and a general third-party connector security guarantee are outside the current client. |
| Public-database connectors | **Implemented** | Two model-facing tools, `science_list_dbs` and `science_search`, reach 18 normalized public sources by default, among them UniProt, RCSB PDB, Ensembl, ChEMBL, PubChem, arXiv, OpenAlex, Crossref, Europe PMC, GEO, ClinVar, PubMed, and ClinicalTrials.gov; `OPENAI4S_STAGE10_SCIENTIFIC_CONNECTORS=0` removes the last three. Records carry their source and retrieval time. Live upstream availability is outside the default offline suite. |
| Experimental semantic judgment | **Prototype** | Default-off layer (first vendor: TypeSafe Jev) reached through `host.judge(...)` and optional control-plane hooks. It needs the operator's own key, sends text to a service hosted in the United States, and returns `unavailable` rather than a default score when it cannot answer. |

## Security and operations

| Area | Status | Implemented scope and boundary |
|---|---|---|
| OS kernel sandbox adapter | **Implemented** | Seatbelt/bubblewrap detection, real write/network self-test, private temp, targeted secret read denials, status reporting, `auto` degradation, and `enforce` failure are wired. In team mode a Cell is refused when the boundary cannot be established, even under `auto`. Availability and containment strength remain OS/deployment dependent. |
| Child environment allowlist | **Implemented** | Python/R children and descendants receive an allowlisted environment rather than daemon secrets. It is a spawn boundary, not protection against secrets deliberately placed in allowed channels. |
| Durable permission broker | **Implemented** | Scoped rules, pending decisions, reconnect/restart semantics, exact expiring continuation grants, default unattended denial, and audit markers are wired. Policy can still be widened by operator-approved broad rules. |
| Code/content/biosecurity screening | **Partial** | Agent Cell classifier and injection annotation are wired, and both the CLI loop and the Web Gateway call the biosecurity trajectory screener before a Cell runs; only `BLOCK` stops a Cell. Classifier/scanner/model exceptions have fail-open paths, injection is annotation-only, and `ESCALATE` is advisory. |
| Network egress policy | **Implemented** | The egress mode is `ask` by default (`off`, `ask`, or `allowlist`; `OPENAI4S_EGRESS` overrides the Settings → Network switch). In `ask`, an agent fetch or download outside the enabled categories raises a per-host approval card, and an unattended run is refused. Under an enforced single-user Seatbelt or bubblewrap sandbox, a Cell reaches HTTP(S) only through the Host egress proxy, which applies the same lists; raw sockets stay denied. Team-mode and WSL Cells have no network. A degraded sandbox or `OPENAI4S_KERNEL_ALLOW_RAW_NETWORK=1` bypasses the proxy. |
| Workbench authentication | **Partial** | Every daemon requires its access token on every bind, loopback included; the `OPENAI4S_REQUIRE_TOKEN=0` opt-out was removed in v0.3.0. The token is stored in `<data_dir>/access-token`, survives restarts, and is presented as a 30-day `HttpOnly` cookie, an `Authorization: Bearer` header, or `X-OpenAI4S-Token`. Host and Origin checks guard the browser path. Opt-in team mode adds named accounts and an admin role. There is no TLS termination or public-service hardening; the bind address remains the security boundary. |
| Backup and disaster recovery | **Partial** | Durable application state and Session portability exist, but there is no built-in whole-instance backup scheduler, cross-file hot snapshot, down-migration, or automatic disaster-recovery orchestrator. A successful schema migration keeps one pre-upgrade copy of the database (`openai4s.db.pre-upgrade.bak`), which is not a whole-data-directory backup. Operators must take stopped whole-data-directory backups. |
| Environments as a transaction | **Implemented** | `openai4s env plan\|apply\|list\|rollback` and `openai4s setup` build the kernel environments from `envs/*.yml` as fresh generations under the data directory, verify each before pointing at it, and keep the previous generation for rollback; a failed apply never moves the active pointer. Building needs a Conda-family manager and package downloads. |
| Online update | **Partial** | `openai4s update --check\|--apply\|--to` installs a release only for a git checkout (fast-forward plus a locked `uv sync`) or a pip-installed wheel (hash-pinned for `--apply`). The desktop app, container image, Linux/WSL bundles, and unidentified installs get printed manual steps. The Web settings page only checks. The daemon is not restarted for the operator, and a snapshot-and-apply transaction is not implemented. |
| Telemetry | **Implemented** | Anonymous, consent-gated, and off by default: without recorded consent nothing opens a socket. Payload values are checked against declared domains, revoking consent destroys the install identity, and `OPENAI4S_TELEMETRY` can only turn it off. |
| Container image and Compose | **Implemented** | A linux/amd64 image (Debian-slim CPython, the wheel, and the `science` extra) runs as an unprivileged user with one `/data` volume; release images pass `scripts/container_smoke.sh` before publication. A wildcard bind inside the container keeps the access token mandatory and switches off the DNS-rebinding `Host` allowlist, so publish the port on loopback. An unprivileged container cannot give bubblewrap its namespaces, so the kernel sandbox degrades visibly and the container becomes the boundary. The image has no R, no OpenMHS lab, and no IPv6 bind. |
| Kubernetes manifests | **Partial** | `deploy/kubernetes.yaml` (PVC, single-replica Deployment, ClusterIP Service) and an optional Ingress example inherit the container's limits. They are checked by an offline manifest test; the container smoke test covers the image, not a cluster. |
| Windows via WSL2 | **Partial** | Native Windows refuses to start a kernel. The Windows x86_64 ZIP runs the Linux bundle inside WSL2 (Ubuntu 24.04 baseline, bubblewrap 0.8.0+). Its acceptance covers x86_64 with the tested Ubuntu 24.04 distribution; Windows on ARM, other distributions, R, and a Windows reboot are unverified. macOS is the stable tier and Linux is beta. |

## External platforms

| Area | Status | Implemented scope and boundary |
|---|---|---|
| General `host.compute` | **Prototype** | `ssh:<alias>` and discovered `byoc:<id>` routing, SDK handles, the bundled NVIDIA and Modal providers, and result methods exist. Submission is approval-gated; result/cancel/close do not request a second approval, and legacy direct SSH/SCP helpers bypass the Tool permission gate. Jobs are recorded in SQLite before submission and rehydrated after a restart, but nothing is resubmitted automatically and there is no background poller: a job nobody polls is never harvested. Live external tests are opt-in. See [Remote compute](../compute.md). |
| `host.fold` / `host.score_mutations` | **Partial** | Registered SSH wrappers return structured real results or explicit no-fabrication errors. Provisioning, model/weight attestation, scientific validation, ongoing health, and remote retention remain deployment responsibilities. |
| Remote capability provisioner | **Prototype** | LLM specialist can inspect/provision through approved shell actions and register a path/executable only after a probe. It is not a deterministic installer or scientific verifier. |
| Local compute-job API | **Prototype** | Host-side process launch, in-memory listing/output state, and cancellation exist for the trusted local UI. Jobs use a confined shared root by default or a caller-selected relative subdirectory; they do not automatically receive job-ID directories. A running job leaves a receipt, so after a daemon restart it is listed as `abandoned`; it is not revived and its output is not retained. This surface is outside the worker sandbox and must not be exposed to untrusted users. |
| Model endpoint provider execution | **Partial** | Endpoint/configuration records and discovery surfaces exist; the fully scoped inference execution path described by the provider architecture is not uniformly wired. |
| Modal BYOC provider | **Prototype** | `byoc:modal` runs each handle in a Modal Sandbox on the operator's account. It is tested offline against a stand-in SDK and has not been run against the live Modal service. |
| Slurm batch scheduling | **Prototype** | `openai4s cluster submit\|list\|cancel\|logs\|profiles` and the orchestration control plane submit batch workloads to the profiles in `<data_dir>/cluster.toml`. The Slurm backend is tested offline against a fake scheduler. Interactive cluster sessions are refused because neither the local nor the Slurm backend provides per-allocation isolation, and the worker channel has no server-authenticated TLS. `host.compute` has no `slurm:` provider. |
| OpenMHS simulated lab | **Partial** | Optional. Uses the pinned `third_party/OpenMHS` submodule, or a copy that `openai4s lab setup` fetches, and adds a Lab tab with three built-in simulated devices plus any of the 799 market devices: 315 hardware devices on fake backends and 484 simulations, 215 of which can also run their upstream simulator in a container. Endpoints enforce limits, e-stops, and hash-chained receipts; device commands are control-plane tool calls under the host permission policy. A pass on a fake backend or simulator is not a hardware qualification, and the PyPI, desktop, and container packages do not bundle OpenMHS. |
| Kubernetes compute and laboratory providers | **Planned** | There is no built-in end-to-end Kubernetes compute provider or hardware laboratory provider. The Kubernetes manifests deploy the daemon itself, and the OpenMHS lab above is simulated. “Planned” carries no release-date commitment. |

## Jupyter compatibility

| Area | Status | Implemented scope and boundary |
|---|---|---|
| KernelSpec export/install | **Implemented** | Pure-stdlib description, export, user/prefix install, replacement checks, and Python/R specs are wired. |
| Standalone Jupyter wire bridge | **Partial** | Optional `ipykernel>=7,<8` bridge supports persistent standalone Python/R execution, text streams, structured errors, interrupt, and shutdown over the existing worker protocol. It has an independent namespace and no Web-session Host RPC, Artifacts, Ledger, permissions, queue, or recovery. Rich display/comms, debugger, completion, inspection, history, stdin, and arbitrary user expressions are absent. |
| Attach Jupyter to a live Web session | **Planned** | No supported adapter attaches an external Jupyter frontend to an existing Workbench namespace or Host RPC context. |

## Compatibility surfaces

| Area | Status | Boundary |
|---|---|---|
| Fenced legacy `tool` blocks | **Historical** | Parser remains for saved prompts/older clients but native provider JSON tools are the advertised control plane. |
| Legacy `app.js` UI | **Historical** | `OPENAI4S_WEBUI=legacy` serves the earlier single-file UI, which receives no new features. The minimal `server/daemon.py` compatibility server has been removed; `openai4s serve` composes the Gateway workbench, the only server the package offers. |
| Compatibility facades | **Implemented** | `server/gateway.py`, `host_dispatch.py`, `store.py`, `sdk/host.py`, `kernel/worker.py`, `kernel/manager.py`, and selected imports preserve public contracts while behavior is extracted into focused services. They are composition boundaries, not new feature homes. |

## Verification policy

The default `uv run pytest` suite is offline and excludes markers requiring external networks, live models, GPUs, SSH, Docker, browsers, or laboratory hardware. Passing it verifies deterministic contracts, not the external environment. Kernel, Gateway/WebSocket, browser, OS sandbox, remote compute, and scientific-model changes need the targeted real-runtime checks described in [Release validation](../release-validation.md) and [Operations](../operations/).

When implementation and prose disagree, code plus executable tests win. Update this page in the same change that wires, removes, or materially narrows a surface.
