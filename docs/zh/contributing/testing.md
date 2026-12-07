---
title: 测试与验证
description: OpenAI4S 变更所需的测试层次和运行时检查。
status: current
audience:
  - contributors
  - operators
verified_commit: d12ab264e
last_verified: 2026-12-07
owner: OpenAI4S maintainers
---

# 测试与验证

默认测试套件是离线门槛：LLM 调用被 mock，用户数据被重定向到临时目录，外部资源、live network、live LLM provider、GPU、SSH、Docker、lab 硬件和真实浏览器这些显式启用的 marker 默认不运行。需要这些资源的测试必须带上对应 marker；`--strict-markers` 会拒绝未注册的 marker。

## 本地门槛

```bash
uv run python scripts/check_changes.py --dry-run   # 打印本次变更需要的门槛
uv run python scripts/check_changes.py             # 运行这些门槛
uv run pytest tests/test_kernel.py -k name         # 迭代时缩小范围
```

`scripts/check_changes.py` 根据变更触及的文件选择离线 CI 门槛，并且即使某个门槛失败也会继续运行其余选中的门槛。Pre-commit（格式、lint、strict mypy，以及每个目录必须具备的双语 README）和并行 pytest 套件总会运行。改动 server 时加入 route response-contract 与 response-schema 捕获；改动 agent、Host、orchestration 和 RL 时加入离线 `pr` harness tier；改动 `frontend/` 时加入前端测试和构建；改动打包输入时加入 wheel 构建与 artifact verification。在四个 worker 上，完整套件的运行时间超过十分钟。

CI 运行的内容多于这个脚本：在 Python 3.11、3.12、3.13 和 3.14 上运行离线套件，以及源码凭据扫描、真实浏览器 job、Linux 与 macOS 沙箱 smoke。用 stub 替换后端服务的测试要带 `@pytest.mark.stubbed_backend`，这样 response-shape 捕获就不会把 stub 的结构发布为该 route 的契约。本文档站点的改动在其自己的仓库中用 `npm run docs:check` 和 `npm run docs:build` 检查。

开发时运行聚焦测试，交付前再运行选中的门槛。

| 变更 | 最小聚焦门槛 |
|---|---|
| Agent 路由或 completion | `tests/test_agent_engine.py`、`tests/test_actions.py`、`tests/test_structured_finalize.py` |
| Kernel/Host 协议 | `tests/test_kernel.py`、相关 R/supervisor/sandbox 测试 |
| 权限/安全 | permission、Host contract、egress、sandbox 与 security 测试集 |
| Store/repository | 所属 repository 测试加 Store 兼容测试 |
| Gateway/会话行为 | Gateway、session service、coordinator 和 Web static-contract 测试，以及 route response 捕获 |
| Web 工作台 | `npm test --prefix frontend` 与 `npm run build --prefix frontend` |
| Artifacts/recovery | artifact manager/repository、checkpoint、recovery 与 branch 测试 |
| Skills | discovery、versions、product surface 与对应 Skill 测试 |
| 打包 | `tests/test_release_gates.py`、`tests/test_release_pipeline.py` 与 artifact verification |
| 文档 | VitePress build、内部链接、locale parity、Mermaid 和搜索冒烟测试 |

## 超出单元测试的运行时验证

测试只是 kernel、WebSocket、artifact 和浏览器行为的最低门槛。改动这些表面时：

1. 用 `./start.sh` 或 `openai4s serve` 启动真实工作台，把 `OPENAI4S_DATA_DIR` 指向一个临时目录并设置 `OPENAI4S_SKIP_DOTENV=1`，不要使用你真实的数据目录；
2. 尽可能运行无模型或 mock 场景；
3. 执行一个 Python Cell，相关时再执行一个 R Cell；
4. 检查 Notebook 事件、Artifact 捕获、取消和重连状态；
5. 对用户可见变更运行浏览器冒烟测试。

Route 或 service 存在并不等于功能完成：还要检查它在 UI 中的调用点。Jupyter adapter、远程计算、live LLM provider、SSH host、GPU 和真实浏览器都属于显式启用的环境。不得把它们加入默认离线门槛。

## 协议敏感型评审清单

- Kernel frame reader 是否仍由唯一组件持有？
- 每个原生工具声明是否仍得到一个规范结果？
- 取消是否只能命中精确 execution owner 和 kernel lease？
- 失败是否保留真实的 Action Ledger 和 execution attempt？
- 文件系统、SQLite、kernel 和 WebSocket 的提交点是否被分别描述，而非伪装成同一事务？
- Worker environment、日志、fixture 和生成文档中是否都没有 secret？
- 变更是否保持 Python core 零硬依赖？

Wheel、source archive 与桌面安装包检查见[发布验证](../release-validation.md)。
