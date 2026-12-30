---
title: Artifacts and provenance
description: Artifact versioning, workspace capture order, immutable snapshots, and the deliberately best-effort Python provenance layer.
status: current
audience:
  - contributors
  - operators
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Artifacts and provenance

An OpenAI4S Artifact is a logical deliverable, not merely a file path. One
`artifact_id` owns a sequence of version rows; `latest_version_id` selects the
current head. A version records a filename, content type, size, checksum, live
path, optional immutable `snapshot_path`, producing Cell, environment snapshot,
and lineage edges.

The implementation provides strong identities and checksums, but workspace
capture and object-level provenance are best-effort. A missing Artifact or
lineage edge is not proof that no file write or dependency occurred.

## Logical object, live file, and frozen bytes

Three representations can coexist:

| Representation | Purpose | Mutability |
|---|---|---|
| `artifacts` row | Logical name, ownership, priority, and current head. | The head and display metadata change. |
| `artifact_versions` row | Version identity, checksum/size, producer, and storage metadata. | Content identity is not replaced, but snapshot binding can be backfilled, and a rename rewrites stored filenames and every live `path` that named the moved file. |
| Workspace `path` | The file that code and users currently edit. | Mutable and may be overwritten outside OpenAI4S. |
| `snapshot_path` | Frozen bytes for one version under trusted Artifact storage. | Treated as immutable; restore verifies root, size, and SHA-256 before use. |

A recorded version without `snapshot_path` is not equivalent to an immutable
snapshot: its `path` can still point at the mutable workspace. `protect_latest()`
tries to backfill such a head before a later Cell or native file tool can
overwrite it. This is a repair aid, not a substitute for checking
`snapshot_path` when restore-grade immutability is required.

The current head is the one of the open branch. Activating another branch sets
every head to the version that this branch has, or to none. A file that arrives
for a branch that is not open, such as the result of a remote job, gets a version
at once, which becomes current when that branch is opened.

Artifact restore never rewinds `latest_version_id` to an old row, and it
refuses to "restore" the current head. It verifies the historical snapshot
(trusted root, size, and SHA-256), then publishes those bytes through the same
journaled writer that Web uploads and text edits use: the new snapshot and the
live file are written inside the repository savepoint, a compare-and-swap on
the expected head appends a fresh version with a lineage edge from the
historical source version, and only then does the new head become visible. A
handled failure leaves the previous live bytes and head unchanged. After a
crash, the next Artifact manager start reads the durable upload journal. It
finishes a publish whose version was committed and whose bytes are still there,
and takes any other back. A file that another program has put there or written
to meanwhile is kept.

Each version is also classified by filename as a `deliverable`, a `process`
file (scripts, logs, copies of inputs, and top-level scratch folders), or
`internal` platform bookkeeping. The classification decides how the Files view
groups and counts a version; it does not change the stored record.

## Automatic workspace capture

The Web Cell transaction in `server/cell_run.py` and `server/artifacts.py`
uses this order:

```mermaid
sequenceDiagram
    participant DB as SQLite
    participant FS as Workspace / snapshots
    participant K as Kernel
    participant WS as WebSocket

    DB->>DB: allocate execution attempt and Cell identity
    WS-->>WS: notebook_cell_start (transient)
    FS->>FS: record pre-run file fingerprints
    FS->>FS: protect latest unsnapshotted Artifact heads
    K->>K: execute Cell
    FS->>FS: optional Matplotlib figure-save probe
    FS->>FS: record post-run file fingerprints
    DB->>DB: capture/deduplicate environment metadata
    DB->>DB: register each changed file/version with environment ID
    FS->>FS: copy each registered version snapshot
    DB->>DB: bind each snapshot path
    DB->>DB: append execution_log and finish attempt
    WS-->>WS: notebook_cell_finished (transient)
```

The diagram shows ordering, not one transaction. In particular, by default
automatic capture registers a version before `write_version_snapshot()` copies
and binds its snapshot. A crash or copy error in that window can leave a
version with only a mutable live path. Snapshot copying is best-effort and
catches filesystem errors; the next `protect_latest()` may repair the gap if
the live bytes still match and have not been replaced. Two paths freeze the
bytes first instead: a file for which a Host call issued an exact Artifact
receipt, and every captured file when the default-off
`OPENAI4S_STAGE1_TRUSTED_DELIVERY=1` flag is set. There the bytes are copied to
a verified snapshot before the SQLite record, and a file that changes during
the copy leaves no snapshot and no row.

The pre/post scan records, for each regular file under the workspace, its
device, inode, size, mtime, and kernel-owned ctime, so restoring an mtime with
`os.utime` does not hide a rewrite. On WSL and on overlayfs mounts, where the
ctime can lag or be preserved, files up to 8 MiB also carry a SHA-256 digest;
`OPENAI4S_ARTIFACT_CONTENT_FINGERPRINT=1` or `=0` forces or disables digests.
The scan excludes hidden paths, dependency trees such as `node_modules`,
`site-packages` and `venv`, bytecode, package metadata directories, and nested
Git repositories. A path is captured when it is new or its fingerprint
differs. Files that a refresh or a cancel brings back from a remote job are
registered by that operation; a Cell that is running at the time does not
register them again unless it wrote to them.

This has explicit limitations:

- an overwrite that leaves device, inode, size, mtime, and ctime identical is
  invisible; that can happen on filesystems whose ctime is not kernel-owned
  (for example FAT or exFAT on macOS) unless digests are forced, and files over
  8 MiB are never hashed;
- a deletion is not versioned, because the post-run scan iterates files that
  still exist; deleting a session Artifact's file only makes the Files list
  re-read which files remain;
- a rename appears as a new path while disappearance of the old path is not a
  deletion event;
- writes outside the session workspace are not found by this scan;
- a worker or capture failure can leave real workspace bytes without an
  Artifact row;
- a native Tool declaring `writes_files=True` is scanned in a `finally` block,
  but capture failure is logged and does not replace that Tool's result;
- environment and remote-compute provenance is attached only when a changed
  file is captured, and its collection is itself best-effort.

The Matplotlib probe runs only for Python Cells. R output is captured by the
same file-diff path but never by a Python figure probe.

## Write-path ordering

Different entry points deliberately have different staging order. Review the
relevant path before changing recovery claims.

| Entry point | Current ordering | Failure implication |
|---|---|---|
| Cell or `writes_files=True` native Tool | pre-scan → protect old heads → execute → post-scan → SQLite version → snapshot copy/bind | A committed version may temporarily or permanently lack a snapshot. Capture failure does not undo the original file write. |
| Python provenance writer | writer closes/saves → `prov_record` registers a provisional version and lineage → end-of-Cell capture can finalize the same matching version with snapshot/environment data | Provenance can exist before normal capture, but failures are swallowed and the final capture can still be absent. |
| `host.save_artifact()` | read source → copy snapshot → register/finalize version with snapshot path → later Cell capture reuses it when identity, checksum, Cell, and path match | The snapshot is removed if registration fails; cleanup is still filesystem best-effort. |
| Web upload | refuse scope and name conflicts → stage bytes durably beside the target → inside the repository savepoint, write a journal, then publish the snapshot and live file → new head becomes visible on commit | A handled failure leaves the previous live bytes, head, checksum, and version count unchanged. After a crash, the next manager start uses the journal to finish the upload or to take it back, as described above. |
| Web text edit | compare the expected head (409 `artifact_version_conflict` on mismatch) → return the existing version when the text is unchanged → otherwise publish through the Web upload transaction above | Same as Web upload. |
| Artifact restore | refuse the current head → verify the historical snapshot → refuse a live file with unversioned changes → publish through the Web upload transaction → compare-and-swap on the expected head appends a fresh version and its lineage edge | Same as Web upload; the historical row is never made current again. |
| `host.materialise_artifact()` | verify the source version's snapshot (same project only) → publish a copy through the Web upload transaction → new Artifact version in this session with a lineage edge to the source | Another session's file is never read in place, so deleting or reverting the source session does not break this session's lineage. |

## Rename and edit semantics

The Web rename operation keeps the file in its folder: a name that points to
another folder is refused, and a name typed without an extension keeps the old
one. A name that another Artifact or another workspace file already uses is
refused with 409 `artifact_exists`. The live file is moved through the pinned,
no-follow parent directory, and the logical Artifact, every version's
`filename`, and every version `path` that named the old file are updated in one
SQLite transaction; if that update fails, the file is moved back. Snapshots are
untouched and no version is appended. When the live file is already gone, the
rename changes metadata only and reports `moved: false`, so the stored paths of
older versions can then differ from the current name. Operators should inspect
both metadata and paths before reconciling such an Artifact.

All branches of a session share its Artifacts, so a rename or a deletion applies
to each of them. While a turn, a Cell, or a background job runs in the session,
an upload, edit, restore, rename, or deletion is refused with 409
`trusted_capture_busy` and writes nothing.

Web editing is restricted to recognized text extensions or text/JSON/CSV/XML/
JavaScript-like media types; images, gzip streams, Office Open XML containers,
and known binary formats are rejected. A changed text is published through the
journaled upload transaction described above. Direct workspace edits bypass
this API and are visible only if a later capture detects their fingerprint
change.

## What object-level provenance actually observes

`openai4s/kernel/provenance.py` runs inside the Python worker. It monkeypatches
a finite set of APIs when their optional libraries are importable:

- built-in `open()` reads and writes;
- `json.loads()`;
- pandas CSV, Parquet, JSON, pickle, and Excel readers;
- pandas `DataFrame`/`Series` slicing, `groupby`, and selected `to_*` writers;
- NumPy `load()` and `save()`;
- Matplotlib `Figure.savefig()`.

On a supported read, the worker resolves the physical path to the latest known
Artifact version and attaches that `version_id` to the returned object. Selected
operations preserve the tag. On a supported write, the worker reports the tags
still present on the exact object or string being written. The Host then
registers the output and inserts `input_version_id → output_version_id` edges in
the same SQLite transaction as that version record.

The mechanism is not general Python taint tracking:

- it is installed only in the Python worker; R has no equivalent object tagger;
- arbitrary libraries, serializers, constructors, copies, joins, reductions,
  scalar arithmetic, container indexing, and user-defined transformations can
  drop tags;
- `json.loads()` tags the returned root object, but generic traversal of all
  descendant values is not instrumented;
- built-in file writes see only tags on the strings/bytes passed to `write()` or
  `writelines()`;
- pandas tag propagation covers `__getitem__`, `groupby`, and a few grouped
  aggregations (`agg`, `aggregate`, `count`, `size`, `sum`, `mean`, `min`,
  `max`), not every pandas operation;
- path resolution and Host recording failures are intentionally swallowed so
  provenance cannot break scientific code;
- `OPENAI4S_PROVENANCE_OFF=1` disables the instrumentation;
- object tags and the read list below are separate mechanisms; neither is a
  complete list of a Cell's data dependencies.

Separately, each Cell's execution record carries a bounded `files_read` list of
workspace paths. The Python worker collects it with a CPython audit hook on
`open` events whose call chain starts in the Cell's own synchronous code; the R
worker traces `readLines`, `readRDS`, `load`, `scan`, the `read.table` family,
and `data.table::fread` when that package is already loaded. Each list keeps at
most 256 paths, and reads from background threads, subprocesses, other readers,
and files outside the workspace are not recorded. After capture, an observed
read becomes an `input_version_id → output_version_id` edge only when its file
is unchanged since the Cell started, was read under its own name, hashes within
8 MiB per file and 32 MiB per Cell, and matches a version of a session
Artifact; every other read stays recorded and unlinked.

Consequently, a lineage edge is positive evidence that a supported path
observed a tag or a verified read. The absence of an edge means “not observed,” not “independent.”
Do not use this graph alone for regulatory reproducibility, security
non-interference, or a complete bill of data dependencies.

## Lineage and environment records

For every captured output version, OpenAI4S can also associate:

- `producing_cell_id`, linking to immutable Cell source and result;
- the actor `frame_id` and root session scope;
- an `env_snapshot_id` containing the local runtime/package snapshot and, after
  `host.fold` or `host.score_mutations`, the machine and engine that computed the
  result;
- explicit input-version edges observed by provenance;
- a restore edge when a historical version becomes a new head.

Environment snapshots are content-addressed and deduplicated. The address
includes the kernel generation, so a kernel restarted into an unchanged
environment gets its own row; rows written before generations were part of the
address carry `generation_confidence` `legacy_unverified`. Snapshots describe
the environment observed for the producing capture; they do not reproduce a
container or prove every dynamically loaded library was represented.

A foreground Cell, background Cells, and sub-agents can change one workspace at
once, and a file diff does not tell whose work a change is. A file therefore
names the machine that one run used only if that run is known to have written it
and no other did, or if it changed during a foreground Cell that nothing else ran
beside. A run is known to have written what its Cell opened itself or wrote
through `host`, not what a thread, a compiled library, or another program wrote.
The files of a background Cell that a sub-agent started name no machine.

Both `.ipynb` exports list, under each Cell that ran, the version that it left of
each file (`metadata.openai4s.output_versions`); an empty list means that no
version is confirmed. **Provenance → Code** can turn the Cells that a version
depends on into a standalone reproduction script. The script takes a variable
only from Cells of the same branch that had run before in the same kernel. A
background Cell counts only for the files that it wrote.

## Contributor and operator rules

- Preserve the separation between logical Artifact identity, mutable live path,
  and verified snapshot bytes.
- Never advertise a version as restoreable merely because its live `path`
  exists; require a trusted, checksum-valid `snapshot_path`.
- If adding a writer integration, document exactly where tags are read, where
  they can be lost, and whether its file write precedes or follows persistence.
- Keep Artifact version insertion and lineage-edge insertion in one SQLite
  transaction.
- Do not make provenance exceptions fail user computation.
- Test same-name versioning, snapshot failure, workspace drift, expected-head
  races, interrupted publishes and journal recovery, rename collisions and a
  missing live file, and capture finalization of provisional provenance
  versions.

The owning modules are `openai4s/server/artifacts.py`,
`openai4s/storage/artifacts.py`, `openai4s/artifact_restore.py`,
`openai4s/artifact_paths.py`, `openai4s/kernel/provenance.py`,
`openai4s/server/notebook_lineage.py`, and `openai4s/host/data.py`.
