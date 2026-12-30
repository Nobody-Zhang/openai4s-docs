---
title: 远程计算
description: 通用远程作业与专用 SSH 科学服务当前的 Partial/Prototype 支持边界。
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
implementation_status: Partial/Prototype
status: current
audience: [operators, contributors, users]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# 远程计算

远程计算属于 **Partial/Prototype**。OpenAI4S 包含真实的 transport、provider、registry、approval、SSH service 与持久 job record code，但它不是 scheduler，也尚未有任何云 GPU provider 被认定为生产级。依赖其科学结果前，必须针对具体部署验证每个 provider 与 remote wrapper。

系统提供两个互不相同的 API：

| API | 用途 | 当前状态 |
|---|---|---|
| `host.compute` | 向 `ssh:<alias>` 或 `byoc:<id>` 分发通用 command/job | **Prototype**：持久 job record 与有界 harvest，由调用方驱动轮询，并存在 provider-specific gap |
| `host.fold` / `host.score_mutations` | 从已验证 SSH capability registry 中选择同步、专用 scientific wrapper | **Partial**：具有真实 no-fabrication path，但 provisioning 与 validation 取决于部署 |

不要把其中一条路径描述为另一条的实现。`host.fold` 不通过 `host.compute` 提交，而通用 `host.compute` job 也不会继承 folding service 的 result validation。

## `host.compute`：通用作业分发

面向 worker 的 [compute SDK](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/sdk/compute.py) 会将 `compute_*` Host RPC call 发送给 Session 的 [ComputeManager](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/compute/manager.py)。Provider family 命名为：

- `ssh:<alias>`：daemon account 已配置的 SSH name；
- `byoc:<id>`：从 `skills/remote-compute-<id>/provider.json` 与 `provider.py` 中发现的 provider。

仓库内置 SSH recipe 和两个 BYOC provider：

- `byoc:nvidia` 在 Docker 容器中运行 job，有两种 mode。`hosted`（默认）下，job 调用 NVIDIA 的托管服务，需要 `NVIDIA_API_KEY`。`self_hosted` 下，容器本身是运行在本地 GPU 上的 NIM server，job 在同一个容器中与它一起运行；这需要 NVIDIA Container Toolkit、在 `image` 中指定的 NIM 镜像，以及 `NGC_API_KEY`。此类 job 中的 `OPENAI4S_NIM_URL` 是 `http://localhost:8000`，且 job 不会得到 `NVIDIA_API_KEY`。Mode 是整个容器的设置，而所有 handle 的 job 共用同一个容器，因此切换到另一种 mode 之前要先关闭 handle。
- `byoc:modal` 在运维人员自己的 Modal 账户上，于 Modal Sandbox 中运行 job。它需要 daemon 解释器中安装 `modal` Python package，并提供 `MODAL_TOKEN_ID`/`MODAL_TOKEN_SECRET`。**它尚未在真实 Modal 服务上运行过**；其测试在离线状态下针对一个替身 `modal` package 驱动它。

出现在 catalog 中不代表这些外部前置条件可用。`host.compute` 没有 `slurm:` provider；Slurm 批处理调度是团队服务器的另一个 surface（`openai4s cluster`）。

代表性的 API 形态如下：

```python
compute = host.compute.create(
    "byoc:nvidia",
    provider_params={"nvidia": {"mode": "hosted"}},
)
job = compute.submit_job(
    intent="run a validated inference script",
    command="bash run_inference.sh",
    inputs=[{"src": "run_inference.sh"}, {"src": "input.json"}],
    outputs=["out/*"],
    timeout_seconds=900,
)

status = job.result()
```

Approval 覆盖范围小于 SDK surface。`compute_submit` 需要 approval；status、result polling、cancellation 与 provider close 不会再次请求 approval，legacy direct SSH/SCP helper 也不进入 Tool permission gate。这些仍是有风险的外部操作，会由 Host-side code 审计或路由，但这并不等同于 approval。智能体给出的 `ssh:<alias>` 必须是已在 OpenAI4S 中注册、或存在于 daemon account `~/.ssh/config` 中的主机。应严格缩小 submission target，并限制 daemon account 的 SSH identity。

### Job 状态与持久性

已结束的 job 恰好处于四种状态之一。`succeeded` 既要求读到的 exit code 为 0，也要求每个声明的 output 都已收取并计算 hash。`failed` 涵盖非零退出、output 无法对上（`termination_reason: outputs_unverified`）、确定没有启动任何工作的提交（`submit_rejected`），以及已经消失且没有留下 exit code 的 job（`no_exit_code`，因此结果未知）。`timed_out` 表示 job 达到了自己的 `timeout_seconds`，或其沙箱已接近寿命终点（`sandbox_deadline`）。`cancelled` 表示取消已得到确认、handle 在 job 运行期间被关闭（`handle_closed`），或为停止同一沙箱中的另一个 job 而销毁了该沙箱（`sandbox_destroyed`）。

`unknown` 表示无法确定结果，而不是 job 失败。Job 保持打开，也就是仍算未结束：它继续占用并发名额，并且可能仍在运行或计费。重新提交前应先与远程核对；盲目重试可能重复已经完成的工作。

每个 job 在尝试提交之前就记录到 SQLite（`compute_jobs`，以及按序编号的 `compute_job_events` 流），provider receipt 在确认后存储。重启会重新加载仍在运行的 job，它们仍可被轮询、收取和取消；`host.compute.reconcile()` 报告这些 job，`host.compute.job_history(job_id)` 返回事件流。系统不会自动重新提交任何 job。向 `submit_job` 传入 `idempotency_key`，同一逻辑工作的重试会被以 `duplicate_request` 拒绝，而不会变成第二个远程 job。

Job 属于提交它时所在 workspace 的 Session。数据目录搬迁时，请在原位置留下指向新位置的符号链接；否则记录在旧路径下的 job 仍会保留，但不会被列出或加载。删除 Session、分支或项目不会停止其中的 job，因此只要那里可能还有 job 在运行，删除就会以 `409 remote_jobs_running` 被拒绝。工作台随后会再询问一次；脚本则带上 `?leave_remote_jobs=1` 重新发送请求。

Harvest 是有界的：返回的 archive 若含路径穿越、绝对路径、链接或设备成员，或是解压炸弹，会被整体拒绝。每次 harvest 都按文件记录 `{path, size, sha256}`。

### Job 目录

`ssh:*` job 在主机上的 `~/.openai4s-jobs/<job_id>/` 中工作。用于跟踪它的文件（例如 exit code）位于 `~/.openai4s-jobs/.state/<job_id>/`。系统不会删除这两个目录；job 结束且文件已经取回后，可以自行删除。

同一智能体向某个 `byoc:*` provider 提交的 job 共用一个沙箱，无论它们来自哪个 handle。每个 job 都从自己的目录 `/work/<job_id>` 启动：输入就在其中，被收取的只有其中的 `out/` 目录和日志。请使用 `input.csv`、`out/result.csv` 这样的相对路径，而不是 `/work/input.csv` 或 `/work/out/result.csv`。希望后续 job 也能找到的内容（例如环境或模型权重）应放在这些目录之外，例如 `/work/cache`；它们会随沙箱一直保留。

前一个 job 仍在运行时，也可以提交下一个 job。两者随后共用 GPU、内存以及其中已安装的内容。Job 结束后，下一次提交会删除它的目录，除非其中可能还有未取回的工作成果；这时 `.result()` 返回值中的 `hint` 会指出该目录，并说明如何取得这些文件。

### 时间限制

`timeout_seconds` 是 job 自身的时限。远程通过 `timeout(1)` 或 `gtimeout` 强制执行它；两者都没有的主机会拒绝设有该时限的提交。达到时限的 job 记为 `timed_out`，exit code 为 124；如果只能强行终止，则为 137。未指定时，`byoc:*` job 最多运行 14,400 秒，`ssh:*` job 没有时限。

`provider_params[<id>]` 中的 `timeout` 是沙箱的寿命，与 `timeout_seconds` 是两项不同的时限。最后十分钟留作收取文件：届时仍在运行的 job 会被停止，并以 `sandbox_deadline` 记为 `timed_out`。这样的 job 需要的是更长的沙箱寿命，而不是更大的 `timeout_seconds`。声明的寿命除这十分钟外，还必须给 job 留出至少一分钟；如果 `timeout_seconds` 更短，则留出这段时间即可。同一沙箱中的下一个 job 只能使用剩余时间。剩余时间不足时，提交会销毁该沙箱并创建新的沙箱；如果旧沙箱中还有 job 尚未收取，则改为以 `reuse_window_exhausted` 拒绝提交。

未声明寿命时，沙箱的这项时限不启用。此时 Modal Sandbox 只存在一小时，尚未收取的文件会随它一起丢失，因此使用 `byoc:modal` 时务必声明 `timeout`，最长 86,400 秒。

### 刷新、取消与关闭

在有操作联系远程之前，job 的记录一直显示 `running`。在 Cell 中，`job.result()` 会联系远程。在工作台中，行动时间线（Action Timeline）的“远程计算任务”下，该 job 所在行的刷新按钮也会联系远程：它轮询该 job 一次，若 job 已结束则收取结果。如果主机没有响应，状态保持不变，该行会说明这一点。

如果主机上既找不到某个 `ssh:*` job 的进程，也没有它的 exit code，该 job 同样保持打开，因为它可能已经完成工作。此时 `job.result()` 返回 `unknown`，记录仍显示 `running`，同时注明结果未知以及 job 文件在主机上的目录；重新提交前请先到那里查看。只有取消或 `close` 才会结束这条记录，并释放它占用的名额。

`cancel` 与 `close` 会先询问 job 是否已经结束。如果已经结束，就不会取消它，而是收取其文件并记录它自己的结果。停止只有在远程确认后才算数。在此之前，job 保持打开，并且可能仍在运行和计费。

- 在 `ssh:*` 上，停止会结束该 job 的每个进程：先发送 SIGTERM，十秒后发送 SIGKILL。已脱离 job 的进程（例如 daemon 或容器）不会被找到。如果一个主机名通向多个登录节点，只有启动该 job 的机器能停止它；在其他节点上，返回结果会指出该 job 所在的机器，job 保持打开。
- 在 `byoc:*` 上，取消会销毁沙箱。其中已经结束的 job 会先被收取，其余 job 随沙箱一起结束。下一次提交会创建新的沙箱。

如果沙箱被停止但内容仍在（例如 Docker 重启后的容器），轮询会返回 `unknown`，其中的 job 保持打开。用 `docker start` 重新启动它并刷新，已经结束的 job 就会被收取。只有取消才会放弃这些 job，并连同其文件一起销毁沙箱。如果记录中尚未注明沙箱已停止，第一次取消只会报告这一点，不会结束任何 job。

如果 provider 不认识某个沙箱，其中的 job 同样保持打开，取消也只会在记录上结束它们。该沙箱可能已被删除；也可能是现在使用的凭据与创建它时不同，或 `docker` 已指向另一个 Docker，这时它可能仍在运行并计费，应换回原来的凭据或原来的 Docker，然后刷新。

工作完成后应关闭每个 handle，但同一沙箱中还有其他 handle 的 job 在运行时不要关闭：关闭会销毁沙箱，仍在其中运行的 job 也随之结束。没有被关闭的沙箱会继续存在，并可能计费：在 Modal 上直到寿命结束，容器则直到有人删除它。子智能体使用自己租用的沙箱，因此必须关闭自己的 handle。

`ssh:*` job 只有在主机响应之后才会发送，因此在此之前的失败没有启动任何工作。如果之后连接中断，job 为 `unknown`，因为它可能正在那里运行；重新提交前应先轮询它。

### 当前 Prototype 限制

- 没有后台轮询器。探测远程并收取已结束工作的是 `job.result()`、工作台中的刷新，以及取消或 `close`；无人过问的 job 永远不会被收取。
- SSH transport 拒绝声明的 `inputs`；请在提交前显式上传。它通过与 BYOC 相同的有界 archive 提取器收取 job 的工作目录；超过约 100 MB 的文件以及声明为远程驻留的 output 留在远程，并在 `left_on_remote_files` 中报告。
- 持久记录让 job 在重启后仍可触达；它们并不会让 OpenAI4S 成为 scheduler、重试策略或成本控制器。
- BYOC path 具有 provider-specific staging 与 harvest behavior，但并非 adversarial-provider boundary。只启用经过审核的 provider code 和可信 output source。
- Provider discovery 只证明 metadata 与 Python shim 存在，不会 probe live credential、capacity、image、endpoint compatibility、scientific model version 或 output correctness。
- 默认测试使用 fake 且离线运行。Docker、GPU、SSH、external API 与 large-output behavior 需要显式选择的实时验证。
- 本地 Gateway `/compute/jobs` 是另一个 Host-side job surface，不是 `host.compute` provider sandbox。

启动昂贵任务前，应记录 provider、remote work directory/sandbox identity、command revision、input hash 与 expected output。工作台 Stop button 或 kernel loss 不等于取消远程 scheduler；必须明确取消或清理 provider resource。已被停止的 Cell 或子智能体不能再提交 job。

## BYOC 凭据边界

Host 只读取 provider `provider.json` 声明的 secret environment name，并通过 stdin/fd 3 把值发送给 helper，而不是放入 job process environment。Helper 在导入 provider code 前执行 baseline secret-name/prefix scrubbing，并在读取 credential 前执行 provider-declared prefix scrubbing。

这是一种基于名称的 heuristic。放在无法识别变量名下的 secret 可能在 provider import 时仍可见。Provider module 是可执行的可信扩展，不是纯数据 manifest。参见[安全架构](security.md#remote-compute-boundaries)。

Helper 本身以 daemon 环境的精确白名单启动，而不是复制整个环境。`OPENAI4S_COMPUTE_CONFINEMENT`（默认 `auto`，也可为 `enforce`/`off`）在能够建立边界时，用 macOS 上的 Seatbelt profile 或 Linux 上的 bubblewrap 包裹 helper。该边界是文件系统边界：真实 home 目录被替换，写入被限制在 job 的 stage 目录中。在 macOS 上，keychain 服务同样被拒绝。网络隔离没有启用，因为 helper 需要调用 provider 的 API。`auto` 在无法建立边界时以无约束方式运行并报告这一点；`enforce` 则拒绝 `byoc:*` 操作。请读取 manager 的 confinement 状态，而不要假定 helper 已受约束。

Docker 可以为任何能与它通信的程序挂载 home 目录，因此该边界也关闭了这条途径。在 Linux 上，Docker 的默认 socket 被隐藏，NVIDIA provider 需要一个仍可触达的 `DOCKER_HOST`，实际上就是通过 TCP。在 macOS 上，只有内置的 NVIDIA provider 能访问 Docker；其他 provider 需要监听 TCP 的 Docker。macOS 上的 NVIDIA provider 会被告知 `docker` 命令的位置以及正在使用的 Docker context，但不会随之得到任何密码或 key。因此，拉取镜像时不会使用保存在 Docker 中的登录信息，也无法使用通过 ssh 访问或要求客户端证书的 Docker。如果当前 context 属于这种情况，请在启动 daemon 时把 `DOCKER_CONTEXT` 设为另一个 context。

`byoc:*` job 打包后的输入与输出会经过 daemon 的临时目录，因此 `TMPDIR` 决定哪块磁盘需要为它们留出空间。

内置 NVIDIA provider 声明 `NGC_API_KEY` 与 `NVIDIA_API_KEY`；Modal provider 声明 `MODAL_TOKEN_ID` 与 `MODAL_TOKEN_SECRET`。它们也都可以通过凭据代理保存在 **Settings → Compute** 中；daemon 环境中的值优先。不要把这些值放入源码、job command、provider parameter、log 或 Artifact。

## `host.fold` 与 `host.score_mutations`

这些服务使用 [remote capability registry](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/compute/registry.py)，并通过 [RemoteScienceService](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/openai4s/host/remote_science.py) 直接经 SSH 运行已注册 wrapper。

### `host.fold`

`host.fold(sequence, ...)` 接受一条 protein sequence，上限为 1,200 个 residue，并调用已注册的 `fold` script。预期 wrapper 返回 structured manifest 与 base64-encoded PDB，可选 confidence 与 provenance block。当前契约只支持 single-sequence，不宣称具备 MSA workflow。

### `host.score_mutations`

`host.score_mutations(sequence, ...)` 接受不超过 1,024 个 residue 的 protein sequence，并调用已注册的 `score_mutations` wrapper。预期结果包含 structured summary 与 encoded CSV score table。

两项调用都只接受 20 个标准氨基酸字母，并规范化大小写与空白。空输入、FASTA header 以及其他 residue（包括 X、U 和 O）会在 SSH 之前失败，报错给出从 1 开始的位置，但不回显序列。即使输出标记齐全，SSH 非零退出状态仍视为失败；structured payload 会在记录成功之前完成校验。

### No-fabrication 契约

当不存在具备 capability 的 host、SSH 失败、wrapper 超时，或缺少/无法解析必要 structured output 时，两项服务都会返回单键 `{"error": ...}` 结果。它们不会用随机 coordinate、heuristic score 或捏造 model output 替代缺失结果。

该契约证明 Host service 没有故意 fallback fabrication，但不能独立验证 remote wrapper 是否运行了所声明模型、使用了所声明 weight，或生成科学有效的输出。

## Host 与 Capability 注册

Settings 可以注册一个已存在于 daemon account `~/.ssh/config` 中的 SSH alias。OpenAI4S 把 host metadata 与 capability record 存在 `remote_compute.json` 中；private key 与 ssh-agent credential 留在 registry 外。

`host.register_remote_capability(...)` 会经 SSH 验证 structured `path_exists` 或 `executable_exists` probe，再记录 capability。probe 成功只代表当时存在该 path 或 binary，并不代表：

- 对 wrapper content 的 cryptographic attestation；
- model-weight/version verification；
- scientific golden test；
- ongoing health check；
- 可不受限制使用 remote account 的授权。

内置 `REMOTE_GPU_PROVISIONER` 是 LLM-driven specialist，会检查 host、运行经批准的 shell step，并仅在 probe 成功后注册。它不是 deterministic installer，成功 delegation 也不能等同于受支持且可复现的 production service。运维人员应通过经过审核的 infrastructure provision wrapper，固定 version/hash，运行 known-answer test，再注册已验证 path。

## Provenance 与结果处理

专用服务可以把 wrapper 提供的 remote environment/provenance JSON block 附加到 producing Cell 的 Artifact environment snapshot。它只附加到发起调用的 Cell 所写文件的环境快照上，不附加到其他文件的快照上。在后台 Cell 中，或有其他 Cell 同时运行时，只有该 Cell 自己打开或通过 `host` 写入的文件，其快照才会带有它。子智能体启动的后台 Cell 所写的文件不会带有它。缺失或 malformed remote provenance 不会导致失败。应将其视为远程提供的 metadata，而非 attestation。

对于任何远程路径，至少应捕获：

- provider/SSH alias 与 remote directory 或 sandbox identity；
- command/wrapper revision 与 model/weight identifier；
- input Artifact version ID 与 content hash；
- container/environment lock 信息；
- start/end time、exit status、stdout/stderr tail 与 output hash；
- expected output file 存在且可解析的显式确认；
- remote retention 与 cleanup decision。

只有通过验证后，才把结果提升为 versioned Artifact。`hpc/` 下收取的文件属于普通实例数据，必须纳入 backup/retention policy。

## 配置

| 设置 | 用途 |
|---|---|
| `~/.ssh/config` 与 ssh-agent/key file | SSH alias 与 authentication；除非单独捕获，否则不在 OpenAI4S backup 内 |
| `OPENAI4S_INSTALL_ID` | 可选稳定 BYOC owner tag；未设置时保存在 `<data_dir>/install-id` |
| `OPENAI4S_COMPUTE_CONFINEMENT` | BYOC helper confinement：`auto`（默认）、`enforce` 或 `off` |
| `TMPDIR` | daemon 的临时目录，`byoc:*` job 打包后的输入与输出会经过它 |
| `DOCKER_CONTEXT` | 当前 Docker context 无法使用时，供 NVIDIA provider 使用的 context |
| `NVIDIA_API_KEY` / `NGC_API_KEY` | 内置 NVIDIA provider credential（或 Settings → Compute） |
| `MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET` | Modal provider credential（或 Settings → Compute） |
| `OPENAI4S_FOLD_SSH` | registry 为空时，为初始 folding SSH host 提供的 compatibility seed |
| `OPENAI4S_FOLD_SCRIPT` | Compatibility/default fold wrapper path |
| `OPENAI4S_FOLD_JOBS_DIR` | Remote folding work root |
| `OPENAI4S_ESM_JOBS_DIR` | Remote mutation-scoring work root |

配置本身不会使 capability 变为 live。以 daemon account 身份非交互地 probe SSH，使用已知输入测试精确 wrapper，验证 result parsing，并测试 cancellation/cleanup。

## 就绪检查清单

将远程计算用于重要工作前：

1. 使用专用 remote account 与 least-privilege SSH key。
2. 审核 provider 与 wrapper code；固定 image、dependency、model weight 与 hash。
3. 验证 network destination 与 credential forwarding。
4. 运行一个小型 known-answer job，并与独立预期比较输出。
5. 测试 timeout、non-zero exit、malformed output、SSH connection lost、cancellation 与 daemon restart。
6. 确认所选 provider 会自动传输哪些 input/output；不要从另一个 provider family 推断。
7. 记录 remote cleanup 与 cost ownership。
8. 保留使用已记录 remote identifier 的手动恢复路径；持久 job record 能在重启后保留，但 `unknown` 结果仍需要人工核对。

在某项具体部署通过这些检查前，应把远程计算报告为不可用或实验性，而不是暗示存在 UI card 或 Skill 就能保证执行。
