---
title: Data, backup, and restore
description: OpenAI4S data-directory contents, consistent backup procedure, restore validation, and portability boundaries.
canonical: true
last_verified: 2026-12-07
verification: code-and-tests
status: current
audience: [operators, contributors]
verified_commit: d12ab264e
owner: OpenAI4S maintainers
---

# Data, backup, and restore

An OpenAI4S instance is more than its SQLite database. Durable state is split between `openai4s.db` and files under `OPENAI4S_DATA_DIR`. A recoverable backup must preserve the **entire directory at one stopped point in time**.

The default directory is `~/.openai4s`; a supervised installation should set an explicit path such as `/var/lib/openai4s`, and every CLI command also accepts `--data-dir`. Only one daemon may own that directory at a time.

## Data classification

Treat the whole directory as confidential research data. Depending on use it can contain:

| Location | Contents |
|---|---|
| `openai4s.db` (with any `-journal`, `-wal`, or `-shm` file) | Sessions, messages, Action Ledger, Cell records, settings and saved model profiles, connector configuration, permission state, Artifact metadata, plans, reviews, memories, checkpoints, branches, recovery records, and credential references (or the credentials themselves when `OPENAI4S_SECRET_STORE=plaintext`) |
| `openai4s.db.pre-upgrade.bak` and `openai4s.db.v<N>.bak` | The database as it was before the most recent successful upgrade, kept from 1.0.3 on, and the copy a failed upgrade leaves behind |
| `access-token` | The daemon's access token, mode `0600`; it survives restarts, and deleting it before a start rotates it |
| `agent-workspaces/`, `cluster-workspaces/`, `connector-workspaces/`, and `delegation-scratch/` | Live working files for sessions and branches, cluster sessions, connectors, and delegated sub-agents |
| `artifact-versions/` and `artifacts/` | Immutable Artifact versions, and `save_artifact` copies |
| `workspace-cas/` | Content-addressed workspace blobs and trees referenced by checkpoints, fork, and revert |
| `uploads/` | Uploaded files not yet confined to a session workspace |
| `user-skills/`, `project-skills/`, and `dynamic-tools/` | User-authored executable recipes, project-scoped Skills, and session/project/global dynamic tool state |
| `session-imports/` | Validated files from imported portable Session packages |
| `compaction-history/`, `tool-results/`, `logs/`, and `orchestration-logs/` | Archived context slices, spilled tool output, the event log `logs/events.log`, supervisor output, and orchestration logs |
| `compute-jobs/`, `hpc/`, and `hpc-stage/` | Command-created local working files and staged or harvested remote-compute output, when used; local job metadata/output buffers themselves are process-memory state |
| `environments/`, `env-provision/`, `micromamba/`, and `bin/` | Managed Python/R kernel environment generations, the provisioning job's state and log, and the package manager; rebuildable from the environment specifications, except for packages installed into them later |
| `cache/` | Regenerable caches; the only category that Settings → Storage can clear |
| `shares/` | Read-only share snapshots, when sharing is used |
| `mhs-lab/` and `openmhs/` | The simulated lab's settings, installed devices, per-device evidence chains and e-stop latches, and LIMS, and an OpenMHS checkout fetched by `openai4s lab setup` |
| `remote_compute.json`, `cluster.toml`, and `install-id` | Registered SSH hosts and remote capability metadata (not SSH private keys), batch-scheduler profiles, and the install identity that tags remote BYOC sandboxes |
| `openai4s_tape.json` | Optional replay material when recording is enabled |
| `openai4s.pid` and `daemon.json` | Ephemeral process metadata; harmless in an archive but stale after restore |

Credentials normally go through a secret broker: the system keychain or Secret Service, or variables injected into the daemon's environment. SQLite holds them in the clear only when `OPENAI4S_SECRET_STORE=plaintext` is selected, or in a database from before credentials moved behind the broker, such as an older backup; the pre-upgrade copy holds whatever the database held before the upgrade. Logs, messages, source Cells, tool output, files, and exports can also contain secrets or regulated research data even when dedicated credential fields are redacted. Apply retention, encryption, and access controls to the complete backup.

## State outside the data directory

A whole-directory backup still does not capture every dependency:

- the deployed code revision and release-specific virtual environment;
- a checkout-local `.env` or a supervisor environment file;
- operating-system keychains, environment-injected credentials, and the in-memory `host.credentials` vault;
- `~/.ssh/config`, SSH private keys, and ssh-agent state;
- conda environments created with `openai4s setup --in-place`, and external R/Python installations;
- linked local project folders, including the `.openai4s/` history archive written inside each one;
- an OpenMHS checkout used from the source tree's submodule or through `OPENAI4S_OPENMHS`;
- provider/cloud credentials, Docker images and containers;
- files intentionally left on remote compute hosts, and the share relay with its tokens file;
- the service user's default compute installation identity when it was not explicitly configured under the managed deployment.

Record the source revision, Python/R versions, selected environments, relevant non-secret configuration, and external service dependencies beside each backup. Store credentials in a separate secret-management system and test their reattachment rather than embedding plaintext in a backup manifest.

## File permissions

Set a private umask before first boot and keep the directory owned by the service account:

```bash
umask 077
chmod 0700 "$OPENAI4S_DATA_DIR"
chmod -R go-rwx "$OPENAI4S_DATA_DIR"
```

At startup the daemon sets the data directory and its `logs/`, `artifacts/`, `tool-results/`, and `compaction-history/` subdirectories to `0700`, and the database with its sidecar files, the access token, and the pre-upgrade copy to `0600`. Other files are created with the process umask, and the application does not retroactively normalize every existing file. Recheck permissions after restore, manual file copies, and package/tool imports. Do not make the data directory the static web server's document root.

## Consistent instance backup

Stopping the daemon is the reference procedure. It closes kernels, the shared SQLite connection, and active HTTP threads, and prevents the database from drifting away from workspaces, Artifact snapshots, and the workspace CAS while files are copied.

1. Prevent new work and wait for or explicitly cancel active local/remote tasks.
2. Stop the daemon cleanly using the process supervisor or `openai4s stop` with the service's environment.
3. Confirm that the process is gone. Do not trust a stale pidfile alone.
4. Copy the complete data directory, including any `openai4s.db-wal` or `openai4s.db-journal` file, with a tool that preserves modes, ownership, timestamps, symlinks, and file names.
5. Hash and encrypt the resulting archive, then restart only after the snapshot has completed.

Representative Linux commands are:

```bash
sudo systemctl stop openai4s
if sudo systemctl is-active --quiet openai4s; then
  echo "OpenAI4S is still active; refusing to copy live state" >&2
  exit 1
fi

sudo install -d -m 0700 /var/backups/openai4s
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
sudo tar -C /var/lib -cpf "/var/backups/openai4s/data-${stamp}.tar" openai4s
sudo sha256sum "/var/backups/openai4s/data-${stamp}.tar" \
  > "/var/backups/openai4s/data-${stamp}.tar.sha256"

sudo systemctl start openai4s
```

Adapt the service and paths to the installation. Avoid placing the backup inside `OPENAI4S_DATA_DIR`, which would recursively include previous backups. Restrict archive and checksum ownership; the checksum protects integrity, not confidentiality.

### Why database-only and live copies are insufficient

An SQLite `.backup` can produce a consistent database image, but it does not atomically capture workspaces, immutable Artifact bytes, checkpoint CAS objects, Skill files, or remote output. The same holds for `openai4s.db.pre-upgrade.bak`, which is the database alone. Copying a live directory can therefore pair one database transaction with older or newer files. Filesystem snapshots may provide an acceptable hot-backup mechanism only when the operator has verified that the filesystem freezes the whole data directory atomically and has tested restores under write load.

## Backup verification

Verification should happen outside the live path:

1. Verify the archive hash before extraction.
2. Extract as the service user into a new private directory.
3. Check that paths stay under the restore root and that no unexpected ownership or group/other permissions were introduced.
4. Run SQLite integrity checking against the extracted database.
5. Start the matching code release on a different loopback port and the restored directory.
6. Inspect an old session, Notebook Cell, Artifact version, branch/checkpoint listing, user Skill, and permission state. Start Python/R only after passive data inspection succeeds.

The SQLite check uses only Python's standard library:

```bash
python -c \
  'import sqlite3,sys; db=sqlite3.connect(sys.argv[1]); print(db.execute("PRAGMA integrity_check").fetchone()[0])' \
  /restore/openai4s/openai4s.db
```

An `ok` result validates the database file, not its agreement with Artifact and CAS files; the isolated application check remains necessary. The same check gates upgrades: a migration refuses to run on a database whose integrity check fails.

## Full restore

1. Stop the daemon and preserve the current directory under a new name. Never restore over a running or partially copied tree.
2. Restore the archive into a new directory on the same local filesystem when possible.
3. Set ownership to the dedicated account and remove all group/other access.
4. Remove stale `openai4s.pid` and `daemon.json` only from the restored copy after confirming no process owns that instance.
5. Select the code release recorded with the backup. Do not first open the database with a newer release “to inspect it”; opening may apply forward migrations.
6. Start on loopback and validate read-only views before running new Cells or remote jobs.
7. Keep the replaced directory until the restored instance has passed a meaningful workload and a new backup.

There is no general database down-migration contract. The current schema version is 52, and a release from 0.3.0 on refuses a database with a newer schema with `future_schema` before writing anything. For an application rollback, restore the data snapshot taken before the upgrade together with the previous code release.

## Retention and deletion

Deleting a Session or project invokes reference-aware cleanup for database rows, owned workspaces, version snapshots, dynamic state, imports, unreferenced CAS objects, and its read-only shares. It is not guaranteed secure erasure from SSDs, copy-on-write filesystems, backups, remote hosts, or external providers. Data deleted or revoked after an upgrade also stays in `openai4s.db.pre-upgrade.bak` until the next successful upgrade replaces it or an operator deletes it, and project-history revisions in a linked folder remain after the live session is deleted.

Define retention separately for:

- live instance data;
- encrypted instance backups and the pre-upgrade database copy;
- exported Session packages and Notebook/Artifact ZIPs;
- read-only shares and copies downloaded from them;
- remote job directories and provider logs;
- revoked credentials and audit evidence.

## Portability features are not instance backups

- **Artifact version restore** verifies an old snapshot and appends a new current version. It does not restore the database or a Session namespace.
- **Checkpoint/recovery actions** can rebuild selected workspace and runtime state. Arbitrary in-memory Python/R objects are not a backup contract.
- **Notebook export** preserves a view of Cells, not Host RPC, permissions, durable ledger state, or live namespace identity.
- **Session package export** is a deterministic, secret-scrubbed interchange format. Import deliberately creates new identities, downgrades authority, and opens ended/view-only in quarantine until a confirmed fresh restart. It is useful for sharing and inspection, not a byte-for-byte instance restore.
- **Read-only shares** publish a redacted snapshot of one session through a relay. A recipient's import is quarantined in the same way; a share is not a backup of the instance.
- **Project history** in a linked folder's `.openai4s/` directory is an append-only, human-readable copy. SQLite remains the live authority, and the archive is never an execution restore or a source of permissions.
