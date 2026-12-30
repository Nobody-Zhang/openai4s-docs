---
title: Kernels and Host RPC
description: Python and R worker lifetimes, JSON-lines frame ownership, synchronous Python Host RPC, restart semantics, and resource-accounting limits.
status: current
audience: [contributors, operators]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Kernels and Host RPC

OpenAI4S executes scientific cells in long-lived child processes. The host-side `Kernel` manager owns one worker and one synchronous JSON-per-line protocol transaction; the Web `KernelSupervisor` owns language-slot lifecycle but never reads a frame.

## Process model

```mermaid
flowchart LR
    Adapter["CLI or Web action adapter"]
    Supervisor["KernelSupervisor<br/>Web lifecycle only"]
    Manager["Kernel manager<br/>sole host-side frame reader"]
    Dispatcher["HostDispatcher<br/>policy + capabilities"]
    Py["Python worker<br/>persistent _NS + injected host"]
    R["R worker<br/>persistent globalenv()"]
    Files[("Workspace files")]

    Adapter --> Supervisor
    Supervisor --> Manager
    Adapter -->|"execute Python"| Manager
    Manager <-->|"execute / host_call / host_response / response"| Py
    Manager --> Dispatcher
    Adapter -->|"separate R manager instance"| R
    Py --> Files
    R --> Files
```

In the Web runtime there is one independently lazy slot for `python` and one for `r`. Each slot contains its own concrete `Kernel` manager and subprocess. The diagram collapses those two manager instances for readability.

The manager reaches its worker through a transport. A local child uses pipes (`PipeTransport`); a worker that dialled in from a compute node uses a socket (`OutboundTcpTransport`). The frame discipline below is identical on both, and only interrupt delivery differs. The built-in local and Slurm cluster backends refuse interactive session placement (`409 remote_isolation_required`) because they do not isolate one allocation from another, so the remote transport is **Partial** and not a supported interactive path with them.

The worker namespace is process memory:

- imports, variables, and functions survive later cells on the same worker generation;
- Python and R namespaces never share objects directly;
- files in the session workspace are the supported interchange mechanism between languages; and
- restart, replacement, crash, timeout reset, idle release, or daemon exit destroys the affected namespace.

## Lazy and persistent lifetime

### One-shot CLI

The local agent wraps Python in `LazyKernel`. Tool-only and `FinalizeAction` turns do not spawn it. The first Python cell starts a worker, runs bootstrap once, and reuses that namespace for later Python cells in the same `Agent.run(...)` call. R is also started only on its first R cell and reused for that run. Both are shut down when the one-shot run closes.

This behavior is **Contract / Implemented**. “Persistent” in the CLI means persistent across model turns inside one run, not across separate CLI invocations.

### Web sessions

The Web session first creates a session-scoped `HostDispatcher` only when control-plane work needs it. The dispatcher is independent of either language slot and survives a kernel stop or replacement within the daemon process.

`KernelSupervisor.ensure(language, key, factory)` reuses a live worker when its runtime key still matches. For a missing, dead, or environment-mismatched slot, `ensure` constructs and records a live replacement before publishing it and shutting down the old worker. A failed candidate therefore leaves an already-usable old environment worker in place. Explicit `restart`, by contrast, restarts the existing manager and creates a new namespace; it is not the same build-first environment-switch path.

Each published Web worker generation receives a durable UUID and lifecycle record in addition to the manager's in-memory generation counter and authorization generation. A daemon restart marks older-daemon live rows abandoned; it does not claim their processes or namespaces survived.

Manual stop, session close, and an optional `OPENAI4S_KERNEL_IDLE_TTL` can release workers without deleting messages, Cells, workspaces, or artifacts. TTL zero disables automatic release. Idle sweeping refuses to release an active turn, pending approval, recovery, or active background execution.

`host.exec_background(code)` runs a Cell in a Python kernel of its own and returns an `exec_id` at once. Such a background Cell shares the session's workspace, but neither side sees the other's variables. `host.exec_peek`, `host.exec_wait`, and `host.exec_interrupt` read its output, wait for it, and stop it. Stopping a turn also stops the background Cells that the agent started in it; one started from a Cell you ran in the Notebook goes on. A background Cell takes its number when it ends and is recorded on the branch on which it ran.

These Web lifetime rules are **Implemented**. General namespace restoration is **Partial**: a verified recovery recipe may rebuild and validate selected state, but arbitrary live objects are not serialized.

## The language-neutral frame protocol

Before its first Cell, a Python worker must complete one `initialize` → `initialized` handshake that hands it a per-generation key; a worker that answers anything else is not used. The key only detects malformed or accidental protocol traffic and is not recovery evidence, because it lives in the Cell's own interpreter.

The manager sends one `execute` frame with a cell ID, source, origin, an optional display label, and, for R, the paths of two host-drained output fifos. It then blocks in a single reader loop until the matching final `response`. During that loop it may receive:

- `stdout_chunk` frames for live Python output;
- `host_call` frames from Python;
- bounded diagnostic `log` frames;
- Skill sidecar load events, which are kept only as untrusted diagnostics; and
- one final `response` frame.

A `response` or `stdout_chunk` that carries another cell's ID is not attributed to the current Cell. The response contract includes the cell ID, captured `stdout`, captured `stderr`, `error`, `interrupted`, trace information, guard information, the files the Cell read (`files_read`), for Python also the workspace files it opened for writing (`files_written`), and a `usage` object. The manager adds host-side fields such as the destinations the egress proxy refused for that Cell. A Web caller supplies the durable Cell ID so worker response, provenance, artifacts, and execution attempt refer to one identity.

With `OPENAI4S_EGRESS=allowlist`, the manager refuses a Cell with `egress_boundary_unavailable` before any `execute` frame is written unless the kernel's sandbox is enforced, self-tested, and network-blocked; a remote kernel is refused.

`Kernel._protocol_transaction_lock` permits only one host thread to write a request and consume frames from a worker at a time. Idle variable inspection uses a dedicated request but acquires that lock without waiting; it fails Busy rather than becoming a second reader. It also fails Busy while a Cell that its caller abandoned has not answered yet. `KernelSupervisor` coordinates identities and signals only—it does not proxy `execute` or inspect the pipe.

This one-reader rule is a **Contract**. Adding another reader thread, reading a response in the supervisor, or sending a second execute request while a Cell owns the transaction can desynchronize the worker.

### Protocol versus user output

The protocol pipe is isolated from ordinary process stdout:

- the Python worker moves the real protocol streams to protected descriptors and aliases raw fd 1 to process stderr;
- the R launcher puts protocol output on fd 3 and input on fd 4, redirects stdin to `/dev/null`, and aliases fd 1 to process stderr;
- Python cell output is captured in the worker, returned as structured data, and streamed as `stdout_chunk` frames; and
- an R Cell's two streams are sunk to two fifos that the host drains as the Cell runs. The host keeps the first 1,000,000 bytes of each stream, discards the rest as it arrives, reports how many bytes it saw and dropped, and passes the retained head on as it lands. The R worker refuses an `execute` frame that names no fifos rather than run the Cell uncaptured.

This protects the JSON wire from `print` and many stray native writes. It does not promise that every raw C-level write becomes attributed Cell output: the manager continuously drains process stderr into a bounded diagnostic tail so a noisy child cannot fill the OS pipe and deadlock the worker.

## Python Host RPC

Python's namespace receives an injected `host` singleton built from the worker's `host_call` function. The normal sequence is exactly:

```mermaid
sequenceDiagram
    participant A as Cell code
    participant W as Python worker
    participant M as Kernel manager
    participant H as HostDispatcher

    M->>W: execute(cell_id, code, origin)
    A->>W: host.some_method(...)
    W->>M: host_call(id, method, args)
    M->>H: dispatch(method, args)
    H-->>M: data or error
    M-->>W: host_response(id, data or error)
    W-->>A: return data or raise RuntimeError
    W-->>M: response(cell_id, stdout, stderr, error, usage)
```

There is no normal `host_ack` step. The worker accepts an ID-matched `host_ack` as a compatibility pre-response and keeps waiting, but the current manager sends `host_response` directly. Documentation or integrations must therefore model the contract as `host_call → host_response`, with `host_ack` compatibility-only.

### RPC transaction discipline

The worker has two distinct locks:

- the protocol write lock protects one frame write at a time; and
- `_HOST_CALL_LOCK` is held from writing `host_call` until reading its matching `host_response`.

Only one Host RPC may be in flight from a worker. This matters if user code starts threads: concurrent SDK calls serialize at the worker transaction lock. The host-side execute loop remains the sole reader and services each `host_call` synchronously before continuing to wait for the Cell response.

A Host RPC begins and ends while a Cell runs. A thread that a Cell leaves behind can still call `host` after that Cell has ended: the call waits in the worker for the next Cell and is answered while that Cell runs. It does not count as a call of that Cell, and it cannot start a background Cell. A finalizer (`__del__`) or a signal handler that calls `host` in the middle of another protocol message gets a `RuntimeError`, and what it prints there goes out after that message.

Call IDs route responses. The worker tolerates a bounded number of malformed or wrong-ID inbound frames before reporting protocol desynchronization. Serialized Host-call payloads above 15 MB are rejected in the worker before transmission.

The manager translates the dispatcher's single-key `{"error": message}` soft-fail value into an error-bearing `host_response`; the SDK call raises `RuntimeError`. A mapping that contains `error` plus other keys is ordinary data. Dispatcher exceptions also become error responses instead of killing the reader loop.

### Capability boundary

`host.*` is an RPC facade, not direct access to daemon objects. Capability families include workspace files, linked project folders, Web/data access and downloads, literature lookups (DOI checks and full text), sub-models and delegation, background execution, artifacts, skills, environments, read-only queries, plans and progress, memory, MCP, credentials, remote compute, and requests to widen network access. The Host applies the capability's permission and audit policy before returning.

`host.collect()` waits for every direct child agent, while `host.collect([])` returns an empty result at once. `host.stop_child(child_id)` stops one running child.

`host.submit_output(...)` is also a Host RPC. It records the scientific completion signal; it does not short-circuit the worker. The rest of the Cell transaction—including Web artifact capture and durable recording—finishes before the outer engine accepts completion.

Object-level provenance hooks are Python-specific and cover supported instrumented operations. They are **Partial coverage**, not a universal data-flow proof for arbitrary extension modules or side effects.

## R execution channel

R is a first-class persistent analysis worker driven by the same `Kernel` manager class with a different `argv`. Its result shape is intentionally compatible with Python, but its execution capabilities differ:

| Capability | Python | R |
|---|---|---|
| Persistent namespace | Yes, worker `_NS` | Yes, R `globalenv()`; the worker's own bindings live in a private environment, so clearing `.GlobalEnv` removes only user variables |
| Mid-cell `host.*` RPC | **Implemented** | Intentionally absent |
| In-cell completion | `host.submit_output(...)` | Absent |
| Live output | **Implemented** as `stdout_chunk` frames | **Implemented** from host-drained fifos, capped at the first 1,000,000 bytes per stream |
| Variable Inspector | Idle-only, safe bounded summaries | Idle-only, safe bounded summaries |
| Object-level lineage hooks | Python-only, partial coverage | Absent; reads through common base R readers are recorded in `files_read` while a Cell evaluates |
| Artifact discovery | Workspace diff plus Python figure capture | Workspace diff; a plot drawn on the default device is saved as a PNG file (`Rplot_*.png`) where this R can write PNG |
| Runtime dependency | Selected Python interpreter | A real `Rscript`; inbound frames are parsed with `jsonlite`, and outbound JSON is escaped by hand so an R without `jsonlite` still reports a structured error |

R interpreter resolution checks the selected environment's own `Rscript`, then a discovered environment named `r`, then `Rscript` on `PATH`, then any other discovered environment that carries `Rscript`. It never silently substitutes Python. If no R runtime is available, the adapter returns a soft error observation so the model can choose another action.

## Interrupt, timeout, and restart semantics

`Kernel.interrupt()` sends one SIGINT to the exact worker and returns what actually happened: whether it was delivered, by which path, and why not when it failed. On Linux the signal is aimed at the worker's main thread (`tgkill`), because a process-directed signal can be consumed by a helper thread such as a BLAS pool and leave the main thread running. A sandbox adapter that pins the worker delivers it itself. A remote worker has no local PID; its transport either delivers the interrupt or the call raises instead of reporting a stop that nobody sent.

Python raises the signal only inside user code. One that arrives earlier in the Cell is raised when that code begins, and one that arrives while the worker writes a protocol message is raised as soon as that message is written; an idle worker ignores it. An externally delivered SIGINT is reported as `interrupted=True` without pretending it is an ordinary user exception. R maps the signal to its interrupt condition. With R 3.5.0 or newer, the worker accepts one only while the Cell's own code runs, printing its values included: an earlier one waits for that code, and one that arrives between two Cells is dropped. A stopped R Cell still reports its running time and the files it read, and its plots are saved. An interrupt may preserve the worker and earlier namespace when the language unwinds cleanly.

A local worker starts in a session of its own, so a signal to the daemon's process group does not reach its Cells. It starts with default SIGINT handling even when the daemon was started with SIGINT ignored. A hard kill ends the worker's whole process group, including the programs that a Cell started in it.

The Web watchdog freezes a `KernelLease` before running a Cell. On timeout or cancellation it:

1. interrupts only that current lease;
2. waits a grace period;
3. kills only that lease if it remains stuck;
4. restarts it if the reader thread exits, or abandons it if the reader remains wedged; and
5. raises a timeout that says which of three outcomes happened: earlier variables were cleared and a fresh worker is ready, the Cell was stopped but its worker was not respawned, or the namespace was cleared but the replacement failed to start.

Every destructive supervisor operation checks that the lease still matches language, key, generation, and worker identity. A stale watchdog cannot kill a newer replacement (the ABA-safety property).

Interrupt delivery and hard kill are necessarily **Best-effort** at the OS boundary. Exact identity checks are **Contract / Implemented**.

## Resource accounting is language- and platform-specific

The shared response keys do not imply one measurement implementation.

### Python

- wall time is a per-cell elapsed-time delta;
- CPU time is a delta of `getrusage` self plus child user/system time; and
- peak RSS uses Linux `VmHWM` when available, otherwise `ru_maxrss` with macOS unit conversion.

The worker attempts a Linux peak-RSS reset through `/proc/self/clear_refs`, but availability and kernel behavior vary. On fallback platforms, `ru_maxrss` is a process-lifetime high-water mark rather than a precise per-cell peak.

### R

- wall time is a `Sys.time()` delta;
- CPU time is a `proc.time()` delta including self and child fields; and
- peak RSS reads Linux `VmHWM`; on systems without `/proc`, such as macOS, the worker reports `null` rather than a measurement it cannot make.

R does not reset its process high-water mark per Cell. Therefore `peak_rss_kb` can reflect an earlier R cell. An R response also reports how many bytes of each output stream the host read, kept, and dropped.

All three metrics are **Best-effort telemetry**, not billing or isolation guarantees. Contributors must preserve the response keys and report non-negative values or `null` where no measurement exists, but must not describe peak RSS as exact per-cell memory usage on every platform.

## Contributor checklist

When changing worker or manager code:

- keep one synchronous frame reader per concrete `Kernel`;
- keep `_HOST_CALL_LOCK` around the complete request/response transaction;
- begin and end a Host RPC only while a Cell runs, because between Cells the worker's main loop is the only reader of its input;
- keep protocol writes serialized and raw stdout off the protocol descriptor;
- preserve explicit cell IDs and one final response per execute request;
- do not add a normal ACK dependency;
- retain `argv` across restart so R cannot respawn as Python;
- never auto-close matplotlib figures in the worker—the Web artifact layer captures unsaved figures after the response; and
- run `uv run pytest tests/test_kernel.py` (and `tests/test_r_kernel.py` for R changes) plus a real Web Cell smoke test for streaming, figure capture, interruption, or Host RPC changes.

## Status summary

| Area | Status |
|---|---|
| One-reader JSON-lines protocol | **Contract / Implemented** |
| Python `host_call → host_response` RPC | **Contract / Implemented** |
| `host_ack` | **Compatibility-only** |
| Lazy Python/R worker slots | **Contract / Implemented** |
| Persistent namespace within a live generation | **Implemented** |
| R Host RPC | **Intentionally absent** |
| Remote (dialled-in) worker transport | **Partial** |
| Wall/CPU/RSS telemetry | **Best-effort** |
| Provenance coverage | **Partial** |
| Arbitrary namespace recovery | **Partial / not claimed** |
