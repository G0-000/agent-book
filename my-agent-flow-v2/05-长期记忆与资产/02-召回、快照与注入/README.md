# 第 05.2 章　召回、快照与注入

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 05.2](./学习卡-05.2.md)** · 上一章：[05.1 长期记忆写入：atom 与 namespace](../01-长期记忆写入：atom%20与%20namespace/README.md) · 下一章：[05.3 巩固、冲突与治理](../03-巩固、冲突与治理/README.md)

**先选范围，再排顺序。** 省略 `namespaces` 或传 `None` 允许在全部命名空间中查找。传 `[]` 就不查任何行，包括置顶行。只查一个项目却没命中时，读过这个项目，结果也是空串。后两种情况都不更新访问时间，不新增快照，也不替换上次的 `last_snapshot`。

按当前正文从空目录累建，05.1 结束时有 166 项。本章原有 16 项，加上 10 项范围回归，定向 **26 项**，累计 **192 项**。第五篇固定版当章定向 16 项、累计 179 项，未收录 04.4 新增的 3 项和本章的 10 项。固定版的空列表仍会误查全部。

## 0. 前置与目录结构

先读 05.1 的 `MemoryStore.list_atoms`，确认什么参数会查全部。接着看 02.4 的 `format_atoms_block` 和 01.3 的 `build_system_prompt`，确定空串经过这两步后会不会出现在提示里。所有文件都在读者工程 `AgentFlowBot/backend` 下。

```text
packages/harness/agentflowbot/memory/
└── recall.py                    召回、裁剪、访问时间和快照
tests/memory/
├── test_ch05_02_recall.py       基础 3 项
├── test_recall_scope.py         范围 10 项
├── test_memory_budget.py        预算 12 项
└── test_recall_source.py        来源与事务 1 项
```

## 1. 功能与知识点

假设 A 正好命中，B 属于另外一个项目且置顶。先预测传 `None`、`[]` 和 `["project-a"]` 各会选谁，然后比较候选、记忆块和实际组装的系统提示。前两层选中 A 也不能保证最后一层一定放得下。

- **范围由调用方核准。** 范围为空时，不用先看每一条是否置顶。置顶只影响范围内的入选与排序。
- **分数看词项。** 按置顶、命中比例、优先级降序排列，先取前 `top_k` 条。置顶可保留零分，普通零分行不入选。
- **字符预算是软目标。** 对格式化整块从末尾移除未置顶项，剩一条或余下全置顶时停。默认 600 字符可能超出。
- **区分三处记录。** SQLite 持久化线程、序号、查询、选中 ID 和时间。`dropped_ids` 只保留在内存快照中。系统提示还要单独组装检查。

## 2. 最小实现 {#implementation}

2026-12-31 查阅本地 EvoFlow `c09c3b8cc9b534807cafaf8a2670eebb60324157`。先从[归档调用方](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/lead_agent/prompt.py#L1593)追到 [memory/facade.py 的 recall](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/memory/facade.py#L249-L262)。上游要求列表，没有有效范围就返回空。第一工程另有一个可省略的参数，不能让 `[]` 也走省略时的分支。

| 顺序 | 文件与施工页 | 写完要观察什么 |
|---|---|---|
| 1 | [召回与快照](./01-召回与快照.md#scope) · `recall.py` | `list_atoms(None)` 一次查全库，空列表一次也不查 |
| 2 | [基础测试](./02-测试-3个用例.md) · `test_ch05_02_recall.py` | 置顶、同轮排序、连续序号和无命中 |
| 3 | [范围实验](./02-测试-3个用例.md#scope-test) · `test_recall_scope.py` | 用独立连接回查两行访问时间和快照，比较本轮提示与上一轮快照 |
| 4 | [双层预算](./02-测试-3个用例.md#budget) · `test_memory_budget.py` | 先看候选如何裁剪，再看系统提示是否放得下 |
| 5 | [来源隔离](./03-验证召回与来源隔离.md) · `test_recall_source.py` | 来源仍在 atom 上，未随正文进入记忆块，外层事务仍可回滚 |

## 3. 内嵌测试

| 哪一组 | 能抓住的错误 | 可观察的证据 |
|---|---|---|
| 基础 3 项 | 置顶排错、第二次注入覆盖第一次、无命中仍成块 | 依次比对命中、序号 1 和 2、空串 |
| 范围 7 项 | 把省略、空列表或未知项目混用 | 看两个项目的文字和写入，空列表还要求没有 SQL |
| 历史 2 项 | 空结果覆盖旧对象，或沿用上次文字填入提示 | `is` 仍指向原对象，历史逐列相同，提示与未传记忆时一致 |
| 双项目 1 项 | 排序、候选上限和软目标的先后顺序颠倒 | `top_k=1` 只取 B，默认上限且目标为零时 A 进入 `dropped_ids` |
| 预算 12 项 | 把块长度、候选上限和系统预算当作同一个量 | 比较整块、被裁 ID、系统提示和 SQLite 历史 |
| 来源 1 项 | 把来源带进提示或提前提交 | 对照返回块、另一连接的可见性和回滚后的原行 |

## 4. 验收

1. 在读者工程 `AgentFlowBot/backend` 运行四个文件，预期 26 项通过。

```bash
.venv/bin/python3.12 -m pytest tests/memory/test_ch05_02_recall.py tests/memory/test_memory_budget.py tests/memory/test_recall_source.py tests/memory/test_recall_scope.py -q
```

2. 在同目录运行累计回归，当前正文预期 192 项通过。

```bash
make test
```

3. 检查代码，预期 `All checks passed!`。

```bash
make lint
```

## 5. 完整化与边界

调用方负责校验访问权限。这里用两个虚构项目验证已给出的范围，测试显式把返回块送给提示组装器。没有调用线上模型，也没有引入身份校验。只匹配词项可能漏掉同义改写，第六篇再练向量检索。

到 [05.3 降权实验](../03-巩固、冲突与治理/02-测试-3个用例.md#demotion) 时，继续看相同查询在降权前后的命中顺序。`settle_decay` 会用 `last_accessed_at` 判断两轮结算间是否被使用过，因此空范围时误调用 `touch` 也会影响后续判断。
