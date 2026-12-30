---
title: 配置
description: 模型、内核、网络、数据目录与 CLI 配置。
outline: deep
status: current
audience: [operators, contributors, users]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# 配置

> 已依据仓库修订版 `b8ae8e966` 于 2026-12-29 验证。Provider 的默认值只是便捷配置，并不保证服务可用。

配置从环境变量或仓库根目录下被 Git 忽略的 `.env` 中读取；`OPENAI4S_SKIP_DOTENV=1` 会完全跳过 `.env` 加载。非秘密设置通常有可用默认值；模型 API key 有意不提供默认值。Daemon 可以在没有 key 时启动，但在所选 provider 完成配置前，live provider call 会失败。**通常无需修改文件**——请在 UI 的 **Settings → Models**（或首次设置向导）中设置模型。若要通过环境变量配置，请将 `.env.example` 复制为 `.env`。

## 模型 Provider

一个 `OPENAI4S_LLM_PROVIDER`（默认 `ark`）用于选择 provider；每个 provider 都自带默认 `base_url` 和 `model`，因此通常只需设置密钥。统一规范化的 `host.llm` 背后支持四种 wire 格式：OpenAI 兼容的 `/chat/completions`、OpenAI `/responses`、Anthropic `/v1/messages` 和 Gemini `generateContent`。

| provider | UI 中的名称 | wire | 默认模型 | 视觉能力 |
|---|---|---|---|:---:|
| `ark` | Ark-compatible | openai | `doubao-seed-2.1-pro`（另有 11 个 Agent Plan 预设） | ✅ |
| `stepfun` | StepFun (Step Plan) | openai | `step-5-preview` | ✅（`step-3.5-flash*` 除外） |
| `chatgpt` | OpenAI-compatible | openai | `gpt-5` | ✅ |
| `openai_responses` | OpenAI Responses | responses | `gpt-5` | — |
| `claude` | Anthropic-compatible | anthropic | `claude-sonnet-4-5` | ✅ |
| `gemini` | Gemini-compatible | gemini | `gemini-2.5-flash` | ✅ |
| `ollama` | Ollama | openai | `gemma4:31b`（Ollama 云端） | ✅ |

`OPENAI4S_LLM_PROVIDER` 和 `openai4s init --provider` 接受的是 provider id。`chatgpt` 是 OpenAI 兼容 `/chat/completions` 协议的 id，因此其他 OpenAI 兼容端点也使用它，只需设置 base URL。

`ark` 默认指向火山引擎 Agent Plan 网关（`plan/v3`）：一个端点和一枚密钥即可使用该套餐的文本模型。模型目录列出其中 12 个：`doubao-seed-2.1-pro`、`doubao-seed-evolving`、`doubao-seed-2.1-lite`、`doubao-seed-2.0-mini`、`glm-5.3`、`glm-5.3-flash`、`kimi-k3.1-pro`、`kimi-k2.8-preview`、`deepseek-v4-{pro,flash}`、`deepseek-v4.1-flash` 和 `deepseek-v4.1-flash-economy`。网关对其他模型 id 返回 HTTP 404 `UnsupportedModel`；1.0.0 中的 `doubao-seed-2.0-{pro,code,lite}` 和 `minimax-*` 预设已不再列出。这些是目录预设，而不是已保存的配置：系统不会预先注册任何配置，需要为每个想切换的模型各保存一个。即使没有密钥，守护进程也会启动；在你完成设置前，UI 会显示 *“configure your API key”* 横幅。

`stepfun` 默认使用阶跃星辰 Step Plan 订阅通道（`https://api.stepfun.ai/step_plan/v1`），并读取 `STEP_API_KEY` 或 `STEPFUN_API_KEY` 作为 native 密钥变量。`ollama` 默认使用 Ollama 云端端点（`https://ollama.com/v1`）和 `OLLAMA_API_KEY`；使用本地 Ollama 服务时，把 base URL 设为 `http://127.0.0.1:11434/v1`，模型设为已安装的名称。对 `ark` 和 `stepfun`，Engine 从第一次调用起就把自己的 `run_cell` 与其他工具一并提供，因为这些模型往往调用工具而不是写围栏代码块；其他 provider 只有在连续两次宣布要运行 Cell 却没有发出时才会得到它。

`base_url` 和 `model` 按**特定 provider 的 OpenAI4S 变量 → 通用 OpenAI4S 变量 → provider 内置默认值**解析。`api_key` 依次检查特定 provider 的 OpenAI4S 变量和通用的 `OPENAI4S_LLM_API_KEY`，再尝试 provider 约定的 native 变量（例如 `ANTHROPIC_API_KEY`）；凭据没有默认值。**已保存的设置优先于以上所有来源：** Settings → Models 或 `openai4s init` 保存的 provider、模型、base URL 和密钥会先于任何环境变量被读取，因此模型一旦保存，修改 `.env` 不会改变它。`openai4s doctor` 会说明所报告的模型来自哪里，并指出被已保存值覆盖的环境变量。已保存配置中的 base URL 要么留空（使用 provider 的默认值），要么是绝对的 `http://` 或 `https://` URL，其他写法会被拒绝。`openai_responses` provider 使用无状态 Responses API wire，并在多轮对话间保留函数调用与 reasoning output items；当前适配器仅支持文本和工具。

部署可以在四种已发布 wire 之一上注册新的 provider，而无需修改对话路由；参见[后端扩展指南](backend-extension-guide.md)中的“添加 LLM 供应商或模型”一节。

## 内核环境（conda）

核心引擎仍只依赖标准库。**启动守护进程绝不会修改任何 Python 环境：** `serve` 只报告缺少哪些基础科学计算包（输出到 stderr，并通过 `GET /api/v1/kernel/packages` 以 `needs_provision` 阶段报告）。安装必须显式进行：运行 `openai4s setup`，或在 UI 的 Settings → Compute 中操作。运维人员应预先构建并验证这些环境。

更重的工具链放在 [`envs/`](https://github.com/PKU-YuanGroup/OpenAI4S/tree/main/envs) 下的 Conda 规格中。默认情况下，`openai4s setup` 在 `<data_dir>/environments` 下构建受管 generation，与 `openai4s env apply` 是同一事务：每个 generation 先验证再成为当前版本，上一版本保留以供 `openai4s env rollback` 使用，不会向你自己的 conda 安装写入任何内容，且受管环境在同名冲突时优先于 conda 环境。`--profile standard` 构建日常使用的 Python + R 组合；不指定 profile（或 `--profile full`）会构建全部四个默认环境。`--update` 即使规格未变也会构建新的 generation；`--in-place` 则改为在你的 conda 工具自己的 envs 目录中创建普通 conda 环境。`--dry-run` 预览，`--only <name>` 只构建一个环境。

- **`python`**（默认）——NumPy / pandas / SciPy / matplotlib / seaborn / Pillow / PDFium，以及 scanpy / anndata / Leiden / UMAP / scikit-learn / RDKit / fair-esm。
- **`struct`**——torch + fair-esm + biotite。
- **`phylo`**——MAFFT / IQ-TREE / FastTree / trimAl / BioPython / ete3。
- **`r`**——R 4.5 / tidyverse / data.table / ggplot2 / survival / survminer / lme4 / broom / R Markdown / knitr / jsonlite / Pandoc。

需显式选择的 `deep-learning` 环境（CPU 版 PyTorch 及相关包）只在被点名时构建，即 `openai4s setup --profile deep-learning`；默认构建和 `--profile full` 都不包含它。

当 standard 环境不完整时，修复仍是显式的受管事务。`plan` 只读；`apply` 构建新的 generation，并在移动 `current` 指针之前完成验证，因此构建失败时仍保留原先选中的 generation：

```bash
openai4s env plan python r --repair
openai4s env apply python r --repair
```

## 端口与数据

`OPENAI4S_HOST`（`127.0.0.1`）· `OPENAI4S_PORT`（`8760`）· `OPENAI4S_DATA_DIR`（`~/.openai4s`，包含 SQLite 数据库、Artifact、日志、pidfile 和访问令牌）。每个 CLI 命令也都接受 `--data-dir PATH`，它优先于 `OPENAI4S_DATA_DIR`；运行多个实例时，给每个实例各自的数据目录和端口。有关远程访问和 SSH 隧道，请参阅[安全架构](security.md)。

守护进程在任何绑定地址（包括回环）上都要求访问令牌。令牌保存在 `<data_dir>/access-token` 中，重启后仍然有效；`openai4s url` 会打印登录链接。当调用者无法读取该文件时，`OPENAI4S_TOKEN` 可以把令牌提供给 CLI 子命令。`OPENAI4S_REQUIRE_TOKEN` **已在 0.3.0 中移除**并被忽略：它不能再关闭这道门。

`OPENAI4S_SEED_DEMO`（`0`）——设为 `1` 可在启动时运行内置示例分析。未设置时，新启动的实例不运行任何 Cell，也不调用任何外部 API；工作台改为通过一个按钮提供该示例。

`OPENAI4S_NOTEBOOK_REPL`（未设置）——设为 `1` 可强制开启 Web UI 中的手动 Notebook 单元（在右侧面板运行任意内核代码）。未设置时，它跟随设置中的“手动 Notebook 单元”开关，该开关默认关闭；关闭期间 Notebook 是只读执行轨迹（参见[安全架构](security.md)）。

`OPENAI4S_TEAM_MODE`（未设置）——设为 `1` 后，需显式开启的多用户模式要求账户登录。账户通过 `openai4s user` 管理。团队模式并不使守护进程可以安全地对外暴露；请把它放在 TLS 反向代理或 SSH 隧道之后。

`OPENAI4S_EGRESS`（未设置时为 `ask`）——智能体网页工具以及经内核出口代理的 Cell HTTP(S) 所用的网络出口模式。默认的 `ask` 会在访问 Settings → Network 中已开启的白名单类别之外的主机之前弹出域名审批卡片，无人值守的运行会被拒绝；`allowlist` 严格应用域名白名单；`off` 不做任何检查。未设置该变量时，模式跟随网络设置页面；设置后，该开关会被锁定。

`TINYFISH_API_KEY`、`SPECSTREAM_API_KEY`、`OPENAI4S_TAVILY_API_KEY` 和 `YDC_API_KEY`（You.com）——备用网页搜索引擎的密钥。也可以在 Settings → Network 中保存它们，各引擎的开关和顺序同样在该页面设置。配置了 Agent Plan key 时，由 Doubao Search 先于这些引擎回答；如果配置了 Ollama 网页搜索，则它优先于以上所有引擎。TinyFish、SpecStream 和免密钥的 Parallel 默认关闭；TinyFish、SpecStream 和 Tavily 只有在有密钥时才能使用。

`OPENAI4S_KERNEL_SANDBOX`（`auto`）——`enforce` 在 Seatbelt 或 bubblewrap 无法证明边界时以关闭方式失败；`auto` 发出警告后在无沙箱状态下继续；`off` 关闭操作系统边界。取其他任何值时，所有内核都不会启动。团队模式下若无法建立边界，即使在 `auto` 下 Cell 也会被拒绝。当前设置下没有任何 Cell 能运行时，Diagnostics 页面会说明这一点。

## 可选 Jupyter 适配器

守护进程与 KernelSpec 工具仍保持零依赖。仅当外部 Jupyter 客户端需要启动独立 OpenAI4S Python/R worker 时，才安装可选 wire stack：

```bash
python -m pip install 'ipykernel>=7,<8'
openai4s jupyter describe
openai4s jupyter install
```

`openai4s jupyter export <directory>` 只写出规格而不安装；`install --prefix <prefix>` 的目标为 `<prefix>/share/jupyter/kernels`。有关独立命名空间和 Host RPC 限制，请参阅[可选 Jupyter 兼容性](jupyter.md)。

## CLI

每个子命令的详细说明见 `openai4s <command> --help`。

```bash
openai4s init      # guided first-run model configuration
openai4s doctor    # model, runtime, sandbox, disk, connectors; no daemon needed
openai4s serve     # daemon + web UI (foreground; --detached to background)
openai4s url       # print a sign-in link (single use, 3 minutes)
openai4s open      # open the running daemon in a browser, signed in
openai4s status    # is it up? (never prints the access token)
openai4s stop      # stop the daemon
openai4s service install|uninstall|status|print   # start at login, restart after a crash
openai4s run "…"   # one task in this terminal, no daemon
openai4s setup     # build the kernel environments (managed generations)
openai4s env plan|apply|list|rollback|recover     # environments as a transaction
openai4s jupyter describe|export|install          # optional KernelSpec bridge
openai4s logs      # the daemon's event log
openai4s diagnostics -o bundle.zip                # redacted support bundle
openai4s verify-package|inspect-package <file>    # exported session packages
openai4s benchmark # workflow benchmark against the real subsystems
openai4s update    # check for, or install, a new release
openai4s share …   # read-only session shares through a relay
openai4s relay …   # run the public share relay
openai4s cluster … # batch jobs through the daemon
openai4s user …    # team-mode accounts
openai4s lab …     # the simulated OpenMHS lab
```
