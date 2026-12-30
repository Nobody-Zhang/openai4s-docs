---
title: 安全架构
description: OpenAI4S 的信任边界、强制控制、heuristic 筛查器、失败模式与安全访问假设。
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
status: current
audience: [operators, contributors, users]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# 安全架构

本页是 OpenAI4S 安全文档的稳定兼容入口。运维人员还应遵循具体的[安全加固检查清单](operations/security-hardening.md)。

> OpenAI4S 是本地或可信主机上的科学工作台：默认单用户，可选启用增加账户的团队模式。它**不是**经过加固的公开多租户服务。它会执行模型编写的代码，并开放高权限的本地/远程操作。许多操作会进入 permission 与 audit control，但 remote-compute 覆盖并不统一；让守护进程保持回环绑定，并通过专用操作系统账户隔离。

## 威胁模型与信任边界

该设计试图限制模型编写的 Cell、shell command、不可信 Web/MCP content 和用户安装扩展带来的意外或对抗性行为。它假设 Host operator、daemon code 和 built-in component 均可信，不宣称能够防御恶意管理员、kernel exploit、受入侵的 Python/R interpreter，或多个互相敌对的用户共享同一个 daemon account。团队模式会在账户之间隔离 OpenAI4S 管理的 Session 与个人数据，但它不是通用的同 UID 主机沙箱。

| 边界 | 运行位置 | 安全含义 |
|---|---|---|
| 公开文档 | `/docs/` 下的静态文件 | 可以公开；不含工作台 runtime 或 data |
| HTTP/WebSocket Gateway | Daemon process | 每个请求都需要 access token（团队模式下为登录会话）；loopback 是主要访问边界 |
| JSON control tool 与 Host RPC | Daemon process | 按能力配置 permission、audit、egress、injection-screening 与 path-policy 检查；覆盖并不统一 |
| Python/R worker | Child process | OS sandbox（默认 `auto`，团队模式下必需）加 sanitized environment；Python 支持 Cell 中 Host RPC，R 不支持 |
| Kernel subprocess / `host.bash` | Worker identity 下 | 继承 worker boundary；shell 还需要一次性 Host capability |
| Local compute job | Daemon-side job manager | 高权限本地操作，不属于 Python/R sandbox |
| `host.compute` provider helper 与 SSH service | 本地 helper/container 或 remote host | 独立的实验性边界：submission 需要 approval，但 result/cancel/close 与 legacy direct SSH/SCP 并非全部进入同一 approval gate |

没有任何一层单独就已足够。预期的安全状态组合了 loopback access、OS-account isolation、kernel sandboxing、least-privilege approval、file/secret policy 与 audit record。

## 控制矩阵

| 层 | 范围 | 默认值 | 失败行为 |
|---|---|---|---|
| Loopback bind | Gateway | `127.0.0.1` | 依赖 Host access control 与 access token；通配地址绑定会扩大暴露面 |
| Access token | Gateway | 任何绑定地址都必需；0.3.0 起无法关闭 | 没有 cookie、header 或根路径引导 token 的请求会被拒绝；它是单一进程凭据，不是 user/role authentication 或 TLS |
| `Host` header allowlist | 非通配绑定上的每个请求 | 开启 | 拒绝回环名称或绑定地址加绑定端口以外的 `Host`（防 DNS rebinding）；通配绑定时关闭 |
| Origin check | 会变更状态的 `/api` request 与 WebSocket upgrade | 开启 | 拒绝带有 cross-origin `Origin` 的请求，除非该 origin 列在 `OPENAI4S_TRUSTED_PROXY_ORIGINS` 中；没有 `Origin` 的 client 会被接受 |
| Child environment allowlist | Python/R worker 与 descendant | 始终开启 | 构建新的 allowlisted environment；不复制 daemon environment |
| OS kernel sandbox | Python/R worker 与 descendant | `OPENAI4S_KERNEL_SANDBOX=auto` | `auto` 失败时带 warning/status 继续无沙箱运行；`enforce` 拒绝启动；团队模式 Cell 在边界无法建立时被拒绝 |
| Raw worker network boundary | OS sandbox | 沙箱强制执行时阻止 | 沙箱 off/degraded 时不强制；Host RPC networking 与 kernel egress proxy 是独立路径 |
| Kernel egress proxy | 强制沙箱下的单用户 Cell | egress 为 `ask`/`allowlist` 时开启 | 仅限 80/443 端口的 HTTP(S)，每个 kernel 一个 token，主机策略与 Host tool 相同；团队模式与 WSL 不提供 |
| Permission broker | 有风险的 Host/control action | seeded rule、交互式 `ask` | Headless/unattended 默认为 deny/pending；显式 `allow` override 会放行 |
| `host.bash` capability | 精确 shell invocation | 必需 | 缺失、过期、复用、不匹配或 generation 错误的 token 均 fail-closed |
| Workspace 与 secret-file check | File tool | 开启 | 拒绝 path escape 与部分 secret-shaped path |
| Code classifier | Agent 编写的 Cell | `heuristic` | 高置信度 static match 会阻止；classifier exception fail-open |
| Python `dlopen` audit hook | Python worker | 开启 | 阻止从 writable root 加载目标库；不是 syscall sandbox，R 中也不存在 |
| Injection scanner | 部分不可信 tool output | 开启 | 标注检测到的内容；不移除/阻止，错误时 fail-open |
| Biosecurity prompt/screener | Agent policy 与 agent Cell（CLI 与 Web） | 开启 | `BLOCK` 拒绝 agent Cell；`ESCALATE` 仅为 advisory；模型缺失/报错会允许 |
| Host egress policy | 部分 Web/download/bash path 与 kernel egress proxy | `OPENAI4S_EGRESS`，否则为 Network 页设置，否则为 `ask` | `ask` 弹出域名审批卡并拒绝无人值守运行；`allowlist` 拒绝；`off` 或无法识别的环境变量值不做任何检查 |
| Web fetch SSRF guard | `web_fetch` redirect chain | 开启 | 阻止解析后的 private/loopback/link-local/reserved/CGNAT target，除非显式 override |
| Secret store | 保存的模型、搜索、connector 与 compute 凭据 | `OPENAI4S_SECRET_STORE=auto` | 往返自检通过后使用系统 keychain，否则使用环境变量注入；两者都不可用时 fail-closed |
| Remote-compute confinement | BYOC provider helper | `OPENAI4S_COMPUTE_CONFINEMENT=auto` | 没有 Seatbelt/bubblewrap 边界时 `auto` 可见地降级；`enforce` 在这种情况下拒绝每个 `byoc:*` 操作 |

## Gateway 以本地访问为先

默认 Gateway 监听 `127.0.0.1:8760`。通过隧道访问远程可信主机：

```bash
ssh -N -L 8760:127.0.0.1:8760 user@trusted-host
```

除 `/health`、`/api/v1/auth/status`、登录路由与携带 grant 的预览 URL（见下文）外，每个请求都需要 daemon 的 access token，回环地址上也一样。Token 只生成一次，写入仅所有者可读的 `<data_dir>/access-token`，重启后仍然有效；启动日志不会打印它。`openai4s url`（或 `openai4s open`）打印一个登录链接，其中的 code 只能在三分钟内用于一次登录，且永远不是 token 本身；`openai4s url --token` 为脚本和启动器打印长期有效的 `/?token=` 形式。`?token=` 只在应用根路径被接受：Gateway 在那里设置有效期 30 天的 `HttpOnly`、`SameSite=Strict` cookie，并重定向以去掉 query；携带 `?token=` 的状态变更请求会被拒绝。脚本以 `Authorization: Bearer <token>` 或 `X-OpenAI4S-Token` 发送 token。0.2.x 中可在回环地址上关闭该门禁的 `OPENAI4S_REQUIRE_TOKEN=0` 自 0.3.0 起被忽略。该 token 不提供 encryption、per-user identity、role 或安全的互联网暴露。团队模式下，浏览器改用每个账户的登录 cookie。

路由之前，非通配绑定会把 `Host` header 限定为 `127.0.0.1`、`localhost`、`::1` 或绑定地址，并要求端口为绑定端口，从而阻止 DNS rebinding 后的页面访问 daemon。通配绑定（容器镜像使用的 `0.0.0.0`）会关闭这一检查，只剩 token 作为唯一控制。当变更型 API request 携带的 `Origin` network location 与 `Host` 不同时会被拒绝，除非该 origin 精确列在 `OPENAI4S_TRUSTED_PROXY_ORIGINS` 中；WebSocket upgrade 执行同样的检查。没有 `Origin` 的非浏览器请求会通过。应把它视为 CSRF 纵深防御，而不是身份验证。

可执行的 HTML Artifact 预览运行在另一个回环主机名上（`127.0.0.1` 与 `localhost` 互换），端口相同，依靠一个签名 grant：它绑定一个 Session、一个 Artifact 版本、签发 origin 和过期时间（默认一小时）。其响应策略阻止 `fetch`、XHR、WebSocket、表单与外部资源；应用 origin 上的预览保持无脚本。通配绑定、远程 origin 与反向代理拓扑不会获得可执行预览。Grant URL 在过期前是持有即可读取的凭据，报告仍可以带着自己的数据把自身导航到别处。

工作台与公开静态文档必须保持独立部署。在 `openai4s.org/docs/` 发布静态文档，不构成把 daemon 反向代理到同一公开 origin 下的理由。

## Worker 进程隔离

### 清理后的环境

每个 Python/R worker environment 都会由明确的 runtime 与可信 OpenAI4S allowlist 重新构建。Provider/model/cloud/OAuth credential、proxy URL、loader injection variable、shell startup injection setting，以及 credential-shaped name 都不会继承。所选 interpreter path、workspace、generation 与 Host protocol value 由 manager 合成。

这可以阻止 ambient daemon secret 越过正常 spawn boundary，但无法保护 operator 放进允许变量、workspace file、command、package 或未识别外部 channel 中的 secret。

### Seatbelt 与 bubblewrap

纯 stdlib sandbox adapter 会使用以下方式包装 worker：

- macOS 上通过 `sandbox-exec` 使用 Seatbelt；或
- Linux 上通过 `bwrap` 使用 bubblewrap。

接受 worker 前，它会真实探测 workspace write、private-temp write、outside-write denial，以及配置后 raw-network denial。强制沙箱为解释器所需而大范围允许 Host read，同时对 OpenAI4S database、access token、worker-bootstrap secret、share 与 cluster 凭据目录（同时覆盖所配置的数据目录和默认的 `~/.openai4s`）、checkout `.env`、`~/.ssh`、`.netrc` 和 `.pgpass` 实施定向 read denial。写入被限制到 Session workspace 与 private temp。Linux 使用 read-only root bind、选定 read mask 与 private network namespace；单用户策略有意保留 Host PID namespace，团队模式与 WSL 策略则额外使用私有 PID namespace。Seatbelt 实施明确的 write/network policy 与定向 read denial，并在 macOS 上拒绝读取其他进程的参数与环境变量。

在 Linux 上，上述每个数据目录只要在 Cell 启动时已经存在，在 Cell 中就显示为一个空目录，只有其中不含凭据的条目会重新挂载进来，因此之后才写入那里的凭据同样读不到。Cell 启动之后才出现在数据目录顶层的条目，要等 kernel 重启后才看得到。在 macOS 上，读取拒绝还覆盖 daemon 与计算 provider 的 helper 交换文件所用的目录。这些目录按名称识别，所以 macOS 上的 Cell 也无法创建这样的目录，因而在 Cell 内部不能运行任何 `byoc:*` provider；`host.compute` 不受影响，因为它的 helper 由 daemon 自己启动。本地 kernel、dynamic tool 或软件包预装的 workspace 如果是某个数据目录的 `cluster-workspaces` 或 `shares` 文件夹，或位于其下，会以 `SandboxConfigurationError` 被拒绝。

`OPENAI4S_KERNEL_SANDBOX` 接受：

- `auto`——成功测试后强制使用，否则发出警告并报告 unavailable，同时继续无沙箱运行；
- `enforce`——worker 启动前 fail-closed；
- `off`——明确关闭并报告该边界。

该变量取其他任何值，或 `OPENAI4S_KERNEL_ALLOW_RAW_NETWORK` 取无法识别的值时，kernel 不会启动。

团队模式的本地 Cell 更严格：它的 Session 读取策略是授权边界，因此 `auto` 不得降级，`off` 会被拒绝，缺少后端或自检失败都会阻止 Cell 启动。该策略还会隐藏整个数据目录、其他成员的区域以及残留的同级 kernel 临时目录，只重新暴露当前 workspace、私有临时目录和该 Session 所需的精确只读输入。

`OPENAI4S_KERNEL_ALLOW_RAW_NETWORK=1` 是 Host 全局兼容 override，不应在常规部署中启用。沙箱状态属于一个精确 worker generation；Python/R worker 实际运行测试前保持 `not_started`。行动时间线（Action Timeline）中的“沙盒与权限”面板显示运行中的 kernel 实测到的结果。“诊断与更新”（Diagnostics）页面显示新启动的本地 kernel 预计能怎样联网；如果当前设置下没有任何 Cell 能运行，页面也会说明。

这是进程 containment layer，不是 VM、seccomp policy 或 tenant boundary。Host-side service 与 local compute job 位于其外部。

## 文件、Shell 与审批

File capability 会以活动 Session workspace 为基准解析 path 并拒绝 escape。`.env`、key file 和常见 SSH private-key name 等 secret-shaped target 会在 file-tool envelope 中被阻止；workspace 根目录之下经过 `.ssh`、`.aws`、`.gnupg`、`.docker`、`.kube`、`.azure`、`.config/gcloud` 或 `.config/gh` 的任何路径也会被阻止。沙箱仍然重要，因为 worker 未沙箱化时，static file-tool check 无法调解任意 library call。

系统没有注册 native shell tool。`host.bash` 请求 Host 授权精确的 command hash、canonical working directory、当前 worker generation、random challenge 与短 expiry。worker 验证并一次性消费 capability，随后自行启动 subprocess；Host 不执行 shell。frame ID 仍是 audit context，不是 consume-time 额外绑定。static command 与 URL-domain check 属于纵深防御，不是 shell parser 或完整 path jail。

Permission broker 依据 SQLite-backed rule 处理有风险的 action：

- `allow`：继续；
- `deny`：返回可恢复错误；
- `ask`：持久化 decision request，并等待人工响应或超时。

没有 browser subscriber 时绝不会悄然批准。除非显式设置 `OPENAI4S_UNATTENDED_APPROVAL=allow`，headless execution 默认 deny。Conversation/project/global rule 会持久保留；宽泛 wildcard rule 会扩大后续 authority。切换分支不会改动会话自己的规则；revert 到某个 checkpoint 或撤销该 revert，会恢复当时的规则。审批卡默认选择 `once`。

为 `bash` 保存的通配 allow（全部放行的 `*` 除外）只能放行这样的命令：shell 会把它当作一条简单命令来运行。这项检查读的是命令文本，读不到脚本或代码运行时做的事，因此对会运行代码的命令（例如 `python3 *`）的 allow，等于放行这段代码做的一切。

安装软件包每次都会询问。`env_setup` 或 `host.env.create` 的审批卡，以及安装软件包的 `bash` 模式，只提供 `once`；无法为它们保存 allow rule，已有的此类规则也会被忽略。无论命令中的词怎样加引号，安装都会被识别，已保存的 `pip *` 也不会替它放行。通过 `env_setup` 或 `host.env.create` 进行的安装只接受索引中的包名（可带 extras 与版本约束，不接受路径、URL 或直接引用），会固定已安装的包版本，并在 Session kernel 自己的解释器中、OS kernel sandbox 之外、以清理后的环境运行。

持久化 request 并不是 execution replay。实时 decision 可恢复精确的 blocked call。Daemon 重启后，批准仍存在的 request 只会记录旧操作未执行，并要求显式 fresh continuation/replan。仅用于重启恢复的 `once` grant 会精确匹配、15 分钟后过期，并且只由匹配的新 action 消费。存储的 approval payload 绝不会作为参数 replay。

## Classifier 与内容筛查

### Agent Cell classifier

`OPENAI4S_SAFETY` 支持 `off`、`heuristic`（默认）和 `llm`：

1. 不含已识别 risk token 的代码，通过 static fast path 判为 safe。
2. 高置信度 attack signature 会被阻止。
3. `heuristic` 模式下，含 risk token 但无 signature 的其余代码会被允许。
4. `llm` 模式下，其余代码交给模型；无法解析的回答视为 unsafe，但 key 缺失、model/transport exception 或 outer gate exception 会 fail-open。

只有 **agent-origin** Cell 会被分类。Notebook 手动单元格模式中的 user Cell 会跳过该 classifier。Web 与 CLI 均对 agent Cell 应用 code classifier。

### Prompt-injection scanner

部分 Web、search、MCP 与 tool 声明的不可信结果会被扫描。命中时，会在内容前添加 warning 或增加 warning field，以便模型把 payload 当作数据。原内容会被保留。因此，该 scanner 是 annotation mechanism，不是 content-security boundary。可选 model pass 和所有 scanner exception 都会 fail-open。

### Biosecurity policy

启用后，校准过的 biosecurity prompt 会包含在 CLI 和 Web system prompt 中。独立的 trajectory screener 在 CLI 与 Web Gateway 上都运行于 agent Cell 的 pre-exec path；Web 路径使用该 Session 解析后的模型配置进行筛查。`BLOCK` 会阻止 Cell，`ESCALATE` 只是 advisory。未配置模型或 screener exception 会返回 `ALLOW`，因此在没有可用模型时，screener 并不是强制保证。

### Python audit hook

Python worker 安装的 CPython audit hook 针对 agent-writable root 下 shared object 的 `ctypes.dlopen`。最合适的理解是防范一种逃逸模式。它仅适用于 Python，不调解任意 syscall、preloaded native dependency、R 或 Host-side execution。

## 网络策略

`web_fetch` 会在每个手动处理的 redirect 上应用 private-address guard。它拒绝 loopback、private、link-local、reserved、multicast、unspecified、共享地址空间（`100.64.0.0/10`）与 site-local 目标，连接的正是它检查过的地址，并拒绝指向非 HTTP(S) scheme 的 redirect。经过 HTTP proxy 时，检查针对的是本机 resolver 的应答，此时拒绝私有地址就是 proxy 的职责。`OPENAI4S_ALLOW_PRIVATE_FETCH=1` 是针对 Host tool 的显式 trusted-local override；它不适用于 kernel egress proxy。

Egress mode 取 `OPENAI4S_EGRESS`（若已设置），否则取 Settings → Network 中保存的模式，否则为 `ask`：

- `ask`（默认）——agent 的 `web_fetch` 或 `web_download` 访问 Network 页已启用类别之外的主机（包括任何 redirect 跳转）时，会弹出域名审批卡；无人值守运行会被拒绝，并指出主机和该设置。回环地址从不询问，Cell 准入不变。
- `allowlist`——除非主机属于已启用类别或已通过 `request_network_access` 授权，上述请求会被拒绝；授权 `host.bash` 命令中静态可见的 URL domain 会被检查；新的 Python/R Cell 只有在其 kernel 已测得 raw network 被阻止（`enforced`、自检通过、`network_policy=blocked`）时才会被准入，否则以 `egress_boundary_unavailable` 结束。远程 kernel 一律被拒绝。
- `off`——没有应用层策略。无法识别的 `OPENAI4S_EGRESS` 值按 `off` 处理。

单用户模式下，处于强制 Seatbelt 沙箱、或 WSL 之外 bubblewrap 中的 Cell，在 `ask` 或 `allowlist` 模式下通过 daemon 运行的正向代理访问 HTTP(S)：macOS 上经由沙箱配置重新开放的一个回环端口，Linux 上经由桥接进 Cell 私有 network namespace 的 unix socket。该代理要求每个 kernel 的 token，只为 80 和 443 端口提供 `CONNECT` 与 absolute-form `http://`，用与 Host tool 相同的类别和授权判定每个主机，对允许的主机只解析一次并拒绝非全局可路由的应答，并把主机与判定结果记录到 `<data_dir>/logs/events.log`。在 `ask` 模式下，访问其他主机的请求会等待同一张域名审批卡；在 `allowlist` 模式下会收到 403。团队模式与 WSL 的 kernel 没有代理，因此没有网络；加载 `host_only` Skill 会暂停该 kernel 的代理。被允许的主机仍是数据通道，`CONNECT` 隧道不会被检查。

`OPENAI4S_ALLOW_NETWORK=0` 会禁用 Web/search helper 与 kernel 代理，但 model/provider traffic 与其他 Host-side integration 有各自路径。部署范围的出口控制属于操作系统/网络边界。

## 数据与 Secret 暴露

Agent 可以通过 `host.query` 发起只读 query，但 Store 会拒绝 write 与访问 denylisted internal/secret-bearing table。denylist 包括 model setting、connector、managed endpoint 凭据、memory、Host-call log、permission record、raw Action Ledger 与 execution attempt、kernel generation、capability/Skill state、delegation state、branch/checkpoint、recovery record、团队账户、登录会话、治理与审计表、用量计量、编排状态以及 RL runtime 的控制表。这是应用 guard，不是通用 SQL information-flow proof。

通过 UI 保存的凭据（模型 profile、搜索 key、connector 环境变量值、compute provider secret 与对象存储 key）由 SecretBroker 持有：数据库行只保存不透明的 `secret://v2/...` 引用，值在往返自检通过后存放在系统 keychain（macOS `security`、Linux Secret Service），或通过环境变量注入。`OPENAI4S_SECRET_STORE=auto` 在两者都不可用时 fail-closed；只有显式选择 `plaintext`，或旧 key 无法迁移时，数据库才保存明文。API 响应只返回 key 名称和 `has_api_key`，从不返回值。

`host.credentials.set(name, value)` 仅将明文存放在 in-memory vault。Credential get/list call 不写入 Host-call log；set argument 会脱敏；replay recording 跳过 set。其他用户内容仍可能含 secret，因此应根据内容保护 database、log、workspace、Artifact、compaction history、导出 Notebook 与 portable Session package。

默认 Notebook 是只读 execution trace。手动单元格是 Settings → General 中的开关，默认关闭并保存在 settings 中；`OPENAI4S_NOTEBOOK_REPL=1` 会强制开启。团队模式下只有管理员可以修改该开关。开关关闭时，`kernel/*` 中的 `execute`、`restart`、`stop`、`start` 与 `interrupt` route 返回 403；`kernel/install` 与 `kernel/env` 仍可使用。Agent 与 user execution 仍共享精确 FIFO ownership 与 cancellation，但启用手动单元格会扩大可提交代码的主体范围。

## 远程计算边界 {#remote-compute-boundaries}

`host.compute` 和专用 SSH 科学服务属于 [Partial/Prototype](compute.md)，不是生产 scheduler 或经过加固的 tenant boundary。Remote credential、provider code、container、SSH account、output 与远程保留都需要独立审核。Agent 指定的 SSH alias 必须已注册，或存在于用户的 `~/.ssh/config` 中。

Host 以 daemon 环境变量的精确 allowlist（命令解析、locale、临时目录、TLS trust store、代理，以及 docker CLI 与凭据 helper 变量）exec BYOC helper，因此其他 daemon 变量无论名称如何都不会到达它。代理 URL 原样传递，其中的用户名和密码也一并传递。在 helper 内部，provider secret 分两阶段清理：

1. 加载 provider module 前，baseline 会移除 credential-shaped name 与已知 cloud/provider prefix；
2. 从 stdin/fd 3 读取 credential 前，resident runtime 会按已加载 provider 声明的 prefix 再次清理。

Credential 本身不会放进 helper environment。Helper 内部的清理是**基于名称**的：以无法识别的变量名到达 helper 的 secret 仍可能被 provider import-time code 看到。Provider module 是可信扩展代码，使用前必须审核。

`OPENAI4S_COMPUTE_CONFINEMENT`（默认 `auto`）在 Seatbelt 或 bubblewrap 中运行 helper：用户 home 目录不可访问，写入限制在作业的 stage 目录，macOS 上还拒绝 keychain 服务。网络有意不隔离，因为调用 provider API 正是 helper 的工作。在无法建立边界的情况下，`enforce` 拒绝每个 `byoc:*` 操作，`auto` 可见地降级，`off` 跳过包装。

Docker 可以为任何与它通信的程序挂载 home 目录。因此在 Linux 上，它的默认 socket 对 helper 隐藏；在 macOS 上，只有内置 NVIDIA provider 的 helper 能连接它。需要 Docker 的自有 provider 可以使用监听 TCP 的 Docker daemon，或在没有该边界（`off`）的情况下运行。Provider 在与 OpenAI4S daemon 共享的目录中留下的链接，或用来顶替该目录的链接，OpenAI4S daemon 和下一个 helper 都不会跟随。

Remote capability registry 保存 SSH alias 与 service metadata，不保存 private key。`host.fold` 和 `host.score_mutations` 在 service 不存在或没有可解析结果时返回错误；不会合成 scientific output。Capability registration probe 目前只证明 path/executable check，而不证明科学正确性或持续服务健康。

## 团队模式与会话分享

### 团队模式

团队模式（`OPENAI4S_TEAM_MODE=1`，默认关闭）增加带角色的账户、按 Session 的所有权与 project 或 private 可见性，以及 `/login` 页面，其会话 cookie 在浏览器中取代机器 token。对无权查看该 Session 的调用者，以 frame 和 Artifact 寻址的 route 返回 404；所有者级生命周期变更是独立于读取权限的检查。上传、服务器保存的 DataPro 结果以及标注，按请求正文中指明的对象检查。成员只能把文件放入自己控制的 Session、自己可以在其中创建 Session 的 project，或共享的 `default` project；标注只能加在自己有权查看的 Session 的文件上。其他情况一律拒绝：对无权查看的对象返回 404，对只能读取的 Session 返回 403 `owner_only`。`default` 对每个成员开放，直到管理员为它指定成员，或有访客兑换了它的邀请；此后它只接受这些指定的成员以及在其中拥有 Session 的人放入文件。成员个人的 LLM key 只发送到该 provider 注册的 HTTPS 非本地端点；否则使用配置自身的凭据。团队 kernel 运行在上文所述更严格的沙箱策略下，且没有 egress proxy。

团队模式不会让 daemon 变得可以安全暴露。保持回环绑定，通过 SSH 隧道或 TLS 反向代理访问：代理需把 `Host` 改写为回环上游，并把外部 origin 列入 `OPENAI4S_TRUSTED_PROXY_ORIGINS`。成员之间互相敌对时，请使用独立的操作系统账户、容器或虚拟机：受管根目录之外、daemon 账户可读的普通文件对 Cell 仍然可读。

### 会话分享

会话分享（`openai4s share`，默认关闭）通过运维者自己运行的 relay 发布只读快照；daemon 通过 WSS 主动外连，从不绑定公网端口。访问者只能读到分享时由 Session-package 导出流水线捕获的字节，其 secret scan 会让发布 fail-closed。快照包含当前分支，不包含 checkpoint、已保存的 memory、permission 或 capability state、API key 或活动 kernel，分享界面也不代理任何 Gateway route。链接是持有即可访问的凭据，relay 能看到明文，publisher token 不授予访问本地 daemon 的能力。设有有效期的分享一到期就停止提供。导入的分享在显式全新重启之前保持隔离和只读。

## 已知安全限制

- 团队模式增加了账户和按 Session 的可见性，但它不是经过加固的公开多租户服务，也不是同 UID 主机沙箱。
- Access token 是单一的进程级凭据，任何绑定地址都必需；它不是 per-user identity、TLS 或公开服务登录。
- `auto` sandbox mode 可能让单用户 worker 无沙箱运行。
- 沙箱大范围允许 Host read，Linux 单用户策略保留 Host PID namespace。
- Classifier、injection scanning 与 biosecurity screening 存在已记录的 fail-open/advisory path。
- 默认 egress mode `ask` 按主机询问而不是阻止；`off` 与无法识别的值不做检查；该策略覆盖部分 Host path 与 kernel egress proxy，而非所有 daemon 侧连接，被允许的主机仍是数据通道。
- User Skill、dynamic tool、scientific package、MCP server、provider module 与 remote wrapper 都是可执行扩展面。
- Local compute job 在 Python/R sandbox 外运行。
- Remote compute 的 job 记录是持久化的，但 provider lifecycle 不属于 scheduler-grade security boundary。

要获得当前支持的最强安全状态，请使用 `OPENAI4S_KERNEL_SANDBOX=enforce`、专用账户、仅回环访问、最小化审批、私有数据权限和经过测试的备份。
