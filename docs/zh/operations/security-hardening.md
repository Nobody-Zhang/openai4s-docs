---
title: 安全加固
description: 面向运维人员的账户隔离、网络暴露、内核沙箱、权限、Secret 与审计检查清单。
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
status: current
audience: [operators, contributors]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# 安全加固

OpenAI4S 会执行模型编写的 Python/R、需要审批的 shell 操作，以及控制覆盖随能力而异的远程操作。请把它作为**面向一位可信运维者的代码执行工作台**（或在团队模式下面向一个可信实验室小组）来加固，而不是供互不信任用户使用的 Web 应用。以下控制可以降低模型失误与不可信内容带来的风险，但不会建立经过加固的多租户安全边界。

有关清单背后的确切强制执行和失败语义，请阅读[安全架构](../security.md)。

## 基线配置

可信主机部署可使用以下配置：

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

`OPENAI4S_UNATTENDED_APPROVAL=deny` 是对默认行为的明确记录；除 `allow` 外的所有值都保持 deny/pending。设置 `OPENAI4S_EGRESS` 会固定 egress mode，只要该变量存在，Settings → Network 页面就无法修改它。在 `allowlist` 下，只有 kernel 已证明 raw network 被阻止时才会准入新 Cell；在 Seatbelt 或 bubblewrap 自检通过的主机上使用 `enforce` 即可满足。这些设置的强度并不相同：操作系统沙箱和权限决定属于强制执行控制，而若干模型/内容筛查器是 heuristic、advisory 或 fail-open。

## 隔离操作系统账户

- 为守护进程创建一个专用账户，不要以 root 运行。
- 不要让该账户访问无关仓库、浏览器 profile、个人 home 目录、cloud CLI 或广泛的 `sudo` 权限。
- 只授予所选计算工作流必需的 SSH identity 与 remote host。
- 以 `umask 077` 启动；将数据目录设为 mode `0700`；使用 `chmod -R go-rwx "$OPENAI4S_DATA_DIR"` 递归移除 group/other 访问，但不改变 owner execute bit。在 POSIX 上，OpenAI4S 自身也会以 `0700` 创建数据目录、以 `0600` 创建数据库。
- 在可行时，让守护进程只能读取、不能修改源码/发行目录。启动守护进程不会安装软件包，但经批准的软件包安装（Settings → Compute，或 agent 的 `env_setup`）会写入 kernel 的解释器环境，而它可能就是发行版环境本身；请在启动前填充完毕，再把发行版设为不可变。
- 将备份放在另一个私有路径下并加密。数据库和日志都可能包含凭据与研究内容。

即便启用了内核沙箱，操作系统账户隔离仍然重要：worker 继承守护进程用户的 identity；沙箱为解释器所需而允许广泛 host read；`auto` 还可能在没有隔离的情况下继续运行。

## 不要将工作台暴露到公网

Listener 默认绑定回环地址，并且在任何绑定地址上（包括回环）都要求守护进程的 access token；回环豁免已在 0.3.0 中移除。请保留回环绑定：

```bash
ssh -N -L 8760:127.0.0.1:8760 user@trusted-host
```

只有当操作员理解新增边界时，才使用可信 VPN 或本地 TLS 反向代理。后端仍应保留回环绑定。反向代理必须把 `Host` 改写为回环上游（否则每个请求都会得到 `403 host not allowed`），外部浏览器 origin 必须精确列入 `OPENAI4S_TRUSTED_PROXY_ORIGINS`。内置 access token：

- 是存放在 `<data_dir>/access-token` 中的全进程共享 token，而非用户 identity；
- 通过一次性的 `openai4s url` 登录链接（或应用根路径上的 `/?token=` 形式）交给浏览器，随后存入有效期 30 天的 `HttpOnly`、`SameSite=Strict` cookie；
- 不提供 TLS、role、revocation list、rate limit 或 tenant isolation；
- `/health`、`/api/v1/auth/status` 与登录路由不要求认证；
- 与 `Host` allowlist（通配绑定时关闭）以及 Origin 检查并存，而后者会接受没有 `Origin` header 的非浏览器请求。

它是可信网络中的纵深防御，不是公开部署机制。尤其要注意，Gateway 暴露 Host 侧本地计算作业路由；不要假设所有代码执行面都位于 Python/R 沙箱内。

发布的容器镜像在容器内绑定 `0.0.0.0`。请把端口发布到宿主机回环地址（`-p 127.0.0.1:8760:8760`）：通配绑定会让 token 成为代码执行路由前唯一的控制；无特权容器无法为 bubblewrap 提供所需的 namespace，因此内核沙箱会可见地降级，容器本身成为边界。团队模式增加了按账户登录，但同样不会让守护进程可以安全暴露。`openai4s share` 与 `openai4s relay` 通过你运营的 relay 发布只读的会话快照，它们不是访问工作台的途径。

将 `openai4s.org/docs/` 作为生成的静态文件，通过独立 Web 服务器配置提供，最好还使用另一个无特权账户。静态服务器绝不能读取 `OPENAI4S_DATA_DIR`、环境文件、SSH key 或工作台日志。

## 必要时强制启用内核沙箱

`OPENAI4S_KERNEL_SANDBOX` 有三种模式。取其他任何值时，所有 kernel 都不会启动。

| 模式 | 行为 |
|---|---|
| `enforce` | 接受每个 worker 前检测并自检 Seatbelt/bubblewrap；边界不可用时拒绝启动 worker |
| `auto` | 自检成功后强制使用；失败则发出警告、以 `unavailable` sandbox status 继续无沙箱运行（仅限单用户；团队模式 Cell 会被拒绝） |
| `off` | 明确关闭操作系统边界并报告该状态（团队模式 Cell 会被拒绝） |

对于无人值守或远程可信主机服务，请使用 `enforce`。在 Linux 上安装 `bubblewrap`，并确认 user namespace/container 限制允许它完成真实自检；在 macOS 上，应在与服务完全相同的上下文中验证 `sandbox-exec`。开发者 shell 中测试通过，不代表受 supervisor 限制的服务也能启动沙箱。

沙箱状态属于每个已启动的 Python/R generation。两种语言均未运行前，工作台会正确报告 `not_started`。“诊断与更新”（Diagnostics）页面显示新启动的本地 kernel 预计能怎样联网；如果当前设置下没有任何 Cell 能运行，页面也会说明。打开该页面不会运行自检，点击“运行检查”（Run checks）才会运行。部署后，以及修改操作系统、service unit、interpreter 或 mount layout 后，应实际运行每一种启用的语言。

当前边界有意保持以下限制：

- 为使解释器与包正常工作，host filesystem 大范围可读，只对目标 secret path 做 deny/mask；
- 写入被限制到 Session workspace 与私有临时目录；
- 除非启用 Host 全局兼容 override，否则会拒绝 raw worker network；在 egress 为 `ask` 或 `allowlist` 的单用户模式下，Cell 只能经由 Host 的 egress proxy 访问 HTTP(S)，团队模式与 WSL 中的 Cell 没有网络；
- Host RPC、守护进程、本地计算作业和远程 provider 操作属于不同信任边界；
- 不宣称具备 seccomp、VM isolation、tenant separation，或能遏制所有 kernel/OS vulnerability。

常规部署不要设置 `OPENAI4S_KERNEL_ALLOW_RAW_NETWORK=1`。如果兼容性要求必须启用，请记录例外并假设任意 Cell 均可访问网络。

## 限制网络出口

Egress mode 取 `OPENAI4S_EGRESS`（若已设置），否则取 Settings → Network 中保存的模式，否则为 `ask`。当 agent 的 `web_fetch`/`web_download` 或 Cell 经代理的 HTTP(S) 请求访问已启用类别之外的主机时，`ask` 会弹出域名审批卡，并在无人值守运行中拒绝；它是询问而不是阻止。设为 `allowlist` 后，这些主机会被直接拒绝，授权 `host.bash` 调用中能够静态检测出的 URL 会被检查，并且只有 kernel 已证明 raw network 被阻止时才会准入新 Cell。关闭部署用不到的类别，并审查运行时域名授权（在 Network 页面列出并可撤销）与长期 permission rule。

Egress 策略并不是透明网络防火墙：

- 它只作用于选定的 Host-tool 边界与 kernel egress proxy；
- malformed target 与无法识别的 `OPENAI4S_EGRESS` 值按设计 fail-open；
- 间接或混淆命令可以绕过静态 shell URL 检测；
- 它不管理每条 daemon-side provider 连接；
- 当操作系统沙箱关闭、降级或明确允许网络时，它无法阻止 raw Python/R socket；
- 被允许的主机仍是数据通道，经代理的 `CONNECT` 隧道不会被检查。

使用操作系统沙箱拒绝 worker raw network，并使用 Host/网络防火墙实施整个部署范围的出口策略。`OPENAI4S_ALLOW_PRIVATE_FETCH=1` 会关闭 Web fetcher 的 private/loopback/metadata address guard，只应在有记录的本地集成中使用；它不适用于 kernel egress proxy。

## 审查权限与交互式执行

- 除非操作员明确需要任意手动 Python/R 输入，否则保持 Notebook 手动单元格关闭（Settings → General 中的开关，默认关闭）。`OPENAI4S_NOTEBOOK_REPL=1` 会强制开启；设为 `0` 并不能锁定为关闭。团队模式下只有管理员可以修改该开关。启用后，用户 Cell 会绕过 agent code classifier，但仍使用 execution queue、worker sandbox 和 audit path。
- 让无人值守审批保持 deny/pending。设置 `OPENAI4S_UNATTENDED_APPROVAL=allow` 会把无人答复的风险门禁变成自动批准，应视为高风险例外。
- 优先使用 `once` 或 project-scoped approval。定期检查 conversation/project/global rule，并移除宽泛 wildcard rule。对会运行代码的命令（例如 `python3 *`）的通配 allow，等于放行这段代码做的一切。
- 从 1.0.4 或更早版本升级后，打开每个有人切换过分支的 Session，在“设置 → 权限”（Settings → Permissions）的“本对话”一栏核对一遍。在 1.0.4 及更早版本中，切换分支会把该 Session 自己的规则换成那个分支最后一个 checkpoint 中保存的规则，升级不会纠正已经被换掉的规则。
- 在团队模式下，每个成员都可以把文件放入共享的 `default` project，直到管理员为它指定成员，或有访客兑换了它的邀请。如果这个范围过宽，请为它指定成员。
- 软件包安装每次都会询问，且无法被记住。请阅读每张审批卡：安装以 daemon user 身份、在 kernel sandbox 之外、写入卡片所指明的环境。
- 重启后的批准不会执行已保存的参数。系统会记录被中断的操作未执行，并要求显式 continue/replan。运维上应保留该行为；不要构建把审批当作 replay 的自动化。
- 远程计算 submission、connector call、文件变更、dynamic tool 以及 package/environment 变更，应使用比只读发现更窄的 target。当前 remote-compute 覆盖并不完整：`compute_submit` 需要 approval，result/cancel/close 不会再次请求 approval，而 legacy direct SSH/SCP helper 不进入 Tool permission gate，尽管 agent 指定的 alias 必须已注册或存在于 `~/.ssh/config` 中。对这些路径，应把 daemon account 及其 SSH identity 视为实际安全边界。

一次性的 `host.bash` capability 会绑定 command hash、canonical working directory、worker generation、challenge 与 expiry。它仍然是以 daemon user 权限执行的 shell，不是账户隔离的安全替代品。

## 管理 Secret

- 优先使用私有 supervisor 环境文件或外部 secret manager。绝不要提交 `.env`，也不要把 secret 放进 shell history、命令参数、文档、Session package 或静态站点构建输入。
- 已保存的模型、搜索、connector 与 compute 凭据是 SecretBroker 引用，其值存放在系统 keychain 中或来自环境变量。在两者都没有的服务器上，`OPENAI4S_SECRET_STORE=auto` 会 fail-closed，因此请通过环境变量提供凭据（例如从 systemd `EnvironmentFile` 或 Kubernetes Secret 提供 `OPENAI4S_SECRET_LLM_LLM_API_KEY`）。不要随意选择 `plaintext`，并且仍应像保护凭据一样保护数据库备份。
- `host.credentials.set` 的值仅存在于内存中，并会在相关 RPC audit/replay path 中脱敏或跳过；重启后即消失，不是持久 secret store。
- 内核子进程接收 allowlisted environment，而不是 daemon 的完整环境。不要轻易放宽该 allowlist。
- file-tool secret-name guard 与 `host.query` table denylist 只保护特定应用路径，并非通用 data-loss-prevention system。
- 远程计算 provider helper 只接收 daemon 环境变量的精确 allowlist（代理 URL 原样传递，包括其中的凭据），helper 内部的 secret 清理基于变量名。只转发 provider 声明的 key，把 `OPENAI4S_COMPUTE_CONFINEMENT` 保持为 `auto` 或 `enforce`，并在启用前检查 provider code。
- SSH authentication 位于 registry 之外。使用专用 key、严格的 host entry，以及无多余权限的 remote account。

怀疑 prompt injection、非预期远程活动、日志暴露或备份遗失时，应轮换凭据。停止 daemon 不会撤销 provider-side token。

## 理解 heuristic 与 fail-open 层

不要把 UI 中的绿色标签解读为比代码更强的保证：

| 层 | 当前失败行为 |
|---|---|
| Agent Cell classifier | 高置信度静态匹配会阻止；其余 heuristic 允许；classifier exception 与未配置 LLM classification 允许 |
| Injection scanner | 为检测到的 tool content 添加 warning，但不移除或阻止；exception 与不可用 LLM scanning 会允许未标注内容 |
| Biosecurity trajectory screen | CLI 与 Web 路径上，`BLOCK` 都会阻止 agent Cell，`ESCALATE` 仅为 advisory，model 缺失或报错会返回 `ALLOW` |
| `dlopen` audit hook | 仅 CPython，针对从 writable root 加载的 shared library；不是通用 syscall policy |
| Egress policy | 默认 `ask` 按主机询问而不是阻止；`off` 与无法识别的值不做检查；仅覆盖选定 Host-tool 边界与 kernel egress proxy |
| Sandbox `auto` | 单用户模式下不可用时继续无沙箱运行；只有 `enforce` 会在此 fail-closed |

这些层仍然是有价值的纵深防御，但运维时必须遵循其真实语义。

## 审计与监控

启动时以及运行第一个 Python/R Cell 后，记录：

- 源码修订版与环境版本；
- `/health` 结果与服务账户 identity；
- Python/R 沙箱 backend、自检结果、网络策略与 egress proxy 状态；
- 科学包安装状态；
- 待处理审批、宽泛长期规则与运行时网络授权；
- 已启用的用户 Skill、dynamic tool、connector 与 remote capability；
- 数据目录下的非预期文件或权限变化；
- 未完成的 `host.compute` job 及其租用的 sandbox。Job 记录是持久化的，重启后的 manager 会重新加载它们，但这不是 scheduler。重启后不会再使用预热的 provider sandbox，删除 Session、分支或 project 也不会停止其中的 job，因此两者都可能留下仍在运行、可能计费的 sandbox。

`<data_dir>/logs/events.log`（由 `openai4s logs` 显示）记录模型调用尝试、工具错误、审批等待、kernel 启动与退出，以及每个按主机记录的 kernel egress 判定，不含 prompt、命令、路径或 key。`openai4s diagnostics` 会写出不含数据库的脱敏支持包。Action Timeline 是经过限量和脱敏的用户投影，不是完整 raw audit database。需要取证完整性时，应按事件保留策略保存整个数据目录与服务日志。

## 加固变更需要端到端测试

修改 service supervision、sandbox package、mount、filesystem permission、proxy 或 network policy 后，请测试：

1. 通过所选访问路径进行同源 HTTP 与 WebSocket streaming；
2. 读取一个已有 Session 与 Artifact；
3. 按需启动 Python/R，并检查各语言沙箱状态；
4. 在 workspace 内写文件并捕获 Artifact；
5. 一条被拒绝和一条被批准的 permission flow；
6. Host Web 访问以及 Cell 经代理的请求，分别访问允许与阻止的 target；
7. 有活动中及排队任务时优雅停止；
8. 备份并在隔离环境中恢复。

单元测试只是最低要求。浏览器 streaming、worker isolation、package availability、SSH 与外部 provider 都需要针对部署进行验证。
