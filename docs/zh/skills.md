---
title: Skills
description: OpenAI4S Skills 的发现、执行、所有权和版本管理。
outline: deep
status: current
audience: [contributors, operators, users]
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Skills——代码能力，而非 schema

> 已于 2026-12-29 对仓库 revision `b8ae8e966` 完成核验。Inventory 数量由
> `skills/` 下的内置目录生成，不构成兼容性承诺。

一个 Skill 是
[`skills/`](https://github.com/PKU-YuanGroup/OpenAI4S/tree/main/skills)
下的一个目录：

```
skills/example_stats/
    SKILL.md      以配方为中心的文档（代码示例，而非 JSON schema）
    kernel.py     可导入的 sidecar 模块（辅助函数）
```

Skill 通过**编写代码**来使用。Loader 以 *progressive disclosure* 向模型展示每个 `SKILL.md`：开始时只有一行摘要，需要时再用 `host.search_skills(query)` 获取全文。Kernel 的 bootstrap finder 把每个获准使用的 Skill package 绑定到它被发现时的确切目录，agent 随后可以运行例如 `from example_stats.kernel import summary`。Skill 的能力最终表现为**内核中的可调用 Python**，与核心范式一致，而不是另一套工具 schema。

Skill 默认开启。**Settings → Skills** 可以为所有会话打开或关闭某个内置或 personal Skill；切换分支或回退到 checkpoint 之后，会话仍然遵循这个开关。

## 内置 Skills（618）

目录分为两个维护层级：57 个精选 OpenAI4S Skill，以及以只读方式固定导入的全部 561 个 MIT 许可 [GPTomics/bioSkills](https://github.com/PKU-YuanGroup/OpenAI4S/tree/main/skills/bioskills) 配方。每个导入的配方都可以单独搜索和加载，但 system prompt 只用一行汇总来代表整个 collection，而不是列出 561 条描述。

**Collection** 是 `skills/` 下任何包含 `COLLECTION.json` 的目录（其中有 `id`，以及希望出现在 system prompt 中的 `prompt_line`，`{count}` 为调用方可见的成员数），其成员 Skill 位于下一层目录。Loader 只依据这个标记文件发现 collection。`list_skills` 返回精选 Skill 的名称，外加每个 collection 一条记录（传入 `collection=<id>` 并按返回的 `next_offset` 继续，即可逐页列出某个 collection），Web 目录把一个 collection 显示为一行折叠条目。Collection 的来源 commit、许可证、清单和逐文件哈希保存在它自己的边界目录中；导入它不会安装任何科学计算包，也不意味着每个可选工具在本地都已就绪。

### 精选 OpenAI4S Skills（57）

| 分类 | Skills |
|---|---|
| **实证数据准备** | `panel-data-preprocessing` |
| **信息系统研究** | `is-research-design` · `is-survey-measurement` · `is-qualitative-analysis` |
| **实证因果分析** | `did-analysis` |
| **结构预测**（GPU） | `alphafold2` · `openfold3` · `boltz` · `chai1` · `esmfold2` |
| **序列 / 组学 / 对接**（GPU） | `fair-esm2` · `evo2` · `borzoi` · `scgpt` · `scvi-tools` · `diffdock` |
| **单细胞分析**（CPU） | `single-cell-rna-analysis` |
| **蛋白质设计**（GPU） | `rfdiffusion` · `proteinmpnn` · `ligandmpnn` · `solublempnn` · `protein-design-mcp` |
| **化学 / 材料**（GPU） | `catalyst_sar_screening` · `sem-particle-analysis` |
| **分子模拟** | `molecular-dynamics` |
| **反应化学** | `reaction-atom-mapping` · `reaction-condition-recommendation` · `reaction-forward-prediction` · `reaction-yield-estimation` · `single-step-retrosynthesis` |
| **科研工作流** | `literature-review` · `pdf-explore` · `paper-narrative` · `figure-composer` · `figure-style` · `indication-dossier` · `evidence-walkthrough` · `retrosynthesis_planning` · `mineral_spectra_analysis` · `xrd-phase-identification` · `trpl-decay-analysis` · `raman-phase-identification` · `admet_genetic` · `protein-mutation-enhancement` · `target_druggability_screening` |
| **机器学习方法 / 基准** | `plan-ml-experiment` · `audit-dataset` · `evaluate-model` · `bioprobench` · `text-features` |
| **平台** | `remote-compute-modal` · `remote-compute-nvidia` · `remote-compute-ssh` · `skill-authoring` · `using-model-endpoint` · `volcengine-datapro` |

`example_stats` 是参考示例 Skill（纯标准库 descriptive-statistics helper）。

`xrd-phase-identification` 和 `raman-phase-identification` 依据你提供的参考库，分别识别实测粉末 X 射线衍射图谱和拉曼光谱中的晶相；拉曼 Skill 还会判断存在一个、两个还是三个物相。`trpl-decay-analysis` 分析时间分辨光致发光（TCSPC）衰减，`sem-particle-analysis` 统计 SEM 图像中颗粒的数量和尺寸。

会话的 Python kernel 会在首次加载 `matplotlib.pyplot` 时应用 `figure-style` 的默认设置，无需加载该 Skill。`matplotlibrc` 或代码中的设置优先。

### 实验性语义判断

**Prototype。** 一个默认关闭的语义判断层在 Settings 中启用并确认披露说明后，可以把 Skill 文本、论文段落或选中的数据行发送到外部服务（TypeSafe Jev，`api.typesafe.ai`）。启用后，`search_skills` 可以追加语义推荐，`literature-review` 增加段落筛查和论断核对，`text-features` Skill 则把选中行的文本转换为特征列。某项能力关闭时，其 helper 返回 `status: "disabled"` 且不发送任何内容；`OPENAI4S_EXPERIMENTAL_JUDGMENT=0` 会关闭整个判断层。

## 编写 Skill

1. 创建 `skills/<name>/SKILL.md`：先写简短 YAML frontmatter（`name`、`description`，以及可选的 `title`、`origin`、`category`、`requirements: [gpu]`），正文提供**可运行代码示例**。`title` 是 Settings → Skills 页面显示的名称；没有它时，页面根据 id 生成名称，id 仍是唯一的键。
2. 可选地添加包含可导入辅助函数的 `kernel.py`。Skill 目录以 namespace package 方式加载，因此不会执行 `__init__.py`；sidecar 的初始化代码应放在 `kernel.py` 中，其精确 bytes 会被哈希并捕获。
3. 对内置 Skill，为目录添加双语 `README.md` + `README_zh.md`（由 `scripts/check_directory_readmes.py` 强制），并运行 `python scripts/render_skill_install_sections.py` 写入 Install 一节；否则 `tests/test_skills_installer_contract.py` 会失败。
4. Loader 会在下次运行时发现它，并向 agent 显示一行摘要。内置 Skill（`origin: openai4s`）只读；你创建或导入的 Skill 可在 UI 的 **Settings → Skills** 中编辑。名称以点开头的目录不是 Skill：保存和删除操作会用这类名称暂存副本。

GPU/模型 Skill（`requirements: [gpu]`）描述如何通过 [`host.compute`](compute.md) 请求兼容的远程 provider。配方能否运行，仍取决于所选 provider、它的实现状态及其暴露的环境。没有该要求的 Skill 通常在所选持久 kernel environment 中运行。

### 商业用途限制

如果某个 Skill 的模型权重或数据只允许非商业使用，它会在 frontmatter 中声明：

```yaml
commercial_use: restricted
commercial_use_note: The model weights are released for non-commercial research only.
```

`no` 和 `non-commercial` 的限制效果相同。加载这样的 Skill 时总会附带 `license_notice`。当 Settings → Licensing 把预期用途记录为商业用途时，该 Skill 不会被加载，其任何文件都不会被读出，在它被拒绝期间启动的 kernel 也无法导入它的 sidecar，直到有人在该页面确认自己持有允许这种用途的许可证。确认记录的是 Skill 名称及其 `SKILL.md` 的 SHA-256，因此文档一旦改变就必须重新确认。目前没有内置 Skill 声明此限制。后台 kernel 和 Jupyter bridge 启动的 kernel 不运行 Skill bootstrap，因此没有许可证门槛；在沙箱允许的范围内，Cell 仍然可以从磁盘读取该 Skill 的文件，被拒绝的是加载和导入。

### 网络清单

Skill 在 frontmatter 中声明自己的网络需求（`capabilities.network.mode`：`none`、带 `domains` 列表的 `host_only`，或 `raw_required`）。这一声明是需求而非授权：它从不扩大出网 allowlist。`host_only` 列表只限制该 Skill 自身 helper 代码（其 `kernel.py`）经由 Host 发出的请求；原生工具、agent 自己的 Cell 代码及其 `host.bash` 仍遵循会话的常规网络策略。加载 `host_only` Skill 仍要求 kernel 的沙箱阻断原始网络，使 helper 无法绕过 Host。本版本拒绝 `raw_required` Skill。因网络清单而被拒绝加载的 Skill 仍会出现在 `search_skills` 的结果中，但不带配方和 import 行，该条结果会说明原因。网络分层见[安全架构](security.md)。

## 加载指引、读取参考文件、导入 sidecar

这三种操作在步骤卡片里看起来相似，机制上却互不相关：

| | 作用 | 方式 | 结果所在 |
|---|---|---|---|
| **加载 SKILL.md** | 把整份配方拉入模型上下文 | `load_skill`（原生）/ `host.load_skill(...)` | 模型上下文 |
| **读取参考文件** | 返回 Skill 目录中某一个文件的内容 | `read_skill_file`（原生）/ `host.skills.read(name, path)` | 模型上下文 |
| **导入 sidecar** | 让 `kernel.py` 中的函数可调用 | 在 Python Cell 中 `import <name>.kernel` | kernel 进程，经过导入门槛 |

`read_skill_file` 与 `host.skills.read` 使用同一个 Host method，因此 Skill allowlist、capability 状态以及 loader 的包含检查（拒绝任何解析到 Skill 目录之外的路径，包括 symlink）都同样适用。agent 无权看到的 Skill 会被报告为不存在：对于只限使用部分 Skill 的子 agent，每个带 Skill 名称的调用都会对名单之外的 Skill 回答 `no such skill`，包括下文的版本工具。输出上限为 50,000 个字符，并带有明确的截断标记，与 `load_skill` 一致。只有导入 sidecar 需要运行中的 kernel，也只有它会因会话中途编辑 `kernel.py` 而失效。

## 可写 Skill 的版本与回滚

内置 `openai4s` Skill 始终权威且只读。可写 Skill 有两个明确的分发作用域：

- `personal` 位于 `<data_dir>/user-skills`；除非 capability policy 禁用，否则每个 project 都可用；
- `project` 位于按 project identity 隔离的 overlay 中，只会被绑定相同 `project_id` 的 `SkillLoader` 发现。Project Skill 会覆盖同名 personal Skill，但两者都不能遮蔽内置 Skill。

`SkillVersionService` 是安装、升级、发布、列出历史和回滚这些 package 的窄 stdlib API。每次操作都会捕获 `SKILL.md`、`kernel.py` 的精确 bytes 及受限的 resource file。SQLite 保存不可变、按 SHA-256 寻址的 blob、不可变 canonical manifest 和追加式 installation event。Active version 以 compare-and-swap 语义修改；runtime directory 在替换前先 staged 并验证，pointer 更新失败时恢复原目录。回滚或删除后，较新的版本仍被保留。

```python
from openai4s.skills_loader import SkillVersionService

versions = SkillVersionService()
installed = versions.install(
    "assay-qc",
    {
        "SKILL.md": "---\nname: assay-qc\norigin: personal\n---\nQC recipe\n",
        "kernel.py": "def accepted(x): return x >= 0.9\n",
    },
)
history = versions.history("assay-qc")
versions.rollback("assay-qc", installed["version_id"])
```

对于 project-local 内容，向同一组 method 传递 `scope="project", project_id="..."`，并用相同 `project_id` 构造 runtime loader。Package ingestion 会拒绝 traversal path、symlink、超大 file/package、非法 UTF-8 文档、trusted-origin 声明，以及（在 install/publish 时）无法通过 compile gate 的 `kernel.py`。Draft editor 可以把损坏的 sidecar 保留为 versioned draft，但在它成功编译前，publish 始终 fail closed。

相同生命周期也通过三个命名 JSON control-tool class 暴露：`skill_status`、`skill_history` 和 `rollback_skill_version`。Status/history 只读；rollback 声明 runtime mutation，需要审批，由 `HostDispatcher` 审计，并且只能访问 `personal` 或 dispatcher 当前 `project` scope。Python Cell 暴露对应的 `host.skills.status(...)`、`host.skills.history(...)` 和 `host.skills.rollback(...)` method。

默认情况下，模型发起的每一次 `host.skills.edit(...)` 都需要人工审批，包括对 `SKILL.md` 的编辑（其中的指令会进入之后的 prompt）和对 `kernel.py` 的编辑（compile gate 只能证明 sidecar 能被解析）。在 team 模式下，所有由 Host 发起的 Skill 变更还额外需要管理员身份；项目成员资格授权的是下面这些经过认证的人工 route，而不是成员的模型。

Settings → Skills 使用窄 HTTP route。Personal history/rollback 位于 `/api/v1/skills/<name>/versions` 和 `/api/v1/skills/<name>/rollback`；project-local 状态使用 `/api/v1/projects/<project_id>/skills/<name>/versions` 和 `.../rollback`。Project ID 由 path 限定，并在 Store 中校验；内置 Skill 永远不暴露 rollback action。

## 从 GitHub 导入 Skill

Settings → Skills → **Import from GitHub**（从 GitHub 导入）接受 `owner/repo[@ref][/path]`。Daemon 通过受保护的下载路径获取仓库归档（网络开关、出网 allowlist，并在每次重定向时做 SSRF 检查；上限 32 MiB），并在写入任何内容之前在内存中读取它：绝对路径、`..` 段、盘符或 NUL 会使整个归档被拒绝，link 成员会使读取中止，成员数量和文件大小也有上限。每个包含 `SKILL.md` 的目录都会被列出供选择，选中的 Skill 通过版本库安装为 personal Skill，并在 frontmatter 中记录 `imported_from: github:owner/repo@<commit>/<dir>`。导入过程中只对 `kernel.py` 做编译检查，从不导入或运行它。内置 Skill 的名称或目录优先，因此发生冲突的导入会被拒绝。对应 route 为 `POST /api/v1/skills/import/github/scan` 和 `.../install`，在 team 模式下仅限管理员使用。

## 在其他环境中安装 Skill 库（`npx`）

Skill 是配方，而不是 OpenAI4S 的 API 对象，因此这套库对任何读取 Markdown 指令的 agent 都有用。`tools/skills-installer/` 是一个零依赖的 Node CLI，以 `@pku-yuangroup/openai4s-skills` 发布，也可以直接从 GitHub 运行。GitHub 形式跟随仓库默认分支；已发布的 npm 版本可能带着较旧的目录。

```bash
npx github:PKU-YuanGroup/OpenAI4S list
npx github:PKU-YuanGroup/OpenAI4S install --all                  # 57 个精选 Skill
npx github:PKU-YuanGroup/OpenAI4S install --collection bioskills # 561 个固定配方
npx github:PKU-YuanGroup/OpenAI4S install alphafold2 --target claude
npx github:PKU-YuanGroup/OpenAI4S uninstall --all
```

`--target claude` 写入 `~/.claude/skills`，`--target claude-project` 写入 `./.claude/skills`，`--target openai4s` 写入 `<data_dir>/user-skills`（遵循 `OPENAI4S_DATA_DIR`），`--dir <path>` 写入其他任意位置。未指定 target 时，若 `~/.claude` 存在则选择 `claude`，否则选择 `openai4s`，并在写入前打印解析后的绝对路径；`--dry-run` 只输出这一计划。安装器记录每个文件的 SHA-256，拒绝覆盖文件已不再匹配的 Skill，从不删除不是它写入的文件，并拒绝会逃出目标目录的归档成员。

对 OpenAI4S 用户来说，这基本是多余的：从仓库构建的 wheel 已包含全部 618 个 Skill，并且内置 Skill 优先于 `<data_dir>/user-skills` 中的同名 Skill。
