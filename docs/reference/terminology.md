---
title: Terminology
description: Canonical terms and identity boundaries used throughout OpenAI4S.
status: current
audience:
  - contributors
  - operators
  - users
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Terminology

| Term | Meaning |
|---|---|
| **Action** | The one route selected from a model reply: a native tool batch, Engine-owned finalization, one complete Python/R Cell, or no action. |
| **Native tool batch** | Ordered provider-native JSON calls used for orchestration, metadata, external services, permissions, and workflow control. |
| **FinalizeAction** | A sole `finalize_response` call owned and validated by the Engine; it is not a registry Tool. |
| **Cell** | One complete Python or R program, sent as a fenced block or through the Engine-owned `run_cell` call, and executed by a persistent language worker. |
| **Background Cell** | Python code that `host.exec_background` runs in a kernel of its own while the session goes on. It shares the workspace but not the variables, and it belongs to the branch on which it ran. |
| **Science runtime** | The Python and R Cell channels used for computation and analysis. |
| **Host RPC** | A synchronous Python-worker request to the Host while a Cell is still running. The normal wire exchange is `host_call → host_response`. |
| **Tool** | A registered deterministic control-plane class with schema, side-effect policy, and execution behavior. |
| **HostDispatcher** | The trusted in-process routing envelope that applies capability-specific permission, approval, audit, and screening where configured. Coverage differs by operation; it is not a plugin sandbox. |
| **Host service** | A focused implementation under `openai4s/host/`, such as files, LLM, skills, delegation, MCP, or remote compute. |
| **Kernel** | The host-side manager plus one Python or R worker process speaking the JSON-line protocol. |
| **Kernel slot** | The Python or R lifecycle position owned by a Web session supervisor. |
| **Generation** | One durable identity for a particular worker incarnation. A restart creates a new generation. |
| **Environment generation** | One built and verified kernel environment under the data directory. `openai4s env apply` points at a new generation only after it verifies, and `openai4s env rollback` points back at an earlier one. It is unrelated to a worker generation. |
| **Kernel lease** | A frozen reference to one exact generation used for scoped interrupt, shutdown, and recovery. |
| **Execution ticket** | FIFO admission record binding a session, execution ID, and owner to the single active scientific writer. |
| **Frame** | Durable actor or conversation record. A delegated child has its own `frame_id`. |
| **Root frame** | The Web session and Artifact-collection boundary inherited by descendants. |
| **Project** | Shared grouping scope for sessions and selected project-level state. A project can link a read-only local source folder; in team mode it is also the membership and visibility scope. |
| **Team mode** | Opt-in multi-user mode (`OPENAI4S_TEAM_MODE=1`) that adds accounts, project membership, visibility, and quotas to one daemon. It does not make the daemon safe to expose without TLS. |
| **Branch** | A logical history projection selected from immutable checkpoints and append-only records. |
| **Workspace** | Session-scoped filesystem area used by Cells and captured deliverables. Each branch of a session has a folder of its own. Files persist independently of in-memory namespaces. |
| **Artifact** | A durable logical deliverable with append-oriented version records and one current head. A version has immutable bytes only when its verified snapshot binding succeeded. |
| **Provenance** | Best-effort evidence relating files, Cells, environments, and supported object transformations. It is not universal Python dataflow tracking. |
| **Action Ledger** | Append-oriented record of proposed actions, canonical results, and terminal events. Attempts and lifecycle rows have separate mutable state. |
| **Projection** | A view derived from durable events/state for one consumer, such as provider history, UI conversation, Notebook, Timeline, or Artifacts. |
| **Completion** | Explicit successful termination from Engine-owned `finalize_response` or Python `host.submit_output(...)`. Ordinary prose, tool success, R Cells, cancellation, and max-turn exhaustion are not completion. |
| **Checkpoint** | Immutable durable record of selected workspace content and structured session state at a known history boundary. |
| **Recovery** | A staged attempt to rebuild workspace/runtime state. Workspace materialization and worker publication have different atomicity guarantees. |
| **Skill** | A versioned code recipe (`SKILL.md`, optionally `kernel.py`) loaded progressively into the scientific workflow. |
| **bioSkills collection** | The pinned, read-only import of the 561 MIT-licensed GPTomics/bioSkills recipes bundled beside the curated Skills and searched on demand. |
| **Compute provider** | A platform integration for staging and executing remote work. Current general remote-compute support is not a full scheduler. |
| **Access token** | The credential every daemon requires on every bind, loopback included. It is kept in `<data_dir>/access-token`; a browser receives it as a cookie through the URL `openai4s url` prints, and scripts send it as a header. It is not a user identity. |
| **Egress mode** | The network policy for the agent's web tools and a Cell's HTTP(S): `off`, `ask` (the default), or `allowlist`. |
| **Egress proxy** | The forward proxy the daemon runs for sandboxed Cells. It is a Cell's only HTTP(S) path under an enforced single-user sandbox and applies the egress lists. |
| **Share** | A read-only, immutable snapshot of one session published through a relay. The link is the credential. |
| **Relay** | The public endpoint the operator runs (`openai4s relay serve`). The daemon dials out to it over WSS; it forwards visitor reads to a share and handles the content in plaintext. |
| **Auto Mode** | The preset that combines automatic result review and repair (`auto_fix`) with an automatic approvals reviewer (`auto_review`) under a bounded budget. Its rollout stages are off by default. |
| **Science Trajectory** | The versioned, append-only record of one RL rollout that `openai4s/rl` exports for an external trainer. |
| **OpenMHS lab** | The optional simulated laboratory built on the OpenMHS Model Hardware Standard. A lab **device** is a simulator or a hardware driver running on a fake backend; it is not a hardware qualification. |
