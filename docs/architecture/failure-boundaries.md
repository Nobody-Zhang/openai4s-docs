---
title: Failure boundaries
description: Crash windows, durable authority, observable residue, and safe repair actions across SQLite, files, kernels, and clients.
status: current
audience:
  - contributors
  - operators
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Failure boundaries

OpenAI4S coordinates several stateful systems but does not pretend they form
one transaction. SQLite records, live workspace files, Workspace CAS blobs,
Artifact snapshots, Python/R processes, and browser events each have their own
publication point. Correct recovery starts by identifying which boundary was
crossed before a failure.

The safe default is to preserve durable audit records, fail closed on ambiguous
replay, and reconstruct derived views. Do not “repair” a session by deleting
physical history or declaring a generation active because its process once
existed.

## Sources of authority

Use the narrow authority appropriate to the question:

| Question | Authoritative source | Not sufficient |
|---|---|---|
| Which logical branch/head is selected? | SQLite branch selection and checkpoint head. | In-memory `SessionState`, a browser tab, or workspace directory name. |
| What provider history should be sent? | Branch-aware Action Ledger reducer. | Public chat messages or raw provider payload fragments. |
| What should Chat/Notebook display? | Branch-aware `messages` and `execution_log` projections. | WebSocket events retained by one client. |
| What bytes define a checkpoint workspace? | Checksum-valid Workspace CAS tree and blobs. | The current mutable workspace. |
| Which files does a branch have now? | The files in the branch's own folder. | The branch's head checkpoint, which may be older. |
| What bytes define a restorable Artifact version? | Trusted `snapshot_path` with matching size/checksum. | A version row whose only `path` is mutable. |
| Is a kernel namespace usable? | A currently published exact generation/lease, or successful verified recovery. | A `kernel_generations` row, PID, or branch selection alone. |
| Did a client receive an update? | Client acknowledgement/reload behavior. | The fact that the underlying database transaction committed. |

The practical model is a chain of local commits with explicit compensation,
not one rollback arrow:

```mermaid
flowchart LR
    W["Mutable workspace write"] --> A["Artifact / execution SQLite commit"]
    A --> S["Artifact snapshot or Workspace CAS bytes"]
    S --> C["Checkpoint / branch SQLite commit"]
    C --> K["Kernel candidate publication"]
    K --> E["WebSocket event delivery"]

    N["No cross-domain rollback"] -.-> W
    N -.-> S
    N -.-> K
    R["Missed event: reload durable projection"] -.-> E
```

Actual paths do not always use this exact order—for example,
`host.save_artifact()` stages snapshot bytes before its version row, while
automatic capture, by default, registers a version before copying the snapshot. The table
below names those differences explicitly.

## Failure and repair matrix

| Interrupted window | Durable truth | Possible residue / symptom | Safe next action |
|---|---|---|---|
| SQLite exception before a repository commit | The current transaction is rolled back; earlier commits remain valid. | No intended rows from that transaction, but prior filesystem work may remain. | Retry only after checking external side effects. Never assume SQL rollback reverted files or a provider call. |
| SQLite commit succeeds but WebSocket delivery fails | The committed projection is authoritative. | A stale Chat, Notebook, Timeline, Files, checkpoint, or recovery view in one browser. | Reload the HTTP/read projection or reconnect. Do not repeat the mutation merely to recreate an event. |
| A message or manual Cell submission is admitted, but the browser never sees the answer (dropped connection, proxy error, reload) | The submission receipt keyed on session root, sender identity, and the client-minted request id: `pending`, `accepted`, or `refused`. A `pending` row that a previous daemon correlated with a ticket reads as `indeterminate`. | The user cannot tell whether the turn or Cell started. | Ask the receipt instead of resending; a request naming the same key never submits again, and the same key with different input is a conflict. Treat `indeterminate` as unknown: inspect the session before sending again. |
| Schema migration fails, or the process dies during an upgrade | The database stays at its previous schema: the steps run in one transaction that is rolled back, and SQLite's journal replays an interrupted write on the next open. A damaged database (failed `integrity_check`) is refused before any step runs. | An `openai4s.db.v<old>.bak` copy taken through SQLite's backup API before the upgrade. A database newer than the release supports is refused with `future_schema` before anything is written. | Fix the cause and start again; re-running is safe. Do not copy a backup over a database that a process still has open. After a successful upgrade, one copy is kept as `openai4s.db.pre-upgrade.bak` and replaced by the next successful upgrade, unless a step removed data that a copy would still hold. |
| Action group or execution attempt is incomplete after a crash | Existing ledger events and monotonic attempt milestones remain. | Missing native-tool observations, an open attempt, or an interrupted provider turn. | Restart reconciliation closes stale attempts; the ledger reducer supplies canonical interruption/cancellation observations. Inspect the Timeline, then start a new action if needed—never re-execute a mutation from arguments alone. |
| Worker dies during a Cell | The allocated attempt and any previously committed milestones remain; no live namespace is trustworthy. | Partial stdout, workspace writes, subprocess effects, or files that were never captured as Artifacts. | Stop/restart or use verified recovery, which leaves this Cell out. Inspect the workspace before rerunning; register or remove residue deliberately. A rerun may duplicate external effects. |
| Workspace file write succeeds before Artifact registration | The file exists, but SQLite has no corresponding logical/version record. | Unregistered tool or Cell output, or a direct workspace edit. | Re-save/register through a supported path or rerun capture after inspecting bytes. Do not create a version row with an invented checksum or producer. |
| The process stops during a Web upload, a text edit, an Artifact restore, or `host.materialise_artifact()` | The new version counts only if its SQLite transaction committed. A journal in `artifact-versions/`, written before any file is moved, describes the operation. | Hidden `.upload-*` copies beside the file, a staged copy of the version, and the journal. | Start OpenAI4S again. It finishes an upload whose version was committed and whose bytes are still there, and takes any other back. A file that another program has put there or written to meanwhile is kept. If a damaged journal keeps it from starting, `openai4s serve` names that file and says what to do. |
| Automatic Artifact version commits before snapshot copy/bind | The version row is valid metadata, but its live `path` is mutable. | `snapshot_path` is absent; later overwrite can destroy the historical bytes. | If the live checksum still matches, `protect_latest()` or a supported re-save can backfill a snapshot. Do not advertise restoreability until the trusted snapshot verifies. |
| Snapshot bytes are staged before version registration | No version references those bytes if registration fails. | An orphan snapshot from `host.save_artifact()` or an Artifact-restore attempt; normal paths try to delete it. | Let path-specific compensation run. If cleanup also failed, inspect trusted snapshot storage and remove only bytes proven unreferenced. |
| Workspace CAS tree is written before checkpoint publication | No checkpoint references the unpublished tree. | Unreferenced content-addressed blobs/tree after database failure. | Retry checkpoint creation. Reclaim only through CAS reference-scanning garbage collection under its lifecycle lock; shared blobs must remain. |
| Source-bound automatic checkpoint capture fails | The completed message/Cell remains durable; no exact checkpoint exists for that source. | Fork control at that boundary is unavailable or fails closed. | Create a later manual checkpoint or rerun an explicitly safe action. Never map the UI boundary to a nearby checkpoint by guess. |
| Fork workspace materializes before branch-row insertion | No branch exists in SQLite. | An isolated orphan directory containing valid checkpoint bytes. | Confirm no branch references the directory, then remove or rematerialize it through the fork workflow. Do not activate it by editing SQLite manually. |
| Multi-file Workspace CAS restore stops mid-apply | The prior SQLite branch/checkpoint remains authoritative unless a later commit occurred. | Some target files replaced, later writes/deletes unapplied, untracked files preserved. | Quiesce writers, preview the authoritative head against the observed workspace, resolve managed-file conflicts, and rematerialize. A single-file `os.replace` guarantee does not make the tree atomic. |
| Revert publishes its undo checkpoint, then target workspace apply or revert-checkpoint creation fails | The branch head is the undo checkpoint until the new revert checkpoint commits. A revert marker, stored before the undo checkpoint, names the operation and, once the undo checkpoint exists, both workspace trees. | Workspace may contain some or all target bytes while SQLite projects the undo state. The revert first restores the undo tree itself (operation `failed_compensated`). If that fails, or the commit outcome is unknown, the marker stays and the Session is view-only: its mutations answer HTTP 423. | The next mutation reconciles from the durable head: it cancels a revert that never touched the workspace, restores the undo tree, or finishes a revert whose checkpoint committed. A marker it cannot resolve stays `recovery_required` until a verified `restore` or `retry` recovery succeeds. Do not delete the marker by hand. |
| Revert checkpoint commits but projection publication fails | The new branch head exists; selected capabilities, permissions, Artifact heads, or structured state may still reflect the prior projection. | Branch-aware history head and materialized “current” tables disagree. The revert marker is released only after the projection is published, so the Session stays view-only (HTTP 423) meanwhile. | The next mutation reconciles: it publishes the projection for the committed head, then releases the marker. If that fails too, the marker stays until a verified `restore` or `retry` recovery succeeds. Do not append another revert merely to force projection updates. |
| Branch activation fills an empty branch folder, stops old workers, or checkpoints the branch being left before SQLite publication | The previously selected branch remains authoritative if activation did not commit. | The target folder exists, complete or still empty; old workers may be ended; the previous branch may have a newer internal checkpoint; in-memory runtime may be unavailable. | Retry activation or reopen the previous branch runtime from its durable head. Do not infer selection from which workspace exists. |
| Branch activation SQLite commit succeeds before in-memory swap/history seed/recovery | The target branch and its SQLite projections are selected. | Process-local session is stale or missing; no target kernel; browser may show a failure. | Recreate/reload the target `SessionState`, rebuild provider history from the branch-aware ledger, then run recovery. Report `partial`/`failed` until namespace validation succeeds. |
| Recovery candidate fails before publication | No candidate generation is live; in an ordinary recovery the previously published worker is unchanged. | Durable recovery journal ends `partial`, `failed`, or `cancelled`; temporary candidate is shut down. | Inspect issues, correct environment/bytes/recipe inputs, then use `retry`. If a file that a Cell read was changed since, or OpenAI4S was upgraded, run the Cells again instead. During branch activation, remember the old workers were already stopped. |
| One language publishes and a later language recovery fails | The successfully published language is live; the session recovery is not complete. | Python active with R absent, or another mixed-language partial state. | Treat the session as `partial`, inspect per-language results, and retry or explicitly restart fresh. Do not collapse language generations into one fictitious transaction. |
| Candidate publishes but terminal journal/event write fails | The exact candidate lease may already be live even though the final status event is missing. | Journal reports an earlier phase or `publish_journal_failed`; UI appears stale. | Inspect current exact leases/generation rows and bounded journal before taking action. Reload the client. Do not blindly start a second worker. |
| Daemon exits with live generation/attempt rows | Rows describe the last known owner, not a reusable namespace. | `active`/`busy` generations and in-progress attempts from the dead daemon; non-terminal background-execution receipts. | Startup reconciliation marks generations `abandoned`. A background job is not resumed or reattached, and its non-terminal receipt reads as `outcome_unknown`. Recover from a checkpoint or confirm `restart_fresh`; never attach based only on PID or row state. |
| A save of the local history to a linked project folder is cut off, or the folder does not answer | SQLite keeps everything. The folder keeps its earlier saves, and a later save continues from there. | The history in `.openai4s/` is behind. While the folder cannot be saved to, neither the project nor any of its sessions can be deleted. Other projects are saved as usual. | Make the folder available again; the next save catches up, and one also runs when OpenAI4S starts. Or remove the path of the folder in Project settings. |
| A session or project deletion is refused or fails after it has stopped the session | Nothing is deleted, and the session takes work again at once. | What ran in the session was stopped, what waited is cancelled, and its kernels are gone. If removing the records failed, its share links may be revoked as well. | Read the code of the answer. `remote_jobs_running`: cancel the jobs while their branch is open, or repeat the request with `leave_remote_jobs=1`. The jobs then go on, and OpenAI4S can no longer list or stop them or collect their files. `project_history_save_failed`: make the project folder available again, or remove its path in Project settings, save, and delete again. The files in the folder are kept. |
| Two processes write the same data directory | `openai4s serve` claims `openai4s.pid` in the data directory and refuses to start beside a live daemon. Nothing else coordinates writers: the process-local `RLock` and CAS lock do not cover a one-shot `openai4s run` against the same data directory or a manual tool. | SQLite contention, branch compare-and-swap failures, filesystem races, or snapshots bound to unexpected bytes. | Stop the extra process, preserve all files, and audit SQLite heads, workspaces, CAS, and Artifact snapshots offline. Resume with one daemon only. |

## Kernel and execution failure semantics

The kernel manager uses one protocol-frame reader and an exact generation lease.
A respawn increments generation identity. A late response, interrupt, or
background completion from an old generation must not be accepted as belonging
to the replacement worker.

Within the Python worker, one lock covers the complete `host_call` request and
response transaction. If the worker or manager fails mid-call, neither side may
infer that the remote capability did or did not execute merely from the absence
of a response. Capability-specific audit records and external idempotency keys,
where available, are the evidence. This is why recovery recipes reject Cells
with side-effecting or unknown Host calls.

Stopping a Cell while a request or its answer is on its way ends the Cell, not
the kernel, so the variables stay. A thread that a Cell left behind waits with
its `host` call until the next Cell runs. The call is answered then, but it does
not count as a call of that Cell and cannot start a background Cell. A finalizer
or a signal handler that calls `host` in the middle of another message gets a
`RuntimeError`.

Cell completion also has a narrow meaning. A successful structured completion
or `host.submit_output()` is not interchangeable with an executed Cell, native
Tool result, max-turn stop, cancellation, or plain model prose. Failure handling
must preserve those terminal distinctions rather than manufacture an answer
from partial execution.

## Operator recovery procedure

When the reported state and visible files disagree:

1. **Quiesce the writer.** Stop additional user execution, background jobs, and
   any second daemon. Do not edit SQLite while the daemon is live.
2. **Record identities.** Capture `root_frame_id`, selected `branch_id`, head
   `checkpoint_id`, current generation leases, last execution attempt, and last
   recovery ID.
3. **Read durable projections.** Inspect the branch/head, Action Timeline,
   recovery journal, and per-dimension activation result. Reload the browser so
   missed WebSocket events are not confused with persistence loss.
4. **Verify bytes.** Check the head Workspace CAS tree and blobs, then Artifact
   snapshot root, size, and checksum. Treat mutable workspace files as observed
   state, not historical authority.
5. **Preview before restore.** Use conflict-aware workspace preview. Preserve
   untracked files and resolve managed-file divergence explicitly.
6. **Choose one semantic action.** Retry exact recovery, activate the exact
   durable head, restore from the undo checkpoint, continue view-only, or
   explicitly confirm a fresh namespace. Do not combine them through manual row
   edits.
7. **Re-read all projections.** Confirm branch selection, workspace tree,
   Artifact heads, provider-history reconstruction, structured state, and exact
   kernel leases before resuming execution.

If a repair can duplicate an external effect—shell command, file upload, remote
compute, provider-side write, or credential operation—stop and require human
confirmation. A database retry is not an idempotency guarantee for another
system.

## Backup and restore boundary

A copy of the SQLite database alone is not a complete OpenAI4S backup. A
session-consistent backup needs, at minimum, the database, session workspaces,
Workspace CAS, Artifact snapshot storage, and configuration/user-authored
content required by the deployment. Kernel memory cannot be backed up as a
supported durable representation. The database copies that a schema upgrade
keeps (`openai4s.db.v<old>.bak` after a failed upgrade,
`openai4s.db.pre-upgrade.bak` after a successful one) cover the database only.

For a coherent offline copy, stop the single daemon and background writers,
then copy the complete data directory as one set. A live filesystem copy can
observe SQLite, workspace, CAS, and snapshots at different publication points.
After restore, run normal startup reconciliation and verified checkpoint
recovery; do not relabel stale generation rows as active.

## Contributor checklist for new mutations

For every operation that crosses a commit domain, document and test:

1. the durable source of authority;
2. the exact order of filesystem, SQLite, worker, external-service, and event
   actions;
3. the residue if failure occurs after each action;
4. whether compensation is possible and how compensation failure is surfaced;
5. the idempotency key or compare-and-swap guard;
6. restart reconciliation and client reload behavior;
7. whether a partial state must block future execution;
8. whether audit history remains available after logical branch projection.

The most relevant implementations are `openai4s/store.py`,
`openai4s/storage/snapshots.py`, `openai4s/storage/activation.py`,
`openai4s/server/artifacts.py`, `openai4s/artifact_restore.py`,
`openai4s/server/session_branching.py`, `openai4s/server/recovery_execution.py`,
`openai4s/kernel/recovery.py`, and `openai4s/kernel/manager.py`.
