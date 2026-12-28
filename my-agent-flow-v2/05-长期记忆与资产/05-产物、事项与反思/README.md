# 第 05.5 章　产物、事项与反思

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 05.5](./学习卡-05.5.md)** · 上一章：[05.4 异步抽取与更新队列](../04-异步抽取与更新队列/README.md) · 下一章：[06.1 文档解析与切块](../../06-知识库与代码理解/01-文档解析与切块/README.md)

**一句话**：会话留下的不只是聊天记录：产物（文件/链接）登记一次，事项按 open → in_progress → done 流转，反思带来源可回查。

本章**新建 1 个模块**，收口线从 156 涨到 **159 passed**。

## 0. 前置与目录结构

**前置**：04.1 的连接。

**本章结束后你能**：

- 登记产物并看到重复登记不重复
- 走完事项状态机并说出 open → done 为什么被拒
- 写反思并按时间倒序读回

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/memory/
└── ⏩ assets.py                   artifacts / items / reflections / AssetStore
tests/memory/
└── ⏩ test_ch05_05_assets.py      3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `assets.py` | 三张表与 `AssetStore`：产物、事项状态机、反思 | `memory/facade.py` 的资产段落 |
| 2 | `test_ch05_05_assets.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 状态机显式化 | `TRANSITIONS = {open: {in_progress, cancelled}, ...}` | open 直接 done 是漏步骤，数据层就该拒 |
| 产物幂等 | `UNIQUE(thread_id, ref)` | 同一文件多次产出只登记一次 |
| 反思带来源 | `source` 字段 | 没有来源的反思无法复核 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 状态机 vs 自由状态字符串 | 状态机 | 新增状态要改表 | 需要时扩 |
| 反思排序 | created_at + rowid | 同一时刻写入靠 rowid | — |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | 建表 | 三张表 | `memory/facade.py` |
| 2 | `add_artifact` | 同 thread 同 ref 不重复 | — |
| 3 | 事项状态机 | 非法转移 ValueError | — |
| 4 | `add_reflection/reflections` | 按 created_at 倒序 | — |
| 5 | 3 个用例 | 159 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `assets.py` | [01 资产登记](./01-资产登记.md) | `AssetStore.add_artifact/list_artifacts/open_item/transition_item/get_item/open_items/add_reflection/reflections` |
| `test_ch05_05_assets.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_artifacts_are_registered_once` | 重复登记 | 两次 add 返回同一 artifact_id |
| 2 | `test_item_state_machine` | 非法转移通过 | open → done 抛 ValueError；取消后不计入 open_items |
| 3 | `test_reflections_keep_source` | 反思丢来源 | source 字段保留；limit 生效 |

**156 + 3 = 159 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（05.5 收口时 159）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 建表 | ✅ | 三张表 |
| 2 `add_artifact` | ✅ | 同 thread 同 ref 不重复 |
| 3 事项状态机 | ✅ | 非法转移 ValueError |
| 4 `add_reflection/reflections` | ✅ | 按 created_at 倒序 |
| 5 3 个用例 | ✅ | 159 passed |

## 5. 完整化与边界

### 5.1 坑：排序只按 `created_at`

同一毫秒写入两条反思，顺序不稳定。**规则**：时间戳后加 `rowid` 作第二排序键。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 产物内容存库 | 只存引用 | 文件内容走 02.1 落盘 |
| 事项负责人 | 单用户 | 按需 |

### 5.3 下一章依赖

06 篇转向知识库：切块、向量、三元组、代码索引；本章的 `artifacts.ref` 可以指向 06 篇索引过的文档。
