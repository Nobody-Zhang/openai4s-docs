---
title: Action routing and completion
description: Exact AgentEngine routing priority, one-cell semantics, completion signals, native batch execution, and canonical provider history.
status: current
audience: [contributors, operators]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Action routing and completion

The outer loop is deliberately small: prepare context, ask the model, choose one action channel, execute it, append a canonical outcome, and repeat until an explicit terminal condition occurs.

The canonical routing implementation is [`agent/actions.py`](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/agent/actions.py); the state machine is [`agent/engine.py`](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/agent/engine.py). CLI and Web behavior may differ in projection and lifecycle, but not in the routing priority described here.

## Outer-loop contract

```mermaid
flowchart TD
    Start["Run state"] --> Cancelled{"Cancellation requested?"}
    Cancelled -->|yes| StopCancel["finish: cancelled"]
    Cancelled -->|no| Submitted{"CompletionPort already has a record?"}
    Submitted -->|yes| StopSubmit["finish: submitted"]
    Submitted -->|no| Circuit{"No-progress circuit tripped?"}
    Circuit -->|yes| StopLoop["finish: no_progress"]
    Circuit -->|no| Prepare["ContextPolicy.prepare"]
    Prepare --> Model["ModelPort.complete"]
    Model --> Append["Append normalized assistant message"]
    Append --> Route["route_action"]
    Route --> Execute["ActionExecutor.execute"]
    Execute --> History["Append outcome history messages"]
    History --> Terminal{"cancelled, stop_reason, or completion?"}
    Terminal -->|yes| Finish["RunFinished"]
    Terminal -->|no| Limit{"turn limit reached?"}
    Limit -->|no| Cancelled
    Limit -->|yes| Max["finish: max_turns"]
```

The engine appends the assistant declaration before execution and appends the executor's history messages afterward. This order matters for provider replay: a native tool declaration must be followed by its result messages, while a cell declaration must be followed by its observation.

Cancellation is checked before a model request and after each execution. Adapters also prevent a late response from a blocking provider call from dispatching a new action after cancellation.

The no-progress circuit is reconstructed from the Action Ledger and checked before each model request. It stops the turn with stop reason `no_progress` when the same call keeps returning the same answer, the same file is reached again and again through varied arguments, calls stay malformed, tool errors repeat, long text repeats, two replies in a row are empty, or a reply keeps promising a cell it never sends. For a repeated successful call it first appends a reminder that names the call and stops only if the call keeps coming. A separate soft budget (`OPENAI4S_TURN_SOFT_BUDGET_CALLS`, `OPENAI4S_TURN_SOFT_BUDGET_INPUT_TOKENS`) adds notes and never stops a turn.

`AgentEngine.step` also accepts a reply sampled outside the Engine. The RL runtime uses this to let an external trainer choose each reply while routing, permissions, kernels, and completion run through the same path.

## Routing decision table

`route_action(content, tool_calls, run_cell_offered=...)` applies the following rules in order:

| Condition in one assistant reply | Selected action | What does not run |
|---|---|---|
| The model call offered `run_cell`, and the reply's only native call is one valid `run_cell` | The same `CodeCell` a fenced cell would produce | Any fenced code in the same reply |
| The model call offered `run_cell`, and a `run_cell` call is malformed or sits beside other calls | `NativeToolBatch` in which every call is answered with an error | Every call in the reply |
| Exactly one native call named `finalize_response` | `FinalizeAction` | Any fenced code in the same reply |
| One or more native calls in every other combination | Ordered `NativeToolBatch` | Any fenced code in the same reply |
| No native calls; at least one closed executable fence | The first `CodeCell` in document order | Every later Python/R fence |
| No native calls; no closed executable fence | No action | Prose and incomplete fences are not executed |

This is a **Contract / Implemented** boundary.

Important consequences:

- Native calls win even when their JSON is malformed. Parse failures become canonical tool errors; they do not fall through to code.
- `finalize_response` is special only when it is the sole native call. If it appears beside another call, the whole reply is a normal native batch. Because finalization is Engine-owned rather than a registered Tool, the ordinary executor rejects that batch entry instead of completing the run.
- Python fences accept a bare info string, `python`, or `py`. R requires `r` (case-normalized by the fence scanner).
- Only backtick fences are executable. The scanner understands nested examples and selects a closed top-level block; an unterminated action fence never executes.
- If the model emits several complete cells, only the first executes. The observation includes a system note that later cells did not run.
- `run_cell(language, code, description?)` is Engine-owned like `finalize_response` and is never registered as a Tool. A `run_cell` call on a reply whose model call did not offer it is answered as an unknown tool. The Engine offers it alone, withholding every other tool for one model call, after two replies in a row promised a cell and sent only tool calls; it offers it beside the other tools on every later call once a session has used it, and from the first call for a model whose capabilities say it needs it. A `run_cell` cell runs through the same executor, approvals, Notebook, provenance, and artifact capture as a fenced cell, and its observation is returned as that call's tool result. An optional `description` becomes the cell's leading `#` comment line.
- When native calls displace a complete cell, when a reply promises a cell but carries none, or when a long streak of tool-only replies runs without a cell, the Engine appends a `[system] NOTE:` to the last tool result saying that no code ran. These notes are recorded in the ledger like any other result.
- The historical fenced `tool` syntax is a compatibility fallback used only after no native call and no Python/R cell was routed. It is not advertised as the primary control surface.

## Why native calls have priority

Provider-native calls are declarations in the provider's assistant message. Executing code from the same message as well would create two concurrent interpretations of one model step and make provider replay ambiguous. Priority makes one reply map to one action channel:

```text
assistant native declaration -> one ordered canonical result per call

or

assistant fenced cell -> one execution observation
```

The priority is about determinism, not capability. Native Tools are intended for bounded orchestration and policy-controlled operations; cells provide language control flow, libraries, persistent memory, and—in Python—synchronous Host RPC.

## Native batch execution

A `NativeToolBatch` preserves provider order and call identity. Each normalized call retains:

- local call ID and optional provider wire ID;
- name and original ordinal;
- raw argument text;
- parsed argument object or parse error; and
- opaque provider metadata.

The executor must produce exactly one `role=tool` history message for every declaration. That totality rule covers:

- valid calls;
- malformed JSON or non-object arguments;
- schema failures and unknown tools;
- calls beyond the per-turn limit;
- permission refusal;
- cancellation before a remaining call starts; and
- executor exceptions.

Every result carries the call ID, wire ID, tool name, bounded text, and `is_error`. A missing result is synthesized explicitly by the Action Ledger reducer rather than leaving a half-open provider group.

### Scheduling

Execution is sequential unless a Tool class positively declares a call read-only and supplies resource keys. A leading read-only lane may execute in bounded parallel waves when keys do not conflict. The first mutating or unclassified executable call is a barrier; that call and later calls remain sequential. Preflight errors stay in their original positions and do not suppress later canonical results.

Physical completion order never changes history order. The executor writes results in the provider's original ordinal order.

This scheduling behavior is **Implemented**. Parallelism is an optimization, not part of a Tool's semantic contract; Tools must not depend on thread completion order.

## Cell execution outcome

A routed `CodeCell` passes the adapter's safety gate and then exactly one language runtime. Its response is formatted as an `[Observation]` containing captured stdout, stderr, error/trace information, and usage when available. That observation is appended to provider history as a `role=user` message for the next reasoning step, or, for a cell sent through `run_cell`, as that call's `role=tool` result.

A cell error is an observation, not automatically a terminal run error. The model can issue a repair action on the next turn. Likewise, a successful cell is not automatically completion.

Web Cell execution has a larger transaction—durable attempt, worker generation, streaming, artifact capture, immutable Cell record—but returns the same conceptual observation to `AgentEngine`. See [Web runtime](web-runtime.md).

## Completion contracts

There are two valid completion paths.

### Engine-owned `finalize_response`

`finalize_response` is provider metadata supplied by the Engine, not an instance in the Tool registry. A sole native call becomes `FinalizeAction`. The executor:

1. closes the provider declaration with exactly one canonical tool result;
2. refuses the completion when the same reply also carried a complete cell, because that cell did not run;
3. validates parse success and the closed completion schema;
4. validates that `completion_bullets` describe completed work;
5. when the run has executed no cell and no tool, refuses bullets that claim executed work (for example "Computed" or "Plotted") and any `artifacts` or `metrics`;
6. for an explicitly selected code task, verifies the claimed source files, entry points, and test evidence, and for a delegated child, checks the output fields its parent asked for; and
7. returns a completion record only if every check succeeds.

The required arguments are a non-empty `summary` and one to four `completion_bullets`; findings, metrics, artifacts, a main table, deliverables, limitations, next steps, and further task-specific fields are optional. Unknown properties are rejected. A malformed or refused finalization produces a repairable tool error and does not complete the run.

`FinalizeAction` does not start a kernel and may close a tool-only conversation or a run that used scientific cells on earlier turns.

### Python `host.submit_output(...)`

The injected Python `host` SDK sends `submit_output` through the normal mid-cell Host RPC path. The Host validates the completion bullets, an optional `task_status`, any declared output schema, and the main table shape; reconciles files the output names against what the run produced; applies the same code-task evidence check as `finalize_response`; and records the payload. The outer adapter observes the dispatcher's completion signal only after the Cell transaction returns, and a submission made mid-cell is checked again once capture has completed; in the Web path, file/figure capture and the durable Cell record therefore finish before the Engine accepts completion.

R has no Host RPC and cannot submit completion directly. An R analysis must be followed by either a Python submission cell or a later sole `finalize_response` action.

### Events that are not completion

The following never imply success:

- assistant prose, including a seemingly final answer;
- a normal native Tool result;
- a Python or R response with no error;
- an R cell of any kind;
- cancellation;
- a safety refusal;
- plan-mode capture;
- a `no_progress` stop; or
- reaching `max_turns`.

Cancellation, a `no_progress` stop, and turn exhaustion are terminal stop reasons with no completion record. This distinction prevents the UI from presenting partial execution as a successful scientific result.

## Canonical Action Ledger

The live message list is not the only source of history. Runtime adapters emit typed events to an append-oriented Action Ledger:

1. an action group is opened around the assistant declaration;
2. normalized declarations and redacted canonical arguments are recorded;
3. every native result or cell observation is appended;
4. execution attempts and generation lifecycle are associated separately; and
5. a terminal group records the run's stop reason and completion, if any.

The reducer reconstructs provider history as complete units. For native/finalize groups it emits the assistant declaration followed by one result per call. For cell/no-action groups it emits the assistant message followed by observations. A corrupt or structurally incomplete group is omitted instead of leaking an ambiguous partial provider message.

Context compaction preserves assistant declarations and their Tool results as atomic groups. Large outputs may be externalized, but compaction must not split a provider call from its result.

## Status and limits

| Behavior | Status | Limit |
|---|---|---|
| Routing priority and first-complete-cell rule | **Contract / Implemented** | One action channel per assistant reply. |
| Sole structured finalization | **Contract / Implemented** | Invalid or mixed finalization is not completion, nor is one sent beside a cell that did not run. |
| Engine-owned `run_cell` | **Implemented** | Offered only as described above; a valid call runs exactly as a fenced cell. |
| No-progress circuit | **Implemented** | Stops a looping turn as `no_progress`; the soft turn budget only adds notes. |
| Canonical native results | **Contract / Implemented** | One result per declaration in provider order. |
| Read-only prefix parallelism | **Implemented** | Only class-declared, resource-compatible calls; maximum concurrency is bounded. |
| Legacy fenced Tool parsing | **Compatibility-only** | Retained for saved prompts/older clients; not the advertised interface. |
| Context compaction | **Best-effort** | Archive or summarization failure preserves live context; a low-yield breaker avoids repeated futile compaction. |
| Plain-prose fallback | **Implemented as a nudge** | It asks the model to issue a valid completion/action; it never silently accepts prose as terminal. |
