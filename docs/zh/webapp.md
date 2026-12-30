---
title: Web 工作台
description: 浏览器工作台已实现的行为及其明确的运行时限制。
outline: deep
status: current
audience: [contributors, operators, users]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Web 应用

> 已于 2026-12-29 对仓库 revision `b8ae8e966` 完成核验。

`openai4s serve` 在 `http://127.0.0.1:8760/` 启动纯标准库科学工作台：`http.server`、手写 WebSocket，以及提交在 `openai4s/server/webui/dist/` 中的 Vite 工作台（installed wheel 把它作为 package data 一并发布）。源码位于 `frontend/`（Preact、`@preact/signals`、TypeScript）；`npm run build` 写出 `dist/`，构建产物与源码一同提交。`OPENAI4S_WEBUI=legacy` 改为提供冻结的 `webui/index.html` + `app.js`。守护进程在任何绑定上都要求访问令牌；`openai4s url` 会打印登录链接。

## 当前可用

- **Project 与 session**——按目录/日期分组、deep link、会话搜索、command palette、重命名/删除，以及关闭标签页后仍继续的后台轮次。Session、branch 或 project 中可能还有远程作业在运行时，页面会在删除前再问一次，并说明如何停止它们：删除本身不会停止远程作业。
- **本地项目文件夹**——项目可以绑定到一个已存在的目录（新建项目 / 项目设置 →“项目文件夹”→“浏览文件夹”），**项目文件**可以浏览该目录并预览文本文件。Agent 可以列出、搜索和读取该文件夹，并把单个数据文件导入会话工作区；文件夹工具是只读的。绑定不会上传或预载整个文件夹。此功能只在本地单用户守护进程上可用；文件夹必须位于主目录、临时目录、已挂载卷，或 `OPENAI4S_PROJECT_ROOTS` 列出的根目录中（见[配置](configuration.md)）。
- **实时轮次**——文本、语义步骤、权限暂停、plan、Cell 输出和 Artifact 通过 WebSocket 流式传输。重新打开运行中的会话会从上次的序号起重放有界的 current-turn buffer；已完成历史或出现重放缺口时，通过 REST 重新加载。
- **版本化 Artifact**——文件写入会创建以追加为主的 version record，服务器随后尝试为其绑定不可变 snapshot。只有 copy/binding 成功的版本才具备 restore-grade 不可变性。版本带有 provenance、环境快照、lineage、annotation、priority、edit、rename、restore，以及 Artifact/project ZIP 下载。当前 viewer 支持图片、CSV/TSV 表格、Markdown/text、HTML/PDF preview 和 vendored 3Dmol 三维分子结构。Restore 校验受信的不可变 snapshot，追加一个新版本和 source→restored lineage；它不会把 Artifact head 移回旧 row。轮次、Cell 或后台作业占用会话文件时，服务器拒绝保存；编辑器会说明原因并保留草稿，之后可以再次保存。完成链接指向该轮次产生的精确版本（`/api/v1/artifacts/versions/{version_id}`）；该路由只提供经过校验的 snapshot 字节，因此没有 snapshot 的版本显示为不可用，而不是显示活动文件。
- **回环地址上的交互式 HTML 预览**——工作台申请一个带签名、会过期的授权，并在守护进程端口上的另一个回环主机名下运行报告。不支持的部署和被拒绝的授权会回退到静态、无脚本的预览。授权是临时的持有者 URL；见[安全](security.md)。
- **默认只读 Notebook**——稳定 Cell ID 投影 Python/R source、stdout/stderr、error、figure、file 和 retry revision。失败的旧 revision 保持折叠且只读；运行中的 Cell 就地更新。模型书写 Python/R fence 时会就地更新一个临时 draft block，只有执行开始时才由不可变 Cell 替换。
- **手动 cell（REPL），需主动开启**——设置 → 通用 → Notebook 手动单元（默认关闭；团队模式下仅限管理员；`OPENAI4S_NOTEBOOK_REPL=1` 强制开启）启用多行 Python/R 输入。Shift+Enter 追加新 Cell，绝不编辑已执行 Cell。User Cell 与 Agent turn 共享同一 per-session FIFO execution coordinator。
- **精确所有权与取消**——runtime event 暴露 active execution owner 和 queue position。Cancel/interrupt 请求发送精确 `execution_id`、`owner.kind` 和 `owner.id`。Notebook Stop 只选择 active 或 queued 的 `user_repl` ticket；没有时 fail closed，不会退回去中断 Agent。Composer/session cancel 以当前显示的精确 owner 为目标。
- **Action Timeline 工作台表面**——右侧 dock 为 native tool（含 delegation call）、Python/R Cell、domain mutation 和 finalization 提供安全 card；另有 Recovery card 显示 restore/retry/fresh-restart 可用性，以及包含 checkpoint fork/activate/revert/undo 控件的 Branch panel。Branch activation 是显式 FIFO lifecycle mutation：停止旧 runtime，把切换前的 branch 保存到内部 checkpoint，原子发布所选 checkpoint 的 side-state，并报告 `Active`、`Partial` 或 `Failed` 恢复结果，而不是假装任意内存已存活。Branch 的文件就是其文件夹中的内容，因此切回时与离开时一致。Context、child-agent 和 Sandbox container 保持分离。Permission wait 仍使用既有 interactive prompt，不使用持久 Timeline card。Frontend 从最近 500 个 action 开始，可显式加载更早的 500-action page；在保留最新状态的同时最多保存 2,000 个 action，且永不渲染 raw argument 或 provider wire state。Canonical token usage 会显示；cost 只有在记录 action 时部署提供了明确 price metadata 才显示，否则保持 unknown。
- **可移植 Session package**——session menu export 生成一个 deterministic、versioned ZIP，并为 ledger、Notebook、branch、workspace CAS、Artifact version、environment/bootstrap reference、lineage、plan/review/memory 和非秘密 policy state 保存 hash。Import 把 ZIP 当作 untrusted input 校验，把 identity remap 到新 project/root，降低 permission/capability，并始终以 `Ended · view only` 打开在持久 quarantine 中。Conversation、Notebook 和 file 仍可读；在用户显式确认 `Restart fresh` 之前，所有 live mutation 返回 423。Package code、hook 和 Kernel generation 永不 replay。每次导出还带可选的 `runtime/*.json` 诊断，`openai4s inspect-package` 无需守护进程即可打印它们。
- **Customize 与科研 UX**——model profile（输入框中带按会话的模型选择器）、Skills/Specialists、connector（目录、启用/停用、探测，以及保留密钥的启动配置编辑器）、compute、network、memory、permission rule、plan/explore mode、voice dictation、upload/paste/drag-drop、annotation，以及中英双语。
- **只读的 Auto Mode 状态**——输入框的会话选项菜单显示 Auto Mode 可用性、已保存的选择、活动分支上的实际运行，以及一个审计视图。它只读取 Auto Mode 路由，不提供编辑器；已保存的 `autonomous` 选择永远不会显示为正在运行或 Verified。
- **网页分享（默认关闭）**——会话菜单可以通过你自己运行的中继发布只读快照，无需绑定公网端口。接收者可以查看它、下载可移植包，并导入到自己的安装中，导入后像任何导入包一样处于隔离状态。

## Notebook 生命周期与真实性

Python 与 R 是 lazy、相互独立的 persistent slot。仅含 metadata 或 tool 的轮次不会启动任何 kernel。有对应 projection 时，Notebook 显示 generation、branch/revision placeholder、owner/queue，以及 `Live / Busy / Ended · view only / Restoring / Partial / Failed` 等状态。

停止或重启 kernel 会保留 message、Cell history、workspace file 和 Artifact version，但不会保留任意内存对象。在 Notebook 或计算面板中停止 kernel，还会取消会话队列中等待的 message 和 Cell；重新启动后它们不会运行。停止前的确认会说明这一点，停止后的提示给出取消的数量。

只有经过验证的 recovery pipeline 确实重建并校验状态后，才能把 daemon restart 描述为 namespace recovery。变量只能靠重新运行已记录的 Cell 恢复。只要其中某个 Cell 读过的文件后来被改动、重命名或删除，或者它现在会打开其他文件，该 Cell 所用语言的变量就都不会恢复；页面会列出这些变量和文件。

后台 Cell（`host.exec_background`）列在它运行时所在 branch 的 Notebook 中，也列在之后从该 branch 分出的每个 branch 的 Notebook 中。

## Session-domain 功能状态

Gateway 现已暴露 session-domain read/write adapter，但部分产品能力仍有意保持 Partial：

| 功能 | 状态 |
|---|---|
| Action Ledger 与安全 Timeline projection | Backend、经脱敏且最大 500 条的 latest/older/newer REST window、UI card 和显式“load earlier actions”控件已实现。近期已完成历史从 REST 重载；没有独立的持久 per-action WS backlog。 |
| Daemon restart 后的持久审批 | Pending card 直接从 SQLite 重载，无需启动 kernel/runtime。Live decision 恢复被它精确阻塞的调用；restart 后的审批绝不 replay 已存 argument，会记录旧 action 未执行并显示显式 “Continue and replan” 控件。仅 restart 的 `once` grant 精确匹配，并在 15 分钟后过期。 |
| Checkpoint / branch / revert preview | Content-addressed snapshot 及公开 checkpoint/fork/activate/preview/apply/undo route 已实现。Durable Cell 与 user message 以 best-effort 捕获精确 cursor checkpoint；只有映射已证明的 record 才显示 Fork，旧 history 返回 409。UI 暴露 Cell Fork，并在带有精确 cursor checkpoint 的已存 user message 上提供“从此问题另开分支”控件。该控件会先请求确认，然后打开新 branch，并把问题放回输入框；从 Cell 创建的 branch 只会创建，不会打开。内部 checkpoint 保持折叠。Activation 先把切换前的 branch 保存到内部 checkpoint，并以被打开 branch 文件夹中的现有文件为准。它恢复 Artifact head、environment 和 checkpoint 的 plan/review snapshot；项目记忆是共享的，因此只撤销本会话自 checkpoint 以来对记忆的改动；然后重建 branch-bound runtime。会话自身的 permission rule 以及 Skill 与 specialist 开关保持不变；revert 则恢复 checkpoint 中的记录。自 checkpoint 以来被删除的文件会在响应中列出。缺少该 sidecar 的 legacy checkpoint 报告 `Partial`，并保留 live structured state。Revert/Undo 从相同 append-only cursor 投影 provider history、chat 与 Notebook。 |
| Recovery Journal 与 verified recovery pipeline | Active branch 已实现 status/action 及 `restore`/`retry`/`restart_fresh` mutation。Candidate worker 只有在 bootstrap、CAS/Artifact validation、replay safety 和 state validation 后才 publish。Bootstrap v2 捕获真实 worker 的完整 package set、locale、interpreter prefix 和 SDK/provenance/Host protocol version。Skill 加载诊断永不泄漏到普通 Cell output，但由于它们与不可信的 Cell 解释器共享进程，无法授权持久 sidecar replay；一旦观察到，该 generation 即被标为不可恢复。没有 verified recipe 的任意历史 namespace 最终仍是 Partial。 |
| Python/R `.ipynb` export | 已实现 deterministic language export/ZIP route。Notebook header 和 provenance execution view 下载清理后的 Notebook；会话同时含有 Python 与 R Cell 时，下载的是包含两份 Notebook 的 ZIP。其菜单还提供原始执行日志（ZIP，或独立的 Python、R `.ipynb` 文件）、Markdown 形式以及已执行的源码。两种 `.ipynb` 形式中，每个运行过的 Cell 都列出它留下的每个文件的精确 version。 |
| 独立 Jupyter adapter | Daemon 外可使用可选 `openai4s-python` / `openai4s-r` KernelSpec 和 lazy `ipykernel` wire bridge。它们拥有独立 namespace，不接入 Web session Host RPC、Artifact、ledger、queue 或 recovery。 |
| Scientific renderer registry | 已实现安全 catalog 与 version-bound descriptor route，并驱动专用 2D chemistry、genome、sequence/MSA 和 LaTeX UI component。Descriptor 始终绑定不可变 Artifact version 与 provenance。 |
| Variable Inspector | 已通过专门的 idle-only protocol request 实现手动 Python/R namespace refresh。它不会启动 worker 或运行 Cell，会避开 custom repr/active binding/promise，并在 Busy/Restoring/Ended 时 fail closed。Fingerprint 是有界 sample，不是 namespace snapshot。 |
| Local model discovery | 设置 → Models 在禁用 proxy 和 redirect 的情况下扫描固定 literal-loopback catalog。结果只是建议，用户必须显式添加 profile。未知 local model capability 保持保守，直到被显式配置。 |
| Context composition / security panel | 已实现安全的 session-specific REST projection 与 frontend container。Sandbox status 汇总真正启动过的 Python/R worker；两者不同时采用较弱声明。只有在两种语言都尚未运行 self-test 时才保持 `not_started`。 |
| Delegation durability 与 policy | Session-wide persistent tree 持有 spawn budget、child progress/result、cancellation propagation 和 turn-boundary steering inbox。Child 的 model/step/permission/capability restriction 在 native-tool catalog 与 Host RPC 两个边界强制执行，不能放宽 parent ceiling。Daemon restart 保留 tree，但如实把未完成 child 标为 `stopped: daemon_restart`；不宣称进程延续。 |
| Session export/import | 已实现 deterministic hashed package 与 dashboard/session-menu UI。Package 保留 branch-owned conversation、完整 canonical provider group、Revert projection metadata、Notebook/Artifact/lineage state、evidence-review history 和 checkpoint plan/review/memory snapshot。来自会话所属项目之外的记忆文本不会导出，除非会话菜单的“导出会话包（含全部记忆）”要求导出。Import 拒绝 traversal、duplicate/symlink entry、tampering、compression/size/secret violation；不会覆盖既有 session，不启动 Kernel，并在确认 fresh restart 前始终处于持久 quarantine。 |

Frontend 有意把缺失 route 视为不可用：控件被禁用或显示 empty state，而不会修改 history 或伪装 backend action 成功。

## 示例会话（按需运行）

会话列表为空时，仪表板提供 **运行示例分析**，它向 `POST /api/v1/example/session` 发送 `{"confirm": true}`。除非设置了 `OPENAI4S_SEED_DEMO=1`，全新启动不会植入任何内容，且两种途径最多只植入一次。示例是一个 NIF3/DUF34 蛋白家族分析；它调用真实 UniProt 和 RCSB PDB API 以及内置 MCP connector，在没有 LLM key 时运行六个 deterministic Notebook Cell：

1. 获取 UniProt sequence。
2. 调用内置 MCP connector。
3. 绘制 Kyte-Doolittle hydropathy plot。
4. 生成 `family_biochemistry.csv`。
5. 执行 RCSB search 并下载 `nif3_structure.pdb`。
6. 生成 `nif3_report.md`。

网络不可用的步骤会被跳过并报告；demo data 绝不伪造。
