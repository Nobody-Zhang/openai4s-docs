---
title: 发布验证
description: 源码、归档、wheel、桌面安装包与发布流程的验证门槛。
outline: deep
status: current
audience: [contributors, operators]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# 发布验证

> 已于 2026-12-29 对仓库 revision `b8ae8e966` 完成核验。

OpenAI4S 把可安装 artifact 视为独立于源码 checkout 的契约。源码树测试通过仍不够：wheel 必须包含 Web 工作台、R worker、compute template、内置 Skills 和 conda 环境规范，并且在未安装可选科学包时仍能导入。

## 本地门槛

构建前运行源码扫描。它检查 Git-tracked 和 non-ignored 文件，不在输出中暴露匹配到的值，并为解包后的 source archive 提供确定性的文件系统 fallback。打 tag 之前先检查即将创建的 tag：其版本必须与 `pyproject.toml` 和 `openai4s.__version__` 完全一致。

```bash
python scripts/source_secret_scan.py
python scripts/verify_release_tag.py vX.Y.Z   # 即将创建的 tag
uv build --no-sources --out-dir dist --clear
python scripts/verify_release_artifacts.py dist
```

随后在全新环境中安装 wheel，不解析或下载 runtime dependency。从 checkout 外运行 smoke script，防止 editable/source import 造成假阳性。

```bash
python -m venv /tmp/openai4s-release-venv
/tmp/openai4s-release-venv/bin/python -m pip install \
  --no-index --no-deps dist/openai4s-*.whl
(cd /tmp && env -u PYTHONPATH \
  /tmp/openai4s-release-venv/bin/python \
  "$OLDPWD/scripts/release_import_smoke.py")
```

Build backend 由 `pyproject.toml` 声明，在全新机器上可能需要由 `uv` bootstrap。Artifact verification、wheel 安装及 import/CLI smoke 均不使用 package index 或应用凭据。

数据库 schema 高于本程序所支持的版本时，程序会在应用初始化写入任何内容之前拒绝打开。CLI 先做一次只读的 SQLite 预检，前台与后台启动都会报告 `future_schema`，并给出实际版本与支持版本（1.0.5 支持 schema 54）。这一保护从 0.3.0 起才存在：它无法保护降级到更早的版本，也从不降级数据库或改写其版本号。升级成功后会保留一份旧数据库副本 `openai4s.db.pre-upgrade.bak`，下一次升级成功时替换它。该副本不是经过校验的快照，也不包含工作区文件、外部凭据或远程任务状态，因此升级前应备份整个数据目录（见[数据、备份与恢复](operations/data-management.md)）。

## 桌面安装包与容器镜像

桌面安装包是 wheel 检查看不到的独立契约。它们不安装 wheel：每个安装包都内嵌一个可重定位的独立 CPython，预装 `scripts/bundled_packages.txt` 中的科学计算栈，并附带源码树。构建脚本安装这份清单，验证脚本断言每个 import 都从安装包内部解析，因此安装集合与检查集合不会漂移。

### macOS 镜像

```bash
bash scripts/build_macos_dmg.sh                                  # Apple Silicon
python3 scripts/verify_macos_bundle.py dist/OpenAI4S-*.dmg
```

验证脚本以只读方式挂载镜像，遇到以下任一情况即 fail closed：runtime 无法重定位、科学计算栈只装了一半、缺少 Web UI 或 R worker、签名失效，或者 `.env` 文件被打进安装包。该镜像不能交叉构建，Intel Mac 通过 PyPI 安装。镜像只包含 Python。R kernel 需要一个 conda 环境，由随附的 `openai4s setup` 命令构建；在此之前，R 通道会报告其解释器不可用，而不是退回到 Python。

签名以每个镜像一个状态记录，依据证据计算，而不是依据配置：

| 状态 | 含义 | 可发布 |
|---|---|---|
| `verified` | Developer ID 签名且已完成公证 | 是 |
| `not_notarized` | Developer ID 签名，但未确认公证 | 否 |
| `preview` | ad-hoc 签名 | 否 |
| `not_configured` | 没有签名证据，或证据无法读取 | 否 |

`build_macos_dmg.sh` 在配置了可用的 Developer ID 身份时使用它，否则使用 ad-hoc 签名。它从不向 Apple 提交镜像；`scripts/notarize_macos_dmg.sh` 是单独的公证与 staple 步骤。迄今发布的 DMG 都是 ad-hoc 签名，且是在发布工作流之外附加到 release 上的，因此 macOS 首次启动时需要选择 *Open Anyway*（仍要打开），release 证据归档也不覆盖它们。

### Linux 安装包

```bash
bash scripts/build_linux_bundle.sh                               # native
python3 scripts/verify_linux_bundle.py \
  --source-sha "$(git rev-parse HEAD)" \
  --smoke-report /tmp/runtime-smoke.json \
  dist/OpenAI4S-*-linux-x86_64.tar.gz
```

Linux 安装包可以交叉构建，因为其中没有需要编译的内容；但外部主机无法执行它，所以验证脚本会说明它达到的是静态检查还是实际执行的 import 探测。在匹配的主机上，它还会运行随附的 `install.sh` 和 `uninstall.sh`。

发布流程随后针对即将发布的那个 tarball 运行 [`scripts/installed_runtime_smoke.py`](https://github.com/PKU-YuanGroup/OpenAI4S/blob/main/scripts/installed_runtime_smoke.py)。该 smoke 把 tarball 解包到名称含空格的目录中，在隔离的数据目录和随机 loopback 端口上启动安装包自带的 daemon，并从环境中移除模型密钥和 `OPENAI4S_LLM_*` 设置。检查项为 `serve`、`auth`（带访问令牌返回 2xx，不带则返回 401）、`kernel_origin`、`state_shared`、`artifact_capture`、`figure`、`exact_version`、`restart_readback`、`browser_open` 和 `clean_exit`。发布构建 receipt 必须把每一项都记录为 `passed`；跳过、`not_run` 或超时都会被拒绝。安装后的 wheel 运行同一场景，其中 `figure` 标记为不适用，因为 wheel 不带科学计算 extras。一个 nightly CI job 运行安装包 smoke，使打包回归在发布日之前暴露。

全新安装场景之后是升级场景。它从一个固定的较早发行版（基线）开始，其 Linux 安装包在 `release.yml` 中按名称、版本和 SHA-256 固定；当前固定的是 1.0.2，它写入 schema 45。基线安装包写入一个项目、一个会话、若干 Cell 和一个 CSV 的两个版本；候选版本接管同一数据目录并完成迁移，必须逐字节读回每条记录，重启后也要读回。最后恢复迁移前拍下的副本，并要求基线安装包能读取它。1.0.1 之后版本的 Linux 安装包 receipt 必须带有这一升级读回结果，且十四项检查全部通过。基线不一定是候选版本的前一个发行版，工作流中也没有任何步骤读回前一个发行版写入的数据。该场景只覆盖 Linux x86_64 安装包；wheel、容器镜像、Windows 安装包和 macOS 镜像各有各的证据。

### Windows 安装包

```bash
bash scripts/build_windows_zip.sh
python3 scripts/verify_windows_zip.py dist/OpenAI4S-*-windows-x86_64.zip
```

这不是原生 Windows 构建：kernel 启动路径会拒绝 `win32`。该 ZIP 是包着同一个 Linux tarball 的 Windows 启动器，首次运行时把它安装进 WSL2；发布 job 复用带 receipt 的 Linux artifact，而不是重新构建。启动器优先使用 Ubuntu 24.04，拒绝 WSL1，要求 bubblewrap 0.8.0 或更新版本，以 `OPENAI4S_KERNEL_SANDBOX=enforce` 启动 daemon，并打开 `openai4s url` 给出的地址。验证脚本遇到任何随附的 `.exe`、`.dll` 或 `.pyd`，或在 Windows 一侧启动 Python 的启动器，都会失败。一个 `windows-latest` CI job 会解析打包后的 PowerShell 启动器，并在没有 WSL 的 runner 上断言它会拒绝运行并给出 `wsl --install` 指引。

### 容器镜像

镜像由仓库中的 `Dockerfile` 基于 Python 3.14 构建，`scripts/container_smoke.sh` 检查它能构建并提供服务。构建镜像的 CI job 不能替代离线测试矩阵；该矩阵运行 Python 3.11、3.12、3.13 和 3.14。

## 强制契约

`.github/workflows/ci.yml` 中的 release job 在 Pull Request、推送到 `main`/`next`、nightly schedule 和 manual dispatch 时运行，并强制检查：

- release source 中没有 credential-shaped token 或 private-key material；
- 恰好一个 wheel 和一个 sdist，archive path 安全；
- 两种 archive 中都没有 `.env`、VCS metadata、cache directory 或 bytecode；
- `Requires-Python >=3.11`、`py3-none-any` wheel 及 `openai4s` console entry point；
- 没有非 extra 的 `Requires-Dist` metadata（core 保持零依赖）；
- 包含 Web UI、R、compute、Skills、environment、provider SDK 与 worker runtime 资源；
- 通过 `pip --no-index --no-deps` 安装、代表性架构 import、installed-resource 检查和隔离的 `python -m openai4s --help`，先在 CI 默认解释器上运行，再在最低支持版本 CPython 3.11 上运行一次；
- 真实的 Linux bubblewrap Python 与 R kernel 在 team 读隔离下运行，使用私有 PID namespace，验证中断送达以及中断后在同一 kernel generation 中继续执行。

Linux 中断 job 有意允许 worker 使用原始网络，因此它只证明私有 PID 下的中断与持久化契约。完整的 Linux 文件系统与出网边界作为独立的 CI job 运行；该 job 还会在真实的 bubblewrap 边界内，通过远程计算 helper 运行沙箱 provider 的作业。常规 CI browser smoke 和 nightly macOS Seatbelt smoke 也保持独立，因为它们验证的是 runtime、浏览器与操作系统边界，而非 archive 完整性。

## 受信发布

发布流程隔离在 `.github/workflows/release.yml` 中，只由 maintainer 手动触发；没有任何 release 事件会触发它。Maintainer 先创建 annotated tag 及其对应的非 prerelease **draft** release，再从 `main` 带着该 tag 触发工作流。`publish=true` 的运行从 tag 指向的不可变 commit 构建，把离线门槛重新跑一遍并写入 quality receipt，构建并验证每个资产，把资产暂存到 draft 上，把 wheel 和 sdist 发布到 PyPI，最后才把 GitHub Release 设为公开。`publish=false` 的运行是演练，不改动 draft，也不改动任何发布渠道。PyPI 发布使用受保护环境中的 OIDC trusted publishing；PyPI job 是唯一获得 `id-token: write` 的 job，不接受长期有效的 PyPI token。不要手动公开 GitHub Release：已经公开的 release 无法再暂存资产。

在批准 PyPI 部署之前，maintainer 把同一次运行产出的 Windows ZIP 安装到一个一次性的 WSL2 发行版上，按固定清单逐项检查（摘要、启动、浏览器登录、离线 Python 示例、重启与重新启动后的读回、R 报告不可用、沙箱已强制、状态与停止），并用 `python scripts/release_receipts.py verify-windows-host` 验证生成的主机记录。该检查不覆盖 R，也只覆盖一台 x86_64 主机，不包括 Windows on ARM 或 Windows 10/11 的完整矩阵。

每次运行（包括中途停止的运行）都会在分发文件旁边封存 `openai4s-<version>-evidence.zip`：

```bash
uv run openai4s verify-package dist/openai4s-X.Y.Z-evidence.zip
```

验证器确认内部一致性：清单中的每个文件都与记录的哈希一致，存在却未列入清单的文件即视为问题。它不能确认是谁生成了这份证据，其中的 provenance 声明未签名，并且如实注明。公开的 GitHub 布局包括 Linux 与 Windows 安装包、证据归档和 `SHA256SUMS`（只有经过公证的 DMG 才会加入）；wheel 和 sdist 由 PyPI 分发，容器由 GHCR 分发。工作流的 `macos_asset` 输入默认为 `omit`，发布模式会拒绝任何不同时具备 Developer ID 签名和公证的 DMG。

## 有意保留的外部门槛

Pull Request CI 不发布软件包，不对原生可执行文件签名或公证，也不执行 live provider、GPU、SSH 和 laboratory validation。发布需要一个非 prerelease 的 draft release、maintainer 的 `publish=true` 触发，以及上文所述单独受保护的 OIDC 环境。其他操作需要明确的身份、网络服务、凭据或硬件，必须留在无 secret 的 Pull Request 执行之外。

发布前，maintainer 手动运行真实模型评测：

```bash
uv run pytest harness/live_eval -m live_llm -s
```

它通过一个隔离的 daemon 用真实模型跑十六个计分任务，需要真实的 API key，因此默认测试套件和 CI 都不运行它。由人把分数与上一版本的运行结果对比；这些分数本身不构成任何门槛。
