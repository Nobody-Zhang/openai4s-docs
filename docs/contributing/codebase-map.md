---
title: Codebase map
description: Ownership and change-routing map for contributors working on OpenAI4S.
status: current
audience:
  - contributors
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Codebase map

OpenAI4S deliberately separates the provider-facing control plane from the
scientific runtime. Start a change in the module that owns its behavior; use
the large compatibility files only for composition and routing.

## Entry points

| Entry | Composition path | Runtime scope |
|---|---|---|
| `openai4s run "…"` | `cli/main.py` → `agent/loop.py` → `AgentEngine` | One in-process run; Python/R workers are lazy and close with the run |
| `openai4s serve` | `cli/main.py` → `server/__init__.py` → `server/gateway.py` | Long-lived Web workbench with persistent session runtimes |
| `python -m openai4s` | `__main__.py` → CLI | Same commands as the installed console script |
| Optional Jupyter bridge | `adapters/jupyter/` → existing kernel manager | Independent namespace; no Web-session Host or Artifact integration |
| `openai4s share …` / `openai4s relay serve` | `cli/main.py` → the running daemon's share routes (`server/share_*.py`); `share/relay.py` for the relay | Read-only session snapshot published through an outbound tunnel to a relay the operator runs |
| `openai4s lab …` | `cli/main.py` → `mhs_lab/cli.py` | Optional OpenMHS simulated lab; needs the `third_party/OpenMHS` submodule or `openai4s lab setup` |
| `python -m openai4s.rl.serve <factory>` | `rl/serve.py` → `rl/rpc.py` → `rl/environment.py` | JSONL environment worker for an external RL trainer; the factory is operator configuration |
| Container | `Dockerfile`, `compose.yaml`, `deploy/` → `openai4s serve` | The same daemon in a linux/amd64 image with one `/data` volume |

`server/gateway.py` is the only HTTP server the package offers; the earlier
minimal `server/daemon.py` server has been removed. The default browser UI is
built from `frontend/` into `server/webui/dist/`; `server/webui/app.js` is the
frozen legacy UI, served only with `OPENAI4S_WEBUI=legacy`.

## Ownership map

```mermaid
flowchart LR
    CLI["CLI adapter"] --> E["agent/ · AgentEngine"]
    UI["frontend/ · workbench UI"] --> WEB
    WEB["server/ · Web adapter"] --> E
    E --> LLM["llm/ · provider wires"]
    E --> CTRL["tools/ · control actions"]
    E --> EXEC["kernel/ + execution/"]
    CTRL --> HD["HostDispatcher policy envelope"]
    EXEC --> HD
    HD --> HS["host/ · capability services"]
    WEB --> STORE["store.py facade"]
    HD --> STORE
    STORE --> REPOS["storage/ · repositories"]
    EXEC --> SDK["sdk/ · worker-facing host API"]
    EXEC --> SEC["security/ · sandbox, egress proxy"]
```

| Area | Owns | Primary modules | Required validation |
|---|---|---|---|
| Provider wires | Capability registry for the seven built-in providers, wire adapters, transport | `llm/`, `llm/providers/` | `test_llm_*` suites |
| Agent core | Provider-neutral state machine, action priority, terminal semantics | `agent/engine.py`, `agent/actions.py`, `agent/finalize.py`, `agent/ports.py` | `tests/test_agent_engine.py`, `tests/test_actions.py`, structured-finalize and provider tool-call tests |
| Local composition | CLI lifecycle, local transcript, lazy kernels | `agent/loop.py`, `agent/runtime.py` | `tests/test_agent.py`, `tests/test_agent_runtime.py`, CLI tests |
| Control tools | Schemas, side-effect taxonomy, validation, execution behavior | `tools/` and `tools/registry.py` | tool schema, native tool, permission, and capability-specific tests |
| Host policy | Permission, approval, audit, injection warnings, RPC routing | `host_dispatch.py`, `permissions.py` | Host contract, permission, security, and audit tests |
| Host capabilities | Files, LLM, completion, skills, MCP, delegation, compute | `host/` | focused `test_host_*` suites |
| Worker API | The injected `host` facade and compute handles | `sdk/` | Host contract and SDK tests |
| Kernel protocol | Worker process, single-reader protocol, R channel, lifecycle | `kernel/` | `tests/test_kernel.py`, R, supervisor, sandbox, and recovery suites |
| Execution ownership | FIFO admission, exact owner/lease cancellation, watchdog | `execution/`, `server/execution_coordinator.py` | coordinator and watchdog suites |
| Persistence | One SQLite owner, forward-only schema migrations, repository composition | `store.py`, `storage/`, `storage/migrations.py` | Store and repository suites |
| Web workbench | REST/WS composition, session services, artifact capture | `server/`, `server/webui/` | Gateway, session service, static contract, and browser smoke tests |
| Workbench UI | Default Preact/TypeScript client, built into `server/webui/dist/` | `frontend/src/` | Vitest with the property tests in `frontend/src/properties/`, type check, build, and browser tests |
| Security boundary | OS sandbox adapters, egress policy and proxy, secret broker, code/injection/biosecurity screeners | `security/`, `egress.py` | `tests/test_security.py`, sandbox, egress, and secret-broker suites |
| Platform integration | Remote compute and sandboxed worker runtime | `compute/`, `openai4s_compute_provider/`, platform Skills | compute, capability probe, security, and opt-in external tests |
| Skills | Bundled recipes, user/project overlays, sidecar bootstrap | `skills/`, `skills_loader/` | skill discovery, product surface, version, and sidecar tests |
| Cluster orchestration | Workload and allocation control plane, worker gateway, local and Slurm backends | `orchestration/` | `test_orchestration_*` suites, including the backend-opacity guard |
| Session sharing | Share projection, read-only router, relay, and tunnel | `share/`, `server/share_*.py` | `test_share_*` suites |
| RL environment | Rollout lifecycle, trajectory recorder, exports, JSONL transport | `rl/`, `storage/rl.py`, `storage/rl_runs.py` | `test_rl_*` suites |
| OpenMHS lab | Lab supervisor, device market, Lab panel data | `mhs_lab/`, `third_party/OpenMHS` (submodule) | `test_mhs_lab*` suites |
| Operations | Update checks and installs, telemetry, diagnostics, doctor, workflow benchmark | `update/`, `telemetry/`, `diagnostics.py`, `doctor.py`, `benchmark/` with `workflows/` | `test_update_*`, `test_telemetry_*`, `test_diagnostics*`, `test_doctor.py`, `test_benchmark_*` |
| Experimental judgment | Default-off semantic judgment layer | `judgment/`, `host/judgment.py` | `test_judgment_*` suites |
| Container deployment | Image, Compose, Kubernetes manifests | `Dockerfile`, `compose.yaml`, `deploy/` | `tests/test_container_deployment.py`, `scripts/container_smoke.sh` |
| Standard-library reference | Hand-written part of the generated reference for the `host` library, native tools, CLI, and environment variables | `docs/std/`, `scripts/build_std_book.py` | `tests/test_std_book.py` |

## Compatibility boundaries

Treat these files as composition facades and edit them surgically:

- `server/gateway.py`
- `host_dispatch.py`
- `store.py`
- `sdk/host.py`
- `kernel/worker.py`
- `kernel/manager.py`

They carry routing, wire shapes, saved-database compatibility, and legacy call
sites. Put new algorithms in the focused service, repository, or Tool class,
then add only the smallest adapter change to the facade. `server/webui/app.js` is
frozen: new workbench features go into `frontend/`.

## Where a new feature belongs

| Requirement | Owning extension seam |
|---|---|
| Deterministic orchestration or approval boundary | A named native `Tool` subclass |
| Scientific analysis or transformation | Python/R Code-as-Action, usually packaged as a Skill |
| Audited service callable from Python | A focused `host/` service plus SDK facade method |
| Persistent domain state | A `storage/` repository composed through `Store` |
| Web-session workflow | A focused `server/` service with Gateway adapter routes |
| Workbench UI feature | A feature module under `frontend/src/features/` |
| New provider wire | `llm/` normalization and provider adapter |
| Remote execution backend | Compute provider/worker-runtime boundary; do not hide it in the engine |
| Cluster scheduler backend | A backend subpackage under `orchestration/`; scheduler vocabulary stays inside it |

Continue with the [backend extension guide](../backend-extension-guide.md) for
the concrete implementation sequence.
