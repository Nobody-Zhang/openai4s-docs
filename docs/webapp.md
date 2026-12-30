---
title: Web workbench
description: Implemented browser workbench behavior and its explicit runtime limits.
outline: deep
status: current
audience: [contributors, operators, users]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# The web app

> Verified against repository revision `b8ae8e966` on 2026-12-29.

`openai4s serve` starts a pure-stdlib scientific workbench at
`http://127.0.0.1:8760/`: `http.server`, a hand-rolled WebSocket, and the
committed Vite workbench in `openai4s/server/webui/dist/`, which installed
wheels ship as package data. Its source lives in `frontend/` (Preact,
`@preact/signals`, TypeScript); `npm run build` writes `dist/`, and the built
tree is committed with the source. `OPENAI4S_WEBUI=legacy` serves the frozen
`webui/index.html` + `app.js` instead. The daemon requires its access token on
every bind; `openai4s url` prints a sign-in link.

## Available now

- **Projects and sessions** — folder/date grouping, deep links, session search,
  command palette, rename/delete, and background turns that survive a closed
  tab. While remote jobs may still run in a session, a branch, or a project, the
  page asks a second time before it deletes it and says how to stop them: a
  deletion does not stop a remote job.
- **Local project folders** — a project can be bound to an existing directory
  (New project / Project settings → "Project folder" → "Browse folders"), and **Project
  files** browses it and previews text files. The agent can list, search, and
  read the folder and import individual data files into its session workspace;
  the folder tools are read-only. Binding does not upload or preload the
  folder. This works on a local, single-user daemon only; folders must lie in
  the home directory, the temporary directory, a mounted volume, or a root
  listed in `OPENAI4S_PROJECT_ROOTS` (see [Configuration](configuration.md)).
- **Live turns** — prose, semantic steps, permission pauses, plans, Cell output,
  and artifacts stream over WebSocket. Reopening an in-flight session replays
  the bounded current-turn buffer from its last sequence number; completed
  history, or a replay gap, reloads over REST.
- **Versioned artifacts** — file writes create append-oriented version records,
  and the server attempts to bind each one to an immutable snapshot. A version
  is restore-grade immutable only when that copy/binding succeeded. Versions
  carry provenance, environment snapshots, lineage, annotations, priority,
  edit, rename, restore, and artifact/project ZIP download. Current viewers cover
  images, CSV/TSV tables, Markdown/text, HTML/PDF previews, and 3D molecular
  structures through vendored 3Dmol. Restore verifies a trusted immutable
  snapshot and appends a fresh version plus source→restored lineage; it never
  moves the Artifact head back onto an old row. While a turn, a Cell, or a
  background job holds the session's files, the server refuses a save; the
  editor says so and keeps the draft open, and you can save it again afterwards.
  Completion links name the exact version the turn produced
  (`/api/v1/artifacts/versions/{version_id}`); that route serves only verified
  snapshot bytes, so a version without a snapshot reads as unavailable instead
  of showing the live file.
- **Interactive HTML previews on loopback** — the workbench requests a signed,
  expiring grant and runs a report on the other loopback hostname at the
  daemon's port. Unsupported deployments and refused grants fall back to the
  static, script-free preview. Grants are temporary bearer URLs; see
  [Security](security.md).
- **Read-only Notebook by default** — stable Cell IDs project Python/R source,
  stdout/stderr, errors, figures, files, and retry revisions. Failed older
  revisions remain collapsed and read-only; a running Cell is updated in place.
  While the model writes a Python/R fence, one transient draft block is updated
  in place and is replaced by the immutable Cell only when execution starts.
- **Manual cells (REPL), opt-in** — Settings → General → Notebook manual cells
  (off by default; admin-only in team mode; `OPENAI4S_NOTEBOOK_REPL=1` forces
  it on) enables multiline Python/R input. Shift+Enter appends a new Cell; it
  never edits an executed Cell. User Cells and Agent turns share the same
  per-session FIFO execution coordinator.
- **Exact ownership and cancellation** — runtime events expose the active
  execution owner and queue positions. Cancel/interrupt requests send the exact
  `execution_id` plus `owner.kind` and `owner.id`. The Notebook Stop control
  selects only an active or queued `user_repl` ticket and fails closed when none
  exists, so it does not fall back to interrupting the Agent. Composer/session
  cancel targets the currently displayed exact owner.
- **Action Timeline workbench surface** — the right dock has safe cards for
  native tools (including delegation calls), Python/R Cells, domain mutations,
  and finalization, plus a Recovery card with restore/retry/fresh-restart action
  availability and a Branch panel with checkpoint fork/activate/revert/undo
  controls. Branch activation is an explicit FIFO lifecycle mutation: it stops
  the old runtime, keeps the branch it leaves in an internal checkpoint,
  atomically publishes the selected checkpoint side-state, and reports `Active`,
  `Partial`, or `Failed` recovery instead of pretending that arbitrary memory
  survived. The files of a branch are what is in its folder, so coming back
  finds them as they were left. Context, child-agent, and Sandbox containers remain separate. Permission
  waits still use their existing interactive prompt rather than a persisted
  Timeline card. The frontend starts
  from the latest 500 actions, can explicitly load earlier 500-action pages,
  keeps at most 2,000 actions while retaining the latest state, and never renders
  raw arguments or provider wire state. Canonical token usage is shown; cost is
  shown only when the deployment supplied explicit price metadata when the
  action was recorded, otherwise it remains unknown.
- **Portable Session packages** — a session menu export produces one
  deterministic, versioned ZIP with hashes for the ledger, Notebook, branches,
  workspace CAS, Artifact versions, environment/bootstrap references, lineage,
  plans/review/memory, and non-secret policy state. Import validates the ZIP as
  untrusted input, remaps identities into a new project/root, downgrades
  permissions/capabilities, and always opens `Ended · view only` in a durable
  quarantine. Conversation, Notebook and files remain readable, while every
  live mutation returns 423 until the user explicitly confirms `Restart fresh`;
  package code, hooks and Kernel generations are never replayed. Each export
  also carries optional `runtime/*.json` diagnostics, which
  `openai4s inspect-package` prints without a daemon.
- **Customize and research UX** — model profiles (with a per-session model
  selector in the composer), Skills/Specialists, connectors (catalog,
  enable/disable, probe, and a launch-configuration editor that keeps secrets),
  compute, network, memory, permission rules, plan/explore modes, voice
  dictation, uploads/paste/drag-drop, annotations, and bilingual 中文/EN.
- **Read-only Auto Mode status** — the composer's session options menu shows
  Auto Mode availability, the saved selection, and the actual run on the active
  branch, plus an Audit view. It only reads the Auto Mode routes and offers no
  editor; a saved `autonomous` selection never reads as running or Verified.
- **Web sharing (off by default)** — the session menu can publish a read-only
  snapshot through a relay you run, without binding a public port. The
  recipient can view it, download a portable bundle, and import it into their
  own install, where it opens quarantined like any imported package.

## Notebook lifecycle and truthfulness

Python and R are lazy, independent persistent slots. A metadata-only or
tool-only turn does not start either kernel. The Notebook shows generation,
branch/revision placeholders, owner/queue, and states such as
`Live / Busy / Ended · view only / Restoring / Partial / Failed` when the
corresponding projections are available.

Stopping/restarting a kernel preserves messages, Cell history, workspace files,
and Artifact versions, but not arbitrary in-memory objects. Stopping it, in the
Notebook or in the Compute panel, also cancels the messages and Cells waiting in
the session's queue; they do not run after a new start. The question before it
says so, and the message after it says how many were cancelled.

A daemon restart must not be described as namespace recovery unless the verified
recovery pipeline actually rebuilds and validates that state. Variables come
back only by running recorded Cells again. When one of those Cells read a file
that was changed, renamed, or deleted since, or would open other files now, the
variables of its language do not come back; the page names the variables and the
files.

A background Cell (`host.exec_background`) is listed in the Notebook of the
branch on which it ran, and of each branch made from that one later.

## Session-domain feature status

The Gateway now exposes the session-domain read/write adapters, while several
product affordances remain intentionally partial:

| Feature | Status |
|---|---|
| Action Ledger and safe Timeline projection | Backend, redacted max-500 latest/older/newer REST windows, UI cards, and an explicit “load earlier actions” control are implemented. Completed recent history reloads from REST; there is no separate durable per-action WS backlog. |
| Durable approval after daemon restart | Pending cards reload directly from SQLite without starting a kernel/runtime. A live decision resumes its exact blocked call; a post-restart approval never replays stored arguments, records the old action as unexecuted, and exposes an explicit “Continue and replan” control. Restart-only `once` grants are exact and expire after 15 minutes. |
| Checkpoint / branch / revert preview | Content-addressed snapshots and public checkpoint/fork/activate/preview/apply/undo routes are implemented. Durable Cells and user messages best-effort capture exact cursor checkpoints; only records with a proven mapping advertise Fork, while old history returns 409. The UI exposes Cell Fork and, on a stored user message that carries an exact cursor checkpoint, a branch-from-this-question control. That control asks for confirmation, then opens the new branch and puts the question back into the composer; a branch made from a Cell is created without being opened. Internal checkpoints stay collapsed. Activation first keeps the branch it leaves in one of them, and takes the files of the opened branch as they are in its folder. It restores Artifact heads, environment and the checkpoint's plan/review snapshot, undoes only this session's own changes to the project's shared memories since the checkpoint, then rebuilds a branch-bound runtime. The session's own permission rules and its own Skill and specialist switches stay as they are; a revert restores the checkpoint's. A file deleted since the checkpoint is named in the answer. Legacy checkpoints without that sidecar report `Partial` and preserve live structured state. Revert/Undo project provider history, chat and Notebook from the same append-only cursors. |
| Recovery Journal and verified recovery pipeline | Status/actions and `restore`/`retry`/`restart_fresh` mutations are implemented for the active branch. Candidate workers publish only after bootstrap, CAS/Artifact validation, replay-safety and state validation. Bootstrap v2 captures the actual worker's complete package set, locale, interpreter prefix and SDK/provenance/Host protocol versions. Skill-load diagnostics never leak into ordinary Cell output, but because they share the untrusted Cell interpreter they cannot authorize durable sidecar replay; observing one marks that generation unrecoverable. Arbitrary historical namespaces without a verified recipe still end Partial. |
| Python/R `.ipynb` export | Deterministic language export/ZIP routes are implemented. The Notebook header and the provenance execution view download a cleaned Notebook, or a ZIP of two when the session has both Python and R Cells. Their menu also offers the raw execution log as a ZIP or as separate Python and R `.ipynb` files, the Markdown form, and the executed sources. In both `.ipynb` forms each Cell that ran lists the exact version of each file it left behind. |
| Standalone Jupyter adapter | Optional `openai4s-python` / `openai4s-r` KernelSpecs and a lazy `ipykernel` wire bridge are available outside the daemon. They use independent namespaces and do not attach to Web-session Host RPC, artifacts, ledger, queue, or recovery. |
| Scientific renderer registry | Safe catalog and version-bound descriptor routes are implemented and drive dedicated 2D chemistry, genome, sequence/MSA, and LaTeX UI components. Descriptors stay bound to immutable Artifact versions and provenance. |
| Variable Inspector | Manual Python/R namespace refresh is implemented through a dedicated idle-only protocol request. It never starts a worker, never runs a Cell, avoids custom repr/active bindings/promises, and fails closed while Busy/Restoring/Ended. Fingerprints are bounded samples, not namespace snapshots. |
| Local model discovery | Settings → Models scans a fixed literal-loopback catalogue with proxies and redirects disabled. Results are suggestions only; a user must explicitly add a profile. Unknown local model capabilities stay conservative until explicitly configured. |
| Context composition / security panels | Safe session-specific REST projections and frontend containers are implemented. Sandbox status aggregates the Python/R workers that actually started and takes the weaker claim when they differ; it remains `not_started` only until neither language has run a self-test. |
| Delegation durability and policy | A session-wide persisted tree owns the spawn budget, child progress/results, cancellation propagation, and turn-boundary steering inbox. Child model/steps/permission/capability restrictions are enforced at both native-tool catalog and Host RPC boundaries and may not widen their parent's ceiling. Daemon restart preserves the tree but truthfully marks unfinished children `stopped: daemon_restart`; it does not claim process continuation. |
| Session export/import | Deterministic hashed packages and the dashboard/session-menu UI are implemented. Packages preserve branch-owned conversation, complete canonical provider groups, Revert projection metadata, Notebook/Artifact/lineage state, evidence-review history and checkpoint plan/review/memory snapshots. The text of memories from outside the session's project is left out unless the session menu's "Export session package with all memories" asks for it. Import rejects traversal, duplicate/symlink entries, tampering, compression/size/secret violations, never overwrites an existing session, never starts a Kernel, and remains durably quarantined until a confirmed fresh restart. |

The frontend deliberately treats absent routes as unavailable: controls are
disabled or show an empty state rather than mutating history or pretending a
backend action succeeded.

## Example session (on demand)

When the session list is empty, the dashboard offers **Run the example
analysis**, which posts `{"confirm": true}` to `POST /api/v1/example/session`.
A fresh boot seeds nothing unless `OPENAI4S_SEED_DEMO=1` is set, and either
path seeds at most once. The example is a NIF3/DUF34 protein-family analysis
that calls the real UniProt and RCSB PDB APIs plus a bundled MCP connector,
running six deterministic Notebook Cells without an LLM key:

1. UniProt sequence retrieval.
2. A bundled MCP connector call.
3. A Kyte-Doolittle hydropathy plot.
4. `family_biochemistry.csv`.
5. An RCSB search and `nif3_structure.pdb` download.
6. `nif3_report.md`.

Network-unavailable steps are skipped and reported; demo data is never
fabricated.
