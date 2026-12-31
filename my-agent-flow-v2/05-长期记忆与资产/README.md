# 第 05 篇　长期记忆与资产

[上一篇](../04-运行状态与持久化/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../06-知识库与代码理解/README.md)

## 本篇对应的代码

[分支 篇05-长期记忆与资产](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8705-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7) 保存 05.1–05.5 全部 5 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7) · [固定代码 3a70e180](https://github.com/G0-000/AgentFlowBot/tree/3a70e180940c16da3cc956b12d908c259f4eb4d0) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇05-长期记忆与资产
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。固定版为 213 项。

```sh
uv run --locked pytest -q
```

**一句话**：记忆是一行行带 namespace 的 atom：按关键词召回、按预算裁剪后注入 prompt；重复的合并、冲突的降权、长期不用的衰减归档；抽取放进队列由 worker 消费；产物和事项单独登记。

在第一工程 `AgentFlowBot/backend` 累建记忆存储、召回、治理、队列与资产，并新增共享事务边界和合并事件模块。固定版未包含空范围修复、并发登记和事项与反思的事务扩展。按当前正文从空目录写来，保留 [04.4 的三项新增回归](../04-运行状态与持久化/04-分享、导出与一致性/README.md#implementation)，再加入 [05.2 的十项范围测试](./02-召回、快照与注入/02-测试-3个用例.md#scope-test)和 [05.5 的十一项登记回归](./05-产物、事项与反思/02-测试-3个用例.md#race)，以及[三十二项事项与反思事务测试](./05-产物、事项与反思/02-测试-3个用例.md#transactions)，篇末实测 **269 项**。下表分列两个版本。

## 0. 前置与目录结构

**前置**：02.4 的 `format_atoms_block()`；04.1 的 `db.get_db()`。

**本篇结束后你能**：

- 写入带 namespace 的 atom，并看到同抽屉同内容被去重
- 在同一组候选上调小 `budget_chars`，解释保留末条或置顶时块为何会超额，并从内存快照读出本轮裁掉的 ID
- 用二元组 Jaccard 合并近似重复，用 `settle_decay()` 做增量衰减
- 让两个 worker 同时 `claim()` 也不拿到同一个任务
- 登记产物、走完事项状态机、写下带来源的反思

**本篇目录结构**（相对 `AgentFlowBot/`；⏩ 本篇新建，✏️ 本篇修改，✅ 已有）

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/memory/
│   ├── ✅ facade.py                       02.4 已有：format_atoms_block
│   ├── ⏩ transaction.py                   05.1 独立写事务和嵌套保存点
│   ├── ⏩ merge_audit.py                   05.3 合并前后快照、分页与跨轮查询
│   ├── ⏩ store.py                         05.1 atoms 表 / MemoryStore
│   ├── ⏩ recall.py                        05.2 recall_snapshots / MemoryRecall
│   ├── ⏩ consolidate.py                   05.3 合并 / 冲突 / 衰减归档
│   ├── ⏩ queue.py                         05.4 memory_jobs / MemoryWorker
│   └── ⏩ assets.py                        05.5 artifacts / items / reflections
└── tests/memory/                          当前正文新增 15 个测试文件，110 个用例
```

## 1. 功能与知识点

| 章 | 功能 | 一句话知识点 |
|---|---|---|
| [05.1 长期记忆写入：atom 与 namespace](./01-长期记忆写入：atom%20与%20namespace/README.md) | `MemoryStore.upsert_atom()` 同抽屉同内容去重；置顶优先、优先级降序 | atom 带 namespace 落库；重复写只更新 |
| [05.2 召回、快照与注入](./02-召回、快照与注入/README.md) | `None` 查全部，`[]` 不查，指定项目只查所列范围。范围内再排序、裁剪 | 置顶不能越过范围。空结果不触碰行、不新增快照、不给提示添加记忆 |
| [05.3 巩固、冲突与治理](./03-巩固、冲突与治理/README.md) | `merge_duplicates` / `resolve_conflict` / `settle_decay` | 合并重复项；降权后用 05.2 对照异分、同分与零分；两轮间被用过不衰减；活力 ≤ 0.25 归档 |
| [05.4 异步抽取与更新队列](./04-异步抽取与更新队列/README.md) | `MemoryQueue` + `MemoryWorker.tick()` | 两 worker 按租约接管；旧令牌拒写；同任务的 atom 与 done 一次提交 |
| [05.5 产物、事项与反思](./05-产物、事项与反思/README.md) | `AssetStore` 三张表；事项状态机 | 四字段同参重试复用 ID，终态不能被覆盖，事项和反思可随外层一起撤回 |

## 2. 运行与验收

1. 在第一工程 `AgentFlowBot/backend` 运行当前正文的来源、召回、合并和队列回归，原 39 项加上 10 项范围测试，预期 49 项通过。

```bash
.venv/bin/python3.12 -m pytest tests/memory/test_recall_scope.py tests/memory/test_memory_source.py tests/memory/test_memory_budget.py tests/memory/test_recall_source.py tests/memory/test_merge_audit.py tests/memory/test_queue_source.py tests/memory/test_queue_recovery.py -q
```

2. 完成 05.5 后，在同目录回归本工程全部章节，累建到本篇末预期 269 项通过。

```bash
make test
```

3. 检查代码。

```bash
make lint
```

| 章 | 验收看到什么 | 固定版累计 | 当前正文累计 |
|---|---|---|---|
| 05.1 | 来源与旧字段读回，外层回滚不提前提交；同内容仍返回已有 ID | ✅ 163 项 | 166 项 |
| 05.2 | 当前正文先限定范围，再按 pin、分数、priority 排序。观察裁剪 ID、旧快照和实际组装的提示 | ✅ 179 项 | 192 项 |
| 05.3 | 按 pin 与 priority 选保留方，带原始来源的事件随删除提交；可分页并跨轮回查 | ✅ 193 项 | 206 项 |
| 05.4 | 硬退出后到期接管，半批 atom 回滚；按已删端点追到真实 job_id 或调用者的消息引用 | ✅ 210 项 | 223 项 |
| 05.5 | 两个写者复用一个 ID，旧引用保留，外层可整体回滚，局部拒写不丢前序工作。拒绝跳过进行中或改写终态 | ✅ 213 项 | 269 项 |

## 3. 与 EvoFlow 的差异（记账）

| 项 | EvoFlow（v1.3.70 / 1.4.0） | 本篇 | 何时补 |
|---|---|---|---|
| 召回打分 | [`memory/facade.py:249 recall`](./02-召回、快照与注入/01-召回与快照.md#scope) 按范围检索，尝试融合关键词与向量 | 范围内按命中查询词项比例打分 | 06 篇有向量索引可换 |
| 衰减 | `memory/consolidate.py` | 半衰期 30 天 + 归档线 0.25 | 可按 layer 调半衰期 |
| 抽取 | `memory/kg_pipeline` 用模型抽三元组 | `extractor` 由调用方注入 | 示例用本地固定候选；外部抽取可能重试 |
| 快照 | `memory/recall_snapshot.py:27 record_thread_recall` | `recall_snapshots` 表 | 仅对照召回记录用途，两个工程各自读写自己的格式 |


**来源链练习。** 从 [05.1 写事务](./01-长期记忆写入：atom%20与%20namespace/00-写事务与保存点.md)进入，按 [05.3 事件与查询](./03-巩固、冲突与治理/00-合并事件与只读查询.md)观察物理删除，再按 [05.4 队列验收](./04-异步抽取与更新队列/03-从抽取任务回查来源.md)从 drop_before.source 回读任务。这里的 Python 文件均由新版正文生成；已有 AgentFlowBot 仓库以其自身提交为准。

先手算 53/54、77/78，再对照内存、SQLite 和系统提示的结果。[05.2 双层预算练习](./02-召回、快照与注入/02-测试-3个用例.md#budget)
