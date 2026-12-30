---
title: Artifact 与来源追踪
description: Artifact 版本管理、工作区捕获顺序、不可变快照，以及特意采用尽力而为方式实现的 Python 来源追踪层。
status: current
audience:
  - contributors
  - operators
verified_commit: b8ae8e966
last_verified: 2026-12-29
owner: OpenAI4S maintainers
---

# Artifact 与来源追踪

OpenAI4S Artifact 是逻辑交付物，而不只是文件路径。一个 `artifact_id` 拥有一系列版本行；
`latest_version_id` 选出当前头。一个版本会记录文件名、内容类型、大小、校验和、实时路径、
可选的不可变 `snapshot_path`、生成该版本的 Cell、环境快照以及血缘边。

该实现提供了强身份标识和校验和，但工作区捕获与对象级来源追踪均采用尽力而为方式。缺少
Artifact 或血缘边，不能证明没有发生文件写入或依赖关系。

## 逻辑对象、实时文件与冻结字节

以下几种表示可以同时存在：

| 表示 | 用途 | 可变性 |
|---|---|---|
| `artifacts` 行 | 逻辑名称、所有权、优先级和当前头。 | 头和显示元数据会变化。 |
| `artifact_versions` 行 | 版本身份、校验和/大小、生成者和存储元数据。 | 内容身份不会被替换，但可以补填快照绑定；重命名会改写已存储的文件名，以及所有指向被移动文件的实时 `path`。 |
| 工作区 `path` | 代码和用户当前编辑的文件。 | 可变，并且可能在 OpenAI4S 之外被覆盖。 |
| `snapshot_path` | 受信任 Artifact 存储中某个版本的冻结字节。 | 视为不可变；恢复在使用前会验证根路径、大小和 SHA-256。 |

缺少 `snapshot_path` 的已记录版本不等同于不可变快照：其 `path` 仍可能指向可变工作区。
`protect_latest()` 会尝试在之后的 Cell 或原生文件工具将其覆盖之前，为这样的头补填快照。
这是一种修复辅助措施；当需要达到可恢复级别的不可变性时，它不能替代对 `snapshot_path`
的检查。

当前头属于已打开的分支。激活另一条分支时，每个头都会设置为该分支所拥有的版本，或设置为空。
如果文件到达时其所属分支没有打开，例如远程作业的结果，它会立即获得一个版本，并在打开该分支时
成为当前版本。

Artifact 恢复绝不会把 `latest_version_id` 回退到旧行，并且拒绝“恢复”当前头。它会验证
历史快照（受信任根路径、大小和 SHA-256），然后通过 Web 上传与文本编辑所用的同一个带日志的
写入器发布这些字节：新快照和实时文件在存储库 savepoint 内写入，针对预期头的比较并交换会
追加一个全新版本及一条从历史源版本出发的血缘边，此后新头才会变为可见。已处理的失败会让此前
的实时字节和头保持不变。崩溃之后，下一次 Artifact 管理器启动会读取持久化的上传日志：如果某次
发布的版本已经提交且字节仍在，就完成这次发布；否则撤回它。其他程序在此期间放到该位置或写入过的
文件会保留。

每个版本还会按文件名被归类为 `deliverable`（交付物）、`process` 文件（脚本、日志、输入副本
以及顶层 scratch 类目录）或 `internal`（平台内部记录）。该分类决定 Files 视图如何分组和计数，
不会改变已存储的记录。

## 工作区自动捕获

`server/cell_run.py` 和 `server/artifacts.py` 中的 Web Cell 事务采用以下顺序：

```mermaid
sequenceDiagram
    participant DB as SQLite
    participant FS as 工作区 / 快照
    participant K as 内核
    participant WS as WebSocket

    DB->>DB: 分配执行尝试和 Cell 身份
    WS-->>WS: notebook_cell_start（临时）
    FS->>FS: 记录运行前的文件指纹
    FS->>FS: 保护尚无快照的最新 Artifact 头
    K->>K: 执行 Cell
    FS->>FS: 可选的 Matplotlib 图形保存探测
    FS->>FS: 记录运行后的文件指纹
    DB->>DB: 捕获环境元数据并去重
    DB->>DB: 使用环境 ID 注册每个已更改文件/版本
    FS->>FS: 复制每个已注册版本的快照
    DB->>DB: 绑定每个快照路径
    DB->>DB: 追加 execution_log 并结束尝试
    WS-->>WS: notebook_cell_finished（临时）
```

该图表示执行顺序，而不是一个事务。具体而言，默认情况下自动捕获会先注册版本，再由
`write_version_snapshot()` 复制并绑定其快照。在此窗口内发生崩溃或复制错误，可能留下一个
只有可变实时路径的版本。快照复制采用尽力而为方式并捕获文件系统错误；如果实时字节仍然匹配
且尚未被替换，下一次 `protect_latest()` 可能会修复这个缺口。有两条路径会先冻结字节：Host
调用为其签发了精确 Artifact 回执的文件，以及在默认关闭的 `OPENAI4S_STAGE1_TRUSTED_DELIVERY=1`
开关打开时被捕获的每个文件。此时字节会先复制为经过验证的快照，再写入 SQLite 记录；复制期间
发生变化的文件既不会留下快照，也不会留下记录行。

运行前/后的扫描会为工作区下的每个普通文件记录设备号、inode、大小、mtime 以及由内核维护的
ctime，因此用 `os.utime` 还原 mtime 无法隐藏改写。在 WSL 和 overlayfs 挂载上，ctime 可能
滞后或被保留，此时不超过 8 MiB 的文件还会带上 SHA-256 摘要；
`OPENAI4S_ARTIFACT_CONTENT_FINGERPRINT=1` 或 `=0` 可强制启用或禁用摘要。扫描排除隐藏路径、
`node_modules`、`site-packages` 和 `venv` 等依赖树、字节码、软件包元数据目录以及嵌套的
Git 仓库。当路径为新路径或其指纹发生变化时，就会被捕获。刷新或取消远程作业时取回的文件，由这次刷新或取消操作
登记；当时正在运行的 Cell 不会再次登记这些文件，除非它自己写入过。

这存在明确的限制：

- 设备号、inode、大小、mtime 和 ctime 全部保持不变的覆盖操作无法被发现；在 ctime 不由内核
  维护的文件系统上（例如 macOS 上的 FAT 或 exFAT），除非强制启用摘要，就可能出现这种情况，
  而超过 8 MiB 的文件从不计算摘要；
- 删除不会形成版本，因为运行后扫描只遍历仍然存在的文件；删除某个会话 Artifact 的文件只会让
  Files 列表重新读取仍然存在的文件；
- 重命名会表现为一个新路径，而旧路径的消失不会成为删除事件；
- 此扫描无法发现会话工作区之外的写入；
- worker 或捕获失败可能留下真实的工作区字节，却没有对应的 Artifact 行；
- 声明 `writes_files=True` 的原生 Tool 会在 `finally` 块中接受扫描，但捕获失败只会被记录，
  不会替换该 Tool 的结果；
- 只有在已更改文件被捕获时，才会附加环境与远程计算来源信息；这些信息的收集本身也采用
  尽力而为方式。

Matplotlib 探测仅针对 Python Cell 运行。R 输出通过同一个文件差异路径捕获，但绝不会经过
Python 图形探测。

## 写入路径顺序

不同入口有意采用不同的暂存顺序。在修改恢复能力声明前，请先审阅相关路径。

| 入口 | 当前顺序 | 失败影响 |
|---|---|---|
| Cell 或 `writes_files=True` 原生 Tool | 预扫描 → 保护旧头 → 执行 → 后扫描 → SQLite 版本 → 快照复制/绑定 | 已提交版本可能暂时或永久缺少快照。捕获失败不会撤销原始文件写入。 |
| Python 来源追踪写入器 | 写入器关闭/保存 → `prov_record` 注册临时版本和血缘 → Cell 结束时的捕获可以使用快照/环境数据最终确定同一个匹配版本 | 来源信息可以先于正常捕获存在，但失败会被吞掉，最终捕获仍可能缺失。 |
| `host.save_artifact()` | 读取源 → 复制快照 → 使用快照路径注册/最终确定版本 → 之后的 Cell 捕获会在身份、校验和、Cell 与路径匹配时复用它 | 如果注册失败，快照会被删除；清理仍然只是文件系统层面的尽力而为操作。 |
| Web 上传 | 拒绝作用域与名称冲突 → 在目标旁持久暂存字节 → 在存储库 savepoint 内先写入日志，再发布快照与实时文件 → 提交后新头才可见 | 已处理的失败会让此前的实时字节、头、校验和与版本数保持不变。崩溃后，下一次管理器启动会按上文所述依据日志完成或撤回该上传。 |
| Web 文本编辑 | 比较预期头（不匹配时返回 409 `artifact_version_conflict`）→ 文本未变化时返回现有版本 → 否则通过上面的 Web 上传事务发布 | 与 Web 上传相同。 |
| Artifact 恢复 | 拒绝当前头 → 验证历史快照 → 若实时文件有尚未形成版本的改动，则拒绝 → 通过 Web 上传事务发布 → 针对预期头的比较并交换追加一个新版本及其血缘边 | 与 Web 上传相同；历史行绝不会重新成为当前头。 |
| `host.materialise_artifact()` | 验证源版本快照（仅限同一项目）→ 通过 Web 上传事务发布一份副本 → 在本会话中生成新的 Artifact 版本，并带有指向源版本的血缘边 | 绝不会原地读取其他会话的文件，因此删除或回退源会话不会破坏本会话的血缘。 |

## 重命名与编辑语义

Web 重命名操作会让文件留在原文件夹中：指向其他文件夹的名称会被拒绝，未输入扩展名的名称会
保留原扩展名。已被其他 Artifact 或其他工作区文件使用的名称会以 409 `artifact_exists` 被拒绝。
实时文件通过已固定、不跟随符号链接的父目录移动，逻辑 Artifact、每个版本的 `filename` 以及
每个指向旧文件的版本 `path` 会在同一个 SQLite 事务中更新；如果该更新失败，文件会被移回原处。
快照不受影响，也不会追加版本。当实时文件已经不存在时，重命名只修改元数据并报告
`moved: false`，此时旧版本中存储的路径可能与当前名称不同。运维人员在协调此类 Artifact 前应
同时检查元数据和路径。

会话的所有分支共享其 Artifact，因此重命名或删除对每条分支都生效。会话中有轮次、Cell 或后台
作业正在运行时，上传、编辑、恢复、重命名和删除都会以 409 `trusted_capture_busy` 被拒绝，并且
不会写入任何内容。

Web 编辑仅限公认的文本扩展名，或文本/JSON/CSV/XML/类 JavaScript 媒体类型；图像、gzip 流、
Office Open XML 容器和已知二进制格式会被拒绝。发生变化的文本会通过上文所述带日志的上传事务
发布。直接编辑工作区会绕过此 API，只有后续捕获检测到其指纹变化时才可见。

## 对象级来源追踪实际观察什么

`openai4s/kernel/provenance.py` 在 Python worker 内运行。当可导入相应可选库时，它会对有限的
API 集合进行 monkeypatch：

- 内置 `open()` 的读取与写入；
- `json.loads()`；
- pandas CSV、Parquet、JSON、pickle 和 Excel 读取器；
- pandas `DataFrame`/`Series` 切片、`groupby` 和选定的 `to_*` 写入器；
- NumPy `load()` 和 `save()`；
- Matplotlib `Figure.savefig()`。

在受支持的读取路径上，worker 会把物理路径解析到已知的最新 Artifact 版本，并将该
`version_id` 附加到返回对象。部分选定操作会保留标签。在受支持的写入路径上，worker 会报告
仍然存在于正在写入的确切对象或字符串上的标签。随后，Host 注册输出，并在记录该版本的同一个
SQLite 事务中插入 `input_version_id → output_version_id` 边。

该机制并不是通用的 Python 污点追踪：

- 它只安装在 Python worker 中；R 没有等价的对象标签器；
- 任意库、序列化器、构造器、复制、连接、归约、标量运算、容器索引和用户自定义变换都可能
  丢失标签；
- `json.loads()` 会标记返回的根对象，但不会检测对所有后代值的通用遍历；
- 内置文件写入只会看到传给 `write()` 或 `writelines()` 的字符串/字节上的标签；
- pandas 标签传播覆盖 `__getitem__`、`groupby` 以及少数分组聚合（`agg`、`aggregate`、
  `count`、`size`、`sum`、`mean`、`min`、`max`），而不是每一项 pandas 操作；
- 路径解析与 Host 记录失败会被有意吞掉，避免来源追踪破坏科学计算代码；
- `OPENAI4S_PROVENANCE_OFF=1` 会禁用该检测机制；
- 对象标签与下文的读取列表是两套独立机制；二者都不是 Cell 数据依赖的完整清单。

另外，每个 Cell 的执行记录都带有一个有界的 `files_read` 工作区路径列表。Python worker 通过
CPython 审计钩子收集 `open` 事件，且只收集调用链起始于该 Cell 自身同步代码的事件；R worker
则跟踪 `readLines`、`readRDS`、`load`、`scan`、`read.table` 系列，以及在 data.table 已加载时
的 `data.table::fread`。每个列表最多保留 256 条路径，后台线程、子进程、其他读取器以及工作区
之外文件的读取都不会被记录。捕获之后，只有当被观察到的读取满足以下条件时才会成为一条
`input_version_id → output_version_id` 边：文件自 Cell 开始以来未变化、以其自身名称被读取、
在单文件 8 MiB 与单 Cell 32 MiB 的预算内完成哈希，并且与某个会话 Artifact 版本匹配；其他读取
只会被记录，不会被链接。

因此，一条血缘边是某条受支持路径观察到标签或经过验证的读取的正向证据。缺少边表示“未观察到”，而不是
“相互独立”。不要仅凭此图满足监管可复现性、安全无干扰性或完整的数据依赖清单要求。

## 血缘与环境记录

对于每个被捕获的输出版本，OpenAI4S 还可以关联：

- `producing_cell_id`，链接到不可变的 Cell 源代码与结果；
- 参与者 `frame_id` 和根会话作用域；
- `env_snapshot_id`，其中包含本地运行时/软件包快照；调用过 `host.fold` 或
  `host.score_mutations` 时，还包含计算出结果的机器与引擎；
- 来源追踪观察到的显式输入版本边；
- 历史版本成为新头时产生的一条恢复边。

环境快照采用内容寻址并会去重。寻址包含内核代次，因此在未变化环境中重启的内核会得到自己的
记录行；在代次纳入寻址之前写入的行带有 `generation_confidence` 值 `legacy_unverified`。快照
描述生成捕获时观察到的环境；不会复现容器，也不能证明其中包含了每一个动态加载的库。

前台 Cell、后台 Cell 和子智能体可能同时修改同一个工作区，而文件差异无法说明某项更改由谁完成。
因此，文件只在两种情况下标明某次运行所用的机器：一是确知它由这次运行写入，而且没有其他运行写入过它；
二是它在某个前台 Cell 运行期间发生变化，而当时没有其他运行同时进行。确知由某次运行写入的文件，
是指其 Cell 自己打开的或通过 `host` 写入的文件，不包括由线程、已编译的库或其他程序写入的文件。
由子智能体启动的后台 Cell 所写的文件不标明任何机器。

两种 `.ipynb` 导出都会在每个运行过的 Cell 下列出它为每个文件留下的版本
（`metadata.openai4s.output_versions`）；空列表表示没有可以确认的版本。**溯源 → 代码**可以把某个
版本所依赖的 Cell 转换为独立运行的复现脚本。脚本中的变量只取自同一分支上、此前在同一内核中运行
过的 Cell；后台 Cell 只作为它所写文件的来源，不作为变量的来源。

## 贡献者与运维人员规则

- 保持逻辑 Artifact 身份、可变实时路径和已验证快照字节之间的区分。
- 绝不能仅因为版本的实时 `path` 存在就宣称该版本可恢复；必须要求一个受信任且校验和有效的
  `snapshot_path`。
- 添加写入器集成时，应准确记录标签在哪里读取、可能在哪里丢失，以及其文件写入发生在持久化
  之前还是之后。
- 将 Artifact 版本插入与血缘边插入保持在同一个 SQLite 事务中。
- 不要让来源追踪异常导致用户计算失败。
- 测试同名版本管理、快照失败、工作区漂移、预期头竞争、中断的发布与日志恢复、重命名冲突与
  实时文件缺失，以及临时来源版本的捕获最终确定过程。

对应模块为 `openai4s/server/artifacts.py`、`openai4s/storage/artifacts.py`、
`openai4s/artifact_restore.py`、`openai4s/artifact_paths.py`、
`openai4s/kernel/provenance.py`、`openai4s/server/notebook_lineage.py` 和
`openai4s/host/data.py`。
