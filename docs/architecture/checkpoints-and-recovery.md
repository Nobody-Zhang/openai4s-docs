---
title: Checkpoints and recovery
description: Workspace CAS snapshots, branch activation, structured-state restoration, and verified Python/R namespace recovery.
status: current
audience:
  - contributors
  - operators
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Checkpoints and recovery

An OpenAI4S checkpoint is a durable reconstruction boundary. It identifies a
logical history prefix, a content-addressed workspace tree, selected Artifact
versions, environment and policy state, runtime bootstrap manifests, and a
recipe for rebuilding the Python/R namespace. It is not a memory dump and does
not freeze a running process.

Restoring a checkpoint is consequently a staged operation:

1. restore the durable and filesystem projections;
2. construct fresh kernel candidates;
3. replay only Cells classified as safe;
4. validate the reconstructed state;
5. publish the candidates only if validation is complete.

Workspace bytes, SQLite state, kernel memory, and WebSocket delivery remain
separate commit domains throughout this sequence. See
[Failure boundaries](failure-boundaries.md) for the resulting crash windows.

## What a checkpoint contains

| Field | Purpose |
|---|---|
| History cursors | Inclusive Action Ledger and Cell boundaries, the public-message boundary used by branch projection, and an Auto Mode event cursor (zero for checkpoints taken before Auto Mode existed). |
| `workspace_tree_id` | SHA-256 identity of a Workspace CAS tree manifest. |
| `artifact_versions` | Version identities that should become logical Artifact heads. |
| `environment_pins` | Selected Python/R environment names for future workers. |
| `generation_refs` | Source generation identities and frozen bootstrap manifests. |
| Capability and permission state | The capability switches and permission rules that applied to the session. Only the session's own are ever put back, and only by a revert. |
| Recovery recipe | Hydration, safe Cell replay, required symbols, expected Artifact hashes, environment requirements, and namespace-coverage state. |
| Metadata | Reason, source boundary, revert projection, and other bounded control data. |
| Structured-state snapshot | A separately checksummed body for plans, review steps and annotations, review settings, and project memories. |

Checkpoint creation inserts the checkpoint row, captures its structured-state
snapshot, and advances the branch head in one SQLite transaction. A branch-head
compare-and-swap prevents two in-process writers from silently publishing
different successors to the same head.

The checkpoint deliberately excludes:

- live Python and R objects;
- open files, sockets, subprocesses, threads, and background jobs;
- provider connections and WebSocket delivery state;
- files excluded or skipped by Workspace CAS capture;
- arbitrary external service state;
- a complete dependency graph for code that was not observed by the finite
  provenance and static-analysis layers.

`generation_id` records which worker incarnation supplied a bootstrap manifest
or was recovered from. It is lifecycle evidence, not proof that the old
namespace survived.

## Workspace CAS

`WorkspaceCAS` stores immutable blobs and tree manifests by SHA-256. Capture
walks the session workspace without following symlinks and, by default, records
regular files up to 64 MiB each. It excludes `.git`, `.openai4s`, `.venv`,
`__pycache__`, `node_modules`, and secret-shaped files such as `.env`,
private-key/certificate containers, and common credential filenames. Skipped
entries and their reasons remain in the tree manifest. The hidden copies that
an upload keeps beside a file, and the folder of a remote job whose files are
still arriving, are left out without an entry.

Checkpoint capture holds the CAS in-process lifecycle lock from tree capture
through the SQLite checkpoint insert. CAS garbage collection takes the same
lock, so it cannot remove a newly written tree in that in-process publication
window. This is not a cross-process or database/filesystem transaction: a
database failure can leave unreferenced content-addressed blobs or a tree
manifest, and an unsupported second daemon is not coordinated by this lock.

Capture opens each file without following a final symlink and compares the
opened file with the entry it listed, so a file swapped for a link between the
listing and the read is skipped rather than captured with daemon privileges.

Restore first computes a three-way preview:

- **target** — the requested checkpoint tree;
- **baseline** — the tree the workspace is expected to match;
- **observed** — a fresh capture of the current workspace.

Managed files changed since the baseline become conflicts. New untracked files
are preserved. Files present in the baseline but intentionally absent from the
target are deleted only when they have not changed externally.

Each restored file is written to a new temporary file inside its folder,
flushed, and renamed over the name inside that folder; folders are opened below
the workspace without following links, and deletions use the same no-follow
folder handles. Replacement of one file is atomic. The tree as a whole is not
atomic: writes happen sequentially, then deletions. A process failure can
therefore leave a partially materialized tree.

## Checkpoint creation boundaries

Manual checkpoints capture current state. The Web runtime also attempts to
create source-bound checkpoints after exact public-message boundaries and after
durably logging agent/user Cells. Source identity makes this operation
idempotent: asking for the same root/source-kind/source-ID tuple returns the
existing checkpoint.

Automatic checkpointing is best-effort. Failure to capture a source-bound
checkpoint does not retroactively fail the already completed message or Cell.
Forking from that exact UI boundary then fails closed because no matching
checkpoint identity exists; OpenAI4S does not guess a nearby state. Forking
from just before a user message uses the message checkpoint's parent only when
the rows prove it is that boundary (same branch and workspace tree, same
action, Cell, and Auto Mode cursors, and a message cursor that stops at the
message); otherwise the fork is refused rather than including the message.

Leaving a branch takes an internal checkpoint of it after its work has stopped.
Opening a branch takes one when its folder or its listed files differ from what
its head recorded. `restore` and `retry` take one before Cells run again. Each is
taken only if something changed since the branch head, and a failure to take it
is recorded as a warning without stopping the operation.

The Workspace CAS capture precedes SQLite publication:

```mermaid
sequenceDiagram
    participant FS as Workspace CAS
    participant DB as SQLite
    participant UI as Client

    DB->>DB: read current branch and durable projections
    FS->>FS: capture blobs and tree manifest
    DB->>DB: insert checkpoint + structured state
    DB->>DB: compare-and-swap branch head
    DB->>DB: commit
    UI-->>UI: checkpoint event (transient)
```

Only the three SQLite mutations shown above share a transaction. The CAS tree
already exists before that transaction, and the UI event is delivered after
durable publication.

## Fork, revert, and activation

These operations reuse checkpoint data but have different publication rules.
A checkpoint, a revert, and the undo of a revert apply to the open branch. A
request that names another branch is refused with `409 branch_changed`.

### Fork

A fork materializes the source checkpoint tree into a new, isolated branch
workspace before it creates the branch row. A newly forked branch initially
points to its parent's immutable checkpoint and is inactive/view-only until
activation. Failure after materialization but before SQLite insertion can leave
an orphan branch workspace; it does not create an active branch.

Deleting a branch writes only a tombstone (`deleted_at`). The main line and the
currently selected branch cannot be deleted. The request is also refused while a
turn or Cell runs in the session, and while remote jobs that the branch submitted
may still be running, unless it says `leave_remote_jobs=1`. The deleted branch
leaves branch lists and can no longer be activated, but its checkpoints,
messages, Cells, Artifact versions, and workspace directory remain, because a
branch forked from it projects them as its own prefix.

### Revert and continue

Revert does not delete history or move a branch head backward. It appends new
records:

1. preview the target tree against the current checkpoint tree;
2. publish a durable session-wide revert barrier before any workspace change;
3. capture an **undo checkpoint** of the current state, advancing the head;
4. preview again to close the edit race;
5. apply the target workspace tree;
6. append a **revert checkpoint** containing the target cursors and state, with
   a history-projection descriptor telling readers where new physical rows
   resume; the same SQLite transaction marks any active Auto Mode run on the
   branch abandoned;
7. transactionally activate the revert checkpoint's SQLite projections,
   including the session's own capability switches and permission rules;
8. stop existing kernels and require namespace recovery before more live work.

The abandoned message, Action Ledger, and Cell rows remain physically present
for audit. Branch-aware readers show the target prefix followed by work written
after the new continuation boundary.

An Artifact version that was deleted after the target checkpoint stays deleted.
The revert leaves it out and names it in the result. An undo has no preview, so it
is checked against what the revert left, also after a switch between branches: a
file changed since the revert is a conflict, and no bytes move. A new file stays
in the folder but is no longer listed. Once a message, a Cell, or a manual
checkpoint has followed the revert, the undo is checked against that later
checkpoint instead.

The undo checkpoint is intentionally published before target bytes are
applied. If a stage fails before the revert checkpoint commits, the service
compensates the workspace back to the undo tree; the revert checkpoint is the
commit point, and a committed head is never compensated. The barrier stays set
until the operation is resolved. If the process dies mid-revert, the next write
to that session first reconciles the barrier from the branch head and the CAS
trees: an unfinished preparation is cancelled, and otherwise the head decides
whether to compensate to the undo state or finish the target. Anything it
cannot prove keeps a fail-closed `recovery_required` barrier, and session writes
are refused with HTTP 423 (view-only) until recovery resolves it.

### Branch activation

Activation runs under the session's exact FIFO lifecycle ticket. A session cannot
change its branch while a background Cell runs: the request is refused with
`409 trusted_capture_busy`.

```mermaid
flowchart TD
    A["Validate branch and immutable head"] --> B["Take the branch folder as it is; fill it from the head only if it is empty"]
    B --> C["Build target SessionState"]
    C --> D["Stop old background work and Python/R workers"]
    D --> E["Checkpoint the branch being left if it changed"]
    E --> F["SQLite transaction: select branch; set Artifact heads, env pin, structured state"]
    F --> G["Checkpoint the opened branch if it differs from its head"]
    G --> H["Swap in-memory session and rebuild provider history"]
    H --> I["Attempt verified namespace recovery"]
    I --> J{"Recovery result"}
    J -->|complete| K["Active"]
    J -->|incomplete| L["Partial or failed; branch remains selected"]
```

Preparation completes before the old workers are stopped. The files of a branch
are the ones in its own folder, including what was edited, uploaded, or brought
back from a remote job after its last checkpoint. Activation never writes over
them. Only an empty folder is filled from the head checkpoint, all of it or
nothing. The response counts the files that differ from the head.

SQLite activation validates every target record before its first mutation, then
selects the branch and sets Artifact heads, the Python environment pin, and
available structured state in one transaction. Artifact versions that were
registered in the branch's folder after its checkpoint become current as well.
Versions deleted since are left out and named in the response. The transaction
cannot include the workspace files or the subsequent in-memory swap.

The session's own Skill and specialist switches and its permission rules belong
to the session, not to a branch. Activation leaves them as they are; only a
revert puts back those of its checkpoint. Neither operation changes global or
project switches and rules.

The selected branch remains selected when namespace recovery is partial or
fails. This is intentional: the API must not report an old branch as active
after its workers and projections have been replaced. Callers must inspect the
returned `status` and namespace dimension; `current_branch_id` alone does not
mean that a usable kernel exists.

## Structured domain state

For current local checkpoints, `checkpoint_state_snapshots` stores canonical
JSON plus a SHA-256 digest for plans, review steps and annotations, review
settings, and project memories with their review state. Activation verifies and
restores this snapshot inside the same SQLite transaction as the other
checkpoint projections.

Project memories are shared by every session in the project, so a restore does
not write the whole memory snapshot back. It undoes only memory changes that
are provably this session's own since the snapshot. A memory that another
session or a person changed, moved to another scope, or deleted, and a memory
that is currently forgotten, is left as it is and counted as `left_as_is`.

A review that was still running when the checkpoint was taken comes back as one
without a result. A plan whose file was deleted comes back without the link to
it, and annotations on a deleted Artifact do not come back.

Compatibility is deliberately conservative:

- a historical checkpoint without a structured-state snapshot is reported as
  partial/unavailable for that dimension; current live structured state is
  preserved rather than falsely attributed to the old checkpoint;
- a revert clones the target's exact snapshot when it exists and does not
  manufacture one when the target predates this feature;
- imported snapshots are validated, identity-remapped, and quarantined before
  they can participate in a trusted runtime;
- the current branch-activation response also evaluates legacy metadata
  summaries for plans and memories. A checkpoint with an exact structured
  snapshot can therefore still receive a conservative `partial` activation
  status when those legacy summaries are present.

Treat `partial` as a real operator signal even when the underlying data is
available: inspect the per-dimension result rather than overriding it from a
single database row.

## Recovery recipe and replay policy

`server/recovery_recipe.py` derives a versioned recipe from durable Cell
records, not from a live namespace. Static analysis tracks variable reads,
writes, deletes, uncertain mutations, source hashes, and producer dependencies.
Workspace and Artifact hydration are separate steps and never justify replaying
side effects.

Cells that cannot have left anything in a variable of the session are omitted: a
background Cell, which ran in a kernel of its own; a Cell none of whose code ran;
and a Cell whose kernel was stopped, reset, or died with it, also by a restart of
OpenAI4S.

A namespace-affecting Cell is marked replay-safe only when all checks pass,
including:

- its recorded source hash matches its stored source;
- it completed successfully and its policy permits replay;
- required variable producers are resolvable;
- its language has a frozen bootstrap manifest;
- it uses only recognized safe Host calls;
- it has no detected direct filesystem, process, network, nondeterministic, or
  file-writing effect.

Unsafe or uncertain Cells remain in the recipe with `replay_policy: never` and
an explanation. Recovery skips them; it never converts “conditional” or
unknown code into permission to run.

Recovery also compares the workspace files that a Cell read with the checkpoint
taken when that Cell had finished. It does not replay the Cell when one of them
was changed, renamed, or deleted since, and it does not accept a replay that opens
other files than the first run did. No variable of that Cell's language is
restored then, nor any of a language that is recovered after it (Python comes
before R), because one could come back with a value that it never had. The result
names the files and the variables. This also applies after a data file was
corrected and the Cell that reads it was run again. On a new branch, a Cell that
takes the newest file or uses a full path can open other files although nothing
was changed, because each file there is a new copy.

Some inputs are not compared, so a value can still come back different: a file
outside the session's folder; one that a library opens without Python, as RDKit
and `sqlite3` do; one that another thread of the Cell opens; one over 64 MiB that
is not listed in the session; the names, sizes, or times of files that were not
opened; and values that a library drew at random without a seed. An object comes
back without a change that a Cell made only by a call, such as
`graph.add_edge("a", "b")`, because that Cell is not run again.

Namespace coverage has three values:

| Value | Meaning | Recovery consequence |
|---|---|---|
| `empty` | No durable Cell affected the language namespace. | A fresh bootstrapped namespace can be complete. |
| `verified` | Every namespace-affecting Cell in the recipe is replay-safe. | Candidate may publish after all other validation passes. |
| `unverified` | At least one namespace-affecting Cell in the recipe is manual, unsafe, failed, uncertain, or otherwise unreconstructable. | Validation records `namespace_unverified`; candidate is shut down and status is `partial`. |

This is a positive verification model. A recipe can still be conservative
because static analysis and dependency observation are finite. It must never
claim completeness from the mere presence of old generation rows.

## Build-first recovery pipeline

For each language manifest, recovery performs these phases and writes bounded,
redacted journal entries as separate SQLite commits:

1. **restore started** — freeze the recovery identity and source generation;
2. **build** — create an unpublished candidate worker;
3. **bootstrap** — verify interpreter/runtime expectations and load frozen
   sidecars/init hooks;
4. **hydrate** — verify the checkpoint tree and Artifact versions already
   materialized in the selected workspace;
5. **replay** — execute only explicitly safe, hash-matching Cells whose input
   files are as they were;
6. **validate** — check namespace coverage, required symbols, Artifact hashes,
   and environment requirements;
7. **publish** — adopt the candidate as the branch's live generation.

The environment requirements include the OpenAI4S version in which the Cells ran.
After an upgrade, a session keeps its messages, files, and Cells, but its earlier
variables are not restored. Run the Cells again to have them back.

If validation has any issue, the unpublished candidate is shut down, and the
partial result names every variable of the candidate's language, and of any
language recovered after it, as missing, also those that had come back in the
candidate. In an ordinary recovery attempt, the previously published worker
remains unchanged.
During branch activation the old branch's workers were already stopped before
SQLite publication, so a partial target recovery can correctly leave the newly
selected branch with no live worker.

Python and R candidates are recovered in manifest order. The session result is
`active` only if every expected language publishes; a later-language failure
after an earlier language succeeds is `partial`, not a fabricated all-or-nothing
kernel transaction.

The public recovery actions are:

- `restore` — attempt the selected checkpoint recipe;
- `retry` — repeat a restorable partial/failed attempt under a new recovery ID;
- `restart_fresh` — after explicit confirmation, publish an intentionally
  empty fresh namespace rather than claiming restoration. It is disabled while
  an unresolved revert barrier requires an explicit restore or reconciliation.

All actions are disabled while the session's newest recovery attempt is still
running. The bounded recovery journal is shown with the recovery state rather
than offered as an action, and a session waiting for recovery stays view-only
until someone recovers it. Imported/quarantined sessions allow only an
explicitly confirmed fresh restart to establish a trusted runtime.

## Restart reconciliation

On daemon startup, kernel generations left in a live state (`starting`,
`bootstrapping`, `active`, `busy`, or `recovering`) by an older daemon instance
are marked `abandoned`, and incomplete execution attempts are closed as
abandoned. A Cell the old daemon was still running is logged `interrupted` at
the revision it reserved. Plans left executing are paused, Auto Mode runs left
in a non-terminal phase are sealed with a terminal outcome (`review_unavailable`
or `daemon_restart`) so nothing already committed runs again, and a recovery attempt whose newest journal event
is a running phase ends as `failed` with reason `daemon_restart`, so retry and
a fresh restart are offered. Workers that may still be running are recorded,
not stopped or adopted. OpenAI4S never attaches to an unknown surviving process
or infers that its memory is valid. A later usable namespace must come from
verified recovery or an explicitly fresh restart.

The owning modules are `openai4s/storage/snapshots.py`,
`openai4s/storage/checkpoint_state.py`, `openai4s/storage/activation.py`,
`openai4s/server/session_branching.py`, `openai4s/server/recovery_recipe.py`,
`openai4s/kernel/recovery.py`, and `openai4s/server/recovery_runtime.py`.
