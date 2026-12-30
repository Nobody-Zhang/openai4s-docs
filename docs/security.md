---
title: Security architecture
description: Trust boundaries, enforced controls, heuristic screeners, failure modes, and safe access assumptions for OpenAI4S.
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
status: current
audience: [operators, contributors, users]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# Security architecture

This page is the stable compatibility entry for OpenAI4S security documentation. Operators should also follow the concrete [security-hardening checklist](operations/security-hardening.md).

> OpenAI4S is a local or trusted-host scientific workbench: single-user by
> default, with an opt-in team mode that adds accounts. It is **not** a
> hardened public multi-tenant service. It executes model-authored code and
> exposes privileged local/remote operations. Many enter permission and audit
> controls, but remote-compute coverage is not uniform; keep the daemon on
> loopback and isolate it with a dedicated OS account.

## Threat model and trust boundaries

The design attempts to limit accidental or adversarial behavior from model-authored Cells, shell commands, untrusted Web/MCP content, and user-installed extensions. It assumes the host operator, daemon code, and built-in components are trusted. It does not claim protection against a malicious administrator, kernel exploit, compromised Python/R interpreter, or mutually hostile users sharing one daemon account. Team mode separates OpenAI4S-managed session and personal data between accounts; it is not a general same-UID host sandbox.

| Boundary | Runs where | Security meaning |
|---|---|---|
| Public documentation | Static files at `/docs/` | May be public; contains no Workbench runtime or data |
| HTTP/WebSocket Gateway | Daemon process | Every request needs the access token (or, in team mode, a login session); loopback is the primary access boundary |
| JSON control tools and Host RPC | Daemon process | Capability-specific permission, audit, egress, injection-screening, and path-policy checks where configured; coverage is not uniform |
| Python/R workers | Child processes | OS sandbox (`auto` by default, mandatory in team mode) plus sanitized environment; Python supports mid-Cell Host RPC, R does not |
| Kernel subprocesses / `host.bash` | Under the worker identity | Inherit the worker boundary; shell additionally requires a one-shot Host capability |
| Local compute jobs | Daemon-side job manager | Privileged local operation, not the Python/R sandbox |
| `host.compute` provider helpers and SSH services | Local helper/container or remote host | Separate experimental boundary: submission is approval-gated, but result/cancel/close and legacy direct SSH/SCP do not all enter the same approval gate |

No one layer is sufficient. The intended posture combines loopback access, OS-account isolation, kernel sandboxing, least-privilege approvals, file/secret policy, and audit records.

## Control matrix

| Layer | Scope | Default | Failure behavior |
|---|---|---|---|
| Loopback bind | Gateway | `127.0.0.1` | Relies on host access control plus the access token; a wildcard bind widens exposure |
| Access token | Gateway | Required on every bind; no opt-out since 0.3.0 | Requests without the cookie, header, or root bootstrap token are refused; it is one process credential, not user/role authentication or TLS |
| `Host` header allowlist | Every request on a non-wildcard bind | On | Rejects a `Host` other than the loopback names or bound address at the bound port (DNS-rebinding defense); off on a wildcard bind |
| Origin check | Mutating `/api` requests and WebSocket upgrade | On | Rejects a present cross-origin `Origin` unless listed in `OPENAI4S_TRUSTED_PROXY_ORIGINS`; clients without `Origin` are accepted |
| Child environment allowlist | Python/R workers and descendants | Always on | Constructs a new allowlisted environment; does not copy the daemon environment |
| OS kernel sandbox | Python/R workers and descendants | `OPENAI4S_KERNEL_SANDBOX=auto` | `auto` continues unsandboxed with warning/status on failure; `enforce` refuses startup; a team-mode Cell is refused when the boundary cannot be established |
| Raw worker network boundary | OS sandbox | Blocked when sandbox enforced | Not enforced when sandbox is off/degraded; Host RPC networking and the kernel egress proxy are separate paths |
| Kernel egress proxy | Single-user Cells under an enforced sandbox | On in egress `ask`/`allowlist` | HTTP(S) to ports 80/443 only, per-kernel token, same host policy as the Host tools; not offered in team mode or WSL |
| Permission broker | Risk-bearing Host/control actions | Seeded rules, interactive `ask` | Headless/unattended defaults deny/pending; explicit `allow` override permits |
| `host.bash` capability | Exact shell invocation | Required | Missing, expired, reused, mismatched, or wrong-generation token fails closed |
| Workspace and secret-file checks | File tools | On | Reject path escapes and selected secret-shaped paths |
| Code classifier | Agent-authored Cells | `heuristic` | Static high-confidence matches block; classifier exceptions fail open |
| Python `dlopen` audit hook | Python worker | On | Blocks targeted loading from writable roots; not a syscall sandbox and absent from R |
| Injection scanner | Selected untrusted tool output | On | Annotates detected content; never removes/blocks it and errors fail open |
| Biosecurity prompt/screener | Agent policy and agent Cells (CLI and Web) | On | `BLOCK` refuses an agent Cell; `ESCALATE` is advisory; missing/erroring model allows |
| Host egress policy | Selected Web/download/bash paths and the kernel egress proxy | `OPENAI4S_EGRESS`, else the Network page setting, else `ask` | `ask` raises a domain approval card and refuses unattended runs; `allowlist` refuses; `off` or an unrecognized environment value checks nothing |
| Web fetch SSRF guard | `web_fetch` redirect chain | On | Blocks resolved private/loopback/link-local/reserved/CGNAT targets unless explicitly overridden |
| Secret store | Saved model, search, connector, and compute credentials | `OPENAI4S_SECRET_STORE=auto` | System keychain after a round-trip self-test, else environment injection; fails closed when neither is available |
| Remote-compute confinement | BYOC provider helper | `OPENAI4S_COMPUTE_CONFINEMENT=auto` | `auto` degrades visibly without a Seatbelt/bubblewrap boundary; `enforce` refuses every `byoc:*` operation there |

## Gateway access is local-first

The default Gateway listens on `127.0.0.1:8760`. Reach a remote trusted host through a tunnel:

```bash
ssh -N -L 8760:127.0.0.1:8760 user@trusted-host
```

Every request except `/health`, `/api/v1/auth/status`, the sign-in route, and grant-bearing preview URLs (described below) requires the daemon's access token, on loopback too. The token is minted once into `<data_dir>/access-token` with owner-only permissions and survives restarts; startup logs do not print it. `openai4s url` (or `openai4s open`) prints a sign-in link whose code works for one sign-in within three minutes and is never the token itself; `openai4s url --token` prints the long-lived `/?token=` form for scripts and launchers. A `?token=` is accepted only on the app root, where the Gateway sets an `HttpOnly`, `SameSite=Strict` cookie that lasts 30 days and redirects to strip the query; a state-changing request carrying `?token=` is refused. Scripts send the token as `Authorization: Bearer <token>` or `X-OpenAI4S-Token`. `OPENAI4S_REQUIRE_TOKEN=0`, which turned the gate off on loopback in 0.2.x, is ignored from 0.3.0. The token does not provide encryption, per-user identity, roles, or safe Internet exposure. In team mode a per-account login cookie replaces it for browsers.

Before routing, a non-wildcard bind pins the `Host` header to `127.0.0.1`, `localhost`, `::1`, or the bound address at the bound port, which stops a DNS-rebound page from reaching the daemon. A wildcard bind (`0.0.0.0`, as the container image uses) switches that check off and leaves the token as the only control. Mutating API requests are rejected when they carry an `Origin` whose network location differs from `Host`, unless that origin is listed exactly in `OPENAI4S_TRUSTED_PROXY_ORIGINS`; the WebSocket upgrade has the same check. Non-browser requests without an `Origin` pass. Treat this as CSRF defense in depth, not authentication.

Executable HTML Artifact previews run on the other loopback hostname (`127.0.0.1` and `localhost` swap) at the same port, under a signed grant bound to one session, one Artifact version, the minting origin, and an expiry (one hour by default). Their response policy blocks `fetch`, XHR, WebSocket, forms, and external resources; app-origin previews stay script-free. Wildcard binds, remote origins, and reverse-proxy topologies get no executable preview. A grant URL is a bearer read capability until it expires, and a report can still navigate itself away with its own data.

The Workbench and public static documentation must remain separate deployments. Serving static docs from `openai4s.org/docs/` does not justify reverse-proxying the daemon under the same public origin.

## Worker process isolation

### Sanitized environment

Every Python/R worker environment is rebuilt from explicit runtime and trusted OpenAI4S allowlists. Provider/model/cloud/OAuth credentials, proxy URLs, loader injection variables, shell startup injection settings, and credential-shaped names are not inherited. The selected interpreter path, workspace, generation, and Host protocol values are synthesized by the manager.

This prevents ambient daemon secrets from crossing the normal spawn boundary. It does not protect secrets that the operator puts in an allowed variable, workspace file, command, package, or unrecognized external channel.

### Seatbelt and bubblewrap

The pure-stdlib sandbox adapter wraps workers with:

- macOS Seatbelt through `sandbox-exec`; or
- Linux bubblewrap through `bwrap`.

Before accepting a worker it performs a real probe for workspace write, private-temp write, outside-write denial, and raw-network denial when configured. An enforced sandbox broadly permits host reads needed by interpreters while applying targeted read denials for the OpenAI4S database, access token, worker-bootstrap secret, share and cluster credential directories (for both the configured data directory and the default `~/.openai4s`), the checkout `.env`, `~/.ssh`, `.netrc`, and `.pgpass`. Writes are confined to the session workspace and private temp. Linux uses a read-only root bind, selected read masks, and a private network namespace; the single-user policy deliberately retains the host PID namespace, while team-mode and WSL policies add a private one. Seatbelt applies explicit write/network policy and targeted read denials, and on macOS also denies reading other processes' arguments and environment.

On Linux, each of those data directories that exists when the Cell starts appears to it as an empty layer, with only the entries that hold no credential bound back, so a credential written there later cannot be read either. An entry that first appears at the top of a data directory after the Cell started shows only once its kernel restarts. On macOS the denials also cover the directories in which a daemon exchanges files with the helper of a compute provider. They go by the name, so a Cell cannot make such a directory either, and no `byoc:*` provider runs from inside a Cell there; `host.compute` is not affected, because the daemon starts that helper itself. A local kernel, dynamic tool, or package preinstall whose workspace is a data directory's `cluster-workspaces` or `shares` folder, or lies below one, is refused with `SandboxConfigurationError`.

`OPENAI4S_KERNEL_SANDBOX` accepts:

- `auto` — enforce after a successful test, otherwise warn and report unavailable while continuing unsandboxed;
- `enforce` — fail closed before worker startup;
- `off` — explicitly disable and report the boundary.

Any other value in this variable, or a value that is not recognized in `OPENAI4S_KERNEL_ALLOW_RAW_NETWORK`, keeps the kernel from starting.

A team-mode local Cell is stricter: its session read policy is an authorization boundary, so `auto` may not degrade, `off` is refused, and a missing backend or failed self-test prevents the Cell from starting. That policy additionally hides the whole data directory, other members' areas, and stale sibling kernel temp directories, and re-exposes only the current workspace, private temp, and exact read-only session inputs.

`OPENAI4S_KERNEL_ALLOW_RAW_NETWORK=1` is a host-global compatibility override. It should not be enabled routinely. Sandbox status belongs to an exact worker generation and remains `not_started` until a Python/R worker actually runs the test. The "Sandbox and permissions" panel of the Action Timeline shows what a running kernel measured. Diagnostics shows which network a new local kernel is expected to have, and says so when no Cell can run with the current settings.

This is a process containment layer, not a VM, seccomp policy, or tenant boundary. Host-side services and local compute jobs are outside it.

## Files, shell, and approvals

File capabilities resolve paths against the active session workspace and reject escapes. Secret-shaped targets such as `.env`, key files, and common SSH private-key names are blocked in the file-tool envelope, as is any path that descends through `.ssh`, `.aws`, `.gnupg`, `.docker`, `.kube`, `.azure`, `.config/gcloud`, or `.config/gh` below the workspace root. The sandbox is still important because static file-tool checks do not mediate arbitrary library calls when a worker is unsandboxed.

There is no registered native shell tool. `host.bash` asks the Host to authorize an exact command hash, canonical working directory, current worker generation, random challenge, and short expiry. The worker validates and consumes the capability once, then starts the subprocess itself; the Host does not execute that shell. The frame ID remains audit context rather than an additional consume-time binding. Static command and URL-domain checks are defense in depth, not a shell parser or complete path jail.

The permission broker resolves risk-bearing actions against SQLite-backed rules:

- `allow` proceeds;
- `deny` returns a recoverable error;
- `ask` persists a decision request and waits for a human or timeout.

An absent browser subscriber never silently approves. Headless execution defaults to deny unless `OPENAI4S_UNATTENDED_APPROVAL=allow` is explicitly set. Conversation/project/global rules persist; broad wildcard rules widen future authority. Switching branches leaves a conversation's rules as they are; a revert to a checkpoint, or its undo, brings back the rules of that time. The approval card defaults to `once`.

A wildcard allow for `bash`, other than the allow-everything `*`, answers only a command that the shell runs as one simple command. The check reads the command's text, not what a script or code does as it runs, so an allow for a command that runs code, such as `python3 *`, allows whatever that code does.

Package installs always ask. An `env_setup` or `host.env.create` card, or a `bash` pattern that installs packages, offers only `once`; no allow rule for them can be saved, and an existing one is ignored. An install is recognized however its words are quoted, and a saved `pip *` does not answer one. An install through `env_setup` or `host.env.create` accepts only index package names with optional extras and version clauses (no paths, URLs, or direct references), pins the packages already present, and runs in the session kernel's interpreter outside the OS kernel sandbox with a scrubbed environment.

A durable request is not an execution replay. A live decision can resume the exact blocked call. After daemon restart, approving a surviving request records that the old operation did not execute and requires an explicit fresh continuation/replan. A restart-only `once` grant is exact, expires after 15 minutes, and is consumed only by a matching new action. Stored approval payloads are never replayed as arguments.

## Classifiers and content screening

### Agent Cell classifier

`OPENAI4S_SAFETY` supports `off`, `heuristic` (default), and `llm`:

1. Code with no recognized risk token takes a static fast path to safe.
2. High-confidence attack signatures are blocked.
3. In `heuristic`, residual code with a risk token but no signature is allowed.
4. In `llm`, residual code is sent to a model; an unparseable answer is unsafe, but a missing key, model/transport exception, or outer gate exception fails open.

Only **agent-origin** Cells are classified. User Cells from the Notebook's manual-cell mode skip this classifier. The Web and CLI both apply the code classifier to agent Cells.

### Prompt-injection scanner

Selected Web, search, MCP, and tool-declared untrusted results are scanned. A hit prepends a warning or adds a warning field so the model treats the payload as data. Original content is retained. The scanner is therefore an annotation mechanism, not a content-security boundary. Its optional model pass and all scanner exceptions fail open.

### Biosecurity policy

The calibrated biosecurity prompt is included in CLI and Web system prompts when enabled. The separate trajectory screener runs in the pre-exec path of agent Cells on both the CLI and the Web Gateway; the Web path screens with the session's resolved model configuration. `BLOCK` prevents the Cell, and `ESCALATE` is advisory. No configured model or a screener exception returns `ALLOW`, so the screener is not an enforcement guarantee where no model is available to it.

### Python audit hook

The Python worker installs a CPython audit hook that targets `ctypes.dlopen` of shared objects from agent-writable roots. It is best viewed as one escape-pattern guard. It is Python-specific and does not mediate arbitrary syscalls, preloaded native dependencies, R, or host-side execution.

## Network policy

`web_fetch` applies its private-address guard on every manually handled redirect. It refuses loopback, private, link-local, reserved, multicast, unspecified, shared-address-space (`100.64.0.0/10`), and site-local targets, dials the addresses it checked, and refuses a redirect to a non-HTTP(S) scheme. Through an HTTP proxy the check applies to the local resolver's answer, so refusing private addresses is then the proxy's job. `OPENAI4S_ALLOW_PRIVATE_FETCH=1` is an explicit trusted-local override for the Host tools; it does not apply to the kernel egress proxy.

The egress mode is `OPENAI4S_EGRESS` when set, otherwise the mode saved on Settings → Network, otherwise `ask`:

- `ask` (default) — an agent `web_fetch` or `web_download` to a host outside the categories enabled on the Network page, including any redirect hop, raises the domain approval card; an unattended run is refused, naming the host and the setting. Loopback is never asked about, and Cell admission is unchanged.
- `allowlist` — those requests are refused unless the host is in an enabled category or was granted through `request_network_access`; statically visible URL domains in authorized `host.bash` commands are checked; and a new Python/R Cell is admitted only when its kernel has measured a raw-network block (`enforced`, self-test passed, `network_policy=blocked`), otherwise it ends with `egress_boundary_unavailable`. Remote kernels are always refused.
- `off` — no application policy. An unrecognized `OPENAI4S_EGRESS` value is treated as `off`.

In single-user mode, a Cell under an enforced Seatbelt sandbox, or bubblewrap outside WSL, reaches HTTP(S) in `ask` or `allowlist` mode through a daemon-run forward proxy: on macOS through one loopback port the profile re-opens, on Linux through a unix socket bridged into the Cell's private network namespace. The proxy requires a per-kernel token, serves `CONNECT` and absolute-form `http://` to ports 80 and 443 only, decides each host with the same categories and grants as the Host tools, resolves an allowed host once and refuses answers that are not globally routable, and logs the host and decision to `<data_dir>/logs/events.log`. In `ask` mode a request to another host waits on the same domain approval card; in `allowlist` it receives a 403. Team-mode and WSL kernels get no proxy and therefore no network, and a loaded `host_only` Skill pauses the proxy for its kernel. An allowed host remains a data channel, and `CONNECT` tunnels are not inspected.

`OPENAI4S_ALLOW_NETWORK=0` disables the Web/search helpers and the kernel proxy, but model/provider traffic and other host-side integrations have their own paths. Deployment-wide egress control belongs at the OS/network boundary.

## Data and secret exposure

The agent can issue read-only queries through `host.query`, but the Store rejects writes and denylisted internal/secret-bearing tables. The denylist includes model settings, connectors, managed endpoint credentials, memories, Host-call logs, permission records, raw Action Ledger and execution attempts, kernel generations, capability/Skill state, delegation state, branches/checkpoints, recovery records, team accounts, login sessions, governance and audit tables, usage metering, orchestration state, and the RL runtime's control tables. This is an application guard, not a general SQL information-flow proof.

Credentials saved through the UI (model profiles, search keys, connector environment values, compute-provider secrets, and object-storage keys) are held by a SecretBroker: the database row stores an opaque `secret://v2/...` reference, and the value lives in the system keychain (macOS `security`, Linux Secret Service) after a round-trip self-test, or is injected through environment variables. `OPENAI4S_SECRET_STORE=auto` fails closed when neither is available; the database holds plaintext only when `plaintext` is selected explicitly or a legacy key could not be migrated. API responses return key names and `has_api_key`, never values.

`host.credentials.set(name, value)` stores plaintext only in an in-memory vault. Credential get/list calls are not written to the Host-call log; set arguments are redacted; replay recording skips set. Other user content can still contain secrets, so protect the database, logs, workspaces, Artifacts, compaction history, exported Notebooks, and portable Session packages according to their contents.

The default Notebook is a read-only execution trace. Manual cells are a Settings → General switch, off by default and stored in settings; `OPENAI4S_NOTEBOOK_REPL=1` forces them on. In team mode only an administrator changes the switch. While it is off, the `kernel/*` routes `execute`, `restart`, `stop`, `start`, and `interrupt` return 403; `kernel/install` and `kernel/env` stay available. Agent and user execution still share exact FIFO ownership and cancellation, but enabling manual cells expands who can submit code.

## Remote-compute boundaries

`host.compute` and the purpose-built SSH science services are [Partial/Prototype](compute.md), not a production scheduler or hardened tenant boundary. Remote credentials, provider code, containers, SSH accounts, outputs, and remote retention need separate review. An SSH alias named by the agent must be registered or present in the user's `~/.ssh/config`.

The host execs the BYOC helper with an exact allowlist of daemon environment variables (command resolution, locale, temporary directories, TLS trust stores, proxies, and the docker CLI and credential-helper variables), so no other daemon variable reaches it, whatever its name. Proxy URLs pass whole, including any user name and password in them. Inside the helper, provider secrets are scrubbed in two stages:

1. before loading a provider module, a baseline removes credential-shaped names and known cloud/provider prefixes;
2. before reading the credential from stdin/fd 3, the resident runtime re-scrubs using the loaded provider's declared prefixes.

The credential itself is not placed in the helper environment. The in-helper scrub is **name-based**: a secret that reaches the helper under an unrecognized variable name can remain visible to provider import-time code. Provider modules are trusted extension code and should be reviewed before use.

`OPENAI4S_COMPUTE_CONFINEMENT` (default `auto`) runs the helper inside Seatbelt or bubblewrap: the user's home is out of reach, writes are confined to the job's stage directory, and on macOS keychain services are denied. The network is deliberately not isolated, because calling a provider's API is the helper's job. `enforce` refuses every `byoc:*` operation where no boundary can be established; `auto` degrades visibly in those cases; `off` skips the wrapping.

Docker can mount the home directory for whoever talks to it. On Linux its default socket is therefore hidden from the helper, and on macOS only the helper of the built-in NVIDIA provider can connect to it. A provider of your own that needs Docker works with a daemon that listens on TCP, or without the boundary (`off`). Neither the OpenAI4S daemon nor the next helper follows a link that a provider leaves in the directory it shares with that daemon, or in place of that directory.

The remote capability registry stores SSH aliases and service metadata, not private keys. `host.fold` and `host.score_mutations` return errors when a service is absent or produces no parseable result; they do not synthesize scientific output. A capability registration probe currently proves a path/executable check, not scientific correctness or ongoing service health.

## Team mode and session sharing

### Team mode

Team mode (`OPENAI4S_TEAM_MODE=1`, off by default) adds accounts with roles, per-session ownership with project or private visibility, and a `/login` page whose session cookie replaces the machine token for browsers. Frame- and Artifact-addressed routes answer 404 to a caller who may not see the session, and owner-level lifecycle mutations are a separate check from read access. Uploads, DataPro results that the server keeps, and annotations are checked by what the request body names. A member can put a file only into a session they control, a project in which they could start a session, or the shared `default` project, and an annotation only on a file of a session they may see. Anything else is refused: 404 for what they may not see, 403 `owner_only` for a session they may only read. `default` is open to every member until an administrator lists members on it or a guest redeems an invite for it; then it takes files only from those listed and from whoever owns a session in it. A member's personal LLM key is sent only to that provider's registered HTTPS, non-local endpoint; otherwise the configuration's own credential is used. Team kernels run under the stricter sandbox policy described above and get no egress proxy.

Team mode does not make the daemon safe to expose. Keep the bind on loopback and reach it through an SSH tunnel or a TLS reverse proxy that rewrites `Host` to the loopback upstream, with the external origin listed in `OPENAI4S_TRUSTED_PROXY_ORIGINS`. Use separate OS accounts, containers, or VMs when members are mutually hostile: ordinary files the daemon account can read outside the managed roots stay readable to a Cell.

### Session sharing

Session sharing (`openai4s share`, off by default) publishes a read-only snapshot through a relay the operator runs; the daemon dials out over WSS and never binds a public port. A visitor reaches only bytes captured at share time by the Session-package export pipeline, whose secret scan fails the publish closed. The snapshot carries the current branch and no checkpoints, saved memories, permission or capability state, API keys, or live kernel, and the share surface does not proxy any Gateway route. The link is a bearer credential, the relay sees plaintext, and the publisher token grants no local-daemon access. A share with an expiry stops being served the moment it expires. Imported shares stay quarantined and view-only until an explicit fresh restart.

## Known security limits

- Team mode adds accounts and per-session visibility, but it is not a hardened public multi-tenant service or a same-UID host sandbox.
- The access token is one process-wide credential, required on every bind; it is not per-user identity, TLS, or a public-service login.
- `auto` sandbox mode may run single-user workers unsandboxed.
- The sandbox broadly permits host reads, and the single-user Linux policy retains the host PID namespace.
- Classifiers, injection scanning, and biosecurity screening have documented fail-open/advisory paths.
- The default egress mode `ask` asks per host rather than blocking; `off` and unrecognized values check nothing; the policy covers selected Host paths and the kernel egress proxy, not every daemon-side connection, and an allowed host is still a data channel.
- User Skills, dynamic tools, scientific packages, MCP servers, provider modules, and remote wrappers are executable extension surfaces.
- Local compute jobs run outside the Python/R sandbox.
- Remote compute job rows are durable, but the provider lifecycle is not a scheduler-grade security boundary.

Use `OPENAI4S_KERNEL_SANDBOX=enforce`, a dedicated account, loopback-only access, narrow approvals, private data permissions, and tested backups for the strongest currently supported posture.
