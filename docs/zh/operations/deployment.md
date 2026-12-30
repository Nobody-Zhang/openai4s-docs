---
title: 部署
description: 将公开静态文档与 OpenAI4S 工作台作为两个独立服务部署和运行。
canonical: true
last_verified: 2026-12-29
verification: code-and-tests
status: current
audience: [operators, contributors]
verified_commit: b8ae8e966
owner: OpenAI4S maintainers
---

# 部署

OpenAI4S 有两个信任模型不同的可部署功能面：

1. **文档**是公开的静态 VitePress 构建产物，适合部署在 `openai4s.org/docs/`，可由普通静态 Web 服务器或 CDN 提供。
2. **工作台**是有状态、会执行代码的守护进程，默认为单用户。应让它仅监听本地或可信主机的回环地址，并通过 SSH 或可信 VPN 访问。

绝不能将工作台放在公开文档路径后面来发布。工作台包含 Host 侧变更路由与本地计算端点。每个请求都需要守护进程的访问令牌，但在单用户模式下，该令牌只是整个实例共用的一份凭据，不是多用户身份验证系统。下文所述的可选分享中继（relay）是第三个独立服务，只提供只读快照，绝不提供工作台本身。

## 公开文档

文档工具链不属于零依赖 Python 核心。它使用 `package-lock.json` 固定的版本，并通过 Node.js 构建：

```bash
npm ci
npm run docs:build
```

输出位于 `docs/.vitepress/dist/`。VitePress 的 base 是 `/docs/`，因此应在这个前缀下而不是 `/` 下测试生成站点：

```bash
npm run docs:preview
```

将每个发行版发布到不可变目录中，且仅在构建通过后切换一个符号链接。代表性的目录结构如下：

```text
/srv/openai4s-docs/
  releases/<source-revision>/
  current -> releases/<source-revision>/
```

只把生成文件复制进新的发行目录。不要将 `.env`、工作台数据目录、源码树凭据或服务器配置复制到文档根目录。让 Web 服务器的 `/docs/` location 指向 `current`，保留 `/` 上已有的落地页，并把 `/docs` 重定向至 `/docs/`。

静态服务器配置应实现与下例等价的行为：

```nginx
location = /docs {
    return 308 /docs/;
}

location /docs/ {
    # The server document root contains docs -> /srv/openai4s-docs/current.
    # 优先选择生成的 clean-URL HTML 文件，避免被同名章节目录遮蔽。
    try_files $uri.html $uri $uri/ =404;
}
```

具体的 `root`/`alias` 路径取决于部署。重载前先运行服务器配置测试进行验证。发布后，检查英文与中文首页、一个 clean URL、搜索、静态资源和直接访问深层链接后的刷新。回滚只需将 `current` 原子切换到前一个不可变发行目录，再重载 Web 服务器；它不涉及工作台数据库。

## 安装渠道

每个发行版都通过以下渠道发布；当前发行版为 [1.0.5](https://github.com/PKU-YuanGroup/OpenAI4S/releases/tag/v1.0.5)。桌面安装包与容器镜像自带 Python；PyPI 与源码安装使用主机上的 Python。

| 渠道 | 内容 | 运维说明 |
|---|---|---|
| macOS Apple Silicon DMG | 内嵌 Python 3.13 与默认科学计算栈的应用 | 仅做 ad-hoc 签名，未经公证，因此首次启动需要选择 **Open Anyway**。Intel Mac 通过 PyPI 安装。 |
| Linux x86_64 tarball | 内嵌 Python 与科学计算栈的可迁移目录；`./OpenAI4S` 启动它，可选的 `install.sh` 只作用于当前用户 | 安装 bubblewrap，使 Cell 在沙箱中运行。arm64 Linux 使用 PyPI。 |
| Windows x86_64 ZIP | 一个 Windows 启动器加上同一个 Linux tarball，安装并运行在 WSL2 内 | 需要 WSL2（基线为 Ubuntu 24.04）以及 bubblewrap 0.8.0 或更新版本。原生 Windows 会拒绝启动内核。 |
| PyPI `openai4s` | 零依赖核心；`science` extra 增加科学计算栈 | Python 3.11 或更新版本。R 内核需要 conda 系列包管理器和 `openai4s setup`。 |
| GHCR `ghcr.io/pku-yuangroup/openai4s` | linux/amd64 镜像：Debian-slim CPython 3.14、wheel 与 `science` extra | 固定使用发行版标签 `1.0.5`；`latest` 会随后续发行版移动。见[容器与 Kubernetes](#容器与-kubernetes)。 |
| 源码检出 | `git clone --recursive` 与 `./setup.sh` | Python 3.11 或更新版本以及 `uv`；见下文。 |

产品仓库的[支持平台](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/platforms.md)页面记录了各操作系统的支持等级以及各安装包在每个发行版上的验证情况。

## 工作台前置条件

- PyPI 与源码安装需要 macOS 或 Linux 上的 Python 3.11 或更新版本。1.0.2 及更早的发行版也接受 3.10。原生 Windows 不受支持，内核会在其上拒绝启动；请使用在 WSL2 内运行的 Windows 安装包。
- 使用源码检出工作流时需要 `uv`。
- 只有需要 R Cell 时，才需要能够加载 `jsonlite` 的真实 `Rscript`：受管理的 `r` 环境，或 `PATH` 上的 R 安装。
- 如果必须启用内核沙箱，需要受支持 macOS 上的 Seatbelt（`sandbox-exec`）或 Linux 上的 bubblewrap（`bwrap`）。
- 根据 `envs/*.yml` 构建受管理的内核环境（`python`、`r`、`phylo`、`struct`，以及需显式选择的 `deep-learning` 环境）时，需要一个 conda 系列工具（micromamba、mamba 或 conda）。如果一个都没有安装，工作台的环境配置任务可以把一个按 checksum 固定的 micromamba 下载到数据目录；`OPENAI4S_NO_BOOTSTRAP=1` 会关闭这次下载。
- SSH、Docker、GPU 与 provider 凭据仅是相应远程计算路径的可选依赖。

源码部署方式：

```bash
git clone --recursive https://github.com/PKU-YuanGroup/OpenAI4S.git
cd OpenAI4S
./setup.sh
uv run pytest
```

`--recursive` 还会拉取模拟实验室所用的、固定版本的 OpenMHS 子模块。`setup.sh` 会在没有 `.env` 时把 `.env.example` 复制为 `.env`，创建包含核心、开发工具与 `science` extra 的 `.venv`（`uv sync --locked --extra science`），安装 pre-commit hook，并在未指定 `--no-link` 时把 `openai4s` 链接到 `~/.local/bin`。`--with-kernel-envs` 还会构建受管理的 Python 与 R 内核环境。正式打包发行版应改为遵循[发行验证](../release-validation.md)中的制品验证流程，并使用发行版专属虚拟环境。

### “纯 stdlib 核心”的含义

该包没有强制运行时依赖：engine、LLM transport、daemon、WebSocket 实现、storage layer 与 kernel protocol 都使用 Python 标准库。这**不**意味着部署后的科学运行时不含第三方软件包。

启动守护进程不会安装任何软件包。`serve` 只报告科学计算栈缺少哪些包（列表在 `serve --verbose` 下打印，`openai4s doctor` 也会报告），绝不会修改它所运行的解释器。这带来三项运维影响：

- `/health` 已开始监听，不代表科学包集合已经齐备；
- 缺失的包在有人安装之前一直缺失：导入它的 Cell 会失败，agent 在安装前会先征询；
- 不可变或离线部署必须在服务启动前预先填充并验证环境。

应显式准备发行环境，例如把 `science` extra 安装到发行版虚拟环境中，并构建受管理的内核环境：

```bash
.venv/bin/openai4s setup --profile standard
.venv/bin/openai4s doctor
```

`openai4s setup` 会在数据目录下把这些环境构建为经过验证的 generation，并保留上一代供 `openai4s env rollback` 使用。在受控的发行构建中运行它，启动后再检查 `GET /api/v1/environments/status`。不要让多个发行版共享一个可变虚拟环境。

## 专用服务账户

使用一个不拥有其他仓库、云凭据、浏览器配置或管理员文件的专用账户来运行守护进程。首次启动前创建数据目录：

```bash
install -d -m 0700 -o openai4s -g openai4s /var/lib/openai4s
```

使用由 root 或服务账户拥有且权限为 `0600` 的私有环境文件。至少设置：

```dotenv
OPENAI4S_HOST=127.0.0.1
OPENAI4S_PORT=8760
OPENAI4S_DATA_DIR=/var/lib/openai4s
OPENAI4S_KERNEL_SANDBOX=enforce
OPENAI4S_NO_OPEN=1
OPENAI4S_SECRET_STORE=env
OPENAI4S_SECRET_ENV=1
```

只有当这个可信主机部署可以接受明确显示的无沙箱降级时，才用 `auto` 取代 `enforce`。不要把 provider secret 放在命令参数、提交到源码控制的 unit 文件或全局可读的环境文件中。

凭据经由 secret broker 管理。其默认 `auto` 模式先尝试系统 keychain，再尝试环境变量注入，两者都不可用时拒绝处理凭据；因此，没有 keychain 也没有 session bus 的无界面服务器应像上例那样选择环境变量注入，并以 `OPENAI4S_SECRET_<SCOPE>_<NAME>` 的形式提供每个凭据（模型密钥为 `OPENAI4S_SECRET_LLM_LLM_API_KEY`）。`OPENAI4S_SECRET_STORE=plaintext` 会把凭据以明文保存在 `openai4s.db` 中，必须按名称显式选择。Cell 与 Web 工具的出站（egress）模式默认为 `ask`；`OPENAI4S_EGRESS=off|ask|allowlist` 会覆盖 Network 设置页上的选择。

## 服务监管

`openai4s serve` 是前台进程，适合由操作系统 supervisor 管理。下面这个最小 systemd 示例有意没有加入可能悄然破坏科学解释器、bubblewrap、SSH 或远程计算的加固选项：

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

任何额外的 supervisor 沙箱都必须与 Python/R worker 启动、所选操作系统内核沙箱、Artifact 写入、包导入、SSH 和优雅停机一起测试。不要再为同一数据目录增加第二个进程管理器。

在个人工作站上，`openai4s service install` 会改为写入一个用户级 unit（macOS 上是 launchd agent，Linux 上是 systemd user unit，无需 root）。它在登录时为一个数据目录启动 `openai4s serve`，在崩溃后重启它（`openai4s stop` 停止后则不会），并把输出追加到 `<data dir>/logs/service.out`；`status`、`print` 与 `uninstall` 用于管理它。`openai4s serve --detached` 会在后台启动守护进程，但不带任何重启策略。

## 容器与 Kubernetes

仓库提供 `Dockerfile`、单机用的 `compose.yaml`，以及 `deploy/` 中的 Kubernetes 清单（一个 PVC、采用 `Recreate` 策略的单副本 Deployment、一个 `ClusterIP` Service，以及一个可选的 Ingress 示例）。镜像以非特权用户（uid 1000）运行，在 `/data` 挂载一个卷，在自己的网络命名空间内绑定 `0.0.0.0`，并选择由环境变量注入凭据（`OPENAI4S_SECRET_STORE=env`）。

```bash
docker run -d --name openai4s --platform linux/amd64 \
  -p 127.0.0.1:8760:8760 \
  -v openai4s-data:/data \
  -e OPENAI4S_SECRET_LLM_LLM_API_KEY="$OPENAI4S_LLM_API_KEY" \
  ghcr.io/pku-yuangroup/openai4s:1.0.5
docker exec openai4s openai4s url
```

决定暴露范围的是发布的端口：随仓库提供的 compose 文件只发布到回环地址，随附的 Service 是 `ClusterIP`。由于容器内绑定的是通配地址，DNS rebinding 的 `Host` 允许列表在那里不生效，访问令牌是执行代码路由前唯一的控制。需要预先考虑的限制：

- 非特权容器无法为 bubblewrap 提供它需要的命名空间，因此在默认的 `OPENAI4S_KERNEL_SANDBOX=auto` 下，内核沙箱会明确显示为降级，容器本身成为边界；降级的 Cell 能读取卷上的访问令牌；
- 镜像不含 R，也不含 OpenMHS 和 Git；要使用实验室，请挂载一个 OpenMHS 检出并设置 `OPENAI4S_OPENMHS`；
- 服务器仅支持 IPv4，停机时正在处理的请求会被丢弃而不是排空；
- 绝不要让两个守护进程指向同一个卷；清单因此固定 `replicas: 1`。

探针使用无需凭据即可应答的 `GET /health`。产品仓库的[容器指南](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/docker.md)说明了 Secret、Ingress 的要求（保留 `Host`、请求缓冲、读取超时、请求体上限）以及令牌文件。

## 远程访问

让监听地址保持在回环接口。对于单一操作员，SSH 隧道是最简单的支持路径：

```bash
ssh -N -L 8760:127.0.0.1:8760 user@trusted-host
```

然后在主机上运行 `openai4s url`，并在本机打开它打印的链接。默认情况下，这是一个只能使用一次、有效期三分钟的登录链接；之后浏览器会持有一个 30 天有效的 cookie。将可达范围限制为该操作员的可信 VPN 也可以接受，但与绑定非回环地址相比，让守护进程保留回环绑定，再通过本地隧道或已认证的 TLS 反向代理访问会更安全。

每种绑定地址都需要守护进程的访问令牌，包括 `127.0.0.1`；回环地址的豁免开关已在 0.3.0 中移除。令牌只生成一次，写入 `<data dir>/access-token`（权限 `0600`），在重启后保持不变；删除该文件并重启即可轮换令牌。浏览器通过登录链接和 cookie 获得令牌，脚本以 `Authorization: Bearer <token>` 或 `X-OpenAI4S-Token: <token>` 发送；在会改变状态的请求中把令牌放在查询字符串里会被拒绝。在单用户模式下，它是整个实例共用的一份凭据：既不提供 TLS、用户身份、角色隔离，也不提供会话隔离。绑定非回环地址时，它是执行代码路由上唯一的锁；绑定通配地址（`0.0.0.0`）时，DNS rebinding 的 `Host` 允许列表也会被关闭。它是可信网络上的最后一道纵深防御，而不是将守护进程暴露到互联网的授权机制。

## 团队模式

团队模式属于 **Partial**，默认关闭。`OPENAI4S_TEAM_MODE=1` 会把一个守护进程变成带账户的实验室服务器：浏览器在 `/login` 登录，账户在主机上通过 `openai4s user add <name> --role admin|member|guest` 创建，这一步不需要守护进程在运行。会话有所有者以及可选的项目，可见性为 `project` 或 `private`；管理员可以设置配额；实例配置（模型、计算、软件包安装、全局权限规则）只有管理员可以修改。出示访问令牌的本地 CLI 以管理员身份操作；配置了受信任的代理来源（见下文）后，HTTP 监听器上的这条路径会被关闭，因此通过代理进行管理时需使用管理员账户登录。

运维约束：

- 绑定地址仍然是安全边界。团队模式只是增加了账户，并不会让守护进程可以安全暴露。请通过 SSH 隧道访问，或通过一个 TLS 反向代理访问：它转发到回环绑定，把 `Host` 改写为回环上游，并在 `OPENAI4S_TRUSTED_PROXY_ORIGINS` 中列出每个公开浏览器来源。
- 团队模式的 Cell 必须运行在经过自检的 Seatbelt 或 bubblewrap 边界内，该边界会隐藏数据目录和其他成员的区域；在 Linux 上它们在 bubblewrap 下启动。如果无法建立该边界，即使是 `OPENAI4S_KERNEL_SANDBOX=auto` 也会拒绝该 Cell，`off` 同样被拒绝。团队模式的 Cell 没有网络。
- 这隔离的是 OpenAI4S 管理的会话与个人数据，并不是针对同一 UID 恶意进程的隔离：当成员之间必须在主机文件系统层面相互隔离时，请使用不同的操作系统账户、容器或虚拟机。
- 成员上传的文件，以及服务器保存的 DataPro 检索结果，只会进入该成员能控制的会话、该成员可以新建会话的项目，或共享的 `default` 项目。`default` 对每个成员开放，直到管理员为它指定成员，或有访客兑换了它的邀请；此后只有名单中的人和在其中拥有会话的人才能往里放文件。
- 关联的本地项目文件夹只在独立的回环守护进程上可用，团队模式下不可用。

`OPENAI4S_DATA_ROOTS` 可增加一个共享文件区，包含只读根目录和每个成员可写的根目录；`<data dir>/cluster.toml` 为 `openai4s cluster` 描述批处理调度器配置。内置的 Local 与 Slurm 后端会拒绝交互式会话放置（`409 remote_isolation_required`）。操作流程见产品仓库的[团队服务器指南](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/team-server.md)。

## 只读会话分享

分享默认关闭。一个会话可以发布为只读快照，任何持有链接的人都可以查看、下载并导入到自己的 OpenAI4S 中。守护进程绝不绑定公开端口：它通过 WebSocket 隧道向外连接到一个由运维人员在自己掌控的基础设施上运行的中继。

- 中继命令为 `openai4s relay serve --listen 127.0.0.1:8770 --base-domain <domain> --tokens-file <file>`，前面需要一个使用通配证书的 TLS 前端。`openai4s relay gen-token` 为 tokens 文件生成一个发布者令牌；修改该文件无需重启即可生效。
- 守护进程需要 `OPENAI4S_SHARE_RELAY_URL`、`OPENAI4S_SHARE_AUTH_TOKEN` 与 `OPENAI4S_SHARE_BASE_DOMAIN`，然后通过 `openai4s share enable` 或会话菜单启用一次分享。在配置中继之前，启用请求会被拒绝，且不会保存任何内容。
- `openai4s share create|update|list|revoke|status|import` 用于管理分享；快照保存在 `<data dir>/shares/` 下，设置的过期时间到达后分享会自动撤销。

链接本身就是凭据。中继以明文处理内容。分享是当前分支的对话、Notebook、Artifact 文件与软件包列表的快照；它绝不包含已保存的 memory、权限或 capability 状态、API key 或活动内核，残留的 secret 会使发布以失败关闭。导入的分享以隔离、只读状态打开，直到接收方执行全新重启。中继只提供快照，不能用来访问工作台。见产品仓库的[Web 分享指南](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/webshare.md)。

## OpenMHS 实验室

模拟仪器实验室是可选的。使用 `--recursive` 克隆的源码检出会自动找到固定版本的 `third_party/OpenMHS` 子模块。PyPI 与桌面安装不捆绑 OpenMHS：`openai4s lab setup` 会把同一个固定提交拉取到 `<data dir>/openmhs`（需要 Git 并能访问 GitHub），也可以用 `OPENAI4S_OPENMHS` 指向已有的检出。

`openai4s lab add <id>` 在假后端或模拟器上安装一个市场设备；`lab up`、`down`、`status` 与 `reset` 分别用于启动、停止、查看以及擦除实验室的证据，实验室的运行时状态位于 `<data dir>/mhs-lab/`。安装、启动、停止和急停都是人工操作；agent 的命令遵循常规的 host 权限策略。在假后端或模拟器上通过不等于硬件认证，驱动真实硬件仍是实验室之外由运维人员明确作出的决定。见产品仓库的[OpenMHS 指南](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/openmhs.md)。

## 升级

使用发行目录，避免代码回滚依赖一个可变 checkout：

1. 记录当前源码修订版与运行时版本。
2. 停止接收新工作，并干净地停止守护进程（`openai4s stop`，再用 `openai4s status` 确认）。
3. 按[数据管理](data-management.md)中的说明，制作一份服务已停止状态下的完整数据目录备份，包括任何 `openai4s.db-wal` 或 `openai4s.db-journal` 文件。如果数据目录是符号链接，请用 `cp -aH`：`cp -a` 只会复制链接本身。对于容器，先停止容器或把 Deployment 缩容到零，再备份卷。
4. 准备新的发行目录及其独立虚拟环境。仍运行在 Python 3.10 上的 PyPI 或源码安装，需要用 Python 3.11 或更新版本新建环境。
5. 运行离线测试；适用时运行发行制品检查；准备科学包与内核环境，并运行沙箱自检。
6. 将 `current` 符号链接切换至新发行版，并启动守护进程。
7. 验证 `/health`、适用的 Python/R 启动、沙箱状态、一个已有会话与 Artifact、一个新的纯工具轮次，以及一个科学 Cell。

新进程打开数据库时，Store 会应用 schema migration。即使没有用户会话正在运行，也应把首次打开视为一次数据变更操作。当前 schema 版本为 54；1.0.3 和 1.0.4 使用 52。迁移不会在 `PRAGMA integrity_check` 失败的数据库上运行，开始前会先复制数据库（从 schema 52 升级时复制为 `openai4s.db.v52.bak`），失败时回滚，使数据库保持原版本。从 1.0.3 起，成功的升级会把这份副本作为 `openai4s.db.pre-upgrade.bak` 保留在数据库旁边，并替换先前的副本；从 schema 32 或更早版本升级时不保留副本。这份副本只包含数据库，不包含数据目录的其余部分，因此不能替代完整目录备份。各发行版迁移的内容见产品仓库的[升级说明](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/docs/upgrading.md)。

升级会保留会话的消息、文件和 Cell，但不保留变量：只有当前的 OpenAI4S 版本与 Cell 运行时的版本相同，变量才会恢复。需要这些变量时，请重新运行相应的 Cell。

1.0.5 修复了两处安全问题，两份公告都在产品仓库的[安全公告页](https://github.com/PKU-YuanGroup/OpenAI4S/security/advisories)上。升级到 1.0.5 时还需要注意以下几点：

- **团队服务器。** 多人共用的服务器请升级：在 1.0.4 及更早的发行版中，已登录的成员可以把文件写进不属于自己的会话和项目，以及服务器数据目录中的其他位置。升级不会清除此前写进去的内容。相关公告说明了管理员该检查什么。
- **他人提供的计算 provider。** 在 1.0.4 及更早的发行版中，沙箱 provider（`byoc:*`）的 helper 与守护进程共用一个文件夹，守护进程会直接信任 helper 在其中留下的内容。他人提供的 provider，或它使用的某个包，可以在其中留下一个链接，守护进程随后就会读取或写入该链接指向的文件。如果安装过这样的 provider，请升级。OpenAI4S 自带的 provider 不会在那里留下链接。
- **权限规则。** 在 1.0.4 及更早的发行版中，打开会话的另一个分支，会把该会话自己的权限规则换成那个分支最后一个检查点中保存的规则。升级不会纠正它们。请打开每个切换过分支的会话，在“设置 → 权限”的“本对话”一栏核对一遍。
- **脚本。** `host.collect([])` 会立即返回空结果。沙箱 provider（`byoc:*`）的作业在自己的目录 `/work/<job_id>` 中启动，因此必须使用相对路径；超时的作业记录为 `timed_out`，而不是 `failed`。会话、分支或项目可能仍有远程作业在运行时，删除它会返回 `409 remote_jobs_running`，除非请求带有 `?leave_remote_jobs=1`。

`openai4s update --check` 报告是否存在更新的发行版，`--apply` 会在 git 检出或通过 pip 安装的 wheel 上安装它；它从不重启守护进程。由 supervisor 管理、使用发行目录的部署应继续沿用上面的流程。

## 回滚

如果验证失败：

1. 趁新守护进程仍在运行，刷新沙箱 provider（`byoc:*`）未结束的作业，并取消仍在运行的作业。快照中没有在它之后提交的作业，而这些作业的沙箱会继续计费。
2. 停止新守护进程。
3. 单独保留它的数据目录以便诊断；升级之后创建的内容只存在于这份目录中。如果数据目录是符号链接，请保留链接，改为重命名它指向的目录。
4. 在同一真实路径上恢复完整的升级前数据快照；已保存的凭据和远程作业与该路径绑定。不要将较旧的 SQLite 文件与较新的 Artifact/CAS/workspace 目录混合。
5. 在任何程序打开恢复副本之前，将 `current` 切回匹配的上一代码发行版。
6. 在回环地址上启动，并重新执行恢复验证清单。

系统不提供通用 down-migration 契约。0.3.0 及之后的发行版遇到更新 schema 的数据库时，会在写入任何内容之前以 `future_schema` 拒绝；例如，1.0.4 会拒绝已由 1.0.5 迁移过的数据库。因此只切换代码、继续使用已经由更新版本迁移过的数据库会以失败关闭，不是回滚方案。
