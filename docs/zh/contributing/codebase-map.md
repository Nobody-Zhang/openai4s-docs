---
title: 代码库地图
description: 面向 OpenAI4S 贡献者的职责归属与变更路由地图。
status: current
audience:
  - contributors
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# 代码库地图

OpenAI4S 有意分离面向 provider 的控制平面和科学运行时。变更应从真正持有该行为的模块开始；大型兼容性文件只负责组合与路由。

## 入口

| 入口 | 组合路径 | 运行时作用域 |
|---|---|---|
| `openai4s run "…"` | `cli/main.py` → `agent/loop.py` → `AgentEngine` | 单次进程内运行；Python/R worker 按需启动，并随本次运行关闭 |
| `openai4s serve` | `cli/main.py` → `server/__init__.py` → `server/gateway.py` | 长期运行的 Web 工作台，含持久会话运行时 |
| `python -m openai4s` | `__main__.py` → CLI | 与安装后的 console script 相同的命令 |
| 可选 Jupyter bridge | `adapters/jupyter/` → 既有 kernel manager | 独立 namespace；不接入 Web 会话 Host 或 Artifact |
| `openai4s share …` / `openai4s relay serve` | `cli/main.py` → 运行中 daemon 的分享 route（`server/share_*.py`）；relay 使用 `share/relay.py` | 通过出站隧道把只读会话快照发布到运维人员运行的 relay |
| `openai4s lab …` | `cli/main.py` → `mhs_lab/cli.py` | 可选的 OpenMHS 模拟实验室；需要 `third_party/OpenMHS` submodule 或 `openai4s lab setup` |
| `python -m openai4s.rl.serve <factory>` | `rl/serve.py` → `rl/rpc.py` → `rl/environment.py` | 供外部 RL trainer 使用的 JSONL 环境 worker；factory 属于运维配置 |
| 容器 | `Dockerfile`、`compose.yaml`、`deploy/` → `openai4s serve` | 同一个 daemon，运行在带一个 `/data` volume 的 linux/amd64 镜像中 |

`server/gateway.py` 是该包提供的唯一 HTTP 服务器；早期最小的 `server/daemon.py` 服务器已被移除。默认浏览器 UI 由 `frontend/` 构建到 `server/webui/dist/`；`server/webui/app.js` 是冻结的旧版 UI，只在 `OPENAI4S_WEBUI=legacy` 时提供。

## 职责地图

```mermaid
flowchart LR
    CLI["CLI 适配器"] --> E["agent/ · AgentEngine"]
    UI["frontend/ · 工作台 UI"] --> WEB
    WEB["server/ · Web 适配器"] --> E
    E --> LLM["llm/ · provider 线协议"]
    E --> CTRL["tools/ · 控制动作"]
    E --> EXEC["kernel/ + execution/"]
    CTRL --> HD["HostDispatcher 策略封装"]
    EXEC --> HD
    HD --> HS["host/ · 能力服务"]
    WEB --> STORE["store.py facade"]
    HD --> STORE
    STORE --> REPOS["storage/ · repositories"]
    EXEC --> SDK["sdk/ · 面向 worker 的 Host API"]
    EXEC --> SEC["security/ · 沙箱、出站代理"]
```

| 区域 | 持有的行为 | 主要模块 | 必需验证 |
|---|---|---|---|
| Provider 线协议 | 七个内置 provider 的能力注册表、线协议适配器、transport | `llm/`、`llm/providers/` | `test_llm_*` 测试集 |
| Agent 核心 | provider-neutral 状态机、动作优先级、终态语义 | `agent/engine.py`、`agent/actions.py`、`agent/finalize.py`、`agent/ports.py` | `tests/test_agent_engine.py`、`tests/test_actions.py`、structured-finalize 与 provider tool-call 测试 |
| 本地组合 | CLI 生命周期、本地 transcript、lazy kernels | `agent/loop.py`、`agent/runtime.py` | `tests/test_agent.py`、`tests/test_agent_runtime.py`、CLI 测试 |
| 控制工具 | Schema、副作用分类、校验、执行行为 | `tools/`、`tools/registry.py` | 工具 schema、native tool、权限和具体能力测试 |
| Host 策略 | 权限、审批、审计、注入警告、RPC 路由 | `host_dispatch.py`、`permissions.py` | Host 契约、权限、安全和审计测试 |
| Host 能力 | 文件、LLM、completion、Skills、MCP、委派、compute | `host/` | 聚焦的 `test_host_*` 测试集 |
| Worker API | 注入的 `host` facade 和 compute handle | `sdk/` | Host 契约与 SDK 测试 |
| Kernel 协议 | Worker 进程、单 reader 协议、R 通道、生命周期 | `kernel/` | `tests/test_kernel.py`、R、supervisor、sandbox 与 recovery 测试 |
| 执行所有权 | FIFO 准入、精确 owner/lease 取消、watchdog | `execution/`、`server/execution_coordinator.py` | coordinator 与 watchdog 测试 |
| 持久化 | 单一 SQLite owner、只能前进的 schema migration、repository 组合 | `store.py`、`storage/`、`storage/migrations.py` | Store 与 repository 测试 |
| Web 工作台 | REST/WS 组合、会话服务、Artifact 捕获 | `server/`、`server/webui/` | Gateway、会话服务、静态契约与浏览器冒烟测试 |
| 工作台 UI | 默认的 Preact/TypeScript 客户端，构建到 `server/webui/dist/` | `frontend/src/` | Vitest（含 `frontend/src/properties/` 中的属性测试）、类型检查、构建与浏览器测试 |
| 安全边界 | OS 沙箱适配器、出站策略与代理、secret broker、代码/注入/生物安全筛查器 | `security/`、`egress.py` | `tests/test_security.py`、沙箱、出站与 secret-broker 测试 |
| 平台集成 | 远程计算和沙箱化 worker runtime | `compute/`、`openai4s_compute_provider/`、平台 Skills | compute、capability probe、安全及显式启用的外部测试 |
| Skills | 内置配方、user/project overlay、sidecar bootstrap | `skills/`、`skills_loader/` | Skill discovery、产品表面、版本和 sidecar 测试 |
| 集群编排 | 工作负载与 allocation 控制平面、worker gateway、本地与 Slurm 后端 | `orchestration/` | `test_orchestration_*` 测试集，包括后端不透明性检查 |
| 会话分享 | 分享投影、只读 router、relay 与隧道 | `share/`、`server/share_*.py` | `test_share_*` 测试集 |
| RL 环境 | rollout 生命周期、trajectory recorder、导出、JSONL transport | `rl/`、`storage/rl.py`、`storage/rl_runs.py` | `test_rl_*` 测试集 |
| OpenMHS 实验室 | 实验室 supervisor、设备市场、Lab 面板数据 | `mhs_lab/`、`third_party/OpenMHS`（submodule） | `test_mhs_lab*` 测试集 |
| 运维 | 更新检查与安装、遥测、诊断、doctor、工作流基准 | `update/`、`telemetry/`、`diagnostics.py`、`doctor.py`、`benchmark/` 与 `workflows/` | `test_update_*`、`test_telemetry_*`、`test_diagnostics*`、`test_doctor.py`、`test_benchmark_*` |
| 实验性判断 | 默认关闭的语义判断层 | `judgment/`、`host/judgment.py` | `test_judgment_*` 测试集 |
| 容器部署 | 镜像、Compose、Kubernetes manifest | `Dockerfile`、`compose.yaml`、`deploy/` | `tests/test_container_deployment.py`、`scripts/container_smoke.sh` |
| 标准库参考手册 | 自动生成的参考手册（覆盖 `host` 库、原生工具、CLI 与环境变量）中由人编写的部分 | `docs/std/`、`scripts/build_std_book.py` | `tests/test_std_book.py` |

## 兼容性边界

以下文件是组合 facade，只做小范围手术式修改：

- `server/gateway.py`
- `host_dispatch.py`
- `store.py`
- `sdk/host.py`
- `kernel/worker.py`
- `kernel/manager.py`

它们承载路由、线协议形状、已保存数据库的兼容性和 legacy call site。新算法应放入聚焦的 service、repository 或 Tool class，再向 facade 添加最小的适配改动。`server/webui/app.js` 已冻结：新的工作台功能放进 `frontend/`。

## 新功能应该放在哪里

| 需求 | 所属扩展接缝 |
|---|---|
| 确定性编排或审批边界 | 命名的原生 `Tool` subclass |
| 科学分析或转换 | Python/R Code-as-Action，通常封装为 Skill |
| Python 可调用的审计服务 | 聚焦的 `host/` service 加 SDK facade method |
| 持久领域状态 | 通过 `Store` 组合的 `storage/` repository |
| Web 会话工作流 | 聚焦的 `server/` service 与 Gateway adapter route |
| 工作台 UI 功能 | `frontend/src/features/` 下的功能模块 |
| 新 provider 线协议 | `llm/` normalization 与 provider adapter |
| 远程执行后端 | Compute provider/worker-runtime 边界；不要藏进 engine |
| 集群调度后端 | `orchestration/` 下的后端子包；调度器词汇只留在其中 |

具体实现顺序见[后端扩展指南](../backend-extension-guide.md)。
