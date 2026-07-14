# OpenAI4S 文档

此仓库维护发布在
[openai4s.org/docs/](https://openai4s.org/docs/) 的公开架构、贡献开发与部署运维文档。
运行时源码仍位于
[`PKU-YuanGroup/OpenAI4S`](https://github.com/PKU-YuanGroup/OpenAI4S)。

[English](README.md)

## 文档模型

- `docs/` 下的英文是 canonical source。
- 每一个公开页面都在 `docs/zh/` 下具有完整的简体中文镜像。
- 架构声明会记录其对照检查的 OpenAI4S 源码 commit 与核验日期。
- 内部路线图、特定机器访问资料、凭据和私有运维数据不得进入此公开仓库。

本站明确区分 **Contract**、**Implemented**、**Best-effort**、**Partial**、
**Prototype**、**Planned** 与 **Historical**，不会因为源码中出现了 class
或 route 就推断功能已经端到端完成。

## 本地工作流

```bash
npm ci
npm run docs:check
npm run docs:dev
```

生成生产构建：

```bash
npm run docs:build
```

VitePress 会把静态站点输出到 `docs/.vitepress/dist/`，配置的 base path 为
`/docs/`。

## 仓库结构

| 路径 | 职责 |
|---|---|
| `docs/` | 英文 canonical 页面与公开兼容入口 |
| `docs/zh/` | 完整的简体中文镜像 |
| `docs/.vitepress/` | 导航、本地化、Mermaid 渲染与主题 |
| `scripts/check_docs.py` | 中英结构、元数据、inventory 与公开内容检查 |
| `.github/workflows/docs.yml` | GitHub 上可复现的检查与生产构建 |

修改架构声明或添加页面前，请先阅读[文档治理](docs/zh/reference/documentation-policy.md)。
