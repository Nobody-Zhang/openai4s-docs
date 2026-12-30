---
title: System context and boundaries
description: Processes, external systems, durable data, trust boundaries, and deployment implications for OpenAI4S contributors and operators.
status: current
audience: [contributors, operators]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# System context and boundaries

OpenAI4S is a single-host scientific agent system with optional external providers. Its core deployment unit owns orchestration, policy, persistence, and worker lifecycle; language kernels are isolated child processes, not independent services.

## Scope and status

| Statement | Status |
|---|---|
| One daemon serves the static UI, REST endpoints, and WebSocket traffic | **Implemented** |
| The same provider-neutral engine is composed for CLI and Web runs | **Contract / Implemented** |
| Python and R execute in separate subprocesses with independent memory | **Contract / Implemented** |
| Core startup and imports require only the Python standard library | **Contract / Implemented** |
| OS-level confinement is enforced on every supported host | **Best-effort** in single-user `auto`; **Contract** when the operator selects `enforce` and startup succeeds, and in team mode, where a Cell is refused unless its boundary is established and self-tested |
| Every daemon requires its access token, on every bind address | **Contract / Implemented** |
| Opt-in team mode: accounts, roles, and per-member isolation of OpenAI4S-managed data | **Partial**: off by default; members share the daemon's OS account, so it is not a sandbox between mutually hostile users |
| Multi-node active-active daemon operation | **Partial / unsupported as a deployment guarantee** |

## People and external systems

| Actor or system | Interaction with OpenAI4S | Trust implication |
|---|---|---|
| Researcher or developer | Uses the browser workbench, opened with the daemon's access token, or the one-shot CLI; may approve risk-bearing actions | User input is task data, but approval is an explicit authority boundary. |
| Team member (opt-in team mode) | Signs in at `/login` with an account that an admin or the local CLI created; sees sessions by project visibility | Accounts identify people to one daemon. They share the daemon's OS account, so ordinary files outside OpenAI4S-managed areas stay readable to their Cells. |
| Operator | Selects bind address, model credentials, sandbox mode, egress mode, storage location, environments, and remote compute | The operator controls the host and is trusted to configure it correctly. |
| LLM provider | Receives provider history and returns prose, native tool calls, and code cells | Model output is untrusted input to routing, schema validation, permission checks, and safety gates. |
| Web, data, MCP, and connector services | Are reached through Host-side capabilities, and from Cells through the daemon's egress proxy where the kernel sandbox offers it | Returned content is untrusted data and may be injection-screened; access remains policy-gated by the egress mode (`ask` by default). |
| Remote compute provider | Optionally executes explicitly submitted jobs; cluster workers dial back only to a worker listener the operator turns on | It is outside the local kernel boundary and has its own transport, credential, and result-validation rules. |
| Share relay and its visitors (optional) | The daemon dials out to a relay the operator runs and serves read-only session snapshots through that tunnel | The link is the credential and the relay sees plaintext; the relay never reaches the kernel, the dispatcher, or a writable route. |
| External RL trainer (optional) | Drives rollouts over newline-delimited JSON on the stdin/stdout of `python -m openai4s.rl.serve`, which composes the same `AgentEngine` | The trainer samples each reply; routing, permissions, kernels, and completion stay with OpenAI4S. |
| OpenMHS lab endpoints (optional) | Simulated instruments reached through native MHS tools or an MCP connector | Ordinary device calls stay approval-gated; a simulated result is not hardware validation. |
| Local filesystem and SQLite | Hold session state, artifacts, snapshots, approvals, and audit records | They are the durable source for product projections; kernel memory is not. |

## Deployment and process view

```mermaid
flowchart TB
    User["User / operator"]
    Browser["Browser"]
    Shell["CLI process"]
    LLM["Configured LLM provider"]
    External["Approved external services"]
    Compute["Optional remote compute"]
    Relay["Optional share relay"]

    subgraph Host["Trusted host, VM, or application container"]
        Gateway["Daemon process<br/>stdlib HTTP + WebSocket<br/>AgentEngine adapters"]
        LocalEngine["One-shot CLI AgentEngine"]
        Dispatcher["HostDispatcher and capability services<br/>permissions · egress · audit"]
        Proxy["Kernel egress proxy<br/>loopback, per-kernel token"]
        DB[("SQLite under OPENAI4S_DATA_DIR")]
        WS[("Session workspace + immutable snapshots")]

        subgraph Workers["Scientific worker subprocesses"]
            Py["Python worker<br/>host SDK + persistent namespace"]
            R["R worker<br/>persistent analysis namespace"]
        end

        Gateway --> Dispatcher
        LocalEngine --> Dispatcher
        Gateway --> DB
        Dispatcher --> DB
        Gateway --> WS
        Py --> WS
        R --> WS
        Gateway <-->|"JSON-lines frames"| Py
        Gateway <-->|"JSON-lines frames"| R
        LocalEngine <-->|"JSON-lines frames"| Py
        Py -->|"HTTP(S), when offered"| Proxy
        R -->|"HTTP(S), when offered"| Proxy
    end

    User --> Browser
    User --> Shell
    Browser <-->|"HTTP / WebSocket, access token"| Gateway
    Shell --> LocalEngine
    Gateway <-->|"LLM wire adapters"| LLM
    LocalEngine <-->|"LLM wire adapters"| LLM
    Dispatcher <-->|"policy-gated calls"| External
    Proxy -->|"checked destinations"| External
    Dispatcher <-->|"optional jobs"| Compute
    Gateway -->|"outbound tunnel, read-only snapshots"| Relay
```

The diagram shows alternatives, not a requirement to run the Web daemon and one-shot CLI against the same active session. A local CLI run owns its lazy workers for that run. A Web session owns lazy worker slots for longer-lived use.

## Runtime components and ownership

| Component | Owns | Does not own |
|---|---|---|
| `agent/engine.py` | Turn state, context preparation, model call, action routing, execution outcome, terminal reason | Concrete tools, kernels, SQLite, WebSockets, or UI text |
| `agent/actions.py` | Lossless normalized call types and the routing decision | Tool behavior or completion rendering |
| `tools/` | Native JSON schemas, tool policy metadata, and concrete built-in behavior | Shell execution or scientific-cell completion |
| `host_dispatch.py` and `host/` | Shared Host envelope and capability services: permission, audit, files, models, delegation, data, and compute | Worker frame reading or Web session admission |
| `kernel/manager.py` | One worker process and its synchronous protocol transaction | Session-level lifecycle policy or durable generation identity |
| `kernel/supervisor.py` | Web-session Python/R slots, exact leases, replacement, stop, and generation lifecycle | Protocol frames and Cell execution |
| `server/cell_run.py` | One Cell transaction from identity allocation through capture and durable record | Deciding whether the whole agent run is complete |
| `server/execution_coordinator.py` | Web-facing FIFO admission, cancellation binding, and execution-state projection | Code execution or process signaling without an injected exact lease operation |
| `security/sandbox.py` and `security/egress_proxy.py` | The OS sandbox wrapped around each local worker, and the loopback proxy that checks a sandboxed Cell's HTTP(S) destinations | The Host tools' own egress checks in `egress.py`, or approval decisions |
| `store.py` and `storage/` | One SQLite connection facade and domain repositories | Kernel variables or files outside the configured storage/workspace scope |
| `server/webui/` | Static browser presentation | Canonical runtime state |

Compatibility facades such as `gateway.py`, `host_dispatch.py`, `store.py`, and `sdk/host.py` compose these components. New algorithms belong in the owning service or repository rather than being added to a facade.

## Trust boundaries

### 1. Model output to action execution

Model replies are not executable by default. The router accepts provider-normalized native calls or the first complete Python/R fence. Native arguments are parsed and validated; agent-authored cells pass the configured pre-execution safety gate. Completion has a separate closed schema.

This is a **Contract**. A new provider adapter must normalize calls without discarding call IDs, raw arguments, parse failures, ordinal, or provider metadata.

### 2. Daemon to language worker

Workers receive a rebuilt allowlisted environment rather than a copy of the daemon environment. Provider keys, cloud credentials, OAuth data, and loader-injection variables must not leak through ordinary inheritance. The manager communicates over a JSON-per-line pipe isolated from user stdout.

The child environment allowlist and one-reader protocol are **Contract / Implemented**. OS sandbox behavior is deployment-dependent: single-user `auto` may continue while reporting sandbox status `unavailable`, `enforce` fails before worker start if confinement is unavailable, and `off` is an explicit trusted-host choice. In team mode a Cell is refused unless its boundary is established and self-tested, even under `auto`, and `off` is refused. On Linux, a single-user bubblewrap Cell sees each existing OpenAI4S data directory through an empty layer that shows only the entries that hold no credential. An entry that first appears at the top of a data directory after the Cell started shows only once its kernel restarts. In team mode the whole data directory is hidden instead, and only the current workspace, the private temporary directory, and the exact read-only inputs of the session are shown again. See [Security](../security.md).

Under the kernel sandbox a Cell has no raw network. Its HTTP(S) reaches the network only through the daemon's loopback egress proxy, which authenticates each kernel with its own token and checks every destination against the same egress policy the Host web tools use: in the default `ask` mode a host outside the enabled categories waits on a domain approval, and an unattended run is refused. The proxy is not offered in team mode or on WSL, so Cells there have no network. With `OPENAI4S_EGRESS=allowlist`, a Cell is refused before it starts unless the kernel's sandbox is enforced, self-tested, and network-blocked.

### 3. Worker code to privileged Host capabilities

Python receives an injected `host` SDK. Calls cross back to the daemon, where `HostDispatcher` applies capability-specific policy, approvals, audit, egress, injection screening, and path rules. `host.bash` is unusual: the Host authorizes a short-lived, one-use token bound to command and worker generation, while the subprocess is launched by the worker, not by the Host.

The shared Host policy envelope is **Implemented**. It is not an in-process sandbox for buggy trusted Tool classes; built-in extensions remain trusted application code.

R has no `host` SDK and cannot cross this boundary mid-cell.

### 4. Web client to daemon

The default bind is `127.0.0.1`, and every daemon requires its access token on every bind, loopback included, because any local process or visited web page can reach a loopback port. The token is stored in `<data_dir>/access-token` and survives restarts. `openai4s serve` opens the browser at a URL that carries the token. `openai4s url` prints a sign-in link instead: its code works for one sign-in within three minutes and is never the token itself. Either way the browser then holds an `HttpOnly` cookie; scripts send `Authorization: Bearer <token>` or `X-OpenAI4S-Token`. A Host-header allowlist and the Origin check defend the browser path against DNS rebinding and cross-site requests. Opt-in team mode replaces the token URL with per-person accounts at `/login`.

The product is designed for a trusted local user or access through a protected tunnel. Binding to a non-loopback interface expands the threat model and needs TLS termination and a reverse proxy; neither the token nor team accounts turn the daemon into a hardened public multi-tenant service.

The loopback default and the required access token are **Implemented**. Team accounts are **Partial** (see the scope table). Safe public multi-tenancy is **not claimed**.

### 5. Durable records to live runtime

SQLite records, workspace files, content-addressed snapshots, artifact versions, and append-only action groups are durable. They can reconstruct product views and provider history. They do not serialize arbitrary Python or R objects.

Durable projection is **Implemented**. Verified recovery may rebuild selected state from manifests and safe recipes, but general namespace restoration is **Partial**. Operators must treat daemon restart, kernel replacement, timeout reset, and idle release as memory-loss boundaries.

## Durable and ephemeral state

| State | Lifetime | Operational consequence |
|---|---|---|
| Messages and canonical Action Ledger groups | SQLite-backed | Survive browser and daemon restarts; incomplete native groups are reduced with canonical synthetic results where needed. |
| Permissions and approval records | SQLite-backed | A post-restart approval records resolution but cannot resume a vanished call stack or replay stored arguments. |
| Artifact metadata and versions | SQLite plus immutable file snapshots | Durable and version-addressable; workspace mutation and artifact registration are distinct steps. |
| Session workspace | Filesystem | Survives worker restart unless an operator deletes or reverts it. |
| Python/R namespace | Worker memory | Survives cells only while that exact worker generation lives. |
| WebSocket replay buffer | In daemon memory, bounded | Helps reconnect to an active turn; completed history must reload from durable REST projections. |
| Session dispatcher | Web daemon memory, lazily created | Survives language-worker stop/restart within the daemon process; rebuilt after daemon restart from durable configuration. |

## Deployment implications

- Run one daemon against one data directory. The daemon is singleton-managed by its pidfile, and the current architecture does not claim coordinated active-active writers.
- Back up both `OPENAI4S_DATA_DIR` and project/session workspaces according to the configured layout. A SQLite-only backup is not a complete artifact backup.
- Keep the HTTP listener on loopback unless a trusted reverse proxy, transport security, and access policy are deliberately configured. Open the workbench through the URL that `openai4s serve` opens or `openai4s url` prints; the bare address answers with the access-token page.
- Choose `OPENAI4S_KERNEL_SANDBOX=enforce` when worker startup must fail rather than run degraded. Monitor the reported Python and R sandbox status independently because workers start independently.
- Set `OPENAI4S_KERNEL_IDLE_TTL` only if releasing idle worker memory is worth losing live Python/R variables. Zero disables automatic release.
- Do not inject model or cloud credentials into worker environments as a workaround. Add or use a Host capability so credentials remain on the trusted side of the boundary.

## Known limits

- **Partial:** a standalone optional Jupyter bridge uses independent namespaces and does not attach to Web-session Host RPC, artifact capture, FIFO admission, or recovery.
- **Partial:** remote compute providers have provider-specific confinement and validation; local worker guarantees do not automatically extend to them.
- **Best-effort:** external services, LLM endpoints, and OS sandbox adapters can be unavailable; adapters surface failures but cannot make those dependencies reliable.
- **Partial:** a cluster session's worker connection authenticates the worker once and is plaintext afterwards; the built-in local and Slurm backends refuse interactive session placement because they do not provide per-allocation isolation.
- **Not claimed:** arbitrary untrusted multi-user code execution on a shared daemon. Team mode isolates OpenAI4S-managed session and personal data; use separate OS identities, containers, or VMs when members are mutually hostile.
