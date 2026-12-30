---
title: Web App API
description: Descriptive HTTP and WebSocket contract implemented by the local workbench Gateway.
outline: deep
status: current
audience: [contributors, operators]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Web App API Contract (as implemented)

> Verified against repository revision `b8ae8e966` on 2026-12-29. This is a
> descriptive implementation contract, not a stable public Internet API.

This document records the **actual** HTTP/WebSocket contract between
`openai4s/server/gateway.py` (backend) and the workbench frontend (source in
`frontend/`, served from `openai4s/server/webui/dist/`; the frozen
`openai4s/server/webui/app.js` UI is served only with `OPENAI4S_WEBUI=legacy`),
including known warts and gaps. It is descriptive, not aspirational: every
claim below maps to the Gateway/frontend or to a focused service they compose
(notably the execution coordinator, session-domain, workbench-state, and
permission services). If you change that public surface, update this document.

Scope note: this covers the **gateway** started by `openai4s serve` /
`./start.sh`, which is the only HTTP surface the package serves. The former
minimal `openai4s/server/daemon.py` server and its `/run` endpoint have been
removed.

## 1. Transport and general behavior

- Server: stdlib `http.server.BaseHTTPRequestHandler`, `HTTP/1.1`
  (`protocol_version = "HTTP/1.1"`), hand-rolled WebSocket upgrade on
  `/api/v1/ws`. Default bind `127.0.0.1:8760`.
- **REST lives under `/api/v1/*` (contract v1).** The handler strips the
  `/api/v1` prefix and matches the remainder (`sub`). Focused
  `server/*_routes.py` modules export declarative `RouteSpec` tables, while the
  rest is still the long `if`/`re.fullmatch` chain in `Handler._api`;
  `server/contract.py` unions both into the route inventory. There is no
  OpenAPI spec.
- **There is no unversioned surface and no legacy alias.** Any path under
  `/api/` that is not `/api/v1/` returns `404` with a JSON body naming
  `api_root`, rather than falling through to the SPA shell.
- **Every error response is `{"error", "code", "status", "request_id"}`** plus
  any route-specific diagnostic fields. `code` is the machine-readable
  contract; match on it, not on the human `error` text. `request_id` matches
  the `X-Request-Id` response header and the structured log line. Success
  bodies are not wrapped in a `{data: …}` envelope.
- **WebSocket events carry a monotonic `seq` per root frame.** A client resumes
  with `{"type":"view_session","root_frame_id":…,"since_seq":N,"epoch":E}` and
  receives only events after `N`. `replay_begin` reports `from_seq`, `to_seq`,
  this daemon run's `epoch`, and `gap: true` when the capped buffer no longer
  reaches back to `N+1` or the cursor belongs to an earlier daemon run; the
  client then refetches the session over REST. Only broadcast events are
  sequenced; subscribe-time snapshots and replay control frames carry no `seq`.
- The frontend is a single-page app. `/`, `/index.html`, and any unknown
  non-API `GET` serve the SPA shell (`webui/dist/index.html`, or
  `webui/index.html` with `OPENAI4S_WEBUI=legacy`) to support deep links;
  `/static/*` is the static tree. Unknown non-GET, non-API paths return
  `404 {"error": "not found"}`.
- All JSON responses are `application/json; charset=utf-8` with
  `Cache-Control: no-cache` and an explicit `Content-Length`.
- Request bodies are JSON except the explicitly documented Session-package
  import and verify routes, which consume raw ZIP bytes. `Handler._body()`
  accepts an empty body, but an unparsable one is rejected with
  `400 malformed_json` and a body that parses to something other than an object
  with `400 invalid_body_type`.
- Query strings are parsed with `parse_qs` (every value is a list;
  handlers read `q.get("x", [default])[0]`).

### Authentication and CSRF

- **CSRF/origin guard:** every mutating request (`POST`/`PUT`/`PATCH`/`DELETE`)
  to `/api/v1/*` whose `Origin` header is present and whose netloc differs from
  the `Host` header is rejected with `403 {"error": "cross-origin request
  refused"}`. Requests without an `Origin` header (curl, same-origin fetches)
  pass.
- **Token gate — on for every bind, including loopback.** All paths except
  `/health`, `/api/v1/auth/status`, the single-use-code `/signin` page, and the
  separately authorized sandbox-grant preview route require a credential: the
  `os_token` cookie, `Authorization: Bearer <token>`, or the
  `X-OpenAI4S-Token` header. Header values are compared in constant time. A
  token with a non-ASCII character is a mismatch (`401`).
- **`?token=` bootstraps the root page only.** A `GET` for `/` or
  `/index.html` with a valid token responds `303` with the cookie set and
  redirects to the same page with the token stripped. A token in the query
  string is not accepted on other paths, deep links and `/preview/…`
  included. A `token` query parameter on a mutating request is refused with
  `401` even when the request also carries a valid cookie or header.
- The token is minted once into `<data_dir>/access-token` (owner-only) and
  survives restarts; the browser cookie lasts 30 days. The CLI reads the same
  file, or `OPENAI4S_TOKEN` when the daemon runs under another account, and
  `openai4s url` prints a fresh sign-in URL.
- **The gate cannot be disabled.** `OPENAI4S_REQUIRE_TOKEN=0` turned it off on
  loopback only in 0.2.x; since 0.3.0 the variable is ignored on every bind.
- `GET /api/v1/auth/status` is reachable without a credential so a client can
  discover that it needs one, and answers `{authenticated, auth_mode: "token",
  token_header}` — a mode string only, never any part of the token.
- With team mode on (`OPENAI4S_TEAM_MODE=1`, off by default) the browser signs
  in at `/login` with an account and a session cookie; see
  [Other route families](#other-route-families).

### Error envelope

- The backend error shape is the enriched envelope above — `{"error", "code",
  "status", "request_id"}` plus route-specific fields. Sources: a raised
  `GatewayError(code, message)` passes its author-written message through; the
  `_api` catch-all answers `404` carrying `path` and `method`.
- An **unhandled** exception never puts its own text on the wire. It is
  projected as `500 {"error": "internal error", "code": "internal_error",
  "status", "request_id"}`, and the original goes to the redacted diagnostics
  bundle. A secret store that failed closed answers `503` with
  `"code": "secret_store_unavailable"`.
- A request that waits in the session's queue, such as
  `POST /api/v1/frames/{fid}/kernel/start` behind a running Cell, answers
  `409 execution_cancelled` when a kernel stop or the closing of the session
  cancels it there, and `409 branch_changed` when the session has switched to
  another branch meanwhile. A message or a Cell that was
  cancelled there, and that the caller waits for, is answered `200`, and its
  result says `status: "cancelled"`.
- The workbench `api()` helper reads `body.error || body.detail`, so the
  Gateway's error text is shown. `detail` remains accepted for compatibility with
  external adapters.
- Some handlers still return errors **inside a 200 body** instead of an error
  status: `POST /api/v1/artifacts/{aid}/versions/{vid}/restore` maps a soft
  `{"error": …}` result to 404, but other handlers pass soft errors through as
  200. Do not assume "2xx ⇒ no `error` key". `POST
  /api/v1/connectors/{id}/call` no longer does this: a failing call answers
  `502 connector_failed`.

### JSON routes vs raw-bytes routes

Most routes return JSON. The exceptions return **raw bytes** with a guessed
or stored `Content-Type`:

| Route | Body | Notes |
| --- | --- | --- |
| `GET /` , `GET /index.html`, unknown non-API GET | HTML | SPA shell from `webui/dist/index.html` (or `webui/index.html` with `OPENAI4S_WEBUI=legacy`). |
| `GET /static/<rel>` | file bytes | Path-traversal-guarded; 404/403 as JSON. |
| `GET /api/v1/artifacts/{ident}` | artifact bytes | Compatibility (mutable-head) route. `ident` may be a **version_id, artifact_id, or filename** (in that resolution order: `store.resolve_artifact_path` tries `artifact_versions.version_id` first, then `artifacts.artifact_id` → its latest version; the handler falls back to a filename lookup, which answers only when a single artifact has that name, with its latest saved version). `Content-Type` comes from stored metadata, else guessed from the filename. It may read the live workspace file for a version that has no snapshot. The unversioned `/api/artifacts/{ident}` form that 0.2.0 wrote into stored messages is a 404 on the server; the workbench rewrites it to this route. |
| `GET /api/v1/artifacts/versions/{version_id}` | immutable version bytes | Canonical exact-version route used by completion links, pinned Viewer tabs, the editor's baseline read, and Notebook outputs. It resolves that exact version row or 404 and never falls back to an artifact id, a filename, or the live workspace path. It serves only the version's snapshot, after the team-scope check, once its size and SHA-256 match the record. A missing, corrupt, or untrusted snapshot answers `404 artifact_version_unavailable`; a read the daemon cannot stage answers a retryable `503 artifact_read_staging_failed`. |
| `GET /api/v1/frames/{fid}/artifacts.zip` | ZIP bytes | Current Artifact versions for one session. |
| `GET /api/v1/projects/{pid}/artifacts.zip` | ZIP bytes | Current Artifact versions across one project. |
| `GET /api/v1/frames/{fid}/notebook/export?language=&variant=` | `.ipynb`, ZIP or Markdown bytes | `python`/`r` returns one Notebook; omitted/`bundle` returns the Python Notebook, the R one only when the branch has R cells, and a manifest; `markdown` returns one `.md` with both languages in execution order. `variant=clean` returns the cleaned Notebook the workbench downloads by default. |
| `GET /api/v1/frames/{fid}/session/export` | Session ZIP bytes | Deterministic `application/vnd.openai4s.session+zip`; carries schema and SHA-256 headers. |
| `GET /preview/{ident}` | artifact bytes | Same resolution, but `Content-Type` is **forced** to `text/html; charset=utf-8`; `ident` may also be a version id, which pins that version. This app-origin preview stays script-free under a response CSP sandbox, including direct navigation. Not under `/api`. |
| `GET /sandbox/{grant}/preview/{ident}` | grant-scoped artifact bytes | Executable HTML is served only on the alternate loopback origin signed into the grant, with the minting app origin as its only framing ancestor. The root-frame scope and deadline are checked before any bytes are served; no session cookie is required or set. Invalid or expired grants, a wrong `Host`, foreign-frame Artifacts, and non-GET methods return 404. Grants are temporary bearer URLs. |
| `GET /ketcher` | HTML | Authenticated first-party document on the app origin. With the artifact-workbench flag (`OPENAI4S_STAGE9_ARTIFACT_WORKBENCH`) off it is a placeholder; with it on it wraps vendored Ketcher 3.7.0 plus an Artifact save/load bridge. |

**Wart:** when a raw-bytes route fails (artifact missing) it responds with a
*JSON* body `404 {"error": "artifact not found"}` — a consumer streaming the
response to disk gets a JSON document.

Note the overlap on `GET /api/v1/artifacts/…`: the specific matchers
(`/lineage`, `/environment`, `/versions`, …) are tried first; the final
`re.fullmatch(r"/artifacts/(.+)")` + GET catch-all serves bytes, and because
it matches `.+` (slashes included) it also catches any otherwise-unmatched
GET under `/api/v1/artifacts/`.

## 2. REST routes

All paths below are under `/api/v1` unless stated otherwise. "→" describes the
success response body. Serializer shapes are in §4. Several routes below are
owner/admin-only or admin-only when team mode is on; a single-user daemon has
no such distinction.

### Identity / config / meta

| Method & path | Behavior |
| --- | --- |
| `GET /health` (not under `/api`) | Public projection `{"status":"ok","model","version","uptime_s","rss_mb","active_sessions","sandbox":{"mode","active","backend"}}`. Exempt from the token gate and deliberately omits host filesystem paths, hosts, and ids. |
| `GET /me` | Local identity: `{"user_id":"local-dev","email":null,"provider","has_api_key","shared_api_key":false,"auth_mode":"token"}`. Behind the credential gate (401 without one). |
| `GET /auth/status` | `{"authenticated":bool,"auth_mode":"token","token_header":"X-OpenAI4S-Token"}`. Exempt from the gate; `authenticated` says whether *this* request carried a valid credential. |
| `GET /csrf` | `{"csrf_token":"local"}` (a stub; the real CSRF defense is the Origin check). |
| `GET\|POST\|PUT\|PATCH /config/llm` | GET → `{provider,model,base_url,has_api_key}`. Write → persists `provider`/`model`/`base_url`; `api_key` only overwrites when non-empty; `clear_api_key:true` empties it. Changing provider without a replacement key also clears the old provider-bound credential → `{"ok":true,"has_api_key"}`. The raw key is never returned. |
| `GET /search?q=` | `{sessions:[{id,project_id,name,task_summary}], artifacts:[{id,filename,content_type,root_frame_id,project_id}], datapro:[{query,dataset_type,json_pointer,content,artifact_id,root_frame_id,project_id}]}`; empty `q` → empty lists. `datapro` searches indexed keys and scalars in successful DataPro results. |
| `GET /` (i.e. `/api/v1` or `/api/v1/`) | `{"service":"openai4s","ok":true}`. |

### Models and model profiles

Profile readiness (`ready` / `needs_key` / `needs_model` / `unsupported`) is
derived from stored state without contacting a provider; only the explicit
probe route spends the user's quota. A session binds the profile id **and**
revision it was sent with: a new revision is minted only when
`(provider, base_url, model)` changes, and a send against a revision that no
longer exists or whose credential no longer resolves is refused with
`409 model_revision_unavailable` rather than silently following the latest
configuration.

| Method & path | Behavior |
| --- | --- |
| `GET /models` | `{"models":{"default":[{id,name,description}…]},"default_model_id"}` — the live model first, then one entry per live saved profile keyed by its profile id (with `model`, `provider`, `base_url`, `revision`, `source`, and `vision`/`reasoning` tags). Built-in provider defaults are not listed. |
| `GET /models/default` | `{"default_model_id"}`. |
| `POST /models/default` (any non-GET) | Body `{model_id}`. A live profile id activates that profile; any other value is written to `llm_model` as a model name → `{"default_model_id"}`. A deleted profile's id → `404`. |
| `GET /model-endpoints/discover?force=1` | Explicitly probes the fixed loopback catalogue for Ollama, LM Studio, vLLM, and llama.cpp, with environment proxies disabled. Returns sanitized profile suggestions plus `mutated_settings:false`; it never accepts a caller-supplied URL and never creates or activates a profile. `force=1` bypasses the short in-process cache. A discovered endpoint is keyless, but vendor capabilities are not inferred: until an explicit override exists it uses conservative Code-as-Action (no inherited vision/tool/schema claim). |
| `GET /model-profiles` | Returns only user-saved profiles as `{"profiles":[masked…],"active_id","protocols":["chatgpt","claude","ark","stepfun","gemini","openai_responses","ollama"]}`; no default endpoints are seeded. Profiles are **masked**: `{id,name,provider,base_url,model,has_api_key,credential_source,readiness,capability_receipt,effective_capabilities,…}` — the API key is never echoed. |
| `POST /model-profiles` | Body `{name,provider,base_url?,model?,api_key?}`, where `provider` selects one of the seven protocols above; a missing `name`, an unsupported protocol, or a non-empty `base_url` that is not an absolute `http(s)://` URL → `400`; success → `201` masked profile. |
| `POST /model-profiles/discover` | Body `{provider,base_url?,api_key?}` → `{models,default_model,count,source}`: the model ids the endpoint actually serves. Saves nothing and echoes no credential; redirects and proxy variables are disabled. Instance configuration (admin-only in team mode). |
| `POST /model-profiles/{id}/probe` | The only route that contacts a provider for a saved profile. Refuses without contacting anything unless readiness is `ready`; returns the redacted provider result plus `capability_receipt` and `effective_capabilities`. |
| `POST /model-profiles/{id}/activate` | Copies the profile's fields into the live `llm_*` settings, moves it to the front of the list → `{"ok":true,"active_id","has_api_key"}`; unknown id → 404. Activating an Ark Agent Plan profile also saves its key as the Agent Plan Key used by DataPro and Doubao Search unless the user saved one there. |
| `PUT\|PATCH /model-profiles/{id}` | Partial edit; `api_key` only overwrites when non-empty; `clear_api_key:true` clears. A `base_url` that `POST /model-profiles` would refuse is `400` here too, and nothing changes. Editing the active profile also syncs the live settings → masked profile; unknown id → 404. |
| `DELETE /model-profiles/{id}` | Removes it (clears `active_model_profile` if it was active) → `{"ok":true}`. Deleting a nonexistent id still returns `{"ok":true}`. |
| `POST /frames/{id}/model-binding` | Re-pins an open session: with `{model_id}` to that live profile's current revision (the composer model selector), without a body to the active profile. The target's credential is checked before the old pin is dropped (`409 model_profile_needs_key`); a list that changed since it was shown is `409 model_selection_stale`. A turn already admitted keeps the pair it was frozen with. |

### Projects, notes, folders

| Method & path | Behavior |
| --- | --- |
| `GET /projects` | `{"projects":[project…],"total":n}` on an unparameterized request (compatibility full dump). With `q`, `limit`, `cursor`, or `offset` the envelope also carries `next_cursor` and `has_more`; `limit` is 1–100. Official clients page by an opaque keyset `cursor`; `offset` is honoured only for a compatibility window and cannot be combined with `cursor`. `q` searches project `name` and `description`. An illegal cursor is `400 invalid_cursor`. |
| `POST /projects` | Body `{name?,description?,context?,folder_path?}` → project JSON (with `conversation_count: 0`). `folder_path` binds an existing absolute local directory. |
| `GET /projects/{pid}` | Project JSON, or `{}` when not found (**not** a 404) — a compatibility shape. Team mode answers `404 project not found` for a project the caller does not participate in. |
| `GET /projects/{pid}/action-timeline?limit=` | Bounded cross-session safe Timeline projection with session labels. Non-integer, zero, or negative `limit` → `400 invalid_limit`; default 500, capped at 2000. |
| `GET /projects/{pid}/lineage?limit=` | Project-wide Artifact/version lineage graph with bounded nodes/edges. Same `invalid_limit` rule; default 2000, capped at 5000. |
| `PUT\|PATCH /projects/{pid}` | Updates `name`/`description`/`context`/`folder_path` → project JSON. An omitted `folder_path` preserves the binding; null/empty detaches it. An unknown id is `404 project not found` and nothing is written. |
| `DELETE /projects/{pid}` | Deletes project + frames, unlinks artifact files and session workspaces → `{"ok":true,"freed_files","freed_sessions"}`. While a remote job may still run in one of its sessions, the answer is `409 remote_jobs_running` and nothing is deleted, with the body and the `?leave_remote_jobs=1` of `DELETE /frames/{fid}`; jobs in sessions the caller may not see count in `live_jobs`, but `places` does not name these sessions. `409 project_history_save_failed` means that the history of a bound project folder could not be saved first; the project is kept. |
| `GET /projects/{pid}/notes` | `{"notes":[note…]}`. |
| `POST /projects/{pid}/notes` | Body `{content}` → note JSON. |
| `DELETE /notes/{note_id}` | `{"ok":true}`, also for an unknown id (team mode: `404` for a non-admin). |
| `GET /projects/{pid}/folders` | `{"folders":[…]}`. |
| `POST /projects/{pid}/folders` | Body `{name}` → folder row. |
| `PUT\|PATCH /folders/{fid}` | Rename → `{"ok":true}`. An unknown id is `404 folder not found`; a missing, blank, or non-string `name` is `400`. |
| `DELETE /folders/{fid}` | `{"ok":true}`, also for an unknown id (team mode: `404` for a non-admin). |
| `POST\|PUT\|PATCH /frames/{fid}/folder` | Body `{folder_id}` (or null) → `{"ok":true}`. |
| `GET /local-folders?path=&hidden=` | Directory picker over the daemon's filesystem: `{path,parent_path,entries:[{name,path}],truncated}`, directories only. A path outside the allowed roots is `403 project_folder_outside_roots`. |
| `GET /projects/{pid}/files?path=` · `GET /projects/{pid}/file?path=` | Read-only listing of a bound project folder and a bounded UTF-8 preview of one file (binary → 415). An unbound project is `409 no_project_folder`. |
| `GET\|POST /projects/{pid}/history` · `GET /projects/{pid}/history/{sid}` | Status, explicit save, and immutable revisions of the project folder's local `.openai4s/` history; saved records never restore execution authority. |
| `GET\|POST /example/session` · `GET\|POST /example/disciplines` | State of the bundled example analysis and the example sessions from other fields. A POST must carry `{"confirm": true}` (else `400 confirmation_required`) and seeds on a background thread. |

Project-folder binding, discovery, reads, and history require an authenticated
standalone daemon bound to loopback without trusted-proxy configuration; team
and non-local deployments return `403 local_project_folders_only`. Reads reject
traversal, symlinks, credential paths, and multiply linked files, and session
import does not restore folder grants.

### Frames (sessions) and turns

| Method & path | Behavior |
| --- | --- |
| `GET /frames?project_id=&limit=&cursor=&running=` | `{"frames":[…],"next_cursor":…,"has_more":bool}`. Keyset pagination, newest first; `limit` 1–200 (default 100); the cursor is opaque and an unreadable one is a `400`. Sessions nobody has used (no message, title, Cell, or file) stay hidden. Each row carries live `running`, `awaiting_approval`, and related state. |
| `POST /frames` | Body `{project_id,model?,reuse_empty?}` → frame JSON for a new root frame. `project_id` is required (`400 project_id_required`); an unknown project is `404`. `reuse_empty:true` returns the newest unused, idle root session in that project instead of creating another. |
| `GET /frames/{fid}` | Frame JSON, including the session's `model_profile_id` / `model_profile_revision` pin. An unknown or deleted id is `404 session not found`. |
| `PATCH /frames/{fid}` | Updates `name`/`task_summary`, broadcasts `frame_update` → frame JSON. An unknown id is `404` and broadcasts nothing. |
| `DELETE /frames/{fid}` | `{"ok":true}`. A sub-agent's frame is `404 not_a_session_root`, as on every route that acts on a session's live state. A deletion does not stop remote jobs, and afterwards no route lists them. While one may still run on any branch, the answer is `409 remote_jobs_running` and nothing is deleted; the body adds `live_jobs` and `places`, at most 10 of `{frame_id,frame_name,branch_id,branch_name,live_jobs,providers}`. `503 compute_record_unavailable` means that the record of jobs could not be read, and nothing is deleted either. `?leave_remote_jobs=1` deletes all the same, and the jobs go on. The jobs are counted again after the session's work has been stopped: a refusal at that point keeps the session, but what ran was stopped, what waited is cancelled, and its kernels are gone. `409 project_history_save_failed` keeps the session too. |
| `GET /frames/{fid}/messages?from=&limit=&branch_id=` | Branch-projected `{"messages":[{message_id,role,content,created_at,fork_checkpoint_id,artifact_refs,…}…]}`, with optional `annotations`, `attachments`, `memories`, `failure`, `cancelled`, `review_status`, `turn_id`, and `execution_id` fields where they apply. Omitted `branch_id` selects the durable active branch; its inherited prefix and post-Revert continuation are included, while sibling/abandoned rows remain only in the audit source. `from` (default 0) and `limit` (default 300) are real slice parameters. |
| `GET /frames/{fid}/steps` | `{"steps":[…]}` (persisted semantic steps); a finished step may carry structured `summary_parts`. |
| `POST /frames/{fid}/message` | Starts a turn. Body `{request}` (or `{input_data:{request}}`), optional `model`, `plan`, `explore`, `task_mode`, `annotation_ids`, `mentions`, `attachments`, `client_request_id`, `steer`. An unknown session is `404` before anything is queued. With `wait:false` → `202 {"status":"accepted","frame_id","job_id","execution_id","owner":{"kind","id"},"queue_position"}`; default (`wait` omitted/true) blocks for the turn result. A `client_request_id` (32 lowercase hex characters, `wait:false` only) makes the send a submission receipt that a client can look up after a lost response. A valid sole `finalize_response` is an Engine completion (even if an earlier step ran a Cell); `host.submit_output(...)` is the only completion emitted from inside a Python Cell. Ordinary prose/results and max-turn exhaustion are not success. |
| `GET /frames/{fid}/message-admissions/{client_request_id}` | Read-only receipt lookup: `admission_state` plus job, request, execution, branch, model binding, and refusal fields. It never submits. |
| `GET /frames/{fid}/execution` | Authoritative FIFO snapshot: `{root_frame_id,owner,queue,queued_count,active_count,closed,close_reason}`. Owner/queue entries include `execution_id`, `{kind,id}` owner, status, position, branch/language/generation and resource keys when known. |
| `POST /frames/{fid}/cancel` | Scoped cancellation. Body `{execution_id,owner:{kind,id}}` (or `owner_kind` + `owner_id`) and optional `reason` → `{ok,execution_id,owner,scope,…}`. Missing identity returns HTTP 400 with `error`; stale/mismatched identity returns `ok:false`. A queued cancellation does not affect the active owner, and a running ticket already `finalizing` returns `ok:false`. Cancelling a running agent execution also stops the background cells that turn launched (`background_stopped`). |
| `GET /frames/{fid}/status` | `{"frame_id","running","status","awaiting_approval","awaiting_answer",kernel:{…kernel status…}}`; `status` is the frame's stored status. |
| `GET /frames/{fid}/approvals` | Every approval request the session asked, oldest first, with its `state` (`pending\|allowed\|denied\|timed_out\|cancelled`) and the card fields. |
| `GET /frames/{fid}/background` · `POST /frames/{fid}/background/{exec_id}/stop` | The session's `host.exec_background` cells on this daemon (redacted previews only), and an exact stop of one of them (owner/admin only in team mode; `423` on a quarantined import). |
| `POST /frames/{fid}/feedback` | Body `{key,rating}` → `{"ok":true}`. |
| `GET /frames/{fid}/feedback` | `{"feedback":[…]}`. |
| `GET /frames/{fid}/session/export` | Raw deterministic Session-package ZIP with `X-Content-SHA256` and `X-OpenAI4S-Session-Schema`. It contains branch-owned messages, complete sanitized provider groups/wire state, Notebook and Artifact/lineage records, Revert cursors, evidence reviews, checkpoint plan/review/memory snapshots, exact-version completion deliveries, and optional `runtime/*.json` diagnostics; secret material is rejected. The text of memories from outside the session's project is withheld unless `?memories=all`. |
| `POST /sessions/verify` | Raw Session ZIP body → `200` verification report (`ok`, format, schema version, archive hash, problems). Reads only the archive and admits nothing. |
| `POST /sessions/import` | Raw Session ZIP body (not JSON, maximum archive 128 MiB) → HTTP 201 with new `{project_id,root_frame_id,active_branch_id,kernel_state:"ended",view_only:true,trust_state:"quarantined",explicit_recovery_required:true,…}`. The entire archive is preflighted as untrusted input, all identities are remapped, permissions are downgraded, review automation is disabled, and no Kernel/hook/package code starts. The quarantine is durable: frame-scoped mutations return HTTP 423 until the user calls `POST /frames/{fid}/recovery/actions/restart_fresh` with `{"confirm":true}`; read/export/delete remain available. |

### Plan mode

| Method & path | Behavior |
| --- | --- |
| `GET /frames/{fid}/plan` | `{"frame_id","plan_id","status","plan"}` (nulls when no plan). |
| `POST /frames/{fid}/plan/approve` | `202 {"status":"accepted","frame_id","job_id","request_id","execution_id"}` — execution runs as a queued turn behind any running one. |
| `POST /frames/{fid}/plan/resume` | `202` with the same shape; runs only a paused plan's unfinished steps. Any other plan status is `409 plan_not_paused`. |
| `POST /frames/{fid}/plan/revise` | Body `{changes}` (or `{feedback}`); empty → `400 {"error":"changes required"}`; else `202 {"status":"accepted","frame_id","job_id","request_id","execution_id"}`. |
| `POST /frames/{fid}/plan/discard` | Result of `runner.discard_plan` (synchronous). |

### Permissions

| Method & path | Behavior |
| --- | --- |
| `POST /frames/{fid}/decision` | Answers a pending `await_permission` prompt. Body `{decision_id,allow,scope?("once"),pattern?,message?}`. A live decision returns `{ok,decision_id,allow,scope,resolution_context:"live_thread",requires_continue:false,original_action_executed:null}` and wakes the exact blocked call. After daemon restart it returns `resolution_context:"after_restart"`, `original_action_executed:false`, and `requires_continue:true` for an approval; no stored arguments are replayed. A restart `once` approval also returns its exact-grant `continuation_expires_at` and `continuation_authorization`; broader scopes persist a standing rule. A network-access answer whose rule would match no request is `400 network_rule_refused` and leaves the prompt pending. Refusals carry `ok:false`, `error`, and a `code`: an unknown decision and one of another session are the same `404 decision_not_found`, a conflicting one is `409`, and an expired one is `410 decision_expired`. |
| `GET /frames/{fid}/permissions` | `{"root_frame_id","project_id","rules":{"global":[…],"project":[…],"conversation":[…]}}` — rules effective for that conversation, grouped by scope. |
| `POST /permissions` | Upsert a rule. Body `{scope("global"),scope_id?,frame_id?,tool("*"),pattern("*"),decision("ask")}`; when `scope_id` is omitted but `frame_id` given, the scope id is derived from the frame → `{"ok":true,"rule_id"}`. A `request_network_access` pattern is normalized to the host it names. |
| `POST /permissions/reset` | Re-seeds defaults → `{"ok":true,"rules":[…]}`. |
| `DELETE /permissions/{rule_id}` | `{"ok":true}`. |

### Image annotations (figure review)

| Method & path | Behavior |
| --- | --- |
| `GET /frames/{fid}/annotations?artifact_id=` | `{"annotations":[annotation…]}`. |
| `POST /frames/{fid}/annotations` | Body `{artifact_id,body` (or `text`)`,artifact_name?,x?,y?}` (`x`/`y` are 0–1 fractions; `rel_x`/`rel_y` accepted as aliases). Missing artifact_id/body → 400 → else `201 {"annotation":…}`. In team mode, an `artifact_id` that is no file the caller may see is `404`. The server binds the pin to the artifact's current version id and checksum; a file overwritten after the pin is refused on send as `version_changed`. |
| `PATCH\|POST\|PUT /annotations/{aid}` | Body `{body?,status?}` → `{"annotation":…}`. An unknown id is `404`, an unsupported `status` is `400 invalid_status`, and a pin that a turn holds is `409 annotation_reserved`. |
| `DELETE /annotations/{aid}` | `{"ok":true}`, or `409 annotation_reserved` while a turn holds the pin. |

### Kernel / notebook (per-session)

Kernel status and execution-log reads are lazy: they never start Python or R.
The first Agent/user Cell starts only the selected language; a native-tool or
`FinalizeAction`-only turn can complete with no kernel process.

| Method & path | Behavior |
| --- | --- |
| `GET /frames/{fid}/execution-log` | `{"kernels":[id…],"entries":[cell…]}`; entries include stable `producing_cell_id`, `cell_index`, session-monotonic `state_revision`, attempt-derived `generation_id` (nullable for legacy rows or when no worker was acquired), `kernel_id`, `language`, `origin`, source/output/error, files/figures, usage, immutable retry metadata when recorded, an optional `inlined_script` when the Cell only ran a workspace script, and `egress_blocked` (how many of the Cell's requests the kernel egress proxy refused). |
| `POST /frames/{fid}/kernel/execute` | Body `{code,language?,execution_id?,client_request_id?,wait?}` where language is `python` (default) or `r`. Default/`wait:false` returns HTTP 202 `{status:"accepted",job_id,execution_id,owner,queue_position}` immediately, so a queued cell remains addressable. `wait:true` blocks for the completed FIFO-owned Cell result. The shipped Notebook sends a `client_request_id` submission receipt instead of an `execution_id`; `GET /frames/{fid}/kernel/admissions/{client_request_id}` reads it back. Execution always appends and never edits history. |
| `POST /frames/{fid}/kernel/restart` | → `{"ok":true,"status":"restarted","generation","generation_id","frame_id"}` + `kernel_status` WS event. Owner/admin only in team mode. |
| `POST /frames/{fid}/kernel/stop` | → `{"ok":true,"state":"stopped"\|"none","frame_id","cancelled_queued":[…]}`. The stop also cancels the messages and Cells that wait in the session's queue; `cancelled_queued` holds their execution ids, without the running one. Owner/admin only in team mode. |
| `POST /frames/{fid}/kernel/start` | → `{"ok":true,"state":"running","generation","frame_id",…}`. Owner/admin only in team mode. |
| `POST /frames/{fid}/kernel/interrupt` | Exact ticket stop. Body `{execution_id,owner:{kind,id}}` (or owner aliases) identifies one ticket. Only a *running* ticket is interrupted, and only through its frozen lease; a queued ticket stays queued and the call returns `ok:false` (use `POST /frames/{fid}/cancel` to remove it), as does a ticket already `finalizing`. The result's `interrupted` flag says whether a lease was actually signalled. Missing identity returns HTTP 400; stale/wrong-owner requests return `ok:false`. The shipped Notebook Stop control selects only `user_repl` tickets. Owner/admin only in team mode. |
| `GET /frames/{fid}/kernel` | Kernel status: `{frame_id,state("none"\|"running"\|"stopped"\|"ended"),alive,generation,generation_id,generation_ordinal,last_activity_at,ended_reason,turn_running,cell_count,manual_stop,repl_enabled,env:{name,language,python_version,pending,kernel_id}}`. `repl_enabled` is the manual-cells switch: `OPENAI4S_NOTEBOOK_REPL` forces it on, otherwise `GET /notebook/settings` decides. |
| `GET\|PUT /notebook/settings` | The Settings switch for manual Notebook cells: `{repl_enabled, env_forced, can_change}`. Instance-wide; the PUT is admin-only in team mode. |
| `POST /frames/{fid}/kernel/install` | Body `{packages:[…]}` or `{package}` (+`restart`, default true) → pip-install report (`{ok,installed,…,restarted}`). Admin only in team mode. |
| `GET /frames/{fid}/environments` | `{"environments":[…],"current","current_r","default","pending","runtimes"}`; `runtimes` says what each language actually runs in, without paths. |
| `POST /frames/{fid}/kernel/env` | Body `{env}` (or `{name}`) — switches the kernel to a prebuilt env (restart) → `{"ok":true,"state","env","generation","language","python_version","frame_id"}`. An R-only env retargets the session's R cells instead. Owner/admin only in team mode. |

**Notebook REPL gate:** the Notebook is a **read-only execution trace** by
default. The mutating `kernel/*` routes — `execute`, `restart`, `stop`,
`start`, `interrupt` — return `403 {"error":…}` unless manual cells are on
(Settings → General, `PUT /notebook/settings`, or `OPENAI4S_NOTEBOOK_REPL`).
`kernel/install` is intentionally not gated: it backs Settings → Compute rather
than arbitrary Notebook execution. Neither is `kernel/env`, which runs no
code. The read-only `GET /frames/{fid}/kernel` and
`GET /frames/{fid}/execution-log` stay available. The REPL flag is not an
authorization grant: in team mode only a session's owner or an admin may stop,
restart, start, interrupt, or change its runtime environment.
`GET /frames/{fid}/kernel` reports the current state in `repl_enabled`. When
enabled, the shipped UI provides multiline Python/R input and Shift+Enter;
every submission appends a Cell through the same FIFO coordinator as Agent and
lifecycle work.

**`kernel_id` runtime segment:** the `kernel_id` returned by the kernel and
execution-log routes now carries the runtime segment — `python` for the
default env, `python — struct` / `python — phylo` etc. when the agent has
switched conda env — so per-cell rows label which environment they ran under.
`state_revision` currently reuses the durable session Cell ordinal. It is a
state-change cursor used for stale/read-only UI labeling, not serialized
variable state and not evidence that an older in-memory namespace is
recoverable. `generation_id` is the UUID bound to the execution attempt rather
than a value reconstructed from this display label.

### Scientific session workbench

These routes are thin Gateway adapters over `SessionDomainService` and
`SessionWorkbenchStateService`:

| Method & path | Behavior |
|---|---|
| `GET /frames/{fid}/action-timeline?branch_id=&before_ordinal=&after_ordinal=&limit=` | Researcher-facing Action Ledger projection. `limit` defaults to 500 and must be 1–500. Without a cursor it returns the latest window; `before_ordinal` moves older and `after_ordinal` moves newer. Cursors must be non-negative and mutually exclusive (invalid values → 400). Fields are bounded/redacted and raw arguments/provider wire state are omitted. Canonical usage is included; `cost` is non-null only when explicit deployment price metadata was recorded. A declined request reads `status: "denied"`. Response metadata includes `count`, `total_count`, `truncated`, `has_earlier`, `has_more`, `first_ordinal`, and `last_ordinal`. |
| `GET /frames/{fid}/execution-queue` | Alias of the authoritative execution snapshot (`/execution`); queued items also carry `held`. `POST …/execution-queue/resume` and `POST …/execution-queue/{execution_id}/steer` resume a held queue and mark a queued message for insertion at the running turn's next step. |
| `GET /frames/{fid}/context` | Safe token-composition projection: totals/limit, message count, handoff/compaction state (including the compaction trigger ratio and threshold), and text/image/tool/wire token layers; no message content. |
| `GET /frames/{fid}/security` | Aggregate sandbox self-test projection plus per-language `sandbox.runtimes[]`, durable-permission pending count, and Notebook interactive flag. Python-only and R-only sessions report the worker that actually ran; before either worker starts, state is truthfully `not_started`, not inferred. |
| `GET /frames/{fid}/delegations` | Safe durable child-agent tree, shared spawn budget, progress/terminal status with a machine-readable `task_status` and `stop_reason`, enforced override summary, and steering delivery counters. Result/output bodies and steering text are excluded from the browser projection. |
| `GET /frames/{fid}/branches` | Branch tree plus checkpoints and capability descriptors. A GET does not create the initial branch/checkpoint. |
| `GET\|POST /frames/{fid}/checkpoints` | List or create immutable checkpoints. `/branches/checkpoints` is an alias. POST accepts `branch_id`, `reason`, `expected_head`. `branch_id` is the branch the caller shows: when another one is open, the answer is `409 branch_changed` and nothing is done. |
| `POST /frames/{fid}/branches/fork` | Body must select exactly one of `from_checkpoint_id`, `from_cell_id`, or `from_message_id`; optional `name`. Cell/message sources resolve only through an exact boundary checkpoint in this root session. Old history without one returns 409. `before_source: true` (with `from_message_id` only) forks from the checkpoint taken just before that question. The new branch has an independent workspace and remains inactive/view-only. |
| `POST /frames/{fid}/branches/{branch_id}/activate` | Exact FIFO lifecycle mutation. Stops the old branch runtime, keeps the branch it leaves in an internal checkpoint when it has changed, atomically selects the requested branch/checkpoint side-state, and returns `status: active\|partial\|failed` plus per-dimension apply/recovery details. The files in the opened branch's folder are never written over: `dimensions.workspace` counts the changed, missing, and new ones, and `dimensions.artifacts.missing` names the files deleted since the checkpoint. The session's own permission rules and its own Skill and specialist switches stay as they are (`applied:false`). While a background Cell runs, the answer is `409 trusted_capture_busy`. It never mutates the old branch history. |
| `DELETE /frames/{fid}/branches/{branch_id}` | Deletes a branch that is neither the active one nor the main line → `{ok,root_frame_id,branch_id,deleted_at}` plus a `branch_deleted` event. The branch is tombstoned, not erased: it leaves the branch list and can no longer be activated. `404 branch_not_found`; `409 branch_active`, `branch_main_line`, or `session_busy`; and, while a remote job may still run on this branch, `409 remote_jobs_running` as for `DELETE /frames/{fid}`. |
| `POST /frames/{fid}/revert/preview` | Body `{target_checkpoint_id,branch_id?}` → `{preview}` including workspace/message/action/Notebook/artifact/env/permission/capability differences and conflicts. `capabilities` names only the Skills and specialists that were turned on or off for the session itself. `/branches/revert-preview` is an alias. |
| `POST /frames/{fid}/revert/apply` | Conflict-checked append-only revert, invalidates live kernels, returns 409 when it cannot safely apply. Project memories are shared, so a revert undoes only this session's own memory changes since the checkpoint. It restores the permission rules and the Skill and specialist switches that the checkpoint recorded for the session itself. `projection.artifacts.missing` names the files deleted since the checkpoint. When `branch_id` is not the open branch, the answer is `409 branch_changed`. `/branches/revert` is an alias. |
| `POST /frames/{fid}/revert/undo` | Body `{revert_checkpoint_id,branch_id?}` — reverts to the recorded pre-revert checkpoint, with the same conflict check and `409 branch_changed`. |
| `GET /frames/{fid}/revert/operations` | Durable revert operation history. |
| `GET /frames/{fid}/recovery` | Safe Recovery Journal status projection. |
| `GET /frames/{fid}/recovery/actions` | Describes five choices on the current root branch: ticketed mutations `restore`, `retry`, and `restart_fresh`, plus the non-mutating guidance choices `inspect_log` and `continue_view_only`. |
| `POST /frames/{fid}/recovery/actions/{restore\|retry\|restart_fresh}` | Runs the advertised verified-recovery action under an exact recovery execution ticket. `restart_fresh` requires `{"confirm":true}` and never claims namespace restoration. |
| `GET /frames/{fid}/kernel/variables?language=python\|r` | Bounded idle-only Variable Inspector projection. It never starts a stopped language worker and returns explicit Busy/Restoring/Ended/Not Started states. |
| `GET /frames/{fid}/notebook/export?language=&variant=` | Raw deterministic `.ipynb` for `python`/`r`; omitted or `bundle` returns a stable ZIP with the Python Notebook, the R one only when R cells exist, and a manifest; `markdown` returns one `.md` in execution order; `variant=clean` returns a cleaned, re-runnable Notebook. In both `.ipynb` forms each Cell that ran carries `metadata.openai4s.output_versions`, the `{filename,artifact_id,version_id}` of each file it left behind; an empty list means that no version is confirmed. Includes `Content-Disposition` and `X-Content-SHA256`. |
| `GET /frames/{fid}/session/export` | Raw deterministic, manifest-hashed Session package. |
| `GET /renderers` | Safe scientific renderer descriptor catalog, including a read-only `notebook` renderer for saved `.ipynb` files. |
| `GET /artifacts/{aid}/renderer?version=&root_frame_id=` | Selects a version-bound renderer descriptor plus immutable checksum/size/provenance metadata; it never executes Artifact content. |
| `POST /artifacts/{aid}/sandbox-grant?version_id=` | Mints the signed, expiring grant used by `GET /sandbox/{grant}/preview/{ident}` (§1). |

The Timeline UI requests the latest 500 records first. When `has_earlier` is
true it exposes an explicit control that requests
`before_ordinal=<first_ordinal>&limit=500`, merges by durable group identity,
and keeps a maximum of 2,000 records without dropping the latest window.

The Notebook header and provenance execution view download the clean form of the
Notebook export route. Their menu also offers the raw bundle, the separate
Python and R files, the Markdown form, and the executed sources
(`GET /frames/{fid}/execution-sources/export`).

### Artifacts

| Method & path | Behavior |
| --- | --- |
| `GET /frames/{fid}/artifacts` | **Bare array** of artifact JSON; rows also carry `exists` (false when the workspace file the current version came from was deleted), `version_count`, and `version_number`. |
| `GET /projects/{pid}/artifacts` | **Bare array** — every artifact across the project's conversations. |
| `GET /frames/{fid}/artifacts.zip` | Raw ZIP of the session's current Artifact versions. |
| `GET /projects/{pid}/artifacts.zip` | Raw ZIP of current Artifact versions across the project. |
| `GET /artifacts/{aid}/lineage?version=` | `{"artifact_id","filename","interactions":[{kind:"cell",…}\|{kind:"save",at}],"dependency_mappings":{"inputs":[…]}}`, plus optional `producer` and `capture_observations` projections. Unknown artifact → the base shape with nulls/empties, HTTP 200 (**not** 404). |
| `GET /artifacts/{aid}/environment?version=` | Env snapshot captured for the producing run, `{"source":"captured",…}`. An explicit missing/foreign version is `404 artifact_version_not_found`; a valid version without a recorded snapshot is `404 environment_snapshot_unavailable`. Only an unversioned request may fall back to a live freeze `{"source":"live",…}`. |
| `POST\|PUT\|PATCH /artifacts/{aid}/priority` | Body `{priority:int}` → `{"ok":true,"artifact":…\|null}`. |
| `GET /artifacts/{aid}/versions` | `{"versions":[{version_id,filename,ordinal,is_latest,size_bytes,content_type,checksum?,producing_cell_id?,created_at,snapshot_available,vector_twin,retrieval_source?}…]}`. `snapshot_available` says whether the exact-version route can serve the version. |
| `POST /artifacts/{aid}/versions/{vid}/restore` | Reverts the live file + latest pointer → `{"ok":true,"artifact","version_id","restored_from_version_id"}`. An unknown version and `restore_denied`, `restore_refused`, or `restore_failed` are `404` with their `error`. Broadcasts an `artifact_created` naming the restored version (see §3). |
| `POST\|PUT\|PATCH /artifacts/{aid}/edit` | Body `{content, expected_version_id?}` (text). An explicit `expected_version_id` must be a non-empty string (`400`), and a different current head is `409 artifact_version_conflict` before anything is written. Non-text artifact → `415`; unknown → `404` → `{"ok":true,"artifact_id","version_id","size_bytes","unchanged"}`; unchanged content creates no version or event. |
| `POST\|PUT\|PATCH /artifacts/{aid}/rename` | Body `{filename}`; missing → `400`; unknown → `404`; a name that another file uses → `409 artifact_exists` → `{"ok":true,"artifact_id","filename","moved"}`. The file in the workspace is renamed as well (`moved:false` when there was none). It stays in its folder, and keeps its extension when the new name has none. |
| `DELETE /artifacts/{aid}` | Deletes rows + snapshot files → `{"ok":true}` and broadcasts a *bare* `artifact_created`. A version pinned by a completion delivery returns `409`; delete the owning session instead. |
| `GET /artifacts/{ident}` | **Raw bytes** (see §1). |
| `POST /uploads` | **Base64 JSON upload — not multipart.** Body `{filename?, content_base64` (or `content`, or `content_text`)`, frame_id?, project_id?}`; exactly one content field (two is a `400`). Base64 decoding is strict: whitespace is stripped and any other character outside the alphabet is a `400`; a rejected upload writes nothing. `content_text` uploads text as UTF-8. File lands in the session workspace (or `data_dir/uploads` without `frame_id`), is registered as a versioned artifact (`is_user_upload`), and a re-upload of the same name in the same frame creates a new version by default → `{"artifact_id","id","filename"}`, where `filename` is the stored name. `if_exists:"error"` refuses a name that is taken with `409 artifact_exists`, and `if_exists:"rename"` stores the file under the first free `name-2.ext`. On a disk that ignores case, `Data.csv` is the same file as `data.csv`. In team mode, `frame_id` must be a session the caller controls (`404` when they may not see it, `403 owner_only` when they may only read it); without one, `project_id` must be a project they could start a session in, or be left out for the shared `default` project when that is open to them (`404` otherwise). |

While a turn, a Cell, a background Cell, or another change holds a session's
files, uploading into the session and editing, restoring, renaming, or deleting
one of its files answer `409 trusted_capture_busy` and write nothing. The
request is not queued; send it again afterwards.

The workbench also uses version-bound Artifact inspection routes —
`/artifacts/{aid}/table`, `/table/profile`, `/table/export.csv`, `/diff`,
`/structure`, `/pdf-text`, `/html-outline`, `/preview-table`, `/word-preview`,
`/review`, `/reproduction`, `/artifacts/versions/{version_id}/vector` and
`/page-preview`, and `GET /projects/{pid}/artifact-index` — none of which
executes Artifact content. The answer of `/reproduction` carries
`script_outdated`: it is `true` when the stored `script` can have wrong values
because of the Cells it was made from; `cells` has the right ones.

### Skills / agents / specialists / connectors

| Method & path | Behavior |
| --- | --- |
| `GET /skills/catalog` | `{"skills":[{…,enabled}…]}`. |
| `PUT\|PATCH /skills/catalog/{name}/enabled` | Body `{enabled}` → `{"ok":true}`. Skill enablement is persisted through scoped capability state and is enforced by discovery/prompt/runtime loading. |
| `POST /skills` | Create a Web-authored `user` Skill under `<data_dir>/user-skills`: `{name,description?,body\|content}`. Bundled-name collisions and unsafe paths are rejected. |
| `POST /skills/import` | Accepts a raw `SKILL.md` in `content` or explicit `{name, description, body}`. Pasted frontmatter is kept; only `name`, `description`, and `origin` are rewritten, and `origin` is always `user`, so imported frontmatter cannot claim bundled trust. An invalid `capabilities.network` mode is `400 skill_capability_invalid` and writes nothing. |
| `GET\|PUT\|PATCH\|DELETE /skills/{name}` | Read / update / delete a user Skill (URL-encoded name). Bundled `openai4s` Skills remain non-editable/non-deletable. |
| `GET /skills/{name}/versions` | Personal immutable version/event history plus safe active manifest; never returns stored source bytes. |
| `POST /skills/{name}/rollback` | Body `{version_id}` atomically activates a retained personal version. |
| `GET /projects/{project_id}/skills/catalog` | Project-owned Skill overlays only; personal fallbacks and bundled entries are omitted. |
| `GET /projects/{project_id}/skills/{name}/versions` | Exact project-scoped immutable history. Unknown projects fail closed. |
| `POST /projects/{project_id}/skills/{name}/rollback` | Body `{version_id}` activates a retained version in that project only. In team mode, versions containing `kernel.py` require an administrator (`409 skill_admin_required`). |
| `GET /agents` | Bare array of built-in agent descriptors (with `enabled`). |
| `PUT\|PATCH /agents/{name}/enabled` | `{"ok":true,"name","enabled","scope"}`; an unknown name is `404`. The switch is stored as a global Specialist capability state, which delegation enforces. |
| `GET /agents/{name}` | Agent descriptor or `404 {"error":"unknown agent"}`. |
| `GET /specialists` | `{"builtin":[…],"specialists":[…]}`. |
| `POST /specialists` | Upsert by `name` (400 when missing) → agent row. |
| `GET\|PUT\|PATCH\|DELETE /specialists/{name}` | CRUD; GET 404s with `{"error":"not found"}`. |
| `GET /connectors` | `{"connectors":[…]}` (MCP servers). |
| `POST /connectors` | `{name,command}` required (400) → connector row. |
| `GET /connectors/directory` | `{"directory":[…]}` — the curated install list. The demo `example` server is listed only with `OPENAI4S_DEMO_CONNECTOR=1`. |
| `PUT\|PATCH /connectors/{id}/enabled` | `{"ok":true}`. |
| `POST /connectors/{id}/probe` | Spawns the server, lists tools; unknown id → 404. |
| `POST /connectors/{id}/call` | Body `{tool,args}` (for DataPro also `frame_id?`, the session its result is indexed under) → tool result; a failing call answers `502 connector_failed` without echoing the server's own message. |
| `DELETE /connectors/{id}` | Disconnect + delete → `{"ok":true}`. |

### Compute / environments / kernel packages

| Method & path | Behavior |
| --- | --- |
| `GET /compute/gpu` | Local GPU detection report. |
| `GET /compute/ssh-aliases` | `{"aliases":[…]}` from `~/.ssh/config`. Admin only in team mode. |
| `GET /compute/remote` | Registered remote-host info plus `available_aliases`. Admin only in team mode. |
| `POST /compute/remote` | Body `{alias,label?}`; alias must exist in `~/.ssh/config` (400 otherwise); probes GPUs over SSH → `{"ok":true,"alias",…,"info"}`. |
| `DELETE /compute/remote/{alias}` | `{"ok":bool}`. |
| `GET /compute/providers` | `{"providers":[…]}`. |
| `GET /compute/local/hostinfo` | Host info snapshot. |
| `GET /compute/jobs` | `{"jobs":[…]}`. |
| `POST /compute/jobs` | Body `{command\|code,kind("bash"),cwd?,deadline_s?}` → job row. `deadline_s` defaults to one hour and must be in (0, 24 h]; refusals carry a stable `code` and a non-200 status. **Local code-exec endpoint** — it runs commands as the daemon's own account, behind the access token and Origin check; admin only in team mode. |
| `POST /compute/jobs/{id}/cancel` | `{"ok":true,"status"}`. An unknown id is `404 job_not_found`; a job the stop did not end is `500 job_cancel_failed`. |
| `GET /compute/jobs/{id}` | Job row plus `output`; an unknown id is `404 job_not_found`. |
| `GET /frames/{fid}/compute/tasks?limit=&state=&cursor=` | The remote jobs on record for the session's open branch → `{tasks,live_count,total_live_count,has_more,next_cursor,polled:false}`. It reads the record and contacts no host. `limit` is at most 200, which is the default; `state` is `all` or `live`; a bad value is `400 invalid_limit`, `invalid_state`, or `invalid_cursor`. An unreadable record is `503 compute_record_unavailable`. |
| `POST /frames/{fid}/compute/tasks/{job_id}/refresh` | Asks the host about one job, and fetches and registers its files when it has ended → the job, with `polled`. `polled` is `false` when the host gave no usable answer or the record already showed an end. |
| `POST /frames/{fid}/compute/tasks/{job_id}/cancel` | Body `{"confirm":true}` (`400 confirmation_required` otherwise) → `{outcome,task}`. `200 cancel_confirmed`; `202 cancel_indeterminate` with `reason` and `hint` when the job may still be running and billing, or, with the reason `sandbox_unconfirmed`, when the job is over but its sandbox may still be billing; `409 already_terminal` when the job had ended, with how it ended in `task`; `404 not_found` for a job that the session has no record of; `503 compute_record_unavailable`. On a `byoc:*` provider, a cancel destroys the sandbox and so ends the other jobs in it. |
| `GET /environments/status` | `{"environments":[{language,status,python_version,package_count,packages,preinstall}],"standard_profile_readiness":{…}}`. The readiness object is always present and reports `feature_disabled` unless the trusted-delivery flag is on. |
| `GET /environments` | Same shape as `GET /frames/{fid}/environments`, without a session. |
| `GET /kernel/packages` | `{"packages":[…],"preinstall":{…}}`. |
| `GET /kernel/environment` | Full env freeze for Provenance → Environment. |
| `POST /kernel/install` | Body `{packages}` or `{package}` → install report with `installed_versions` (no kernel restart). Admin only in team mode. |

### Memory / network / web-search config

| Method & path | Behavior |
| --- | --- |
| `GET /memory/enabled` | `{"enabled":bool,"override":null}`; memory is on unless it was turned off. |
| `PUT\|PATCH\|POST /memory/enabled` | Body `{enabled}` → `{"enabled"}`. |
| `GET /memory?project_id=` | `{"enabled","memories":[…]}`; `project_id` is a project id, `global`, or `all` for the cross-project view, and defaults to `default`. Each row carries `source` (`user`, `agent`, `auto`, or `null` for older rows). |
| `POST /memory` | Body `{content,block?("general"),project_id}` → memory row. `project_id` is `global` or a project id; without it the answer is `400 memory_scope_required`. |
| `GET /memory/categories?project_id=` | `{"categories":[…]}`. |
| `GET /memory/context?project_id=` | `{"context":"- …\n- …"}`. |
| `DELETE /memory/{id}?project_id=` | `{"ok":true}`. `project_id` is required (`400 memory_scope_required`); an id outside that scope is `404 memory_not_found`. |
| `GET\|PUT /memory/auto` · `GET /memory/pending` · `POST /memory/{id}/confirm\|dismiss\|move` | Automatic memory capture: its switch and daily budget, and the review queue of proposed memories, which take effect only after a person confirms them. |
| `GET\|PUT\|PATCH\|POST /network/status` | Write toggles `OPENAI4S_ALLOW_NETWORK` (process env + setting); always returns `{"enabled":bool}`. |
| `GET\|PUT /network/settings` | Egress mode (`off`, `ask`, or `allowlist`; default `ask`), allowlist categories, install proxy/index settings, and contact email. When `OPENAI4S_EGRESS` is set it wins, and a PUT that would change the mode is `409 egress_mode_env_locked`. Writes are admin-only in team mode. |
| `GET /preferences/builtin-allowlist` | `{"enabled","egress_mode","granted":[domains],"groups"}`. |
| `DELETE /frames/{fid}/network-grants/{host}` | Takes back a network grant bound to that session alone. |
| `GET\|PUT\|PATCH\|POST /search/config` | Backup web-search engines behind Doubao Search: `{endpoint, api_key_configured, doubao_configured, order, engines}`. The engines are `tavily`, `you`, and `builtin`, on by default, and `parallel`, `specstream`, and `tinyfish`, off by default. Writes accept keys and engine order; keys are never echoed. |

### Other route families

These families shipped after the routes above; each is backed by a focused
`server/*_routes.py` module or a Gateway branch and its own tests. The
[code-adjacent Web API document](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/webapp-api.md) lists their full shapes.

| Family | Purpose | Status |
| --- | --- | --- |
| `/auth/login`, `/auth/logout`, `/auth/me`, `/auth/redeem-invite`, `/auth/me/password`, `/auth/me/llm-key`, `/auth/me/replays` | Team-mode sign-in (`/login`), invites, password change, per-user model keys held by the secret broker, and the read-only replay list. | **Implemented**, off by default (`OPENAI4S_TEAM_MODE=1`) |
| `/team/users/…`, `/team/projects/{pid}/members/…`, `/team/invites/…`, `/team/quotas/…` | Team administration: disable/enable/reset accounts, project membership, invites, quotas. | **Implemented**, off by default; admin only |
| `/files`, `/files/download`, `/files/upload` | Shared lab data roots from `OPENAI4S_DATA_ROOTS`. | **Implemented** when roots are configured |
| `/onboarding`, `/onboarding/profile`, `/onboarding/complete` | First-run wizard state derived from stored configuration; contacts no provider. | **Implemented** |
| `/diagnostics/status`, `/diagnostics/checks`, `/diagnostics/bundle` | Passive security posture, the `doctor` checks, and the redacted support bundle. In the status, `security.resolved.kernel_network` says which network a new local kernel is expected to have, or that no Cell can run (`state:"no_cells"`). | **Implemented**; admin only in team mode |
| `/updates/status`, `/updates/check` | Report-only release check; there is no install action and `apply_available` is always `false`. | **Implemented** (report only) |
| `/mhs-lab/…` | OpenMHS simulated lab: status, activity, results, chain verification, device market, device install/remove, start/stop, setup, e-stop, reset. Without OpenMHS only `status` and `setup` answer; other routes are `404 mhs_lab_unavailable`. | **Implemented** when OpenMHS is importable; operator actions admin only in team mode |
| `/volcengine/…` | Volcengine Ark account connector that wraps the official `arkcli`; never returns IAM identifiers, tokens, or keys. | **Implemented**; needs `arkcli` |
| `/frames/{fid}/auto-mode`, `/frames/{fid}/auto-audits` | Auto Mode selection read/configure and the audit list. No transition endpoint exists; PATCH is `409 auto_mode_storage_disabled` unless `OPENAI4S_STAGE2_AUTO_RUN_STORAGE` is on. | **Partial** |
| `/shares`, `/frames/{id}/shares`, `/shares/{id}` | Read-only session shares published through an outbound relay you operate; `403` when sharing is disabled or the relay is unconfigured. An expired share stops serving at its expiry. | **Implemented**, off by default |
| `/orchestration/jobs/…`, `/orchestration/profiles` | Backend-neutral batch jobs written as durable rows and submitted by a reconciler; local by default, a scheduler when `cluster.toml` configures one. A job belongs to whoever submitted it; an admin sees all, and another person's job answers `404`. | **Implemented** (batch) |
| `/sessions/{id}/compute`, `/sessions/{id}/compute/release` | Placing a session's kernel on a granted resource. The built-in local and Slurm backends refuse interactive placement with `409 remote_isolation_required`. | **Partial** |
| `/attention`, `/frames/{id}/seen`, `/session-pins` | Cross-session "waiting for you" list, per-person seen marks, and pinned sessions. | **Implemented** |
| `/usage`, `/usage/prices`, `/licensing`, `/credentials/…`, `/storage/usage`, `/storage/cache/clear`, `/object-storage/…`, `/cluster/config`, `/compute/providers/{id}/credentials`, `/kernels/monitor` | Settings surfaces: usage and price metadata, licensing, credential inventory, storage, object-storage export, cluster configuration, provider credentials, and running kernels. Instance-wide writes are admin-only in team mode. | **Implemented** |
| `/doubao-search/…`, `/datapro/…`, `/ollama-web/config`, `/connectors/science-sources` | Search and data-connector configuration. | **Implemented** |
| `/telemetry/consent` | Opt-in anonymous telemetry consent; off by default, and revoking deletes the install id. | **Implemented**, off by default |
| `/experimental/judgment` | Default-off experimental semantic-judgment settings. | **Prototype**, off by default |

## 3. WebSocket contract (`/api/v1/ws`)

Standard RFC-6455 upgrade (hand-rolled: `Sec-WebSocket-Accept` computed, no
extensions/subprotocols). Messages both ways are JSON text frames. Protocol
`ping` frames (opcode 0x9) are answered with `pong` frames; a JSON
`{"type":"ping"}` is answered with `{"type":"pong"}` (the frontend sends the
JSON form every 25 s).

### Client → server messages

| Message | Effect |
| --- | --- |
| `{"type":"ping"}` | → `{"type":"pong"}`. |
| `{"type":"view_session","root_frame_id":fid}` | Subscribes this connection to `fid`'s events. If a turn is in flight, the buffered current-turn events after `since_seq` are replayed (`replay_begin` … events … `replay_end`); any pending `await_permission` prompts are re-sent from durable storage even when no session runtime has been rebuilt after restart. `frame_id` is accepted as an alias. |
| `{"type":"unview_session","root_frame_id":fid}` | Unsubscribes. |
| `{"type":"view_directory","project_id":pid}` | Names the session list this tab shows (a project id, or `null` for all), so the connection receives `session_status` for sessions it is not viewing; `status:"deleted"` says that a session is gone. Each event is still checked against the login's session visibility. |
| `{"type":"cancel_execution","root_frame_id":fid,"execution_id", "owner":kind,"owner_id":id}` | Requests exact-ticket cancellation and receives `execution_cancel_result`. `cancel` is accepted as a compatibility type, but missing/stale/mismatched identity fails closed. |

Events are only delivered to connections subscribed to the event's
`root_frame_id`. `session_status` is the exception: it goes to the connections
whose `view_directory` covers the session's project.

### Server → client events

Every event has `type` and (via the hub emitter) a `root_frame_id`; most also
carry a redundant `frame_id`. The frontend keys off `m.root_frame_id ||
m.frame_id`. The table lists the core events; the
[code-adjacent document](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/webapp-api.md) also covers newer ones such as `user_message`, `model_wait`,
`candidate_resolved`, `memory_proposed`, `background_exec_finished`,
`steering_delivered`, `model_fallback`, `session_status`, and the branch
activation and recovery events.

| Event `type` | Fields (beyond `root_frame_id`) | Meaning |
| --- | --- | --- |
| `replay_begin` / `replay_end` | `replay_begin` carries `from_seq`, `to_seq`, `epoch`, and `gap` | Bracket the buffered-event replay after `view_session` mid-turn. |
| `text_reset` | `frame_id` | Start of a fresh streamed assistant message (clears the live bubble). |
| `text_chunk` | `frame_id`, `block_type` (`"text"` for prose, `"tool"` for code-cell echo/stdout/errors), `chunk`; a code-cell start also carries `cell_index`, canonical `kernel_id`, and `language`; the stopped marker of a cancelled turn carries `cancelled` | Incremental stream. The frontend uses the start metadata directly so live Notebook grouping matches the persisted execution log without a status-cache race. |
| `notebook_cell_start` | `frame_id`, `producing_cell_id`, `cell_index`, `state_revision`, `generation_id`, `kernel_id`, `language`, `origin`, `source`, `title`, `status`, `started_at` | Starts/upserts one immutable Cell identity using the exact attempt-bound runtime generation. |
| `notebook_cell_chunk` | `frame_id`, `producing_cell_id`, `stream`, `chunk` | Appends output to that exact live Cell. Unknown/replayed fields are tolerated. |
| `notebook_cell_finished` | start identity (including the unchanged `state_revision` and `generation_id`) plus complete source/output/error, figures/files, usage, `inlined_script`, and `egress_blocked` when the kernel egress proxy refused requests | Replaces the live projection with the authoritative finished revision. |
| `step` | `frame_id`, `step_id`, `kind`, `title`, `input`, `status:"running"` | A semantic step began (host call, artifact save, …). |
| `step_update` | `frame_id`, `step_id`, `status`, `output`, `summary` | Step finished/patched (`done` or `error`; a delegate step may end `warning`). Artifact-save steps emit `step`+`step_update` back-to-back. |
| `plan_ready` | `frame_id`, `plan_id`, `status`, `plan`, `artifact_id` | A plan-mode turn produced a structured plan. |
| `plan_progress` | `frame_id`, `plan_id`, `step_id`, `status`, `note` | A plan step ticked during auto-execution. |
| `await_permission` | `frame_id`, `decision_id`, `tool`, `kind`, `title`, `input`, `target`, `suggested_patterns`, `scopes`, `sub_agent`, optional `choices` | A tool call is blocked awaiting user approval (answer via `POST /api/v1/frames/{fid}/decision`). Emitted from `openai4s/permissions.py`. |
| `permission_resolved` | `frame_id`, `decision_id`, `allow`, `scope`, `state`, optional `message`, and after restart: `resolution_context`, `requires_continue`, `original_action_executed`, `continuation_expires_at`, `continuation_authorization` | The pending prompt was answered / timed out. An after-restart event explicitly says the old operation did not execute and whether the user must start a fresh continuation. |
| `frame_update` | `frame_id`, `status`, `execution_id`, `request_id`, `code`, `task_summary` (only with `status:"titled"`) | Turn/session lifecycle. Emitted statuses: `processing`, `completed`, `failed`, `cancelled`, `success` (a finished REPL cell; an interrupted one ends `cancelled`), `updated` (rename/PATCH), and `titled` — the background auto-title thread's upgrade of the placeholder session title, which carries an extra `task_summary` field (the new title) that no other status has. Clients filter turn events on `execution_id`. The frontend treats `completed\|failed\|cancelled\|success\|done` as terminal — note `done` is in the frontend's terminal set but is **never emitted** by the gateway as a `frame_update` status (it is only the *stored* frame status for a completed turn). |
| `kernel_status` | `frame_id`, `status` ∈ `restarted\|stopped\|started\|env_changed\|packages_installed\|ended`, plus per-status extras (`generation`, `env`, `installed`, `ok`, `state`, `ended_reason`, `requires_kernel_recovery`) | Kernel lifecycle changes. A successful branch revert emits `ended` after invalidating both language slots. |
| `execution_state` | `frame_id`, `execution_id`, `owner:{kind,id}`, `status` (`queued\|running\|finalizing\|completed\|failed\|cancelled`), `queue_position`, `reason` | One exact ticket changed state. |
| `execution_queue` | authoritative snapshot fields from `GET /frames/{fid}/execution` | Queue/position projection; also sent immediately after `view_session`. |
| `execution_owner` | `execution_id`, `owner`, previous identity, `reason` | Active writer changed. |
| `execution_cancel_result` | scoped cancellation result | Direct reply to a WS cancellation request. In team mode a session the caller may not see answers `ok:false` with `reason:"session not found"`. |
| `checkpoint_created` | `branch_id`, `checkpoint_id`, `reason` | An immutable checkpoint committed. |
| `branch_created` | `branch_id`, `from_checkpoint_id` | A checkpoint-backed branch committed. |
| `branch_deleted` | `branch_id`, `ok` | A branch was deleted; clients must refresh their branch list. |
| `branch_revert_conflict` | `branch_id`, `operation_id`, `target_checkpoint_id`, `reason` | Revert was recorded but not applied because the conflict check failed. |
| `branch_reverted` | `branch_id`, `operation_id`, `target_checkpoint_id`, `checkpoint_id`, `undo_checkpoint_id`, `ok`, `requires_kernel_recovery` | Revert committed append-only state; clients must refresh branch/recovery projections. Full previews/checkpoint records stay in the direct REST result and never enter WebSocket. |
| `artifact_created` | **non-uniform — see below** | An artifact was produced, edited, renamed, uploaded, restored, or deleted. |
| `pong` | — | Reply to JSON ping. |

### `artifact_created` payload non-uniformity (wart, load-bearing)

The gateway emits **four different shapes** under the same event type:

1. **Auto-capture** (a cell wrote a file) — the richest form:
   `{"type":"artifact_created","artifact":{"id","artifact_id","version_id",
   "filename","content_type","size_bytes","project_id","root_frame_id"}}`.
   Note the duplicated `id`/`artifact_id`.
2. **Edit / rename / upload** — a *partial* `artifact` object: edit has
   `{id,filename,version_id,root_frame_id}`; rename has
   `{id,filename,root_frame_id}` (**no** `version_id`); upload has
   `{id,filename,content_type,root_frame_id}` (**no** `version_id`).
3. **Plan artifact** (`plan_*.json`) — a *flat* event with **no nested
   `artifact` key at all**: `{"type":"artifact_created","frame_id",
   "artifact_id","filename"}`.
4. **Delete** (and a Cell that removed one of the session's files) — a bare
   refresh signal: `{"type":"artifact_created","root_frame_id"}` with **no
   artifact info whatsoever**.

A version restore sends a nested `artifact` with `id`, `artifact_id`,
`filename`, `content_type`, `version_id`, `root_frame_id`, and
`restored_from_version_id`. Where the event names its file (auto-capture,
edit, rename, version restore), the nested `artifact` also carries `role`
(`deliverable` | `process` | `internal`), the same value the list routes
return; upload omits it.

The event can also be **absent entirely**: the edit/rename/upload/delete/
restore broadcasts only fire when the artifact has a `root_frame_id` (for
uploads, only when `frame_id` was supplied in the request) — an upload
without `frame_id` stores the file but emits no `artifact_created` at all.

Consumers must treat every field as optional. The workbench does exactly this
(`const aid = art.id || art.artifact_id || m.artifact_id;`): when an id is
present it syncs that file's version cache and open Viewer tabs, and every
shape refreshes the Files list. **Do not** rely on
`artifact_created.artifact.id` being present or stable across emit sites.

## 4. JSON serializers (shared shapes)

Defined at module level in `gateway.py` so tests can import them. All
timestamps are ISO-8601 strings (or null).

- **Frame** (`_frame_json`): `{id, root_frame_id, parent_frame_id, project_id,
  name, task_summary, model, status, folder_id,
  conversation_type:"agent", message_count, input_tokens, output_tokens,
  created_at, updated_at}`, plus `model_profile_id` / `model_profile_revision`
  (the session's pin, or null). A `failed` frame whose last turn a daemon
  restart ended also carries `status_reason: "daemon_restart"`. List rows
  additionally get `running` and `kernel_alive`.
- **Project** (`_project_json`): `{project_id, id, name, description, context,
  folder_path, conversation_count, last_active_at, created_at, updated_at,
  is_example}` (`project_id`/`id` duplicated).
- **Artifact** (`_artifact_json`): `{id, artifact_id, filename, content_type,
  size_bytes, version_id` (= latest version, the UI cache-bust key)`,
  checksum, project_id, root_frame_id, priority, created_at,
  is_user_upload, role}` (`id`/`artifact_id` duplicated).
- **Note** (`_note_json`): `{note_id, id, content, created_at, updated_at}`.
- **Annotation** (`_annotation_json`): `{id, annotation_id, root_frame_id,
  artifact_id, artifact_name, x, y` (0–1 fractions)`, number, body,
  status("open"|"sent"), version_id, kind, locator, created_at, updated_at}`;
  `version_id` is the artifact version the pin was taken against (`null` on
  older pins), and `kind` defaults to `"image"`.

The duplicated-key pattern (`id` + a typed id) is deliberate frontend
compatibility; keep both when touching these serializers.

## 5. Known gaps and sharp edges (summary)

- `GET /api/v1/projects` pages by opaque `cursor` (`limit` 1–100) and honours
  `offset` only for a compatibility window; an unparameterized request still
  returns the full list. Real bounded reads also exist for `from`/`limit` on
  messages, `limit`/`cursor` on frames, and the Timeline's
  `before_ordinal`/`after_ordinal` + `limit` windows (§2).
- `artifact_created` has four payload shapes; every field is optional (§3).
- Uploads are JSON/base64, not multipart, and are strict: exactly one content
  field, and anything outside the base64 alphabet other than whitespace is
  refused with `400` (§2).
- Missing resources are still inconsistently signaled: some routes 404 with
  the error envelope, others return `{}` (project GET), `{"ok":true}`
  (idempotent deletes), or a nulls-filled 200 (`/artifacts/{aid}/lineage`).
- Malformed JSON request bodies are rejected with `400 malformed_json`.
- Raw-bytes artifact routes return JSON bodies on 404.
- Skill and agent enable-disable state is durable; the agent switch is stored as
  a Specialist capability state, which delegation enforces.
- Every bind, loopback included, requires the access token; the CSRF Origin
  check and the token gate are the HTTP boundary. The token is one
  process-wide credential, not a user identity (team mode adds accounts).
  Kernel execution additionally uses environment scrubbing, permission/audit
  layers, the kernel egress proxy, and the configured OS sandbox; local
  `/compute/jobs` is still a privileged surface.
- The WS replay buffer covers only the **current in-flight turn**; a client
  connecting after a turn ends, or receiving `gap: true`, must reload state
  over REST (the frontend does).
- Structured `notebook_cell_*` events are live projections; reconnect safety
  still relies on the compatibility `text_chunk` stream and authoritative
  `/execution-log` reload rather than a durable per-Cell WS backlog.
- The workbench has verified recovery mutations, checkpoint/Cell fork,
  activation, Revert/Undo, Notebook export, and specialized renderer controls.
  The API nevertheless remains a local-workbench implementation surface:
  message-boundary fork remains less complete than Cell/checkpoint flows, the
  UI exposes only the three mutating recovery actions, and there is no
  compatibility/version-negotiation layer for third-party clients beyond the
  `/api/v1` prefix.
