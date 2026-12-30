---
title: Web App API
description: 本地工作台 Gateway 所实现的 HTTP 与 WebSocket 描述性契约。
outline: deep
status: current
audience: [contributors, operators]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Web App API 契约（以实际实现为准）

> 已于 2026-12-29 对照仓库修订版本 `b8ae8e966` 验证。这是一份
> 描述性实现契约，而非稳定的公共互联网 API。

本文记录 `openai4s/server/gateway.py`（后端）与工作台前端（源码在
`frontend/`，从 `openai4s/server/webui/dist/` 提供；冻结的
`openai4s/server/webui/app.js` 界面只在 `OPENAI4S_WEBUI=legacy` 时提供）之间
**实际存在的** HTTP/WebSocket 契约，包括已知瑕疵与缺口。它描述现状，而非
愿景：下文每项陈述都能映射到 Gateway/前端，或映射到它们组合的某个专门服务
（尤其是执行协调器、会话域、工作台状态和权限服务）。如果你修改了这一公共
表面，请同步更新本文档。

范围说明：本文覆盖由 `openai4s serve` / `./start.sh` 启动的 **gateway**，
它是本软件包提供的唯一 HTTP 表面。以前的精简版
`openai4s/server/daemon.py` 服务器及其 `/run` 端点已被移除。

## 1. 传输与一般行为

- 服务器：标准库 `http.server.BaseHTTPRequestHandler`、`HTTP/1.1`
  （`protocol_version = "HTTP/1.1"`），并在 `/api/v1/ws` 上手写 WebSocket
  升级逻辑。默认绑定 `127.0.0.1:8760`。
- **REST 位于 `/api/v1/*` 下（契约 v1）。** 处理器移除 `/api/v1` 前缀后匹配
  余下部分（`sub`）。专门的 `server/*_routes.py` 模块导出声明式 `RouteSpec`
  表，其余部分仍是 `Handler._api` 中的一长串 `if`/`re.fullmatch`；
  `server/contract.py` 把两者合并成路由清单。没有 OpenAPI 规范。
- **不存在无版本前缀的表面，也没有旧别名。** `/api/` 下任何不属于
  `/api/v1/` 的路径都返回 `404`，JSON 正文给出 `api_root`，而不会落到
  SPA 外壳。
- **每个错误响应都是 `{"error", "code", "status", "request_id"}`**，外加
  路由特有的诊断字段。`code` 是机器可读的契约；请按它匹配，而不是按给人读
  的 `error` 文本。`request_id` 与 `X-Request-Id` 响应头和结构化日志行一致。
  成功正文不包在 `{data: …}` 信封里。
- **WebSocket 事件在每个根 frame 内带单调递增的 `seq`。** 客户端用
  `{"type":"view_session","root_frame_id":…,"since_seq":N,"epoch":E}` 续接，
  只接收 `N` 之后的事件。`replay_begin` 报告 `from_seq`、`to_seq`、本次
  守护进程运行的 `epoch`，以及在有上限的缓冲区已无法回溯到 `N+1`、或游标
  属于更早一次守护进程运行时的 `gap: true`；此时客户端通过 REST 重新获取
  会话。只有广播事件带序号；订阅时的快照和重放控制帧不带 `seq`。
- 前端是单页应用。`/`、`/index.html` 以及任何未知的非 API `GET` 都返回
  SPA 外壳（`webui/dist/index.html`，或 `OPENAI4S_WEBUI=legacy` 时的
  `webui/index.html`），以支持深层链接；`/static/*` 是静态资源树。未知的
  非 GET、非 API 路径返回 `404 {"error": "not found"}`。
- 所有 JSON 响应均为 `application/json; charset=utf-8`，带有
  `Cache-Control: no-cache` 和明确的 `Content-Length`。
- 除明确记录的 Session 包导入与校验路由（消费原始 ZIP 字节）外，请求体均为
  JSON。`Handler._body()` 接受空请求体，但无法解析的请求体返回
  `400 malformed_json`，解析结果不是对象的请求体返回 `400 invalid_body_type`。
- 查询字符串用 `parse_qs` 解析（每个值都是列表；处理器读取
  `q.get("x", [default])[0]`）。

### 身份认证与 CSRF

- **CSRF/来源守卫：** 发往 `/api/v1/*` 的每个变更请求
  （`POST`/`PUT`/`PATCH`/`DELETE`）若带有 `Origin` 头且其 netloc 与 `Host`
  头不同，则以 `403 {"error": "cross-origin request refused"}` 拒绝。不带
  `Origin` 头的请求（curl、同源 fetch）放行。
- **令牌闸门——对每种绑定都开启，包括回环地址。** 除 `/health`、
  `/api/v1/auth/status`、一次性代码登录页 `/signin` 以及另行授权的沙箱授权
  预览路由外，所有路径都要求凭据：`os_token` cookie、
  `Authorization: Bearer <token>` 或 `X-OpenAI4S-Token` 头。头部值以恒定
  时间比较。含非 ASCII 字符的令牌视为不匹配（`401`）。
- **`?token=` 只用于引导根页面。** 对 `/` 或 `/index.html` 携带有效令牌的
  `GET` 会以 `303` 响应、设置 cookie，并重定向到去掉令牌的同一页面。其他
  路径（包括深层链接和 `/preview/…`）不接受查询字符串里的令牌。变更请求
  只要带 `token` 查询参数就返回 `401`，即使它同时带有有效的 cookie 或头部。
- 令牌只生成一次，写入 `<data_dir>/access-token`（仅属主可读），重启后
  沿用；浏览器 cookie 有效期 30 天。CLI 读取同一个文件；守护进程以其他账户
  运行时读取 `OPENAI4S_TOKEN`。`openai4s url` 打印一个新的登录 URL。
- **闸门无法关闭。** `OPENAI4S_REQUIRE_TOKEN=0` 只在 0.2.x 中能关闭回环地址
  上的闸门；自 0.3.0 起，这个变量在任何绑定上都被忽略。
- `GET /api/v1/auth/status` 无需凭据即可访问，让客户端得知自己需要凭据；
  它返回 `{authenticated, auth_mode: "token", token_header}`——只有模式
  字符串，从不包含令牌的任何部分。
- 开启团队模式（`OPENAI4S_TEAM_MODE=1`，默认关闭）后，浏览器在 `/login`
  用账户和会话 cookie 登录；见[其他路由族](#其他路由族)。

### 错误封装

- 后端错误形状是上面的增强信封——`{"error", "code", "status",
  "request_id"}` 外加路由特有字段。来源：抛出的
  `GatewayError(code, message)` 原样传递作者写的消息；`_api` 的兜底分支
  回答 `404`，带 `path` 与 `method`。
- **未处理的**异常从不把自身文本放到线上。它被投影为
  `500 {"error": "internal error", "code": "internal_error", "status",
  "request_id"}`，原始异常进入已脱敏的诊断包。以失败关闭方式失效的密钥
  存储返回 `503`，`"code": "secret_store_unavailable"`。
- 在会话队列中等待的请求（例如排在运行中 Cell 之后的
  `POST /api/v1/frames/{fid}/kernel/start`），
  若因停止 kernel 或关闭会话而在队列中被取消，返回 `409 execution_cancelled`；
  若会话在此期间切换到另一个分支，返回 `409 branch_changed`。
  消息或 Cell 在队列中被取消、而调用方正在等待其结果时，返回 `200`，
  结果为 `status: "cancelled"`。
- 工作台的 `api()` 辅助函数读取 `body.error || body.detail`，因此会显示
  Gateway 的错误文本。为兼容外部适配器，`detail` 仍被接受。
- 部分处理器仍把错误放在 **200 正文里**而不是错误状态码：
  `POST /api/v1/artifacts/{aid}/versions/{vid}/restore` 会把软
  `{"error": …}` 结果映射为 404，但其他处理器会把软错误以 200 透传。不要
  假设“2xx ⇒ 没有 `error` 键”。`POST /api/v1/connectors/{id}/call` 已不再
  这样：调用失败时返回 `502 connector_failed`。

### JSON 路由与原始字节路由

大多数路由返回 JSON。以下例外返回**原始字节**，`Content-Type` 为猜测值或
存储值：

| 路由 | 正文 | 说明 |
| --- | --- | --- |
| `GET /` , `GET /index.html`、未知的非 API GET | HTML | 来自 `webui/dist/index.html` 的 SPA 外壳（`OPENAI4S_WEBUI=legacy` 时为 `webui/index.html`）。 |
| `GET /static/<rel>` | 文件字节 | 有路径穿越防护；404/403 以 JSON 返回。 |
| `GET /api/v1/artifacts/{ident}` | artifact 字节 | 兼容（可变 head）路由。`ident` 可以是 **version_id、artifact_id 或文件名**（按此顺序解析：`store.resolve_artifact_path` 先尝试 `artifact_versions.version_id`，再尝试 `artifacts.artifact_id` → 其最新版本；处理器最后回退到按文件名查找：仅当只有一个 artifact 使用该名称时才应答，并提供其最近保存的版本）。`Content-Type` 来自存储的元数据，否则按文件名猜测。对没有快照的版本，它可能读取活动工作区文件。0.2.0 写入已存消息的无版本 `/api/artifacts/{ident}` 形式在服务器上是 404；工作台会把它改写为本路由。 |
| `GET /api/v1/artifacts/versions/{version_id}` | 不可变版本字节 | 规范的精确版本路由，用于完成链接、固定的 Viewer 标签页、编辑器的基线读取和 Notebook 输出。它只解析该精确版本行，否则 404，从不回退到 artifact id、文件名或活动工作区路径。它只提供该版本的快照，先做团队范围检查，并在大小与 SHA-256 与记录一致后才返回。缺失、损坏或不可信的快照返回 `404 artifact_version_unavailable`；守护进程无法暂存的读取返回可重试的 `503 artifact_read_staging_failed`。 |
| `GET /api/v1/frames/{fid}/artifacts.zip` | ZIP 字节 | 一个会话的当前 Artifact 版本。 |
| `GET /api/v1/projects/{pid}/artifacts.zip` | ZIP 字节 | 一个项目内所有当前 Artifact 版本。 |
| `GET /api/v1/frames/{fid}/notebook/export?language=&variant=` | `.ipynb`、ZIP 或 Markdown 字节 | `python`/`r` 返回单个 Notebook；省略或 `bundle` 返回 Python Notebook、仅在分支有 R cell 时才有的 R Notebook 以及清单；`markdown` 返回按执行顺序包含两种语言的单个 `.md`。`variant=clean` 返回工作台默认下载的清理版 Notebook。 |
| `GET /api/v1/frames/{fid}/session/export` | Session ZIP 字节 | 确定性的 `application/vnd.openai4s.session+zip`；带 schema 与 SHA-256 头。 |
| `GET /preview/{ident}` | artifact 字节 | 同样的解析方式，但 `Content-Type` **强制**为 `text/html; charset=utf-8`；`ident` 也可以是版本 id，此时固定该版本。这个应用源上的预览在响应 CSP 沙箱下保持无脚本，包括直接导航。不在 `/api` 下。 |
| `GET /sandbox/{grant}/preview/{ident}` | 受授权范围约束的 artifact 字节 | 可执行 HTML 只在签入授权的备用回环源上提供，签发它的应用源是唯一允许的框架祖先。返回字节前先检查根 frame 范围和截止时间；不需要也不设置会话 cookie。无效或过期的授权、错误的 `Host`、其他 frame 的 Artifact 以及非 GET 方法都返回 404。授权是临时的持有者 URL。 |
| `GET /ketcher` | HTML | 应用源上的已认证第一方文档。artifact 工作台开关（`OPENAI4S_STAGE9_ARTIFACT_WORKBENCH`）关闭时是占位页；开启时包装内置的 Ketcher 3.7.0 以及 Artifact 保存/加载桥。 |

**瑕疵：** 原始字节路由失败（artifact 缺失）时，会返回 *JSON* 正文
`404 {"error": "artifact not found"}`——把响应流式写入磁盘的消费者会得到
一个 JSON 文档。

注意 `GET /api/v1/artifacts/…` 上的重叠：先尝试具体的匹配器
（`/lineage`、`/environment`、`/versions` 等）；最后的
`re.fullmatch(r"/artifacts/(.+)")` + GET 兜底分支提供字节，并且因为它匹配
`.+`（包括斜杠），也会捕获 `/api/v1/artifacts/` 下任何其他未匹配的 GET。

## 2. REST 路由

除另有说明外，以下路径都位于 `/api/v1` 下。“→”描述成功响应正文。序列化器
形状见 §4。下文若干路由在开启团队模式时仅限所有者/管理员或仅限管理员；
单用户守护进程没有这种区分。

### 身份 / 配置 / 元信息

| 方法与路径 | 行为 |
| --- | --- |
| `GET /health`（不在 `/api` 下） | 公开投影 `{"status":"ok","model","version","uptime_s","rss_mb","active_sessions","sandbox":{"mode","active","backend"}}`。不受令牌闸门约束，并刻意省略主机文件系统路径、主机名和 id。 |
| `GET /me` | 本地身份：`{"user_id":"local-dev","email":null,"provider","has_api_key","shared_api_key":false,"auth_mode":"token"}`。位于凭据闸门之后（无凭据时 401）。 |
| `GET /auth/status` | `{"authenticated":bool,"auth_mode":"token","token_header":"X-OpenAI4S-Token"}`。不受闸门约束；`authenticated` 表示*本次*请求是否带有有效凭据。 |
| `GET /csrf` | `{"csrf_token":"local"}`（桩实现；真正的 CSRF 防护是 Origin 检查）。 |
| `GET\|POST\|PUT\|PATCH /config/llm` | GET → `{provider,model,base_url,has_api_key}`。写入 → 持久化 `provider`/`model`/`base_url`；`api_key` 仅在非空时覆盖；`clear_api_key:true` 清空它。切换 provider 而不提供替换密钥时，也会清除绑定在旧 provider 上的凭据 → `{"ok":true,"has_api_key"}`。从不返回原始密钥。 |
| `GET /search?q=` | `{sessions:[{id,project_id,name,task_summary}], artifacts:[{id,filename,content_type,root_frame_id,project_id}], datapro:[{query,dataset_type,json_pointer,content,artifact_id,root_frame_id,project_id}]}`；`q` 为空 → 空列表。`datapro` 搜索成功的 DataPro 结果中已索引的键和标量。 |
| `GET /`（即 `/api/v1` 或 `/api/v1/`） | `{"service":"openai4s","ok":true}`。 |

### 模型与模型配置档

配置档就绪状态（`ready` / `needs_key` / `needs_model` / `unsupported`）由
存储状态推导，不联系任何提供方；只有显式探测路由才会消耗用户额度。会话绑定
发送时所用配置档的 id **和**修订号：只有 `(provider, base_url, model)`
变化时才生成新修订号；针对已不存在、或凭据已无法解析的修订号发送，会以
`409 model_revision_unavailable` 拒绝，而不是悄悄跟随最新配置。

| 方法与路径 | 行为 |
| --- | --- |
| `GET /models` | `{"models":{"default":[{id,name,description}…]},"default_model_id"}`——先列出当前模型，然后每个仍存在的已保存配置档一项，以配置档 id 为键（带 `model`、`provider`、`base_url`、`revision`、`source` 以及 `vision`/`reasoning` 标签）。不列出内置的提供方默认值。 |
| `GET /models/default` | `{"default_model_id"}`。 |
| `POST /models/default`（任意非 GET） | 请求体 `{model_id}`。仍存在的配置档 id 会激活该配置档；其他值作为模型名写入 `llm_model` → `{"default_model_id"}`。已删除配置档的 id → `404`。 |
| `GET /model-endpoints/discover?force=1` | 在禁用环境代理的情况下，显式探测固定的回环目录中的 Ollama、LM Studio、vLLM 与 llama.cpp。返回已净化的配置档建议以及 `mutated_settings:false`；从不接受调用方提供的 URL，也从不创建或激活配置档。`force=1` 绕过进程内短时缓存。发现的端点无需密钥，但不推断厂商能力：在存在显式覆盖之前，它使用保守的 Code-as-Action（不继承任何视觉/工具/schema 声明）。 |
| `GET /model-profiles` | 只返回用户保存的配置档：`{"profiles":[已遮蔽…],"active_id","protocols":["chatgpt","claude","ark","stepfun","gemini","openai_responses","ollama"]}`；不预置任何默认端点。配置档是**已遮蔽**的：`{id,name,provider,base_url,model,has_api_key,credential_source,readiness,capability_receipt,effective_capabilities,…}`——从不回显 API 密钥。 |
| `POST /model-profiles` | 请求体 `{name,provider,base_url?,model?,api_key?}`，`provider` 从上面七种协议中选一；缺少 `name`、协议不受支持，或非空的 `base_url` 不是绝对的 `http(s)://` URL → `400`；成功 → `201` 已遮蔽配置档。 |
| `POST /model-profiles/discover` | 请求体 `{provider,base_url?,api_key?}` → `{models,default_model,count,source}`：端点实际提供的模型 id。不保存任何内容，也不回显凭据；禁用重定向和代理变量。属于实例配置（团队模式下仅限管理员）。 |
| `POST /model-profiles/{id}/probe` | 唯一会为已保存配置档联系提供方的路由。就绪状态不是 `ready` 时直接拒绝，不联系任何方；返回脱敏的提供方结果以及 `capability_receipt` 与 `effective_capabilities`。 |
| `POST /model-profiles/{id}/activate` | 把配置档字段复制到当前 `llm_*` 设置，并把它移到列表最前 → `{"ok":true,"active_id","has_api_key"}`；未知 id → 404。激活 Ark Agent Plan 配置档时，除非用户已在 DataPro 和豆包搜索处保存过 Agent Plan Key，否则也会把它的密钥保存为该 Key。 |
| `PUT\|PATCH /model-profiles/{id}` | 部分编辑；`api_key` 仅在非空时覆盖；`clear_api_key:true` 清空。`POST /model-profiles` 会拒绝的 `base_url` 在这里同样返回 `400`，且不做任何改动。编辑当前激活的配置档也会同步当前设置 → 已遮蔽配置档；未知 id → 404。 |
| `DELETE /model-profiles/{id}` | 删除它（若是激活项则清除 `active_model_profile`）→ `{"ok":true}`。删除不存在的 id 仍返回 `{"ok":true}`。 |
| `POST /frames/{id}/model-binding` | 重新固定一个打开的会话：带 `{model_id}` 时固定到该配置档的当前修订号（输入框的模型选择器），不带请求体时固定到当前激活的配置档。在丢弃旧绑定之前先检查目标凭据（`409 model_profile_needs_key`）；列表在显示后已变化时返回 `409 model_selection_stale`。已被准入的轮次保留它被冻结时的组合。 |

### 项目、笔记与文件夹

| 方法与路径 | 行为 |
| --- | --- |
| `GET /projects` | 无参数请求返回 `{"projects":[project…],"total":n}`（兼容性的完整列表）。带 `q`、`limit`、`cursor` 或 `offset` 时，信封还带 `next_cursor` 与 `has_more`；`limit` 为 1–100。官方客户端按不透明的键集 `cursor` 分页；`offset` 只在一个兼容窗口内有效，且不能与 `cursor` 合用。`q` 搜索项目的 `name` 与 `description`。非法游标返回 `400 invalid_cursor`。 |
| `POST /projects` | 请求体 `{name?,description?,context?,folder_path?}` → 项目 JSON（带 `conversation_count: 0`）。`folder_path` 绑定一个已存在的本地绝对目录。 |
| `GET /projects/{pid}` | 项目 JSON；不存在时返回 `{}`（**不是** 404）——一种兼容形状。团队模式下，对调用方未参与的项目返回 `404 project not found`。 |
| `GET /projects/{pid}/action-timeline?limit=` | 有界的跨会话安全 Timeline 投影，带会话标签。非整数、零或负数的 `limit` → `400 invalid_limit`；默认 500，上限 2000。 |
| `GET /projects/{pid}/lineage?limit=` | 项目范围的 Artifact/版本谱系图，节点/边数有界。同样的 `invalid_limit` 规则；默认 2000，上限 5000。 |
| `PUT\|PATCH /projects/{pid}` | 更新 `name`/`description`/`context`/`folder_path` → 项目 JSON。省略 `folder_path` 保留绑定；null/空值解除绑定。未知 id 返回 `404 project not found`，且不写入任何内容。 |
| `DELETE /projects/{pid}` | 删除项目及其 frames，并删除 artifact 文件和会话工作区 → `{"ok":true,"freed_files","freed_sessions"}`。其中某个会话可能仍有远程作业在运行时，返回 `409 remote_jobs_running` 且不删除任何内容，响应体以及 `?leave_remote_jobs=1` 的用法与 `DELETE /frames/{fid}` 相同；调用方无权查看的会话，其作业计入 `live_jobs`，但 `places` 不列出这些会话。`409 project_history_save_failed` 表示未能先保存所绑定项目文件夹的历史；项目保留。 |
| `GET /projects/{pid}/notes` | `{"notes":[note…]}`。 |
| `POST /projects/{pid}/notes` | 请求体 `{content}` → 笔记 JSON。 |
| `DELETE /notes/{note_id}` | `{"ok":true}`，未知 id 也如此（团队模式：非管理员得到 `404`）。 |
| `GET /projects/{pid}/folders` | `{"folders":[…]}`。 |
| `POST /projects/{pid}/folders` | 请求体 `{name}` → 文件夹行。 |
| `PUT\|PATCH /folders/{fid}` | 重命名 → `{"ok":true}`。未知 id 返回 `404 folder not found`；`name` 缺失、为空白或不是字符串时返回 `400`。 |
| `DELETE /folders/{fid}` | `{"ok":true}`，未知 id 也如此（团队模式：非管理员得到 `404`）。 |
| `POST\|PUT\|PATCH /frames/{fid}/folder` | 请求体 `{folder_id}`（或 null）→ `{"ok":true}`。 |
| `GET /local-folders?path=&hidden=` | 守护进程文件系统上的目录选择器：`{path,parent_path,entries:[{name,path}],truncated}`，只列目录。允许根之外的路径返回 `403 project_folder_outside_roots`。 |
| `GET /projects/{pid}/files?path=` · `GET /projects/{pid}/file?path=` | 已绑定项目文件夹的只读列表，以及单个文件的有界 UTF-8 预览（二进制 → 415）。未绑定文件夹的项目返回 `409 no_project_folder`。 |
| `GET\|POST /projects/{pid}/history` · `GET /projects/{pid}/history/{sid}` | 项目文件夹本地 `.openai4s/` 历史的状态、显式保存与不可变修订；保存的记录从不恢复执行权限。 |
| `GET\|POST /example/session` · `GET\|POST /example/disciplines` | 内置示例分析以及其他领域示例会话的状态。POST 必须带 `{"confirm": true}`（否则 `400 confirmation_required`），并在后台线程中植入。 |

项目文件夹的绑定、发现、读取与历史要求一个经过认证、绑定在回环地址上且
未配置受信代理的独立守护进程；团队部署和非本地部署返回
`403 local_project_folders_only`。读取会拒绝路径穿越、符号链接、凭据路径
和多重链接文件，会话导入也不会恢复文件夹授权。

### Frames（会话）与轮次

| 方法与路径 | 行为 |
| --- | --- |
| `GET /frames?project_id=&limit=&cursor=&running=` | `{"frames":[…],"next_cursor":…,"has_more":bool}`。键集分页，最新在前；`limit` 1–200（默认 100）；游标不透明，无法读取的游标返回 `400`。无人使用过的会话（没有消息、标题、Cell 或文件）保持隐藏。每行带实时的 `running`、`awaiting_approval` 及相关状态。 |
| `POST /frames` | 请求体 `{project_id,model?,reuse_empty?}` → 新根 frame 的 frame JSON。`project_id` 必填（`400 project_id_required`）；未知项目返回 `404`。`reuse_empty:true` 时返回该项目中最新的、未被使用且空闲的根会话，而不是再创建一个。 |
| `GET /frames/{fid}` | frame JSON，包含会话固定的 `model_profile_id` / `model_profile_revision`。未知或已删除的 id 返回 `404 session not found`。 |
| `PATCH /frames/{fid}` | 更新 `name`/`task_summary`，广播 `frame_update` → frame JSON。未知 id 返回 `404`，且不广播任何内容。 |
| `DELETE /frames/{fid}` | `{"ok":true}`。子智能体的 frame 返回 `404 not_a_session_root`，所有作用于会话实时状态的路由都如此。删除不会停止远程作业，而且删除后没有路由再列出它们。只要任一分支上可能仍有作业在运行，就返回 `409 remote_jobs_running` 且不删除任何内容；响应体另有 `live_jobs` 和 `places`，后者最多 10 项 `{frame_id,frame_name,branch_id,branch_name,live_jobs,providers}`。`503 compute_record_unavailable` 表示无法读取作业记录，同样不删除任何内容。`?leave_remote_jobs=1` 仍然删除，作业继续运行。会话的工作停止后会再次清点作业：此时若被拒绝，会话保留，但运行中的工作已停止，排队的已取消，kernel 也已结束。`409 project_history_save_failed` 同样保留会话。 |
| `GET /frames/{fid}/messages?from=&limit=&branch_id=` | 按分支投影的 `{"messages":[{message_id,role,content,created_at,fork_checkpoint_id,artifact_refs,…}…]}`，适用时带可选的 `annotations`、`attachments`、`memories`、`failure`、`cancelled`、`review_status`、`turn_id` 与 `execution_id` 字段。省略 `branch_id` 时选择持久的活动分支；包括它继承的前缀和 Revert 之后的延续，而兄弟/废弃行只保留在审计源中。`from`（默认 0）与 `limit`（默认 300）是真正的切片参数。 |
| `GET /frames/{fid}/steps` | `{"steps":[…]}`（已持久化的语义步骤）；完成的步骤可能带结构化的 `summary_parts`。 |
| `POST /frames/{fid}/message` | 启动一个轮次。请求体 `{request}`（或 `{input_data:{request}}`），可选 `model`、`plan`、`explore`、`task_mode`、`annotation_ids`、`mentions`、`attachments`、`client_request_id`、`steer`。未知会话在入队前即返回 `404`。`wait:false` 时 → `202 {"status":"accepted","frame_id","job_id","execution_id","owner":{"kind","id"},"queue_position"}`；默认（省略 `wait` 或为 true）阻塞直到轮次结果。`client_request_id`（32 个小写十六进制字符，仅 `wait:false`）把这次发送变成一张提交回执，客户端在响应丢失后可以查询。合法的单独 `finalize_response` 是一次 Engine 完成（即使前面某步运行过 Cell）；`host.submit_output(...)` 是 Python Cell 内部唯一能发出的完成。普通文字/结果以及耗尽最大轮数都不算成功。 |
| `GET /frames/{fid}/message-admissions/{client_request_id}` | 只读的回执查询：`admission_state` 以及作业、请求、执行、分支、模型绑定和拒绝字段。它从不提交。 |
| `GET /frames/{fid}/execution` | 权威 FIFO 快照：`{root_frame_id,owner,queue,queued_count,active_count,closed,close_reason}`。owner/queue 条目在已知时包括 `execution_id`、`{kind,id}` 所有者、状态、位置、分支/语言/generation 以及资源键。 |
| `POST /frames/{fid}/cancel` | 限定范围的取消。请求体 `{execution_id,owner:{kind,id}}`（或 `owner_kind` + `owner_id`）及可选 `reason` → `{ok,execution_id,owner,scope,…}`。缺少身份时返回 HTTP 400 并带 `error`；过期/不匹配的身份返回 `ok:false`。取消排队项不影响活动所有者；已处于 `finalizing` 的运行中票据返回 `ok:false`。取消一次正在运行的智能体执行时，也会停止该轮次启动的后台 cell（`background_stopped`）。 |
| `GET /frames/{fid}/status` | `{"frame_id","running","status","awaiting_approval","awaiting_answer",kernel:{…kernel 状态…}}`；`status` 是 frame 存储的状态。 |
| `GET /frames/{fid}/approvals` | 会话发出过的每个审批请求，最早在前，带其 `state`（`pending\|allowed\|denied\|timed_out\|cancelled`）和卡片字段。 |
| `GET /frames/{fid}/background` · `POST /frames/{fid}/background/{exec_id}/stop` | 会话在本守护进程上的 `host.exec_background` cell（只有脱敏预览），以及精确停止其中一个（团队模式下仅限所有者/管理员；隔离中的导入返回 `423`）。 |
| `POST /frames/{fid}/feedback` | 请求体 `{key,rating}` → `{"ok":true}`。 |
| `GET /frames/{fid}/feedback` | `{"feedback":[…]}`。 |
| `GET /frames/{fid}/session/export` | 原始、确定性的 Session 包 ZIP，带 `X-Content-SHA256` 与 `X-OpenAI4S-Session-Schema`。它包含分支所属消息、完整且已净化的提供方分组/线路状态、Notebook 与 Artifact/谱系记录、Revert 游标、证据审阅、检查点的计划/审阅/记忆快照、精确版本的完成交付，以及可选的 `runtime/*.json` 诊断；密钥材料会被拒绝。来自会话所属项目之外的记忆文本会被扣留，除非带 `?memories=all`。 |
| `POST /sessions/verify` | 原始 Session ZIP 请求体 → `200` 校验报告（`ok`、格式、schema 版本、归档哈希、问题）。只读取归档，不准入任何内容。 |
| `POST /sessions/import` | 原始 Session ZIP 请求体（不是 JSON，归档上限 128 MiB）→ HTTP 201，返回新的 `{project_id,root_frame_id,active_branch_id,kernel_state:"ended",view_only:true,trust_state:"quarantined",explicit_recovery_required:true,…}`。整个归档作为不可信输入进行预检，所有身份重新映射，权限降级，审阅自动化被禁用，不启动任何 Kernel/hook/包代码。隔离是持久的：在用户以 `{"confirm":true}` 调用 `POST /frames/{fid}/recovery/actions/restart_fresh` 之前，frame 范围的变更返回 HTTP 423；读取/导出/删除仍可用。 |

### Plan 模式

| 方法与路径 | 行为 |
| --- | --- |
| `GET /frames/{fid}/plan` | `{"frame_id","plan_id","status","plan"}`（无计划时为 null）。 |
| `POST /frames/{fid}/plan/approve` | `202 {"status":"accepted","frame_id","job_id","request_id","execution_id"}`——执行作为排队轮次运行在任何正在运行的轮次之后。 |
| `POST /frames/{fid}/plan/resume` | `202`，形状相同；只运行已暂停计划中未完成的步骤。其他计划状态返回 `409 plan_not_paused`。 |
| `POST /frames/{fid}/plan/revise` | 请求体 `{changes}`（或 `{feedback}`）；为空 → `400 {"error":"changes required"}`；否则 `202 {"status":"accepted","frame_id","job_id","request_id","execution_id"}`。 |
| `POST /frames/{fid}/plan/discard` | `runner.discard_plan` 的结果（同步）。 |

### 权限

| 方法与路径 | 行为 |
| --- | --- |
| `POST /frames/{fid}/decision` | 回答待处理的 `await_permission` 提示。请求体 `{decision_id,allow,scope?("once"),pattern?,message?}`。实时决定返回 `{ok,decision_id,allow,scope,resolution_context:"live_thread",requires_continue:false,original_action_executed:null}`，并唤醒那个被阻塞的确切调用。守护进程重启之后，它返回 `resolution_context:"after_restart"`、`original_action_executed:false`，对批准还返回 `requires_continue:true`；不会重放任何已存储的参数。重启后的 `once` 批准还会返回其精确授权的 `continuation_expires_at` 与 `continuation_authorization`；更宽的范围会持久化一条常设规则。规则不会匹配任何请求的网络访问回答返回 `400 network_rule_refused`，提示保持待处理。决定未被接受时，响应带有 `ok:false`、`error` 与 `code`：未知的决定与属于其他会话的决定同为 `404 decision_not_found`，冲突的决定为 `409`，已过期的为 `410 decision_expired`。 |
| `GET /frames/{fid}/permissions` | `{"root_frame_id","project_id","rules":{"global":[…],"project":[…],"conversation":[…]}}`——对该对话生效的规则，按作用范围分组。 |
| `POST /permissions` | 插入或更新规则。请求体 `{scope("global"),scope_id?,frame_id?,tool("*"),pattern("*"),decision("ask")}`；省略 `scope_id` 但给出 `frame_id` 时，从 frame 推导 scope id → `{"ok":true,"rule_id"}`。`request_network_access` 的模式会被规范化为它所指的主机。 |
| `POST /permissions/reset` | 重新植入默认规则 → `{"ok":true,"rules":[…]}`。 |
| `DELETE /permissions/{rule_id}` | `{"ok":true}`。 |

### 图像标注（图形审阅）

| 方法与路径 | 行为 |
| --- | --- |
| `GET /frames/{fid}/annotations?artifact_id=` | `{"annotations":[annotation…]}`。 |
| `POST /frames/{fid}/annotations` | 请求体 `{artifact_id,body`（或 `text`）`,artifact_name?,x?,y?}`（`x`/`y` 为 0–1 的比例；接受 `rel_x`/`rel_y` 作为别名）。缺少 artifact_id/body → 400；否则 → `201 {"annotation":…}`。团队模式下，`artifact_id` 不是调用方可见的文件时返回 `404`。服务器把标注钉绑定到 artifact 当前的版本 id 与校验和；钉之后被覆盖的文件在发送时以 `version_changed` 拒绝。 |
| `PATCH\|POST\|PUT /annotations/{aid}` | 请求体 `{body?,status?}` → `{"annotation":…}`。未知 id 返回 `404`，不支持的 `status` 返回 `400 invalid_status`，轮次持有该钉期间返回 `409 annotation_reserved`。 |
| `DELETE /annotations/{aid}` | `{"ok":true}`；轮次持有该钉期间返回 `409 annotation_reserved`。 |

### Kernel / Notebook（每会话）

Kernel 状态与执行日志的读取是惰性的：从不启动 Python 或 R。第一个
Agent/用户 Cell 只启动所选语言；只用原生工具或只有 `FinalizeAction` 的轮次
可以在没有任何 kernel 进程的情况下完成。

| 方法与路径 | 行为 |
| --- | --- |
| `GET /frames/{fid}/execution-log` | `{"kernels":[id…],"entries":[cell…]}`；条目包括稳定的 `producing_cell_id`、`cell_index`、会话内单调的 `state_revision`、由尝试派生的 `generation_id`（旧行或未获取 worker 时可为 null）、`kernel_id`、`language`、`origin`、源码/输出/错误、文件/图形、用量、已记录时不可变的重试元数据、Cell 只运行了工作区脚本时可选的 `inlined_script`，以及 `egress_blocked`（kernel 出站代理拒绝了该 Cell 的多少个请求）。 |
| `POST /frames/{fid}/kernel/execute` | 请求体 `{code,language?,execution_id?,client_request_id?,wait?}`，language 为 `python`（默认）或 `r`。默认/`wait:false` 立即返回 HTTP 202 `{status:"accepted",job_id,execution_id,owner,queue_position}`，使排队中的 cell 仍可寻址。`wait:true` 阻塞直到 FIFO 拥有的 Cell 完成并返回结果。随产品发布的 Notebook 发送 `client_request_id` 提交回执而不是 `execution_id`；`GET /frames/{fid}/kernel/admissions/{client_request_id}` 读回它。执行总是追加，从不编辑历史。 |
| `POST /frames/{fid}/kernel/restart` | → `{"ok":true,"status":"restarted","generation","generation_id","frame_id"}` + `kernel_status` WS 事件。团队模式下仅限所有者/管理员。 |
| `POST /frames/{fid}/kernel/stop` | → `{"ok":true,"state":"stopped"\|"none","frame_id","cancelled_queued":[…]}`。停止还会取消在会话队列中等待的消息和 Cell；`cancelled_queued` 是它们的 execution id，不含正在运行的那一个。团队模式下仅限所有者/管理员。 |
| `POST /frames/{fid}/kernel/start` | → `{"ok":true,"state":"running","generation","frame_id",…}`。团队模式下仅限所有者/管理员。 |
| `POST /frames/{fid}/kernel/interrupt` | 精确票据停止。请求体 `{execution_id,owner:{kind,id}}`（或所有者别名）标识一张票据。只有*运行中*的票据会被中断，且只通过其冻结租约；排队中的票据保持排队，调用返回 `ok:false`（要移除它请用 `POST /frames/{fid}/cancel`），已处于 `finalizing` 的票据同样如此。结果中的 `interrupted` 标志说明是否真的向某个租约发了信号。缺少身份返回 HTTP 400；过期/所有者错误的请求返回 `ok:false`。随产品发布的 Notebook 停止控件只选择 `user_repl` 票据。团队模式下仅限所有者/管理员。 |
| `GET /frames/{fid}/kernel` | Kernel 状态：`{frame_id,state("none"\|"running"\|"stopped"\|"ended"),alive,generation,generation_id,generation_ordinal,last_activity_at,ended_reason,turn_running,cell_count,manual_stop,repl_enabled,env:{name,language,python_version,pending,kernel_id}}`。`repl_enabled` 是手动 cell 开关：`OPENAI4S_NOTEBOOK_REPL` 强制开启，否则由 `GET /notebook/settings` 决定。 |
| `GET\|PUT /notebook/settings` | 手动 Notebook cell 的设置开关：`{repl_enabled, env_forced, can_change}`。全实例生效；团队模式下 PUT 仅限管理员。 |
| `POST /frames/{fid}/kernel/install` | 请求体 `{packages:[…]}` 或 `{package}`（+`restart`，默认 true）→ pip 安装报告（`{ok,installed,…,restarted}`）。团队模式下仅限管理员。 |
| `GET /frames/{fid}/environments` | `{"environments":[…],"current","current_r","default","pending","runtimes"}`；`runtimes` 说明每种语言实际运行在什么环境里，不含路径。 |
| `POST /frames/{fid}/kernel/env` | 请求体 `{env}`（或 `{name}`）——把 kernel 切换到预构建环境（会重启）→ `{"ok":true,"state","env","generation","language","python_version","frame_id"}`。仅含 R 的环境则改为重定向会话的 R cell。团队模式下仅限所有者/管理员。 |

**Notebook REPL 闸门：** Notebook 默认是**只读执行轨迹**。变更性的
`kernel/*` 路由——`execute`、`restart`、`stop`、`start`、`interrupt`——
除非手动 cell 已开启（设置 → 通用、`PUT /notebook/settings` 或
`OPENAI4S_NOTEBOOK_REPL`），否则返回 `403 {"error":…}`。`kernel/install`
刻意不受此闸门约束：它支撑的是设置 → 计算，而不是任意的 Notebook 执行。
不运行代码的 `kernel/env` 也不受约束。只读的 `GET /frames/{fid}/kernel` 与
`GET /frames/{fid}/execution-log` 始终可用。REPL 标志不是授权：团队模式下
只有会话所有者或管理员可以停止、重启、启动、中断它或更改其运行环境。
`GET /frames/{fid}/kernel` 在 `repl_enabled` 中报告当前状态。开启后，随
产品发布的 UI 提供多行 Python/R 输入和 Shift+Enter；每次提交都通过与 Agent
和生命周期工作相同的 FIFO 协调器追加一个 Cell。

**`kernel_id` 运行时片段：** kernel 与执行日志路由返回的 `kernel_id` 现在
带有运行时片段——默认环境为 `python`，智能体切换 conda 环境后为
`python — struct` / `python — phylo` 等——以便每个 cell 行标明它在哪个环境
下运行。`state_revision` 目前复用会话中持久的 Cell 序号。它是用于过期/只读
UI 标注的状态变更游标，不是序列化的变量状态，也不能证明更早的内存命名空间
可以恢复。`generation_id` 是绑定到执行尝试的 UUID，而不是从这个显示标签
反推出来的值。

### 科学会话工作台

这些路由是 `SessionDomainService` 与 `SessionWorkbenchStateService` 之上的
薄 Gateway 适配层：

| 方法与路径 | 行为 |
|---|---|
| `GET /frames/{fid}/action-timeline?branch_id=&before_ordinal=&after_ordinal=&limit=` | 面向研究者的 Action Ledger 投影。`limit` 默认 500，必须为 1–500。不带游标时返回最新窗口；`before_ordinal` 向更早移动，`after_ordinal` 向更新移动。游标必须非负且互斥（非法值 → 400）。字段有界/已脱敏，省略原始参数与提供方线路状态。包含规范化用量；只有记录了显式部署价格元数据时 `cost` 才非 null。被拒绝的请求显示为 `status: "denied"`。响应元数据包括 `count`、`total_count`、`truncated`、`has_earlier`、`has_more`、`first_ordinal` 与 `last_ordinal`。 |
| `GET /frames/{fid}/execution-queue` | 权威执行快照（`/execution`）的别名；排队项还带 `held`。`POST …/execution-queue/resume` 与 `POST …/execution-queue/{execution_id}/steer` 分别恢复被挂起的队列，以及把一条排队消息标记为在运行中轮次的下一步插入。 |
| `GET /frames/{fid}/context` | 安全的 token 构成投影：总量/上限、消息数、交接/压缩状态（包括压缩触发比例与阈值），以及文本/图像/工具/线路 token 分层；不含消息内容。 |
| `GET /frames/{fid}/security` | 汇总的沙箱自检投影，外加按语言的 `sandbox.runtimes[]`、持久权限待处理数和 Notebook 交互标志。仅 Python 与仅 R 的会话报告实际运行过的 worker；两个 worker 都未启动前，状态如实为 `not_started`，而不是推断值。 |
| `GET /frames/{fid}/delegations` | 安全且持久的子智能体树、共享的派生预算、带机器可读 `task_status` 与 `stop_reason` 的进度/终止状态、强制覆盖摘要以及引导投递计数。浏览器投影不包含结果/输出正文和引导文本。 |
| `GET /frames/{fid}/branches` | 分支树，以及检查点和能力描述符。GET 不会创建初始分支/检查点。 |
| `GET\|POST /frames/{fid}/checkpoints` | 列出或创建不可变检查点。`/branches/checkpoints` 是别名。POST 接受 `branch_id`、`reason`、`expected_head`。`branch_id` 是调用方正在显示的分支：当前打开的是另一个分支时返回 `409 branch_changed`，且不执行任何操作。 |
| `POST /frames/{fid}/branches/fork` | 请求体必须恰好选择 `from_checkpoint_id`、`from_cell_id` 或 `from_message_id` 之一；可选 `name`。Cell/消息来源只能通过本根会话中精确的边界检查点解析。没有这种检查点的旧历史返回 409。`before_source: true`（仅与 `from_message_id` 一起）从该问题之前刚拍下的检查点分叉。新分支有独立工作区，并保持非活动/只读。 |
| `POST /frames/{fid}/branches/{branch_id}/activate` | 精确的 FIFO 生命周期变更。停止旧分支的运行时；旧分支若有改动，先把它存入一个内部检查点；再原子地选择所请求分支/检查点的附属状态，并返回 `status: active\|partial\|failed` 以及逐维度的应用/恢复细节。被打开分支文件夹中的文件从不会被覆盖：`dimensions.workspace` 给出已改动、缺失和新增文件的数量，`dimensions.artifacts.missing` 列出自检查点以来被删除的文件。会话自身的权限规则以及 Skill 与 specialist 开关保持不变（`applied:false`）。有后台 Cell 在运行时返回 `409 trusted_capture_busy`。它从不修改旧分支的历史。 |
| `DELETE /frames/{fid}/branches/{branch_id}` | 删除既非活动分支、也非主线的分支 → `{ok,root_frame_id,branch_id,deleted_at}`，并广播 `branch_deleted` 事件。分支只作墓碑标记，不抹除记录：它从分支列表中消失，也不能再被激活。`404 branch_not_found`；`409 branch_active`、`branch_main_line` 或 `session_busy`；该分支上可能仍有远程作业在运行时返回 `409 remote_jobs_running`，规则同 `DELETE /frames/{fid}`。 |
| `POST /frames/{fid}/revert/preview` | 请求体 `{target_checkpoint_id,branch_id?}` → `{preview}`，包括工作区/消息/动作/Notebook/artifact/环境/权限/能力差异及冲突。`capabilities` 只列出为会话自身开启或关闭的 Skill 与 specialist。`/branches/revert-preview` 是别名。 |
| `POST /frames/{fid}/revert/apply` | 经过冲突检查的仅追加 revert，会使活动 kernel 失效；无法安全应用时返回 409。项目记忆是共享的，所以 revert 只撤销本会话自检查点以来的记忆变更。它会恢复检查点为会话自身记录的权限规则以及 Skill 与 specialist 开关。`projection.artifacts.missing` 列出自检查点以来被删除的文件。`branch_id` 不是当前打开的分支时返回 `409 branch_changed`。`/branches/revert` 是别名。 |
| `POST /frames/{fid}/revert/undo` | 请求体 `{revert_checkpoint_id,branch_id?}`——回到记录的 revert 前检查点，冲突检查与 `409 branch_changed` 同上。 |
| `GET /frames/{fid}/revert/operations` | 持久的 revert 操作历史。 |
| `GET /frames/{fid}/recovery` | 安全的 Recovery Journal 状态投影。 |
| `GET /frames/{fid}/recovery/actions` | 描述当前根分支上的五个选择：带票据的变更 `restore`、`retry` 与 `restart_fresh`，以及不做变更的指引选择 `inspect_log` 与 `continue_view_only`。 |
| `POST /frames/{fid}/recovery/actions/{restore\|retry\|restart_fresh}` | 在精确的恢复执行票据下运行所声明的已验证恢复动作。`restart_fresh` 要求 `{"confirm":true}`，且从不声称恢复了命名空间。 |
| `GET /frames/{fid}/kernel/variables?language=python\|r` | 有界、仅在空闲时可用的变量检查器投影。从不启动已停止的语言 worker，并返回明确的 Busy/Restoring/Ended/Not Started 状态。 |
| `GET /frames/{fid}/notebook/export?language=&variant=` | `python`/`r` 时返回原始、确定性的 `.ipynb`；省略或 `bundle` 时返回稳定的 ZIP，含 Python Notebook、仅在存在 R cell 时才有的 R Notebook 以及清单；`markdown` 返回按执行顺序的单个 `.md`；`variant=clean` 返回清理过、可重新运行的 Notebook。两种 `.ipynb` 形式中，每个运行过的 Cell 都带 `metadata.openai4s.output_versions`，即它留下的每个文件的 `{filename,artifact_id,version_id}`；空列表表示没有已确认的版本。带 `Content-Disposition` 与 `X-Content-SHA256`。 |
| `GET /frames/{fid}/session/export` | 原始、确定性、带清单哈希的 Session 包。 |
| `GET /renderers` | 安全的科学渲染器描述符目录，包括用于已保存 `.ipynb` 文件的只读 `notebook` 渲染器。 |
| `GET /artifacts/{aid}/renderer?version=&root_frame_id=` | 选择与版本绑定的渲染器描述符，以及不可变的校验和/大小/来源元数据；从不执行 Artifact 内容。 |
| `POST /artifacts/{aid}/sandbox-grant?version_id=` | 签发 `GET /sandbox/{grant}/preview/{ident}`（§1）所用的、带签名且会过期的授权。 |

Timeline UI 先请求最新的 500 条记录。当 `has_earlier` 为 true 时，它提供一个
显式控件，请求 `before_ordinal=<first_ordinal>&limit=500`，按持久分组身份
合并，并最多保留 2,000 条记录，同时不丢弃最新窗口。

Notebook 标题栏和来源执行视图下载的是 Notebook 导出路由的 clean 形式。
其菜单还提供原始 bundle、独立的 Python 与 R 文件、Markdown 形式以及已执行的源码
（`GET /frames/{fid}/execution-sources/export`）。

### Artifacts

| 方法与路径 | 行为 |
| --- | --- |
| `GET /frames/{fid}/artifacts` | artifact JSON 的**裸数组**；行还带 `exists`（当前版本来源的工作区文件被删除时为 false）、`version_count` 与 `version_number`。 |
| `GET /projects/{pid}/artifacts` | **裸数组**——项目内所有对话的全部 artifact。 |
| `GET /frames/{fid}/artifacts.zip` | 会话当前 Artifact 版本的原始 ZIP。 |
| `GET /projects/{pid}/artifacts.zip` | 项目内当前 Artifact 版本的原始 ZIP。 |
| `GET /artifacts/{aid}/lineage?version=` | `{"artifact_id","filename","interactions":[{kind:"cell",…}\|{kind:"save",at}],"dependency_mappings":{"inputs":[…]}}`，外加可选的 `producer` 与 `capture_observations` 投影。未知 artifact → 填充 null/空值的基础形状，HTTP 200（**不是** 404）。 |
| `GET /artifacts/{aid}/environment?version=` | 为产生它的那次运行捕获的环境快照，`{"source":"captured",…}`。显式给出的缺失/外部版本返回 `404 artifact_version_not_found`；有效版本但没有记录快照返回 `404 environment_snapshot_unavailable`。只有不带版本的请求才可能回退到实时冻结 `{"source":"live",…}`。 |
| `POST\|PUT\|PATCH /artifacts/{aid}/priority` | 请求体 `{priority:int}` → `{"ok":true,"artifact":…\|null}`。 |
| `GET /artifacts/{aid}/versions` | `{"versions":[{version_id,filename,ordinal,is_latest,size_bytes,content_type,checksum?,producing_cell_id?,created_at,snapshot_available,vector_twin,retrieval_source?}…]}`。`snapshot_available` 说明精确版本路由能否提供该版本。 |
| `POST /artifacts/{aid}/versions/{vid}/restore` | 回滚活动文件与最新指针 → `{"ok":true,"artifact","version_id","restored_from_version_id"}`。未知版本以及 `restore_denied`、`restore_refused`、`restore_failed` 都返回带 `error` 的 `404`。广播一个指明已恢复版本的 `artifact_created`（见 §3）。 |
| `POST\|PUT\|PATCH /artifacts/{aid}/edit` | 请求体 `{content, expected_version_id?}`（文本）。显式给出的 `expected_version_id` 必须是非空字符串（`400`），当前 head 不同则在写入任何内容前返回 `409 artifact_version_conflict`。非文本 artifact → `415`；未知 → `404` → `{"ok":true,"artifact_id","version_id","size_bytes","unchanged"}`；内容未变时不创建版本也不发事件。 |
| `POST\|PUT\|PATCH /artifacts/{aid}/rename` | 请求体 `{filename}`；缺失 → `400`；未知 → `404`；名称已被其他文件占用 → `409 artifact_exists` → `{"ok":true,"artifact_id","filename","moved"}`。工作区中的文件一并重命名（没有该文件时 `moved:false`）。文件仍留在原文件夹；新名称没有扩展名时保留原扩展名。 |
| `DELETE /artifacts/{aid}` | 删除行和快照文件 → `{"ok":true}`，并广播一个*裸*的 `artifact_created`。被完成交付固定的版本返回 `409`；请改为删除其所属会话。 |
| `GET /artifacts/{ident}` | **原始字节**（见 §1）。 |
| `POST /uploads` | **Base64 JSON 上传——不是 multipart。** 请求体 `{filename?, content_base64`（或 `content`，或 `content_text`）`, frame_id?, project_id?}`；内容字段恰好一个（两个则 `400`）。Base64 解码是严格的：空白被去除，字母表之外的其他字符一律 `400`；被拒绝的上传不写入任何内容。`content_text` 以 UTF-8 上传文本。文件落在会话工作区（无 `frame_id` 时为 `data_dir/uploads`），注册为带版本的 artifact（`is_user_upload`），在同一 frame 中重复上传同名文件默认创建新版本 → `{"artifact_id","id","filename"}`，其中 `filename` 是实际保存的名称。`if_exists:"error"` 在名称已被占用时以 `409 artifact_exists` 拒绝，`if_exists:"rename"` 把文件存为第一个空闲的 `name-2.ext`。在不区分大小写的磁盘上，`Data.csv` 与 `data.csv` 是同一个文件。团队模式下，`frame_id` 必须是调用方可控制的会话（无权查看时 `404`，只能读取时 `403 owner_only`）；不带 `frame_id` 时，`project_id` 必须是调用方可以在其中新建会话的项目，或在共享的 `default` 项目对其开放时省略（否则 `404`）。 |

轮次、Cell、后台 Cell 或另一处改动占用会话文件期间，向该会话上传文件，
以及编辑、恢复、重命名或删除其中的文件，都会返回 `409 trusted_capture_busy`，
且不写入任何内容。请求不会排队；之后需要重新发送。

工作台还使用与版本绑定的 Artifact 检查路由——
`/artifacts/{aid}/table`、`/table/profile`、`/table/export.csv`、`/diff`、
`/structure`、`/pdf-text`、`/html-outline`、`/preview-table`、`/word-preview`、
`/review`、`/reproduction`、`/artifacts/versions/{version_id}/vector` 与
`/page-preview`，以及 `GET /projects/{pid}/artifact-index`——它们都不执行
Artifact 内容。`/reproduction` 的响应带 `script_outdated`：
为 `true` 时，已保存的 `script` 中的变量可能取自错误的 Cell，因此值可能不对；
`cells` 给出正确的 Cell。

### Skills / agents / specialists / connectors

| 方法与路径 | 行为 |
| --- | --- |
| `GET /skills/catalog` | `{"skills":[{…,enabled}…]}`。 |
| `PUT\|PATCH /skills/catalog/{name}/enabled` | 请求体 `{enabled}` → `{"ok":true}`。Skill 启用状态通过限定范围的能力状态持久化，并由发现/提示/运行时加载强制执行。 |
| `POST /skills` | 在 `<data_dir>/user-skills` 下创建一个 Web 编写的 `user` Skill：`{name,description?,body\|content}`。与内置名称冲突以及不安全的路径会被拒绝。 |
| `POST /skills/import` | 接受 `content` 中的原始 `SKILL.md`，或显式的 `{name, description, body}`。粘贴的 frontmatter 被保留；只重写 `name`、`description` 与 `origin`，且 `origin` 恒为 `user`，因此导入的 frontmatter 无法冒充内置信任。无效的 `capabilities.network` 模式返回 `400 skill_capability_invalid`，且不写入任何内容。 |
| `GET\|PUT\|PATCH\|DELETE /skills/{name}` | 读取 / 更新 / 删除用户 Skill（名称需 URL 编码）。内置 `openai4s` Skill 仍不可编辑/不可删除。 |
| `GET /skills/{name}/versions` | 个人的不可变版本/事件历史以及安全的活动清单；从不返回存储的源字节。 |
| `POST /skills/{name}/rollback` | 请求体 `{version_id}`，原子地激活一个保留的个人版本。 |
| `GET /projects/{project_id}/skills/catalog` | 只返回项目自有的 Skill 覆盖层；省略个人回退项和内置条目。 |
| `GET /projects/{project_id}/skills/{name}/versions` | 精确的项目范围不可变历史。未知项目以失败关闭。 |
| `POST /projects/{project_id}/skills/{name}/rollback` | 请求体 `{version_id}`，只在该项目内激活一个保留版本。团队模式下，含 `kernel.py` 的版本需要管理员（`409 skill_admin_required`）。 |
| `GET /agents` | 内置智能体描述符的裸数组（带 `enabled`）。 |
| `PUT\|PATCH /agents/{name}/enabled` | `{"ok":true,"name","enabled","scope"}`；未知名称返回 `404`。该开关保存为全局的 Specialist 能力状态，由委派强制执行。 |
| `GET /agents/{name}` | 智能体描述符或 `404 {"error":"unknown agent"}`。 |
| `GET /specialists` | `{"builtin":[…],"specialists":[…]}`。 |
| `POST /specialists` | 按 `name` 插入或更新（缺失时 400）→ 智能体行。 |
| `GET\|PUT\|PATCH\|DELETE /specialists/{name}` | CRUD；GET 找不到时返回 `{"error":"not found"}` 的 404。 |
| `GET /connectors` | `{"connectors":[…]}`（MCP 服务器）。 |
| `POST /connectors` | 必须提供 `{name,command}`（否则 400）→ connector 行。 |
| `GET /connectors/directory` | `{"directory":[…]}`——精选的安装列表。演示用的 `example` 服务器只在 `OPENAI4S_DEMO_CONNECTOR=1` 时列出。 |
| `PUT\|PATCH /connectors/{id}/enabled` | `{"ok":true}`。 |
| `POST /connectors/{id}/probe` | 启动服务器并列出工具；未知 id → 404。 |
| `POST /connectors/{id}/call` | 请求体 `{tool,args}`（对 DataPro 还可带 `frame_id?`，指定其结果编入哪个会话的索引）→ 工具结果；调用失败时返回 `502 connector_failed`，不回显服务器自己的消息。 |
| `DELETE /connectors/{id}` | 断开并删除 → `{"ok":true}`。 |

### Compute / environments / kernel packages

| 方法与路径 | 行为 |
| --- | --- |
| `GET /compute/gpu` | 本地 GPU 检测报告。 |
| `GET /compute/ssh-aliases` | 来自 `~/.ssh/config` 的 `{"aliases":[…]}`。团队模式下仅限管理员。 |
| `GET /compute/remote` | 已登记远程主机信息以及 `available_aliases`。团队模式下仅限管理员。 |
| `POST /compute/remote` | 请求体 `{alias,label?}`；alias 必须存在于 `~/.ssh/config`（否则 400）；通过 SSH 探测 GPU → `{"ok":true,"alias",…,"info"}`。 |
| `DELETE /compute/remote/{alias}` | `{"ok":bool}`。 |
| `GET /compute/providers` | `{"providers":[…]}`。 |
| `GET /compute/local/hostinfo` | 主机信息快照。 |
| `GET /compute/jobs` | `{"jobs":[…]}`。 |
| `POST /compute/jobs` | 请求体 `{command\|code,kind("bash"),cwd?,deadline_s?}` → 作业行。`deadline_s` 默认一小时，必须在 (0, 24 h] 内；拒绝带稳定的 `code` 和非 200 状态码。**本地代码执行端点**——它以守护进程自身账户运行命令，位于访问令牌和 Origin 检查之后；团队模式下仅限管理员。 |
| `POST /compute/jobs/{id}/cancel` | `{"ok":true,"status"}`。未知 id 返回 `404 job_not_found`；停止未能结束的作业返回 `500 job_cancel_failed`。 |
| `GET /compute/jobs/{id}` | 作业行及 `output`；未知 id 返回 `404 job_not_found`。 |
| `GET /frames/{fid}/compute/tasks?limit=&state=&cursor=` | 会话当前打开的分支上记录的远程作业 → `{tasks,live_count,total_live_count,has_more,next_cursor,polled:false}`。只读取记录，不联系任何主机。`limit` 最大为 200（也是默认值）；`state` 为 `all` 或 `live`；取值错误返回 `400 invalid_limit`、`invalid_state` 或 `invalid_cursor`。记录无法读取时返回 `503 compute_record_unavailable`。 |
| `POST /frames/{fid}/compute/tasks/{job_id}/refresh` | 向主机询问一个作业；作业已结束时取回并登记其文件 → 该作业，带 `polled`。主机没有给出可用的答复，或记录已显示作业结束时，`polled` 为 `false`。 |
| `POST /frames/{fid}/compute/tasks/{job_id}/cancel` | 请求体 `{"confirm":true}`（否则 `400 confirmation_required`）→ `{outcome,task}`。`200 cancel_confirmed`；作业可能仍在运行并计费时返回 `202 cancel_indeterminate`，带 `reason` 与 `hint`；若 `reason` 为 `sandbox_unconfirmed`，则作业已结束，但其沙箱可能仍在计费；作业此前已结束时返回 `409 already_terminal`，作业如何结束见 `task`；会话没有该作业的记录时返回 `404 not_found`；`503 compute_record_unavailable`。对 `byoc:*` provider，取消会销毁沙箱，其中的其他作业也随之结束。 |
| `GET /environments/status` | `{"environments":[{language,status,python_version,package_count,packages,preinstall}],"standard_profile_readiness":{…}}`。就绪对象始终存在，除非开启了可信交付开关，否则报告 `feature_disabled`。 |
| `GET /environments` | 与 `GET /frames/{fid}/environments` 形状相同，但不针对会话。 |
| `GET /kernel/packages` | `{"packages":[…],"preinstall":{…}}`。 |
| `GET /kernel/environment` | 供“来源 → 环境”使用的完整环境冻结。 |
| `POST /kernel/install` | 请求体 `{packages}` 或 `{package}` → 带 `installed_versions` 的安装报告（不重启 kernel）。团队模式下仅限管理员。 |

### Memory / network / web-search 配置

| 方法与路径 | 行为 |
| --- | --- |
| `GET /memory/enabled` | `{"enabled":bool,"override":null}`；除非被关闭，记忆默认开启。 |
| `PUT\|PATCH\|POST /memory/enabled` | 请求体 `{enabled}` → `{"enabled"}`。 |
| `GET /memory?project_id=` | `{"enabled","memories":[…]}`；`project_id` 为项目 id、`global`，或表示跨项目视图的 `all`，默认为 `default`。每行带 `source`（`user`、`agent`、`auto`，较旧的行为 `null`）。 |
| `POST /memory` | 请求体 `{content,block?("general"),project_id}` → 记忆行。`project_id` 为 `global` 或项目 id；缺失时返回 `400 memory_scope_required`。 |
| `GET /memory/categories?project_id=` | `{"categories":[…]}`。 |
| `GET /memory/context?project_id=` | `{"context":"- …\n- …"}`。 |
| `DELETE /memory/{id}?project_id=` | `{"ok":true}`。`project_id` 必填（`400 memory_scope_required`）；不在该范围内的 id 返回 `404 memory_not_found`。 |
| `GET\|PUT /memory/auto` · `GET /memory/pending` · `POST /memory/{id}/confirm\|dismiss\|move` | 自动记忆捕获：它的开关与每日预算，以及待审阅的候选记忆队列；候选记忆只有经人确认后才生效。 |
| `GET\|PUT\|PATCH\|POST /network/status` | 写入时切换 `OPENAI4S_ALLOW_NETWORK`（进程环境 + 设置）；始终返回 `{"enabled":bool}`。 |
| `GET\|PUT /network/settings` | 出站模式（`off`、`ask` 或 `allowlist`；默认 `ask`）、允许名单分类、安装代理/索引设置和联系邮箱。设置了 `OPENAI4S_EGRESS` 时以它为准，会改变模式的 PUT 返回 `409 egress_mode_env_locked`。团队模式下写入仅限管理员。 |
| `GET /preferences/builtin-allowlist` | `{"enabled","egress_mode","granted":[domains],"groups"}`。 |
| `DELETE /frames/{fid}/network-grants/{host}` | 收回只绑定在该会话上的网络授权。 |
| `GET\|PUT\|PATCH\|POST /search/config` | 豆包搜索之后的备用网页搜索引擎：`{endpoint, api_key_configured, doubao_configured, order, engines}`。引擎有默认开启的 `tavily`、`you`、`builtin`，以及默认关闭的 `parallel`、`specstream`、`tinyfish`。写入接受密钥与引擎顺序；从不回显密钥。 |

### 其他路由族

这些路由族在上面的路由之后发布；每个都由一个专门的 `server/*_routes.py`
模块或一个 Gateway 分支以及各自的测试支撑。
[代码旁的 Web API 文档](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/webapp-api.md)列出了它们的完整形状。

| 路由族 | 用途 | 状态 |
| --- | --- | --- |
| `/auth/login`、`/auth/logout`、`/auth/me`、`/auth/redeem-invite`、`/auth/me/password`、`/auth/me/llm-key`、`/auth/me/replays` | 团队模式登录（`/login`）、邀请、修改密码、由密钥代理保管的每用户模型密钥，以及只读的回放列表。 | **Implemented**，默认关闭（`OPENAI4S_TEAM_MODE=1`） |
| `/team/users/…`、`/team/projects/{pid}/members/…`、`/team/invites/…`、`/team/quotas/…` | 团队管理：停用/启用/重置账户、项目成员、邀请、配额。 | **Implemented**，默认关闭；仅限管理员 |
| `/files`、`/files/download`、`/files/upload` | 来自 `OPENAI4S_DATA_ROOTS` 的共享实验室数据根。 | 配置了数据根时为 **Implemented** |
| `/onboarding`、`/onboarding/profile`、`/onboarding/complete` | 由存储配置推导的首次运行向导状态；不联系任何提供方。 | **Implemented** |
| `/diagnostics/status`、`/diagnostics/checks`、`/diagnostics/bundle` | 被动的安全态势、`doctor` 检查项，以及已脱敏的支持包。status 中的 `security.resolved.kernel_network` 说明新的本地 kernel 预计拥有怎样的网络，或没有任何 Cell 能运行（`state:"no_cells"`）。 | **Implemented**；团队模式下仅限管理员 |
| `/updates/status`、`/updates/check` | 只报告的版本检查；没有安装动作，`apply_available` 恒为 `false`。 | **Implemented**（仅报告） |
| `/mhs-lab/…` | OpenMHS 模拟实验室：状态、活动、结果、链校验、设备市场、设备安装/移除、启动/停止、设置、急停、重置。没有 OpenMHS 时只有 `status` 与 `setup` 应答；其他路由返回 `404 mhs_lab_unavailable`。 | 可导入 OpenMHS 时为 **Implemented**；团队模式下操作员动作仅限管理员 |
| `/volcengine/…` | 包装官方 `arkcli` 的火山引擎 Ark 账户连接器；从不返回 IAM 标识、令牌或密钥。 | **Implemented**；需要 `arkcli` |
| `/frames/{fid}/auto-mode`、`/frames/{fid}/auto-audits` | Auto Mode 选择的读取/配置，以及审计列表。不存在状态转换端点；除非开启 `OPENAI4S_STAGE2_AUTO_RUN_STORAGE`，PATCH 返回 `409 auto_mode_storage_disabled`。 | **Partial** |
| `/shares`、`/frames/{id}/shares`、`/shares/{id}` | 通过你自己运营的出站中继发布的只读会话分享；分享被禁用或中继未配置时返回 `403`。分享到期后即停止提供。 | **Implemented**，默认关闭 |
| `/orchestration/jobs/…`、`/orchestration/profiles` | 与后端无关的批处理作业，写成持久行并由协调器提交；默认在本机运行，`cluster.toml` 配置了调度器时交给调度器。作业属于提交者；管理员可见全部，他人的作业返回 `404`。 | **Implemented**（批处理） |
| `/sessions/{id}/compute`、`/sessions/{id}/compute/release` | 把会话的 kernel 放到已授予的资源上。内置的本地与 Slurm 后端以 `409 remote_isolation_required` 拒绝交互式放置。 | **Partial** |
| `/attention`、`/frames/{id}/seen`、`/session-pins` | 跨会话的“等你处理”列表、按人记录的已读标记，以及置顶会话。 | **Implemented** |
| `/usage`、`/usage/prices`、`/licensing`、`/credentials/…`、`/storage/usage`、`/storage/cache/clear`、`/object-storage/…`、`/cluster/config`、`/compute/providers/{id}/credentials`、`/kernels/monitor` | 设置页面：用量与价格元数据、许可、凭据清单、存储、对象存储导出、集群配置、提供方凭据以及运行中的 kernel。团队模式下全实例写入仅限管理员。 | **Implemented** |
| `/doubao-search/…`、`/datapro/…`、`/ollama-web/config`、`/connectors/science-sources` | 搜索与数据连接器配置。 | **Implemented** |
| `/telemetry/consent` | 需主动选择加入的匿名遥测同意；默认关闭，撤销时删除安装 id。 | **Implemented**，默认关闭 |
| `/experimental/judgment` | 默认关闭的实验性语义判断设置。 | **Prototype**，默认关闭 |

## 3. WebSocket 契约（`/api/v1/ws`）

标准 RFC-6455 升级（手写实现：计算 `Sec-WebSocket-Accept`，无扩展/子协议）。
双向消息都是 JSON 文本帧。协议 `ping` 帧（opcode 0x9）以 `pong` 帧应答；
JSON `{"type":"ping"}` 以 `{"type":"pong"}` 应答（前端每 25 秒发送一次 JSON
形式）。

### 客户端 → 服务器消息

| 消息 | 效果 |
| --- | --- |
| `{"type":"ping"}` | → `{"type":"pong"}`。 |
| `{"type":"view_session","root_frame_id":fid}` | 让此连接订阅 `fid` 的事件。若有轮次正在进行，会重放 `since_seq` 之后缓冲的当前轮次事件（`replay_begin` … 事件 … `replay_end`）；任何待处理的 `await_permission` 提示都会从持久存储重新发送，即使重启后尚未重建会话运行时。`frame_id` 被接受为别名。 |
| `{"type":"unview_session","root_frame_id":fid}` | 取消订阅。 |
| `{"type":"view_directory","project_id":pid}` | 声明此标签页显示的会话列表（一个项目 id，或 `null` 表示全部），使该连接能收到它未在查看的会话的 `session_status`；`status:"deleted"` 表示该会话已被删除。每个事件仍会按登录身份的会话可见性检查。 |
| `{"type":"cancel_execution","root_frame_id":fid,"execution_id", "owner":kind,"owner_id":id}` | 请求精确票据取消，并收到 `execution_cancel_result`。`cancel` 作为兼容类型被接受，但缺失/过期/不匹配的身份以失败关闭。 |

事件只投递给订阅了该事件 `root_frame_id` 的连接。`session_status` 是例外：
它发给 `view_directory` 覆盖该会话所属项目的连接。

### 服务器 → 客户端事件

每个事件都有 `type`，并（经由 hub 发射器）带 `root_frame_id`；大多数还带一个
冗余的 `frame_id`。前端以 `m.root_frame_id || m.frame_id` 为键。下表列出核心
事件；[代码旁的文档](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/webapp-api.md)
还涵盖更新的事件，例如 `user_message`、`model_wait`、`candidate_resolved`、
`memory_proposed`、`background_exec_finished`、`steering_delivered`、
`model_fallback`、`session_status`，以及分支激活与恢复事件。

| 事件 `type` | 字段（`root_frame_id` 之外） | 含义 |
| --- | --- | --- |
| `replay_begin` / `replay_end` | `replay_begin` 带 `from_seq`、`to_seq`、`epoch` 与 `gap` | 在轮次中途 `view_session` 后，包围缓冲事件的重放。 |
| `text_reset` | `frame_id` | 新一条流式助手消息的开始（清空实时气泡）。 |
| `text_chunk` | `frame_id`、`block_type`（散文为 `"text"`，代码 cell 回显/stdout/错误为 `"tool"`）、`chunk`；代码 cell 开始时还带 `cell_index`、规范的 `kernel_id` 与 `language`；被取消轮次的停止标记带 `cancelled` | 增量流。前端直接使用开始元数据，使实时 Notebook 分组与持久化的执行日志一致，而不存在状态缓存竞争。 |
| `notebook_cell_start` | `frame_id`、`producing_cell_id`、`cell_index`、`state_revision`、`generation_id`、`kernel_id`、`language`、`origin`、`source`、`title`、`status`、`started_at` | 用与尝试绑定的确切运行时 generation 开始/插入一个不可变 Cell 身份。 |
| `notebook_cell_chunk` | `frame_id`、`producing_cell_id`、`stream`、`chunk` | 向那个确切的实时 Cell 追加输出。容忍未知/重放字段。 |
| `notebook_cell_finished` | 开始时的身份（包括未改变的 `state_revision` 与 `generation_id`）以及完整的源码/输出/错误、图形/文件、用量、`inlined_script`，以及 kernel 出站代理拒绝过请求时的 `egress_blocked` | 用权威的完成修订替换实时投影。 |
| `step` | `frame_id`、`step_id`、`kind`、`title`、`input`、`status:"running"` | 一个语义步骤开始（host 调用、artifact 保存等）。 |
| `step_update` | `frame_id`、`step_id`、`status`、`output`、`summary` | 步骤完成/被修补（`done` 或 `error`；委派步骤可能以 `warning` 结束）。Artifact 保存步骤会背靠背发出 `step`+`step_update`。 |
| `plan_ready` | `frame_id`、`plan_id`、`status`、`plan`、`artifact_id` | Plan 模式轮次产生了结构化计划。 |
| `plan_progress` | `frame_id`、`plan_id`、`step_id`、`status`、`note` | 自动执行期间某个计划步骤推进。 |
| `await_permission` | `frame_id`、`decision_id`、`tool`、`kind`、`title`、`input`、`target`、`suggested_patterns`、`scopes`、`sub_agent`，可选 `choices` | 某个工具调用被阻塞，等待用户审批（通过 `POST /api/v1/frames/{fid}/decision` 回答）。由 `openai4s/permissions.py` 发出。 |
| `permission_resolved` | `frame_id`、`decision_id`、`allow`、`scope`、`state`，可选 `message`，重启后还有：`resolution_context`、`requires_continue`、`original_action_executed`、`continuation_expires_at`、`continuation_authorization` | 待处理提示已被回答 / 超时。重启后的事件明确说明旧操作没有执行，以及用户是否必须开始一个新的延续。 |
| `frame_update` | `frame_id`、`status`、`execution_id`、`request_id`、`code`、`task_summary`（仅 `status:"titled"` 时） | 轮次/会话生命周期。发出的状态：`processing`、`completed`、`failed`、`cancelled`、`success`（一个完成的 REPL cell；被中断的以 `cancelled` 结束）、`updated`（重命名/PATCH），以及 `titled`——后台自动标题线程对占位会话标题的升级，它带一个其他状态都没有的额外 `task_summary` 字段（新标题）。客户端按 `execution_id` 过滤轮次事件。前端把 `completed\|failed\|cancelled\|success\|done` 视为终止——注意 `done` 在前端的终止集合里，但 gateway **从不**把它作为 `frame_update` 状态发出（它只是已完成轮次的*存储* frame 状态）。 |
| `kernel_status` | `frame_id`、`status` ∈ `restarted\|stopped\|started\|env_changed\|packages_installed\|ended`，以及按状态的额外字段（`generation`、`env`、`installed`、`ok`、`state`、`ended_reason`、`requires_kernel_recovery`） | Kernel 生命周期变化。成功的分支 revert 在使两个语言槽失效后发出 `ended`。 |
| `execution_state` | `frame_id`、`execution_id`、`owner:{kind,id}`、`status`（`queued\|running\|finalizing\|completed\|failed\|cancelled`）、`queue_position`、`reason` | 一张确切票据的状态变化。 |
| `execution_queue` | 来自 `GET /frames/{fid}/execution` 的权威快照字段 | 队列/位置投影；`view_session` 之后也会立即发送。 |
| `execution_owner` | `execution_id`、`owner`、先前身份、`reason` | 活动写入者变化。 |
| `execution_cancel_result` | 限定范围的取消结果 | 对 WS 取消请求的直接回复。团队模式下，调用方看不到的会话返回 `ok:false`，`reason:"session not found"`。 |
| `checkpoint_created` | `branch_id`、`checkpoint_id`、`reason` | 一个不可变检查点已提交。 |
| `branch_created` | `branch_id`、`from_checkpoint_id` | 一个基于检查点的分支已提交。 |
| `branch_deleted` | `branch_id`、`ok` | 某个分支已被删除；客户端必须刷新分支列表。 |
| `branch_revert_conflict` | `branch_id`、`operation_id`、`target_checkpoint_id`、`reason` | Revert 已记录但未应用，因为冲突检查失败。 |
| `branch_reverted` | `branch_id`、`operation_id`、`target_checkpoint_id`、`checkpoint_id`、`undo_checkpoint_id`、`ok`、`requires_kernel_recovery` | Revert 提交了仅追加的状态；客户端必须刷新分支/恢复投影。完整预览/检查点记录只留在直接的 REST 结果中，从不进入 WebSocket。 |
| `artifact_created` | **不统一——见下文** | 某个 artifact 被产生、编辑、重命名、上传、恢复或删除。 |
| `pong` | — | 对 JSON ping 的回复。 |

### `artifact_created` 载荷不统一（瑕疵，但属于关键兼容行为）

gateway 在同一事件类型下发出**四种不同形状**：

1. **自动捕获**（某个 cell 写了文件）——最丰富的形式：
   `{"type":"artifact_created","artifact":{"id","artifact_id","version_id",
   "filename","content_type","size_bytes","project_id","root_frame_id"}}`。
   注意 `id`/`artifact_id` 重复。
2. **编辑 / 重命名 / 上传**——*部分*的 `artifact` 对象：编辑带
   `{id,filename,version_id,root_frame_id}`；重命名带
   `{id,filename,root_frame_id}`（**没有** `version_id`）；上传带
   `{id,filename,content_type,root_frame_id}`（**没有** `version_id`）。
3. **计划 artifact**（`plan_*.json`）——*扁平*事件，**完全没有嵌套的
   `artifact` 键**：`{"type":"artifact_created","frame_id",
   "artifact_id","filename"}`。
4. **删除**（以及删除了会话某个文件的 Cell）——裸的刷新信号：
   `{"type":"artifact_created","root_frame_id"}`，**不含任何 artifact
   信息**。

版本恢复发送的嵌套 `artifact` 带 `id`、`artifact_id`、`filename`、
`content_type`、`version_id`、`root_frame_id` 与 `restored_from_version_id`。
在事件指明文件的场合（自动捕获、编辑、重命名、版本恢复），嵌套的 `artifact`
还带 `role`（`deliverable` | `process` | `internal`），与列表路由返回的值
相同；上传不带它。

该事件也可能**完全不出现**：编辑/重命名/上传/删除/恢复的广播只在 artifact
有 `root_frame_id` 时才触发（对上传而言，只在请求中提供了 `frame_id` 时）——
不带 `frame_id` 的上传会存储文件，但根本不发出 `artifact_created`。

消费者必须把每个字段都视为可选。工作台正是这样做的
（`const aid = art.id || art.artifact_id || m.artifact_id;`）：有 id 时，它
同步该文件的版本缓存和已打开的 Viewer 标签页，任何形状都会刷新文件列表。
**不要**依赖 `artifact_created.artifact.id` 在各发出点都存在或稳定。

## 4. JSON 序列化器（共享形状）

定义在 `gateway.py` 的模块级别，便于测试导入。所有时间戳都是 ISO-8601 字符串
（或 null）。

- **Frame**（`_frame_json`）：`{id, root_frame_id, parent_frame_id, project_id,
  name, task_summary, model, status, folder_id,
  conversation_type:"agent", message_count, input_tokens, output_tokens,
  created_at, updated_at}`，外加 `model_profile_id` / `model_profile_revision`
  （会话的固定绑定，或 null）。上一轮被守护进程重启终止的 `failed` frame 还带
  `status_reason: "daemon_restart"`。列表行额外带 `running` 与 `kernel_alive`。
- **Project**（`_project_json`）：`{project_id, id, name, description, context,
  folder_path, conversation_count, last_active_at, created_at, updated_at,
  is_example}`（`project_id`/`id` 重复）。
- **Artifact**（`_artifact_json`）：`{id, artifact_id, filename, content_type,
  size_bytes, version_id`（= 最新版本，UI 的缓存失效键）`,
  checksum, project_id, root_frame_id, priority, created_at,
  is_user_upload, role}`（`id`/`artifact_id` 重复）。
- **Note**（`_note_json`）：`{note_id, id, content, created_at, updated_at}`。
- **Annotation**（`_annotation_json`）：`{id, annotation_id, root_frame_id,
  artifact_id, artifact_name, x, y`（0–1 比例）`, number, body,
  status("open"|"sent"), version_id, kind, locator, created_at, updated_at}`；
  `version_id` 是钉下时所针对的 artifact 版本（较旧的钉为 `null`），`kind`
  默认为 `"image"`。

重复键模式（`id` + 带类型的 id）是刻意为前端兼容而保留的；修改这些序列化器时
请两者都保留。

## 5. 已知缺口与尖锐边缘（摘要）

- `GET /api/v1/projects` 按不透明 `cursor` 分页（`limit` 1–100），`offset`
  只在一个兼容窗口内有效；无参数请求仍返回完整列表。真正有界的读取还包括
  消息的 `from`/`limit`、frames 的 `limit`/`cursor`，以及 Timeline 的
  `before_ordinal`/`after_ordinal` + `limit` 窗口（§2）。
- `artifact_created` 有四种载荷形状；每个字段都是可选的（§3）。
- 上传是 JSON/base64，而非 multipart，且是严格的：恰好一个内容字段，除空白外
  base64 字母表之外的任何字符都以 `400` 拒绝（§2）。
- 缺失资源的表示仍不一致：有些路由以错误信封返回 404，其他返回 `{}`（项目
  GET）、`{"ok":true}`（幂等删除）或填充 null 的 200
  （`/artifacts/{aid}/lineage`）。
- 格式错误的 JSON 请求体以 `400 malformed_json` 拒绝。
- 原始字节 artifact 路由在 404 时返回 JSON 正文。
- Skill 与智能体的启用/禁用状态都是持久的；
  智能体开关保存为 Specialist 能力状态，由委派强制执行。
- 每种绑定（包括回环地址）都要求访问令牌；CSRF Origin 检查与令牌闸门构成
  HTTP 边界。令牌是一个进程范围的凭据，而不是用户身份（团队模式才加入账户）。
  Kernel 执行还使用环境清理、权限/审计层、kernel 出站代理以及所配置的 OS
  沙箱；本地 `/compute/jobs` 仍是一个特权表面。
- WS 重放缓冲区只覆盖**当前进行中的轮次**；在轮次结束后才连接、或收到
  `gap: true` 的客户端，必须通过 REST 重新加载状态（前端就是这样做的）。
- 结构化的 `notebook_cell_*` 事件是实时投影；重连安全仍依赖兼容性的
  `text_chunk` 流和权威的 `/execution-log` 重新加载，而不是持久的逐 Cell
  WS 积压。
- 工作台具备已验证的恢复变更、检查点/Cell 分叉、激活、Revert/Undo、Notebook
  导出以及专门的渲染器控件。尽管如此，该 API 仍是本地工作台的实现表面：
  消息边界分叉仍不如 Cell/检查点流程完整，UI 只暴露三种变更性恢复动作，且
  除 `/api/v1` 前缀外，没有面向第三方客户端的兼容/版本协商层。
