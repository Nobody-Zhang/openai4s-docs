---
title: Deployment
description: Deploy the public static documentation and operate the OpenAI4S workbench as two separate services.
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
status: current
audience: [operators, contributors]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# Deployment

OpenAI4S has two deployable surfaces with different trust models:

1. **Documentation** is a public, static VitePress build. It belongs at `openai4s.org/docs/` and can be served by an ordinary static web server or CDN.
2. **Workbench** is a stateful, code-executing daemon, single-user by default. Keep it on loopback on a local or trusted host and reach it through SSH or a trusted VPN.

Never publish the Workbench by placing it behind the public documentation path. The Workbench includes host-side mutation routes and a local compute endpoint. Every request to it needs the daemon's access token, but in single-user mode that token is one instance-wide credential, not a multi-user authentication system. The optional share relay described below is a third, separate service that serves read-only snapshots and never the Workbench itself.

## Public documentation

The documentation toolchain is not part of the zero-dependency Python core. It uses the versions pinned in `package-lock.json` and builds with Node.js:

```bash
npm ci
npm run docs:build
```

The output is `docs/.vitepress/dist/`. The VitePress base is `/docs/`, so test the generated site under that prefix, not at `/`:

```bash
npm run docs:preview
```

Publish immutable release directories and switch one symlink only after the build has passed. A representative layout is:

```text
/srv/openai4s-docs/
  releases/<source-revision>/
  current -> releases/<source-revision>/
```

Copy only the generated files into a new release directory. Do not copy `.env`, the Workbench data directory, source-tree credentials, or server configuration into the document root. Point the web server's `/docs/` location at `current`, preserve the existing landing page at `/`, and redirect `/docs` to `/docs/`.

A static-server configuration should implement the equivalent of:

```nginx
location = /docs {
    return 308 /docs/;
}

location /docs/ {
    # The server document root contains docs -> /srv/openai4s-docs/current.
    # Prefer the generated clean-URL HTML file over a same-named section directory.
    try_files $uri.html $uri $uri/ =404;
}
```

Exact `root`/`alias` paths are deployment-specific. Validate them with the server's configuration test before reload. After publication, check the English and Chinese roots, a clean URL, a search, static assets, and a direct deep-link refresh. Rollback is an atomic switch of `current` to the preceding immutable release followed by a web-server reload; it does not involve the Workbench database.

## Installation channels

Each release is published through the channels below; the current one is [1.0.5](https://github.com/PKU-YuanGroup/OpenAI4S/releases/tag/v1.0.5). The desktop packages and the container image bring their own Python; PyPI and source installs use the host's.

| Channel | What it contains | Operator notes |
|---|---|---|
| macOS Apple Silicon DMG | An app with embedded Python 3.13 and the default science stack | Ad-hoc signed, not notarized, so the first launch needs **Open Anyway**. Intel Macs install from PyPI. |
| Linux x86_64 tarball | A relocatable directory with embedded Python and the science stack; `./OpenAI4S` starts it and the optional `install.sh` is per-user | Install bubblewrap so Cells run sandboxed. arm64 Linux uses PyPI. |
| Windows x86_64 ZIP | A Windows launcher plus the same Linux tarball, installed and run inside WSL2 | Needs WSL2 (Ubuntu 24.04 is the baseline) and bubblewrap 0.8.0 or newer. Native Windows refuses to start a kernel. |
| PyPI `openai4s` | The zero-dependency core; the `science` extra adds the scientific stack | Python 3.11 or newer. The R kernel needs a conda-family manager and `openai4s setup`. |
| GHCR `ghcr.io/pku-yuangroup/openai4s` | A linux/amd64 image: Debian-slim CPython 3.14, the wheel, and the `science` extra | Pin the release tag, `1.0.5`; `latest` follows later releases. See [Containers and Kubernetes](#containers-and-kubernetes). |
| Source checkout | `git clone --recursive` and `./setup.sh` | Python 3.11 or newer and `uv`; see below. |

The product repository's [supported platforms](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/platforms.md) page records the support tier of each operating system and the per-release validation of each package.

## Workbench prerequisites

- Python 3.11 or newer for PyPI and source installs, on macOS or Linux. Releases up to 1.0.2 also accepted 3.10. Native Windows is unsupported and the kernel refuses to start there; use the Windows package, which runs inside WSL2.
- `uv` for the source checkout workflow.
- A real `Rscript` that can load `jsonlite` only if R Cells are required: the managed `r` environment, or an R installation on `PATH`.
- Seatbelt (`sandbox-exec`) on supported macOS or bubblewrap (`bwrap`) on Linux if the kernel sandbox is required.
- A conda-family tool (micromamba, mamba, or conda) for the managed kernel environments built from `envs/*.yml` (`python`, `r`, `phylo`, `struct`, and an opt-in `deep-learning` environment). When none is installed, the Workbench's environment provisioning can fetch a checksum-pinned micromamba into the data directory; `OPENAI4S_NO_BOOTSTRAP=1` turns that download off.
- Optional SSH, Docker, GPUs, and provider credentials only for the corresponding remote-compute paths.

For a source deployment:

```bash
git clone --recursive https://github.com/PKU-YuanGroup/OpenAI4S.git
cd OpenAI4S
./setup.sh
uv run pytest
```

`--recursive` also fetches the pinned OpenMHS submodule used by the simulated lab. `setup.sh` copies `.env.example` to `.env` when no `.env` exists, creates `.venv` with the core, the development tools, and the `science` extra (`uv sync --locked --extra science`), installs the pre-commit hook, and links `openai4s` into `~/.local/bin` unless `--no-link` is given. `--with-kernel-envs` additionally builds the managed Python and R kernel environments. A packaged production release should instead follow the artifact-validation procedure in [Release validation](../release-validation.md) and use a release-specific virtual environment.

### What “pure stdlib core” means

The package has no mandatory runtime dependency: the engine, LLM transport, daemon, WebSocket implementation, storage layer, and kernel protocol are standard-library Python. This does **not** mean a deployed scientific runtime contains no third-party packages.

Starting the daemon does not install packages. `serve` only reports what the scientific stack is missing (the list is printed under `serve --verbose`, and `openai4s doctor` reports it too); it never mutates the interpreter it runs under. This has three operational consequences:

- a listening `/health` endpoint does not prove that the scientific package set is present;
- a package that is missing stays missing until someone installs it: a Cell that imports it fails, and the agent asks before installing one;
- an immutable or offline deployment must populate and verify the environment before service start.

Prepare the release environment explicitly, for example by installing the `science` extra into the release virtual environment and building the managed kernel environments:

```bash
.venv/bin/openai4s setup --profile standard
.venv/bin/openai4s doctor
```

`openai4s setup` builds the environments as verified generations under the data directory and keeps the previous generation for `openai4s env rollback`. Run it during a controlled release build, then inspect `GET /api/v1/environments/status` after start. Do not let multiple releases share a mutable virtual environment.

## Dedicated service account

Run the daemon under a dedicated account that does not own unrelated repositories, cloud credentials, browser profiles, or administrator files. Create the data directory before first boot:

```bash
install -d -m 0700 -o openai4s -g openai4s /var/lib/openai4s
```

Use a private environment file owned by root or the service account and mode `0600`. At minimum set:

```dotenv
OPENAI4S_HOST=127.0.0.1
OPENAI4S_PORT=8760
OPENAI4S_DATA_DIR=/var/lib/openai4s
OPENAI4S_KERNEL_SANDBOX=enforce
OPENAI4S_NO_OPEN=1
OPENAI4S_SECRET_STORE=env
OPENAI4S_SECRET_ENV=1
```

Choose `auto` instead of `enforce` only if visible unsandboxed degradation is acceptable for this trusted-host deployment. Keep provider secrets out of command arguments, unit files checked into source control, and world-readable environment files.

Credentials go through a secret broker. Its default `auto` mode tries the system keychain, then environment injection, and refuses to handle credentials when neither is available, so a headless server with no keychain or session bus should select environment injection as above and supply each credential as `OPENAI4S_SECRET_<SCOPE>_<NAME>` (the model key is `OPENAI4S_SECRET_LLM_LLM_API_KEY`). `OPENAI4S_SECRET_STORE=plaintext` keeps credentials in the clear in `openai4s.db` and must be chosen by name. The egress mode for Cells and web tools defaults to `ask`; `OPENAI4S_EGRESS=off|ask|allowlist` pins it over the Network settings page.

## Service supervision

`openai4s serve` is a foreground process and fits an OS supervisor. This minimal systemd example intentionally avoids hardening options that would silently break scientific interpreters, bubblewrap, SSH, or remote compute:

```ini
[Unit]
Description=OpenAI4S single-user scientific workbench
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=openai4s
Group=openai4s
WorkingDirectory=/opt/openai4s/current
EnvironmentFile=/etc/openai4s/openai4s.env
UMask=0077
ExecStart=/opt/openai4s/current/.venv/bin/openai4s serve --no-open
Restart=on-failure
RestartSec=5
TimeoutStopSec=60

[Install]
WantedBy=multi-user.target
```

Any additional supervisor sandboxing must be tested with Python and R worker startup, the selected OS kernel sandbox, artifact writes, package imports, SSH, and graceful shutdown. Do not add a second process manager around the same data directory.

For a personal workstation, `openai4s service install` writes a user-level unit instead (a launchd agent on macOS, a systemd user unit on Linux, no root). It starts `openai4s serve` for one data directory at login, restarts it after a crash but not after `openai4s stop`, and appends its output to `<data dir>/logs/service.out`; `status`, `print`, and `uninstall` manage it. `openai4s serve --detached` starts a daemon in the background without any restart policy.

## Containers and Kubernetes

The repository ships a `Dockerfile`, a single-machine `compose.yaml`, and Kubernetes manifests in `deploy/` (a PVC, a single-replica Deployment with a `Recreate` strategy, and a `ClusterIP` Service, plus an optional Ingress example). The image runs as an unprivileged user (uid 1000) with one volume at `/data`, binds `0.0.0.0` inside its own network namespace, and selects environment-injected credentials (`OPENAI4S_SECRET_STORE=env`).

```bash
docker run -d --name openai4s --platform linux/amd64 \
  -p 127.0.0.1:8760:8760 \
  -v openai4s-data:/data \
  -e OPENAI4S_SECRET_LLM_LLM_API_KEY="$OPENAI4S_LLM_API_KEY" \
  ghcr.io/pku-yuangroup/openai4s:1.0.5
docker exec openai4s openai4s url
```

What decides exposure is the published port: the shipped compose file publishes to loopback and the shipped Service is a `ClusterIP`. Because the bind inside the container is a wildcard, the DNS-rebinding `Host` allowlist does not apply there and the access token is the only control in front of the code-executing routes. Limits to plan for:

- an unprivileged container cannot give bubblewrap the namespaces it needs, so with the default `OPENAI4S_KERNEL_SANDBOX=auto` the kernel sandbox degrades visibly and the container becomes the boundary; a degraded Cell can read the access token on the volume;
- the image contains no R and neither OpenMHS nor Git; mount an OpenMHS checkout and set `OPENAI4S_OPENMHS` to use the lab;
- the server is IPv4-only, and in-flight requests are dropped rather than drained on shutdown;
- never point two daemons at one volume; the manifests pin `replicas: 1` for that reason.

Probes use `GET /health`, which answers without a credential. The product repository's [container guide](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/docker.md) covers the Secret, the Ingress requirements (preserved `Host`, request buffering, read timeout, body limit), and the token file.

## Remote access

Keep the bind on loopback. For one operator, an SSH tunnel is the simplest supported path:

```bash
ssh -N -L 8760:127.0.0.1:8760 user@trusted-host
```

Then run `openai4s url` on the host and open the printed link locally. By default it is a single-use sign-in link that lasts three minutes; the browser then holds a cookie for 30 days. A trusted VPN that restricts reachability to the operator is also acceptable, but retaining the daemon's loopback bind behind a local tunnel or an authenticated TLS reverse proxy is safer than a non-loopback bind.

Every bind requires the daemon's access token, including `127.0.0.1`; the loopback opt-out was removed in 0.3.0. The token is minted once into `<data dir>/access-token` (mode `0600`) and survives restarts; deleting the file and restarting rotates it. Browsers receive it through a sign-in link and a cookie, and scripts send it as `Authorization: Bearer <token>` or `X-OpenAI4S-Token: <token>`; a token in the query string of a state-changing request is refused. In single-user mode it is one instance-wide credential: it provides neither TLS, user identities, role separation, nor session isolation. On a non-loopback bind it is the only lock on the code-executing routes, and on a wildcard bind (`0.0.0.0`) the DNS-rebinding `Host` allowlist is also switched off. It is a last defensive layer for a trusted network, not authorization to expose the daemon to the Internet.

## Team mode

Team mode is **Partial** and off by default. `OPENAI4S_TEAM_MODE=1` turns one daemon into a lab server with accounts: browsers sign in at `/login`, and accounts are created from the host with `openai4s user add <name> --role admin|member|guest`, which needs no running daemon. Sessions have owners and optional projects with `project` or `private` visibility, admins can set quotas, and instance configuration (models, compute, package installs, global permission rules) is admin-only. The local CLI, which presents the access token, acts as an administrator; configuring a trusted proxy origin (below) switches that path off on the HTTP listener, so management through a proxy uses an admin login.

Operator constraints:

- The bind address is still the security boundary. Team mode adds accounts; it does not make the daemon safe to expose. Reach it through an SSH tunnel, or through a TLS reverse proxy that forwards to the loopback bind, rewrites `Host` to the loopback upstream, and names each public browser origin in `OPENAI4S_TRUSTED_PROXY_ORIGINS`.
- Team-mode Cells must run inside a self-tested Seatbelt or bubblewrap boundary that hides the data directory and other members' areas; on Linux they start under bubblewrap. If the boundary cannot be established the Cell is refused, even with `OPENAI4S_KERNEL_SANDBOX=auto`, and `off` is refused. Team-mode Cells have no network.
- This isolates OpenAI4S-managed session and personal data. It is not hostile same-UID containment: use separate OS accounts, containers, or VMs when members must be isolated from each other at the host-filesystem level.
- An upload, or a DataPro result that the server keeps, goes only into a session the member controls, a project in which they could start a session, or the shared `default` project. `default` is open to every member until an admin lists some on it or a guest redeems an invite for it; then it takes files only from those listed and from whoever owns a session in it.
- Linked local project folders are available only on a standalone loopback daemon, not in team mode.

`OPENAI4S_DATA_ROOTS` adds an optional shared file area with read-only and per-member writable roots, and `<data dir>/cluster.toml` describes batch-scheduler profiles for `openai4s cluster`. The built-in Local and Slurm backends refuse interactive session placement (`409 remote_isolation_required`). The product repository's [team server guide](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/team-server.md) is the operator procedure.

## Read-only session sharing

Sharing is off by default. A session can be published as a read-only snapshot that anyone with the link can view, download, and import into their own OpenAI4S. The daemon never binds a public port: it dials out over a WebSocket tunnel to a relay that the operator runs on infrastructure they control.

- The relay is `openai4s relay serve --listen 127.0.0.1:8770 --base-domain <domain> --tokens-file <file>`, behind a TLS front with a wildcard certificate. `openai4s relay gen-token` prints a publisher token for the tokens file; edits to that file take effect without a restart.
- The daemon needs `OPENAI4S_SHARE_RELAY_URL`, `OPENAI4S_SHARE_AUTH_TOKEN`, and `OPENAI4S_SHARE_BASE_DOMAIN`, then sharing is enabled once with `openai4s share enable` or from the session menu. Until a relay is configured, enabling is refused with nothing stored.
- `openai4s share create|update|list|revoke|status|import` manage shares; snapshots are kept under `<data dir>/shares/`, and an expiry revokes a share automatically.

The link is a credential. The relay handles content in plaintext. A share is a snapshot of the current branch's conversation, Notebook, Artifact files, and package list; it never includes saved memories, permission or capability state, API keys, or the live kernel, and residual secrets fail the publish closed. An imported share opens quarantined and view-only until the recipient restarts it fresh. The relay serves snapshots only; it is not a way to reach the Workbench. See the product repository's [web sharing guide](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/webshare.md).

## OpenMHS lab

The simulated instrument lab is optional. A source checkout cloned with `--recursive` finds the pinned `third_party/OpenMHS` submodule automatically. PyPI and desktop installs do not bundle OpenMHS: `openai4s lab setup` fetches the same pinned commit into `<data dir>/openmhs` (it needs Git and access to GitHub), and `OPENAI4S_OPENMHS` can point at an existing checkout instead.

`openai4s lab add <id>` installs a market device on its fake backend or simulator; `lab up`, `down`, `status`, and `reset` start, stop, inspect, and erase the lab's evidence, and the lab's runtime state lives under `<data dir>/mhs-lab/`. Installing, starting, stopping, and e-stop are human actions; agent commands follow the ordinary host permission policy. A pass on a fake backend or simulator is not a hardware qualification, and driving real hardware stays an explicit operator decision outside the lab. See the product repository's [OpenMHS guide](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/openmhs.md).

## Upgrade

Use release directories so code rollback does not depend on a mutable checkout:

1. Record the current source revision and runtime versions.
2. Stop admission and stop the daemon cleanly (`openai4s stop`, then confirm with `openai4s status`).
3. Take a stopped, whole-data-directory backup as described in [Data management](data-management.md), including any `openai4s.db-wal` or `openai4s.db-journal` file. If the data directory is a symbolic link, use `cp -aH`: `cp -a` copies only the link. For a container, stop it or scale the Deployment to zero, then back up the volume.
4. Prepare a new release directory and its own virtual environment. A PyPI or source install that still runs on Python 3.10 needs a new environment built with Python 3.11 or newer.
5. Run offline tests, release artifact checks when applicable, scientific-package and kernel-environment preparation, and sandbox self-tests.
6. Switch the `current` symlink to the new release and start the daemon.
7. Verify `/health`, Python and R startup as applicable, sandbox status, an existing session and artifact, a new tool-only turn, and a scientific Cell.

The Store applies schema migrations when the new process opens the database. Treat the first open as a data-changing step even when no user session is running. The current schema version is 54; 1.0.3 and 1.0.4 use 52. A migration refuses to run on a database that fails `PRAGMA integrity_check`, copies the database before it starts (from schema 52, to `openai4s.db.v52.bak`), and rolls back on failure, leaving the database at its old version. From 1.0.3, a successful upgrade keeps that copy as `openai4s.db.pre-upgrade.bak` beside the database, replacing any earlier one; an upgrade from schema 32 or older keeps none. The copy is the database alone, not the rest of the data directory, so it does not replace the whole-directory backup. The product repository's [upgrading notes](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/upgrading.md) list what each release migrates.

An upgrade keeps a session's messages, files, and Cells, but not its variables: OpenAI4S brings variables back only in the version in which their Cells ran. Run the Cells again to have them back.

1.0.5 fixes two security problems. Both advisories are on the product's [security page](https://github.com/PKU-YuanGroup/OpenAI4S/security/advisories). An upgrade to it also needs attention in these places:

- **Team servers.** Upgrade a server that several people share: up to 1.0.4 a signed-in member could write files into sessions and projects that are not theirs, and elsewhere in the server's data directory. The upgrade does not undo what was written before it. The advisory about it tells an admin what to look for.
- **Compute providers from somebody else.** Up to 1.0.4 the daemon trusted what the helper of a sandbox provider (`byoc:*`) left in the folder that the two share. A provider from somebody else, or a package that it uses, could leave a link there, and the daemon then read or wrote the file that the link led to. Upgrade if you have installed such a provider. The providers that come with OpenAI4S leave no links there.
- **Permission rules.** Up to 1.0.4, opening another branch of a session replaced the session's own permission rules with the ones saved in that branch's last checkpoint. The upgrade does not correct them. Open each session in which you have switched branches and go through “This conversation” in Settings → Permissions.
- **Scripts.** `host.collect([])` returns an empty result at once. A job of a sandbox provider (`byoc:*`) starts in its own directory, `/work/<job_id>`, so it has to use relative paths; one that runs out of time is recorded as `timed_out`, not `failed`. Deleting a session, a branch, or a project while one of its remote jobs may still be running answers `409 remote_jobs_running`, unless the request carries `?leave_remote_jobs=1`.

`openai4s update --check` reports whether a newer release exists, and `--apply` installs it on a git checkout or a pip-installed wheel; it never restarts the daemon. Supervised release-directory deployments should keep using the procedure above.

## Rollback

If validation fails:

1. While the new daemon still runs, refresh the open jobs of sandbox providers (`byoc:*`) and cancel those that are still running. The snapshot knows nothing of a job submitted after it was taken, while its sandbox goes on billing.
2. Stop the new daemon.
3. Preserve its data directory separately for diagnosis; it is the only copy of anything created after the upgrade. If the data directory is a symbolic link, leave the link in place and rename the directory it points to.
4. Restore the complete pre-upgrade data snapshot at the same real path, to which saved credentials and remote jobs are tied. Do not combine an older SQLite file with newer artifact/CAS/workspace trees.
5. Switch `current` back to the matching previous code release before anything opens the restored copy.
6. Start on loopback and repeat the restore validation checklist.

There is no general down-migration contract. A release from 0.3.0 on refuses a database with a newer schema with `future_schema` before it writes anything; 1.0.4, for example, refuses a database that 1.0.5 has migrated. Switching only the code while retaining a database already migrated by a newer release therefore fails closed and is not a rollback plan.
