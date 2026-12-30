---
title: Security hardening
description: Operator checklist for account isolation, network exposure, kernel sandboxing, permissions, secrets, and auditing.
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
status: current
audience: [operators, contributors]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# Security hardening

OpenAI4S executes model-authored Python/R, approval-gated shell operations, and remote operations whose controls vary by capability. Harden it as a **code execution workbench for one trusted operator** (or, with team mode, one trusted lab group), not as a web application for mutually untrusted users. The controls below reduce risk from model mistakes and untrusted content; they do not create a hardened multi-tenant security boundary.

Read [Security architecture](../security.md) for the exact enforcement and failure semantics behind this checklist.

## Baseline profile

Use this profile for a trusted-host deployment:

```dotenv
OPENAI4S_HOST=127.0.0.1
OPENAI4S_DATA_DIR=/var/lib/openai4s
OPENAI4S_KERNEL_SANDBOX=enforce
OPENAI4S_EGRESS=allowlist
OPENAI4S_SAFETY=heuristic
OPENAI4S_SAFETY_AUDIT_HOOK=1
OPENAI4S_INJECTION_SCAN=1
OPENAI4S_BIOSECURITY=1
OPENAI4S_UNATTENDED_APPROVAL=deny
```

`OPENAI4S_UNATTENDED_APPROVAL=deny` is explicit documentation of the default; any value other than `allow` stays deny/pending. Setting `OPENAI4S_EGRESS` pins the egress mode, so the Settings → Network page cannot change it while the variable is set. Under `allowlist` a new Cell is admitted only when its kernel has proven a raw-network block, which `enforce` on a host where Seatbelt or bubblewrap passes its self-test provides. These settings are not equivalent in strength: the OS sandbox and permission decisions are enforcement controls, while several model/content screeners are heuristic, advisory, or fail open.

## Isolate the OS account

- Create one dedicated account for the daemon. Do not run it as root.
- Do not give that account unrelated repositories, browser profiles, personal home directories, cloud CLIs, or broad `sudo` access.
- Give it only the SSH identities and remote hosts required by selected compute workflows.
- Start it with `umask 077`; make the data directory mode `0700`; remove all group/other access recursively without changing owner execute bits: `chmod -R go-rwx "$OPENAI4S_DATA_DIR"`. On POSIX, OpenAI4S itself creates the data directory `0700` and the database `0600`.
- Keep source/releases readable but not writable by the daemon where practical. Starting the daemon does not install packages, but an approved package install (Settings → Compute, or the agent's `env_setup`) writes into the kernel's interpreter, which may be the release environment itself; populate it before start and then make the release immutable.
- Put backups under a different private path and encrypt them. The database and logs can contain credentials and research content.

OS-account separation matters even with the kernel sandbox: workers inherit the daemon user's identity, the sandbox permits broad host reads needed by interpreters, and `auto` can continue without isolation.

## Keep the Workbench off the public Internet

The listener binds loopback by default and requires the daemon's access token on every bind, loopback included; the loopback opt-out was removed in 0.3.0. Preserve the loopback bind:

```bash
ssh -N -L 8760:127.0.0.1:8760 user@trusted-host
```

Use a trusted VPN or a local TLS reverse proxy only when the operator understands the added boundary. Keep the backend on loopback. A reverse proxy must rewrite `Host` to the loopback upstream (otherwise every request gets `403 host not allowed`), and the external browser origin must be listed exactly in `OPENAI4S_TRUSTED_PROXY_ORIGINS`. The built-in access token:

- is one process-wide token stored in `<data_dir>/access-token`, not a user identity;
- reaches a browser through a single-use `openai4s url` sign-in link (or the `/?token=` form on the app root) and then an `HttpOnly`, `SameSite=Strict` cookie that lasts 30 days;
- does not provide TLS, roles, revocation lists, rate limiting, or tenant isolation;
- excludes `/health`, `/api/v1/auth/status`, and the sign-in route from authentication;
- sits beside a `Host` allowlist, which a wildcard bind switches off, and an Origin check that accepts non-browser requests without an `Origin` header.

It is defense in depth for a trusted network, not a public deployment mechanism. In particular, the Gateway exposes a host-side local compute-job route; do not assume every code-execution surface runs inside the Python/R sandbox.

The published container image binds `0.0.0.0` inside the container. Publish its port on host loopback (`-p 127.0.0.1:8760:8760`): a wildcard bind leaves the token as the only control in front of the code-execution routes, and an unprivileged container cannot give bubblewrap its namespaces, so the kernel sandbox degrades visibly and the container becomes the boundary. Team mode adds per-account logins but does not make the daemon safe to expose either. `openai4s share` and `openai4s relay` publish read-only session snapshots through a relay you operate; they are not a way to reach the Workbench.

Serve `openai4s.org/docs/` as generated static files under a separate web-server configuration and, preferably, a separate unprivileged account. The static server must have no read access to `OPENAI4S_DATA_DIR`, environment files, SSH keys, or Workbench logs.

## Require the kernel sandbox when it matters

`OPENAI4S_KERNEL_SANDBOX` has three modes. Any other value keeps every kernel from starting.

| Mode | Behavior |
|---|---|
| `enforce` | Detect and self-test Seatbelt/bubblewrap before each worker is accepted; refuse worker startup if the boundary is unavailable |
| `auto` | Enforce after a successful self-test, otherwise continue unsandboxed with a warning and `unavailable` sandbox status (single-user only; a team-mode Cell is refused instead) |
| `off` | Deliberately run without the OS boundary and report that state (refused for team-mode Cells) |

Use `enforce` for an unattended or remote trusted-host service. Install `bubblewrap` on Linux and verify user-namespace/container restrictions allow its real self-test. On macOS, verify `sandbox-exec` in the exact service context. A passing developer-shell test does not prove a supervisor-constrained service can start the sandbox.

Sandbox status is per started Python/R generation. Before either language runs, the Workbench correctly reports `not_started`. Diagnostics shows which network a new local kernel is expected to have, and says so when no Cell can run with the current settings. Opening it does not run the self-test; "Run checks" does. Exercise every enabled language after deployment and after changes to the OS, service unit, interpreter, or mount layout.

The current boundary is intentionally limited:

- the host filesystem is broadly readable so the interpreter and packages work, with targeted secret paths denied/masked;
- writes are confined to the session workspace and a private temporary directory;
- raw worker network is denied unless the host-global compatibility override is enabled; in single-user mode with egress `ask` or `allowlist`, Cells reach HTTP(S) only through the Host's egress proxy, and team-mode and WSL Cells have no network;
- Host RPC, the daemon, local compute jobs, and remote provider operations are separate trust boundaries;
- there is no claim of seccomp, VM isolation, tenant separation, or containment against every kernel/OS vulnerability.

Do not set `OPENAI4S_KERNEL_ALLOW_RAW_NETWORK=1` on a routine deployment. If compatibility forces it, record the exception and assume arbitrary Cell network access.

## Restrict network egress

The egress mode is `OPENAI4S_EGRESS` when set, otherwise the mode saved on Settings → Network, otherwise `ask`. `ask` raises a domain approval card when an agent `web_fetch`/`web_download` or a Cell's proxied HTTP(S) request targets a host outside the enabled categories, and refuses it in an unattended run; it asks rather than blocks. Set `allowlist` to refuse those hosts outright, to check statically detected URLs in authorized `host.bash` calls, and to admit a new Cell only when its kernel has proven a raw-network block. Switch off categories the deployment does not need, and review runtime domain grants (listed and revocable on the Network page) and standing permission rules.

The egress policy is not a transparent network firewall:

- it operates at selected Host-tool boundaries and at the kernel egress proxy;
- malformed targets and an unrecognized `OPENAI4S_EGRESS` value fail open by design;
- static shell URL detection can be bypassed by indirect or obfuscated commands;
- it does not govern every daemon-side provider connection;
- it does not stop raw Python/R sockets when the OS sandbox is off, degraded, or explicitly permits network;
- an allowed host remains a data channel, and `CONNECT` tunnels through the proxy are not inspected.

Use the OS sandbox for worker raw-network denial and host/network firewalling for deployment-wide egress policy. `OPENAI4S_ALLOW_PRIVATE_FETCH=1` disables the Web fetcher's private/loopback/metadata-address guard and should be limited to a documented local integration; it does not apply to the kernel egress proxy.

## Review permissions and interactive execution

- Leave manual Notebook cells off (a Settings → General switch, off by default) unless the operator explicitly needs arbitrary manual Python/R input. `OPENAI4S_NOTEBOOK_REPL=1` forces them on; setting it to `0` does not lock them off. In team mode only an administrator changes the switch. When enabled, user Cells bypass the agent code classifier, although they still use the execution queue, worker sandbox, and audit path.
- Keep unattended approval deny/pending. Setting `OPENAI4S_UNATTENDED_APPROVAL=allow` changes unanswered risk gates into automatic approval and should be treated as a high-risk exception.
- Prefer `once` or project-scoped approvals. Review conversation/project/global rules regularly and remove broad wildcard rules. A wildcard allow for a command that runs code, such as `python3 *`, allows whatever that code does.
- After an upgrade from 1.0.4 or earlier, open each session in which somebody switched branches and go through "This conversation" in Settings → Permissions. Up to 1.0.4 a switch replaced the session's own rules with the ones saved in that branch's last checkpoint, and the upgrade does not correct rules that were already replaced.
- In team mode, every member can put files into the shared `default` project until an administrator lists members on it or a guest redeems an invite for it. List members there if that is too wide.
- Package installs ask every time and cannot be remembered. Read each card: the install runs as the daemon user outside the kernel sandbox, in the environment the card names.
- A post-restart approval does not execute stored arguments. It records that the interrupted action did not run and requires an explicit continue/replan. Preserve this behavior operationally; do not build automation that treats approval as replay.
- Remote compute submission, connector calls, file mutations, dynamic tools,
  and package/environment changes deserve narrower targets than read-only
  discovery. Current remote-compute coverage is incomplete: `compute_submit`
  is approval-gated, while result/cancel/close do not request a second
  approval, and legacy direct SSH/SCP helpers do not enter the Tool permission
  gate, although an alias named by the agent must be registered or present in
  `~/.ssh/config`. Treat the daemon account and its SSH identity as the
  effective boundary for those paths.

The one-shot `host.bash` capability binds command hash, canonical working directory, worker generation, challenge, and expiry. It is still permissioned shell execution by the daemon user, not a safe substitute for account isolation.

## Manage secrets

- Prefer a private supervisor environment file or an external secret manager. Never commit `.env` or put secrets in shell history, command arguments, documentation, Session packages, or static-site build inputs.
- Saved model, search, connector, and compute credentials are SecretBroker references whose values live in the system keychain or come from environment variables. `OPENAI4S_SECRET_STORE=auto` fails closed on a server with neither, so supply them there through the environment (for example `OPENAI4S_SECRET_LLM_LLM_API_KEY` from a systemd `EnvironmentFile` or a Kubernetes Secret). Do not select `plaintext` casually, and still protect database backups as credentials.
- `host.credentials.set` values are memory-only and redacted/skipped in the relevant RPC audit/replay paths; they disappear on restart and are not a durable secret store.
- Kernel children receive an allowlisted environment rather than the daemon's complete environment. Do not weaken that allowlist casually.
- File-tool secret-name guards and `host.query` table denylisting protect specific application paths. They are not a general data-loss-prevention system.
- Remote-compute provider helpers receive an exact allowlist of daemon environment variables (proxy URLs pass whole, credentials included), and the scrubbing inside the helper is name-based. Forward only provider-declared keys, keep `OPENAI4S_COMPUTE_CONFINEMENT` at `auto` or `enforce`, and inspect provider code before enabling it.
- SSH authentication remains external to the registry. Use dedicated keys, restrictive host entries, and remote accounts without unnecessary privilege.

Rotate credentials after suspected prompt injection, unexpected remote activity, log exposure, or backup loss. Stopping the daemon does not revoke provider-side tokens.

## Understand heuristic and fail-open layers

Do not turn green UI labels into stronger claims than the code makes:

| Layer | Current failure behavior |
|---|---|
| Agent Cell classifier | High-confidence static matches block; heuristic residuals allow; classifier exceptions and unconfigured LLM classification allow |
| Injection scanner | Adds a warning to detected tool content but does not remove or block it; exceptions and unavailable LLM scanning allow unannotated content |
| Biosecurity trajectory screen | On both the CLI and Web paths, `BLOCK` prevents an agent Cell, `ESCALATE` is advisory, and a missing/erroring model returns `ALLOW` |
| `dlopen` audit hook | CPython-only, targeted at shared libraries from writable roots; it is not a general syscall policy |
| Egress policy | Default `ask` asks per host instead of blocking; `off` and unrecognized values check nothing; selected Host-tool boundaries and the kernel egress proxy only |
| Sandbox `auto` | Continues unsandboxed when unavailable in single-user mode; only `enforce` fails closed there |

These layers remain valuable defense in depth. Operate them with their actual semantics.

## Audit and monitoring

At startup and after a first Python/R Cell, record:

- source revision and environment versions;
- `/health` result and service-account identity;
- Python and R sandbox backend, self-test result, network policy, and egress-proxy state;
- scientific package installation status;
- pending approvals, broad standing rules, and runtime network grants;
- enabled user Skills, dynamic tools, connectors, and remote capabilities;
- unexpected files or permission changes under the data directory;
- outstanding `host.compute` jobs and the sandboxes they rent. Job rows are durable and a restarted manager rehydrates them, but this is not a scheduler. A restart does not reuse a warm provider sandbox, and deleting a session, branch, or project stops none of its jobs, so either can leave a sandbox that goes on and may bill.

`<data_dir>/logs/events.log` (shown by `openai4s logs`) records model-call attempts, tool errors, approval waits, kernel spawn and exit, and each kernel egress decision by host, without prompts, commands, paths, or keys. `openai4s diagnostics` writes a redacted support bundle that excludes the database. The Action Timeline is a bounded/redacted user projection, not the complete raw audit database. Preserve the whole data directory and service logs under incident-retention policy when forensic completeness matters.

## Hardening changes require end-to-end tests

After changes to service supervision, sandbox packages, mounts, filesystem permissions, proxying, or network policy, exercise:

1. same-origin HTTP and WebSocket streaming through the selected access path;
2. an existing session and Artifact read;
3. lazy Python and R startup and per-language sandbox status;
4. file write and Artifact capture inside a workspace;
5. a denied and an approved permission flow;
6. Host Web access and a Cell's proxied request to an allowed and a blocked target;
7. graceful stop with active and queued work;
8. backup and isolated restore.

Unit tests are the floor. Browser streaming, worker isolation, package availability, SSH, and external providers require deployment-specific validation.
