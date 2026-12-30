---
title: 实现状态
description: 依据代码验证的 OpenAI4S Core、Web、Recovery、Rendering、Skill、Jupyter、安全、部署与远程计算成熟度标签。
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
status: current
audience: [contributors, operators, users]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# 实现状态

本页描述源码树中已经实现的内容，而非预期架构。每个标签只适用于所述范围；**Implemented** 不代表可安全暴露于互联网、支持多租户、已经针对所有数据集通过科学验证，或已经与每个外部 provider 做过实时测试。

## 标签

| 标签 | 含义 |
|---|---|
| **Implemented** | 已接入相应产品路径，并且在所述范围内有离线契约测试覆盖 |
| **Partial** | 存在有用的端到端路径，但重要格式、生命周期情形、产品控制或保证仍受限制 |
| **Prototype** | 可执行的早期集成，需要专家监督和针对部署的验证；不代表生产支持承诺 |
| **Planned** | 已在公开架构中命名，但尚没有可用的端到端产品路径 |
| **Historical** | 为兼容性或参考而保留，并非当前首选功能面 |

## 核心运行时

| 领域 | 状态 | 已实现范围与边界 |
|---|---|---|
| Provider-neutral outer loop | **Implemented** | 路由一个有序 native-tool batch、唯一且由 Engine 拥有的 `finalize_response`、一个完整 Python/R Cell，或不执行 action。Cell 也可以通过 Engine 拥有的 `run_cell` 调用到达；它与 `finalize_response` 一样不是 registry Tool。native call 优先，terminal state 有 ledger 支撑。 |
| Native JSON control tool | **Implemented** | 已接入命名的 `Tool` class、provider-wire normalization、permission/resource metadata、有序结果、有界并行只读 wave，以及单一 registry composition root。 |
| Python Code-as-Action kernel | **Implemented** | 按需启动的持久 subprocess、stdout/stderr 捕获、准确 Cell 行号映射、资源计量、Cell 中同步 Host RPC、取消与 generation identity。 |
| R analysis kernel | **Implemented** | 使用共享 frame/result protocol 与 fd 隔离 I/O 的独立持久 R worker，按需启动。R 仅用于分析，有意不提供 Cell 中 Host RPC 或 `host.submit_output`。 |
| Kernel execution coordination | **Implemented** | Web Agent、可选 user REPL、lifecycle、branch 与 recovery mutation 共享精确的 FIFO ownership/lease；取消只作用于某个 execution owner，而停止 kernel 还会取消在会话队列中等待的消息与 Cell。 |
| Action Ledger 与完成语义 | **Implemented** | Provider declaration、canonical tool result、attempt、terminal event、structured completion 与确定性 Web fallback message 都会持久化。plain prose 与 max-turn exhaustion 不会被悄然当作完成。 |
| Context compaction 与 raw archive | **Implemented** | 基于 token threshold 的 compaction 会保留 atomic tool group，并把压缩掉的 raw slice 归档到数据目录。 |
| Host capability envelope | **Implemented** | 在适用路径上，native tool 与 Python Host RPC 共享 permission、audit/replay、activity event、file policy、untrusted-result screening 与 service routing。 |
| Object-level provenance | **Partial** | Python worker tagging 覆盖受支持的文件读取、部分 JSON/scalar/indexing 操作与 Artifact write edge。它仅适用于 Python，instrumentation 无法捕获每个第三方 transformation、native object、copy 或手动 file path。缺少 object tag 时仍提供 Cell/file/Artifact provenance。 |
| Standalone one-shot CLI | **Implemented** | `openai4s run` 在没有 Web daemon 的情况下组合共享 engine 与 lazy kernel，但不提供持久 Web Session 生命周期。 |
| Agentic RL 环境 | **Implemented** | `openai4s/rl` 让外部 trainer 通过 reset、observe、step、finish 与 release 驱动真实 engine，可在进程内调用，也可通过换行分隔的 JSON（`python -m openai4s.rl.serve`）调用。每次 rollout 记录为带版本的 Science Trajectory，并导出为带字节哈希的 JSON、JSONL 或 ATIF。reward 与 cost 是独立的追加式记录；中断的 rollout 报告为 `recovery_required`，不会被重放。它不附带 trainer、loss、optimizer 或 reward model。 |

## Web 工作台与持久化

| 领域 | 状态 | 已实现范围与边界 |
|---|---|---|
| Gateway 与 Web UI | **Implemented** | 标准库 HTTP/WebSocket Gateway、project/Session、streaming turn、permission、plan、Artifact、Notebook trace、Customize surface 与安全 Session projection。默认 UI 是由 `frontend/` 构建的 Preact/TypeScript 工作台；`OPENAI4S_WEBUI=legacy` 提供早期的 `app.js` UI，它不再获得新功能。默认作为本地/可信主机上的单用户工作台运行；可选的 team mode 见下文。它不是公开互联网服务。 |
| HTTP/WebSocket contract | **Implemented** | REST 与 WebSocket 只位于 `/api/v1` 之下；其他任何 `/api/*` 路径返回 404。错误共用一个 envelope（`error`、`code`、`status`、`request_id`），project 与 Session 列表使用 keyset pagination，WebSocket 可从在同一次 daemon 运行内有效的 cursor 续接。route 已在 [Web API](../webapp-api.md) 中手动记录；route inventory 与捕获的 response shape 冻结在源码仓库中，并由契约测试覆盖。没有 OpenAPI spec，成功响应的 payload 仍随 route 而异。 |
| Action Timeline | **Implemented** | 已接入经过脱敏的分页 REST projection，以及 native call、Cell、mutation、delegation 与 finalization 的 UI card。permission wait 仍保留独立交互 card，不会变成 raw Timeline argument。 |
| Versioned Artifact | **Implemented** | 已接入 Cell/control-tool 文件捕获、以追加为主的 version row、best-effort 不可变 snapshot binding、append-only restore、metadata、annotation、ZIP download、environment snapshot 与 version-bound renderer descriptor。只有 snapshot copy 与 binding 成功的版本才具备 restore-grade 不可变性；object-level lineage completeness 仍为 Partial。 |
| Live Notebook trace | **Implemented** | 会投影 immutable Python/R Cell source、output、error、figure、file、retry revision、runtime segment 与 exact ownership。direct protocol-only submission Cell 不显示在 live/read-only Notebook 中，但仍保留在 audit record。 |
| Notebook developer REPL | **Implemented** | 开启 Settings → General 中的“Notebook 手动单元”后，可通过同一个 FIFO queue 输入多行 Python/R；`OPENAI4S_NOTEBOOK_REPL=1` 会强制开启。默认关闭；在 team mode 下，只有管理员可以修改这个开关。user Cell 会绕过 agent code classifier。 |
| Branch、checkpoint、Revert/Undo | **Partial** | 已接入 content-addressed workspace snapshot、branch fork/activate、preview/apply/undo、Artifact head、environment，以及 structured plan/review/memory state。打开一个 branch 时，文件取自该 branch 自己的文件夹，会话的权限规则以及 Skill 与 specialist 开关保持不变；只有 revert 或其 undo 才会恢复 checkpoint 中的规则与开关。后台 Cell 属于它运行时所在的 branch。cursor checkpoint 是 best-effort；legacy checkpoint 可能缺少 side-state；任意内存变量不是 checkpoint snapshot。UI 可以从行动时间线（Action Timeline）的“分支与检查点”面板中的 checkpoint、从 Cell，或从带有精确 cursor checkpoint 的已保存用户消息 fork。“从此问题另开分支”会先请求确认，然后打开新 branch，并把问题放回输入框；从 checkpoint 或 Cell 创建的 branch 只会创建，不会打开。没有已证明映射的记录返回 409。 |
| Kernel Recovery Journal | **Partial** | 已实现 status/action、build-first candidate worker、bootstrap manifest、frozen Python Skill sidecar、CAS/Artifact check、replay-safety check 与 atomic publish。变量通过重新运行 Cell 恢复，且只能在当时运行这些 Cell 的 OpenAI4S 版本中恢复。如果其中某个 Cell 读取过的文件后来被修改、改名或删除，或者它这次打开的文件与当时不同，该 Cell 所用语言的变量就都不会恢复。没有明确且经过验证的 recipe/symbol coverage 时，先前 namespace state 会保持 Partial，而不是猜测。 |
| Portable Session export/import | **Implemented** | 已接入 deterministic hashed package、path/size/secret validation、identity remapping、downgraded authority 与 ended/view-only quarantine。导入绝不恢复 live namespace，也不是实例备份。 |
| Variable Inspector | **Implemented** | 手动、有界、仅空闲时进行的 Python/R inspection 会避免 custom repr/active binding，且绝不启动 worker。fingerprint 是 sample，不是 namespace serialization。 |
| Scientific renderer registry | **Partial** | 已有 version-bound safe descriptor，以及 3D molecule、2D chemistry、genome record、sequence/MSA、CSV/TSV table、Excel workbook、Word 文档、gzip 文件、image、audio、PDF、sandboxed HTML、LaTeX、Markdown、已保存的 Jupyter notebook 与 text 的 UI path。这些 viewer 是受限的本地 parser，不是完整的 chemistry/genome tooling，因此 catalog presence 不代表完整格式支持。binary columnar table（Parquet、Arrow、Feather）只提供下载；只有启用可选的 Artifact workbench（`OPENAI4S_STAGE9_ARTIFACT_WORKBENCH`）且能导入 Parquet 引擎时，Parquet 才有表格视图。 |
| Python/R Notebook export | **Implemented** | 工作台默认下载清理版 Notebook：一个 `.ipynb`，或在清理后同时留有 Python 与 R Cell 时为 ZIP。菜单还提供确定性的原始执行日志（ZIP bundle，或每种语言一个 `.ipynb`）、Markdown 版本以及已执行代码的源文件。在两种 `.ipynb` 形式中，每个运行过的 Cell 都会列出它留下的文件版本（`metadata.openai4s.output_versions`）。 |
| 模型发现 | **Implemented** | 本地发现使用已禁用 proxy/redirect 的固定 loopback-only catalog 进行 probe 并返回 suggestion。首次运行设置还可以列出已配置 endpoint 实际提供的模型 ID，key 只发送给该 endpoint，并禁用 redirect 与 proxy 变量。未知模型在明确配置前保持 conservative。 |
| 项目文件夹与本地历史 | **Implemented** | 项目可以链接一个本地源文件夹，agent 通过有界、只读的项目工具读取；文件被导入会话 workspace，而不是挂载。已链接的项目会在 `<project>/.openai4s/` 下保存去重的本地历史。该历史是数据库的次级副本，进程被强制终止时可能落后；在别处重新链接只能只读查看，不会恢复 live kernel 或权限。 |
| 只读会话分享 | **Implemented** | 默认关闭。`openai4s share` 通过出站 WSS 隧道，把一个会话的不可变快照发布到运维人员自己运行的 relay（`openai4s relay serve`）；daemon 从不绑定公网端口，relay 只能访问只读快照。链接本身就是凭据，relay 能看到明文。记忆、权限状态、密钥和 live kernel 不会被发布，残留的 secret 会让发布 fail closed。 |
| Team mode（多用户） | **Partial** | 默认关闭（`OPENAI4S_TEAM_MODE=1`）。增加带 admin 角色的账户、`/login` 登录、项目成员与可见性、配额，以及可选的共享文件区。上传的文件和服务器保存的 DataPro 检索结果只会进入该成员能控制的会话、该成员可以新建会话的项目，或共享的 `default` 项目。Cell 由 Seatbelt 或 bubblewrap 限制在其所有者的 workspace 内，无法建立该边界时 Cell 被拒绝；team mode 的 Cell 没有网络。它不是同一 UID 下的主机沙箱，绑定地址仍是安全边界：请使用 SSH 隧道或 TLS 反向代理。在后端提供逐 allocation 隔离之前，交互式集群会话会被拒绝。 |
| Auto Mode | **Partial** | 结果评审、修复与 approval reviewer 各阶段已实现为相互独立、默认关闭的 rollout flag。`autonomous` 预设会规范化为 `auto_fix` 加 `auto_review`，并受有界预算约束，绝不削弱其他安全层。工作台显示只读的状态、预算与审计界面；编辑器尚未构建，因此 UI 不会修改该选择。对已完成回答的自动评审与此相互独立，默认开启（`OPENAI4S_AUTO_REVIEW_DEFAULT=off` 可改变默认值）；turn 随回答一起结束，评审结论随后给出。 |

## Skill 与扩展

| 领域 | 状态 | 已实现范围与边界 |
|---|---|---|
| Skill loader 与 progressive disclosure | **Implemented** | 已接入 bundled/user root、frontmatter、enablement、search/load、compile-checked Python sidecar、origin separation 与 Store-generation-safe capability lookup。 |
| Bundled Skill catalog | **Partial** | 当前源码树内置 **618 个 Skill**：57 个精选 OpenAI4S Skill directory，加上固定版本、MIT 许可的 GPTomics/bioSkills 集合中的 561 个 recipe；该集合按需检索，而不是列在每个 prompt 中。catalog loading 已实现；许多 scientific Skill 需要外部模型、包、数据服务、GPU 或 SSH，默认离线测试套件不会实时验证这些依赖。每次发布应从源码树计数，不要复制旧的数量。 |
| User Skill lifecycle | **Implemented** | 已接入 user-space confinement、bundled-name precedence、immutable version、`draft`/`personal` 与 Web `user` origin、project overlay 及 rollback。用户内容仍属于可执行扩展代码。 |
| Dynamic control tool | **Partial** | 已有 Session/project/global manifest、schema/policy check、persistence、hash binding 与 rollback。模型编写的实现会在 enforced OS sandbox 下以新的隔离 Python 进程完成测试和调用；sandbox 不可用时，定义会 fail closed。它仍是有作用域的 dynamic-tool system，而不是通用 plugin ABI 或 hot-unload mechanism。 |
| MCP client | **Partial** | 可复用的 JSON-RPC client（默认走 stdio，也可按 connector 选择 MCP Streamable HTTP transport）与 bundled example server 支持 tool/resource/prompt。sampling、server-initiated request 与通用第三方 connector security guarantee 不在当前 client 范围内。 |
| 公共数据库 connector | **Implemented** | 两个面向模型的工具 `science_list_dbs` 与 `science_search` 默认可访问 18 个经过规范化的公共数据源，其中包括 UniProt、RCSB PDB、Ensembl、ChEMBL、PubChem、arXiv、OpenAlex、Crossref、Europe PMC、GEO、ClinVar、PubMed 与 ClinicalTrials.gov；`OPENAI4S_STAGE10_SCIENTIFIC_CONNECTORS=0` 会移除最后三个。记录会携带来源与检索时间。上游服务的实时可用性不在默认离线套件范围内。 |
| 实验性语义判断 | **Prototype** | 默认关闭的层（首个供应商：TypeSafe Jev），通过 `host.judge(...)` 与可选的控制平面 hook 调用。默认情况下，它需要运维人员自己的 TypeSafe key，并把文本发送到位于美国的服务；设置 `OPENAI4S_JUDGMENT_PROVIDER=llm` 后改由已配置的主模型作答，结果未经校准。无法作答时返回 `unavailable`，而不是给出默认分数。 |

## 安全与运维

| 领域 | 状态 | 已实现范围与边界 |
|---|---|---|
| OS kernel sandbox adapter | **Implemented** | 已接入 Seatbelt/bubblewrap 检测、真实 write/network 自检、private temp、目标 secret read denial、status reporting、`auto` degradation 与 `enforce` failure。在 team mode 下，即使是 `auto`，无法建立边界时 Cell 也会被拒绝。可用性与 containment strength 仍取决于操作系统/部署。 |
| Child environment allowlist | **Implemented** | Python/R child 与 descendant 获得 allowlisted environment，而非 daemon secret。它是 spawn boundary，无法保护被故意放入允许 channel 的 secret。 |
| Durable permission broker | **Implemented** | 已接入 scoped rule、pending decision、reconnect/restart semantics、exact expiring continuation grant、默认 unattended denial 与 audit marker。operator 批准的宽泛规则仍可扩大 policy。 |
| Code/content/biosecurity screening | **Partial** | 已接入 Agent Cell classifier 与 injection annotation，CLI loop 与 Web Gateway 都会在 Cell 运行前调用 biosecurity trajectory screener；只有 `BLOCK` 会阻止 Cell。classifier/scanner/model exception 存在 fail-open path，injection 只做 annotation，`ESCALATE` 仅为 advisory。 |
| 网络出站策略 | **Implemented** | 出站模式默认为 `ask`（可选 `off`、`ask` 或 `allowlist`；`OPENAI4S_EGRESS` 优先于 Settings → Network 开关）。在 `ask` 下，agent 对已启用类别之外主机的 fetch 或下载会弹出逐主机审批卡片，无人值守的运行会被拒绝。在已强制的单用户 Seatbelt 或 bubblewrap 沙箱下，Cell 只能通过 Host egress proxy 访问 HTTP(S)，代理应用同一组列表；原始 socket 仍被拒绝。team mode 与 WSL 的 Cell 没有网络。沙箱降级或关闭，或设置了 `OPENAI4S_KERNEL_ALLOW_RAW_NETWORK=1` 时，`ask` 与 `off` 模式下的 Cell 会绕过代理；`allowlist` 模式下 Cell 会被拒绝。 |
| Workbench authentication | **Partial** | 每个 daemon 在任何绑定地址上（包括 loopback）都要求访问令牌；`OPENAI4S_REQUIRE_TOKEN=0` 豁免已在 v0.3.0 移除。令牌保存在 `<data_dir>/access-token`，重启后保留，以 30 天的 `HttpOnly` cookie、`Authorization: Bearer` header 或 `X-OpenAI4S-Token` 出示。Host 与 Origin 检查保护浏览器路径。可选的 team mode 增加具名账户与 admin 角色。没有 TLS termination 或 public-service hardening；绑定地址仍是安全边界。 |
| Backup 与 disaster recovery | **Partial** | 已有持久 application state 与 Session portability，但没有内置 whole-instance backup scheduler、cross-file hot snapshot、down-migration 或自动 disaster-recovery orchestrator。成功的 schema migration 会保留一份升级前的数据库副本（`openai4s.db.pre-upgrade.bak`），它不是完整数据目录的备份。运维人员必须在停止服务后备份完整数据目录。 |
| 环境事务 | **Implemented** | `openai4s env plan\|apply\|list\|rollback` 与 `openai4s setup` 依据 `envs/*.yml` 在数据目录下把 kernel 环境构建为新的 generation，在指向它之前先验证，并保留上一个 generation 以便回滚；失败的 apply 绝不移动当前指针。构建需要 Conda 系管理器并下载软件包。 |
| 在线更新 | **Partial** | `openai4s update --check\|--apply\|--to` 只为 git checkout（fast-forward 加锁定的 `uv sync`）或 pip 安装的 wheel（`--apply` 时固定哈希）安装发行版。桌面应用、容器镜像、Linux/WSL 包与无法识别的安装只会打印手动步骤。Web 设置页只能检查。不会替运维人员重启 daemon，也没有实现快照加应用的事务。 |
| 遥测 | **Implemented** | 匿名、需同意、默认关闭：没有记录同意时不会打开任何 socket。payload 的取值按声明的值域检查，撤回同意会销毁安装身份，`OPENAI4S_TELEMETRY` 只能关闭遥测。 |
| 容器镜像与 Compose | **Implemented** | linux/amd64 镜像（Debian-slim CPython、wheel 与 `science` extra）以非特权用户运行，只有一个 `/data` volume；发行镜像在发布前通过 `scripts/container_smoke.sh`。容器内的通配绑定仍强制要求访问令牌，并关闭防 DNS rebinding 的 `Host` allowlist，因此请把端口发布到 loopback。非特权容器无法为 bubblewrap 提供所需 namespace，kernel 沙箱会可见地降级，容器本身成为边界。镜像不含 R、不含 OpenMHS 实验室，也不支持 IPv6 绑定。 |
| Kubernetes manifest | **Partial** | `deploy/kubernetes.yaml`（PVC、单副本 Deployment、ClusterIP Service）与可选的 Ingress 示例继承容器的限制。它们由离线 manifest 测试检查；容器冒烟测试覆盖镜像，不覆盖集群。 |
| 通过 WSL2 运行于 Windows | **Partial** | 原生 Windows 拒绝启动 kernel。Windows x86_64 ZIP 在 WSL2 中运行 Linux 包（以 Ubuntu 24.04 为基线，需 bubblewrap 0.8.0+）。其验收覆盖 x86_64 与所测试的 Ubuntu 24.04 发行版；Windows on ARM、其他发行版、R 以及 Windows 重启均未验证。macOS 为 stable 级别，Linux 为 beta。 |

## 外部平台

| 领域 | 状态 | 已实现范围与边界 |
|---|---|---|
| 通用 `host.compute` | **Prototype** | 已有 `ssh:<alias>` 与发现的 `byoc:<id>` routing、SDK handle、内置 NVIDIA 与 Modal provider 以及 result method。Submission 需要 approval；result/cancel/close 不会再次请求 approval，legacy direct SSH/SCP helper 则绕过 Tool permission gate。job 在提交前写入 SQLite，重启后重新载入，但不会自动重新提交，也没有 background poller：无人过问的 job 永远不会被收回结果。agent 提交给沙箱 provider（`byoc:*`）的 job 共用一个沙箱，各自使用自己的目录；取消其中一个会销毁该沙箱。cancel 与 close 会先询问远端该 job 是否已经结束；远端没有确认的停止会报告为未确认。会话、branch 或项目可能仍有远程 job 在运行时，删除会被拒绝，除非请求说明保留这些 job。实时外部测试需显式选择。参见[远程计算](../compute.md)。 |
| `host.fold` / `host.score_mutations` | **Partial** | 已注册的 SSH wrapper 会返回 structured real result 或明确 no-fabrication error。provisioning、model/weight attestation、scientific validation、持续健康状态与远程保留仍由部署方负责。 |
| Remote capability provisioner | **Prototype** | LLM specialist 可通过经批准的 shell action 检查/provision，并仅在 probe 后注册 path/executable。它不是 deterministic installer 或 scientific verifier。 |
| Local compute-job API | **Prototype** | 可信本地 UI 所用的 Host-side process launch、内存 listing/output state 与 cancellation 已存在。Job 默认使用受限的共享根目录，也可使用调用方指定的相对子目录；系统不会自动创建 job-ID 目录。运行中的 job 会留下 receipt，因此 daemon 重启后它会被列为 `abandoned`；它不会被恢复运行，输出也不会保留。此功能面位于 worker sandbox 外，绝不能暴露给不可信用户。 |
| Model endpoint provider execution | **Partial** | endpoint/configuration record 与 discovery surface 已存在；provider architecture 描述的完整 scoped inference execution path 尚未统一接线。 |
| Modal BYOC provider | **Prototype** | `byoc:modal` 在运维人员自己的 Modal 账户中，以 Modal Sandbox 运行 job。它只针对替身 SDK 做过离线测试，尚未在真实 Modal 服务上运行过。 |
| Slurm 批处理调度 | **Prototype** | `openai4s cluster submit\|list\|cancel\|logs\|profiles` 与编排控制平面把批处理工作负载提交到 `<data_dir>/cluster.toml` 中定义的 profile。Slurm 后端只针对模拟调度器做过离线测试。由于本地后端与 Slurm 后端都不提供逐 allocation 隔离，交互式集群会话会被拒绝；worker 通道也没有服务端认证的 TLS。`host.compute` 没有 `slurm:` provider。 |
| OpenMHS 模拟实验室 | **Partial** | 可选。使用固定版本的 `third_party/OpenMHS` submodule，或由 `openai4s lab setup` 下载的副本，并提供 Lab 标签页：三个内置模拟设备，加上市场中 799 个设备里的任意设备——315 个运行在 fake backend 上的硬件设备与 484 个模拟，其中 221 个模拟还可以在容器中运行其上游模拟器。endpoint 会强制执行限制、急停与哈希链 receipt；设备命令是受 host 权限策略约束的控制平面工具调用。在 fake backend 或模拟器上通过不等于硬件认证，PyPI、桌面与容器包都不包含 OpenMHS。 |
| Kubernetes 计算与实验室 provider | **Planned** | 没有内置的端到端 Kubernetes 计算 provider 或硬件实验室 provider。Kubernetes manifest 部署的是 daemon 本身，上面的 OpenMHS 实验室是模拟实验室。“Planned”不包含发布日期承诺。 |

## Jupyter 兼容性

| 领域 | 状态 | 已实现范围与边界 |
|---|---|---|
| KernelSpec export/install | **Implemented** | 已接入纯标准库 description、export、user/prefix install、replacement check 与 Python/R spec。 |
| Standalone Jupyter wire bridge | **Partial** | 可选 `ipykernel>=7,<8` bridge 通过现有 worker protocol 支持持久 standalone Python/R execution、text stream、structured error、interrupt 与 shutdown。它有独立 namespace，不具备 Web Session Host RPC、Artifact、Ledger、permission、queue 或 recovery。rich display/comm、debugger、completion、inspection、history、stdin 与任意 user expression 均不存在。 |
| 将 Jupyter 附加到 live Web Session | **Planned** | 没有受支持的 adapter 能将外部 Jupyter frontend 附加到已有 Workbench namespace 或 Host RPC context。 |

## 兼容功能面

| 领域 | 状态 | 边界 |
|---|---|---|
| Fenced legacy `tool` block | **Historical** | parser 为已保存 prompt/旧 client 保留，但 native provider JSON tool 才是公开 control plane。 |
| Legacy `app.js` UI | **Historical** | `OPENAI4S_WEBUI=legacy` 提供早期的单文件 UI，它不再获得新功能。最小的 `server/daemon.py` compatibility server 已被移除；`openai4s serve` 组合 Gateway workbench，这是该包提供的唯一服务器。 |
| Compatibility facade | **Implemented** | `server/gateway.py`、`host_dispatch.py`、`store.py`、`sdk/host.py`、`kernel/worker.py`、`kernel/manager.py` 与部分 import 在行为提取至专门 service 的同时保留 public contract。它们是 composition boundary，不是新 feature 的归属位置。 |

## 验证策略

默认 `uv run pytest` 套件离线运行，并排除需要外部网络、实时模型、GPU、SSH、Docker、浏览器或实验室硬件的 marker。测试通过验证的是 deterministic contract，而非外部环境。Kernel、Gateway/WebSocket、浏览器、操作系统沙箱、远程计算与科学模型变更，需要按照[发行验证](../release-validation.md)和[运维](../operations/)执行有针对性的真实运行时检查。

当实现与文档不一致时，以代码和可执行测试为准。接入、移除或实质收窄某个功能面的同一项变更中，应同步更新本页。
