# 第 01.2 章　消息、会话与 ThreadState

[章节目录](../README.md#章节) · [学习卡 01.2](./学习卡-01.2.md) · [agent_learning · 消息角色与状态合并](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/02_core_concepts.md)

**知识点**　角色描述消息的语义，线程键决定状态的归属，Reducer 决定新消息如何合并。

**动手观察**　用两个独立 thread 运行同一句问题，在测试里找出两组状态键。检查同线程合并后消息顺序是否仍正确。

## 0. 前置与目录结构

**前置**：沿用01.1创建的项目根目录和Python环境；本章独立实现消息类型、会话标识与序列化，不要求预先存在其他课程模块。

**本章结束后你能**：完成本章最小实现，并通过 §3 的测试。

**本章目录结构**（相对练习根目录 `AgentFlowBot/`；✅ 是 01.1 已有的，⏩ 是本章要动的）

```text
AgentFlowBot/
└── backend/
    ├── packages/harness/agentflowbot/
    │   ├── persistence/
    │   │   ├── ⏩ __init__.py                加 init_schema() 并统一导出（本章改）
    │   │   ├── ⏩ db.py                      连接 + 写锁（本章新建）
    │   │   ├── ⏩ chat_message_repositories.py  消息表读写（本章新建）
    │   │   └── ⏩ session_repositories.py    会话表 upsert / 列表（本章新建）
    │   ├── agents/checkpointer/
    │   │   ├── ✅ __init__.py
    │   │   └── ⏩ thread_state_reader.py    快照读取（本章新建）
    │   └── cli/main.py                      加 --thread / history
    └── tests/persistence/
        ├── ⏩ test_ch01_02_messages.py
        ├── ⏩ test_ch01_02_sessions.py
        └── ⏩ test_ch01_02_thread_state.py
```

**本章动 6 个文件 + 3 个测试**

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 1 | `persistence/db.py` | 单连接 + 一把可重入写锁 | `persistence/db.py` |
| 2 | `persistence/chat_message_repositories.py` | 建表、追加、读、计数、删 | `persistence/chat_message_repositories.py` |
| 3 | `persistence/session_repositories.py` | 会话 upsert（标题只写一次）、列表 | `persistence/session_repositories.py` |
| 4 | `agents/checkpointer/thread_state_reader.py` | checkpoint → 三个字段 | `agents/checkpointer/thread_state_reader.py` |
| 5 | `cli/main.py` | `ask --thread` 落库、`history` 回读 | `cli/main.py` |
| 6 | `persistence/__init__.py` | 加 `init_schema()`，统一导出仓储函数 | `persistence/__init__.py` 的 `init_schema` |

`app/gateway/routers/chat.py` 的双写属于 01.6 接 FastAPI 时再做，本章不建。

## 1. 功能与知识点

### 功能

一次聊天会产生三份状态，各自解决不同问题：

1. **消息表**（`chat_messages`）：给人看、给审计看的事实记录；只追加、有 `seq`、可回读。
2. **会话表**（`sessions`）：会话列表与标题；`updated_at` 决定排序。
3. **ThreadState**（checkpointer）：给模型看的对话状态；`thread_id` 是键，图恢复时用它。

目标调用链是：先写 user 消息 → 跑图（带 checkpointer）→ 成功后写 assistant 消息。本章空目录练习实现消息与会话仓储、只读快照及CLI落库回读；尚未实现 `/api/chat` 路由和真实图检查点接线，不能把目标流程当成本章已完成代码。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 消息只追加 | 没有 UPDATE 消息正文的接口；修正靠插新消息 | 仓储只有 `append_message` |
| seq 必须由库算 | `INSERT ... SELECT ... RETURNING seq` 在同一SQL语句内计算并写入 | 数据库唯一键约束与原子写入共同保证序号不重 |
| 「最近 N 条」要先倒序 | `ORDER BY seq DESC LIMIT ?` 再翻转 | `list_messages(limit=2)` 是最新两条 |
| 会话标题不覆盖 | `title` 只在非空时更新 | 第二轮不把标题改成第二句 |
| 两份事实源要分清 | 检查点给模型，消息表给人 | 消息表有 `list_messages`，检查点有 `get_thread_state_snapshot`，两条读路径互不替代 |

**本章验收**：同 thread 追加三条 → `seq` 为 1/2/3，`list_messages(limit=2)` 返回第 2、3 条；图历史接线不属于本章已实现验收。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[/api/chat] --> B[upsert_session_row title=前40字]
    B --> C[append_message user]
    C --> D[build_graph + checkpointer]
    D --> E[模型回复]
    E --> F[append_message assistant]
    F --> G[list_messages 供前端/审计]
    D --> H[read_thread_state 只读快照]
    H --> I[checkpoint_id / values / metadata]
```

### 2.0 先看 EvoFlow 里对应哪几段

本章的每个函数都能在 EvoFlow 找到原型。先照着读到「知道它在干什么」，再自己写。

| 本章要写的东西 | EvoFlow 文件 | 具体符号（行号按 v1.3.70） |
|---|---|---|
| 连接与写锁 | `backend/packages/harness/evoflow/persistence/db.py` | `get_db()`（763）、`run_db_transaction()`（441） |
| seq 递增 | `persistence/chat_message_repositories.py` | `append_message()`：一条 `INSERT ... SELECT COALESCE(MAX(seq),0)+1 ... RETURNING seq`，不拆两步 |
| 追加消息 | 同上 | `append_message()`（889）：签名带 `role / content / conn / seq` |
| 读消息 | 同上 | `list_messages()`（1146）：`ORDER BY seq DESC LIMIT ?` 再 `reversed()` |
| 计数 | 同上 | `count_messages()`（685） |
| 删整会话 | 同上 | `delete_messages_for_session()`（598） |
| 会话 upsert | `persistence/session_repositories.py` | `upsert_session_row()`（1038）、`resolve_session_title_for_upsert()`（118） |
| 会话列表 | 同上 | `list_sessions_for_ui()`（1806） |
| 线程状态结构 | `agents/thread_state.py` | `class ThreadState(AgentState)`（77） |
| 快照读取 | `agents/checkpointer/thread_state_reader.py` | `get_thread_state_snapshot()`（124）、`json_safe_channel_values()`（100） |

**三处故意不一样**（后面某章会补回来，先记着）

| EvoFlow 做法 | 本章做法 | 为什么 | 哪章补 |
|---|---|---|---|
| 表名 `evoflow_chat_messages`，键是 `session_key` | 表名 `chat_messages`，键是 `thread_id` | 先把「一条消息归哪个会话」讲清；`session_key` 与 `thread_id` 的一对多关系在 02 篇才需要 | 02 篇 |
| `db.py` 有 `run_db_transaction`（BEGIN IMMEDIATE + 重试 + SAVEPOINT） | 一把 `RLock` + 立即 `commit()` | 单进程练习不需要重试；锁的语义先讲透 | 08 篇 |
| `read_thread_state` 叫 `get_thread_state_snapshot` | 本章同 EvoFlow 用 `get_thread_state_snapshot` | 名字照抄，避免自己发明 | — |

### 2.1 五个文件，各管一件事

代码不堆在这一节，每个文件有自己的施工页（含完整代码、调用关系、知识点、常见错误）：

| 顺序 | 文件 | 施工页 | 一句话职责 |
|---|---|---|---|
| 1 | `persistence/db.py` | [01 数据库连接与写锁](./01-数据库连接与写锁) | 一个连接 + 一把写锁 |
| 2 | `persistence/chat_message_repositories.py` | [02 消息表](./02-消息表-建表追加回读删除) | 建表、追加、回读、删除 |
| 3 | `persistence/session_repositories.py` | [03 会话表](./03-会话表-标题只写一次) | 标题只写一次、列表排序 |
| 4 | `agents/checkpointer/thread_state_reader.py` | [04 线程快照](./04-线程快照-只回三个键) | checkpoint → 三个键 |
| 5 | `cli/main.py` | [05 命令行](./05-命令行-落库与回读) | `ask --thread`、`history` |

测试单独一页：[06 测试](./06-测试-六个用例各挡什么错)。

**必须记住的一条**：本章的库是**文件库**，不是 `:memory:`。CLI 跑一次就退出，内存库会随进程消失，`history` 读不到 `ask` 写的东西。测试里才用 `:memory:`，因为测试是同一个进程。

### 2.2 本章实现步骤

先按《学习卡 01.2》的九步走，每一步写到哪个文件、对应 EvoFlow 哪个函数，卡里都有。顺序是固定的：

```text
读 EvoFlow 三段 → db.py → 消息表 → 会话表 → 快照 → 测试 → CLI → 验收 → 记差异
```

不要先写 CLI：CLI 依赖四个模块的函数名，先写会反复改名。


### 2.3 标题只更新一次

`persistence/session_repositories.py`，只有一行是关键：

```python
# 旧标题非空就永远保留；只有旧标题还是空的时候才补写
new_title = row[0] if row[0] else clipped
```

首条消息决定标题；后续消息只刷新 `updated_at`。否则会话列表会随最后一句乱跳。完整代码与踩坑见 [03 会话表](./03-会话表-标题只写一次)。

### 2.4 检查点快照刻意收窄

`agents/checkpointer/thread_state_reader.py`：

```python
return {
    "checkpoint_id": checkpoint.get("id"),
    "values": _json_safe(checkpoint.get("channel_values") or {}),  # messages 就在这儿
    "metadata": _json_safe(checkpoint.get("metadata") or {}),
}
```

检查点里没有完整对话，这是设计选择：要正文去消息表。读路径不 compile 图，避免刷新页面变成秒级。`_json_safe` 为什么必须存在，见 [04 线程快照](./04-线程快照-只回三个键)§5.2。

### 2.5 失败隔离

app/gateway/routers/chat.py（01.6 才建，这里只作对照）
```python
# 网关层的兜底：写消息表失败不能让聊天请求整体失败，所以只记日志不抛出。
def _safe_append(thread_id: str, role: str, content: str) -> None:
    try:
        ...
        append_message(thread_id, role, content)
    except Exception:
        logger.exception("append_message failed")   # exception() 会带堆栈，便于排查是哪一步坏了
```

归档失败只记日志：回答已经生成，不能因为落库挂了就把整轮判成失败。代价是「消息表可能缺一条」，要靠审计日志补。

### 2.6 两份事实源的对齐方式

- 目标写路径：`/api/chat` 先追加 user/assistant 消息，图运行时由 checkpointer 保存状态；本章练习没有此路由。
- 目标读路径：前端会话列表读 `sessions` + `list_messages`；图恢复读检查点。本章练习只提供 `list_messages`。
- 不做：以消息表为唯一事实源重建图状态；这需要「消息 → 图状态」的投影，本章没有实现。

## 3. 内嵌测试

### 3.1 覆盖矩阵

| 文件 | 用例 | 验证什么 |
|---|---|---|
| `tests/persistence/test_ch01_02_messages.py` | `test_message_repository_is_scoped_by_thread` | seq 连续、不同会话从 1 开始、limit 取最近、计数与按会话删除 |
| 同上 | `test_limit_keeps_ascending_order` | `limit=2` 拿到的是第 2、3 条且仍升序 |
| `tests/persistence/test_ch01_02_sessions.py` | `test_title_kept_after_first_message` | 第二轮传新标题不覆盖旧的，`updated_at` 变新 |
| `tests/persistence/test_ch01_02_sessions.py` | `test_empty_title_keeps_old_one` | 完全不带标题时不把已有标题清空 |
| `tests/persistence/test_ch01_02_thread_state.py` | `test_snapshot_only_three_keys` | 只回 `checkpoint_id` / `values` / `metadata`，`values` 里的消息被转成可 JSON 的 dict |
| 同上 | `test_none_returns_none` | 空 checkpoint 返回 `None`，不是空 dict |

合计 6 个用例，加 01.1 的 11 个 → `make test` 应为 **17 passed**。每个用例挡什么错，见 [06 测试](./06-测试-六个用例各挡什么错)。

### 3.2 运行

在 `AgentFlowBot/backend` 下运行：

```bash
make test                                  # 全量
.venv/bin/python3.12 -m pytest tests/persistence -q   # 只看本章
```

本章测试不依赖图，也不依赖真实模型。

### 3.3 测试文件为什么叫 ch01_02

沿用 01.1 的命名：`test_ch<篇>_<章>_<主题>.py`。改章号时一起改文件名，别留在旧编号里。

## 4. 验收

```bash
cd AgentFlowBot/backend
make test        # 期望 17 passed（01.1 的 11 + 本章 6）
make lint        # All checks passed!
```

### 4.1 手工施工进度（按盘上文件核对，2026-12-12）

| 文件 | 状态 | 证据 / 缺什么 |
|---|---|---|
| `persistence/db.py` | ✅ | 文件库 + 懒连接 + RLock；`get_db()` 两次返回同一连接 |
| `persistence/chat_message_repositories.py` | ✅ | 5 个函数齐全；`append_message` 已合成一条 `INSERT ... SELECT ... RETURNING seq`，10 进程 × 40 条 = 400/400 无重号 |
| `persistence/session_repositories.py` | ✅ | 标题 `row[0] if row[0] else clipped`；8 进程并发 upsert 未撞主键 |
| `persistence/__init__.py` | ✅ | `init_schema()` + 统一导出 |
| `cli/main.py` | ✅ | `--thread` / `history` / `--limit` 全通，端到端 seq 1..4 |
| `agents/checkpointer/thread_state_reader.py` | ✅ | `_json_safe` + `get_thread_state_snapshot`；`AIMessage` 能 json.dumps |
| `agents/checkpointer/__init__.py` | ✅ | 空文件，存在即可 |
| `tests/persistence/test_ch01_02_messages.py` | ✅ | 2 个用例：thread 隔离 + limit 取尾部仍升序 |
| `tests/persistence/test_ch01_02_sessions.py` | ✅ | 2 个用例：标题不被覆盖、空标题保留旧值 |
| `tests/persistence/test_ch01_02_thread_state.py` | ✅ | 2 个用例：精确三键、`None` → `None` |

**2026-12-12 实测：`make test` 17 passed（01.1 的 11 + 本章 6），`make lint` All checks passed。01.2 收口。**

> 口径：「✅」= 文件写完且我按本章命令实际跑过；「◐」= 写了一半；「⬜」= 0 字节。不要凭文件名判断完成。

再手动走一遍回读：

```bash
export AGENTFLOWBOT_DB_PATH="$(mktemp -d)/demo.sqlite"                    # 别污染真实库
.venv/bin/python3.12 -m agentflowbot ask "你好" --thread t1
.venv/bin/python3.12 -m agentflowbot ask "再说一句" --thread t1
.venv/bin/python3.12 -m agentflowbot history t1          # seq=1..4
.venv/bin/python3.12 -m agentflowbot ask "你好"           # 不传 --thread：不落库，同 01.1
```

失败先查两处：

| 症状 | 先查 |
|---|---|
| `limit=2` 拿到第 1、2 条 | SQL 里是不是只写了 `DESC LIMIT`，忘了外层再 `ORDER BY seq` |
| 两个 thread 的 seq 互相影响 | `INSERT ... SELECT` 的 `WHERE` 是不是漏了 `thread_id` |

## 5. 完整化与边界

1. **聊天回读消息表**：`/api/chat` 第二轮应从消息表拼历史，再与检查点比对；现在是「图自己记，消息表只写」。
2. **会话列表 API**：`list_sessions_for_ui` 有仓储，没有路由；前端拿不到列表。
3. **消息角色校验**：仓储信任调用方；应在 DB 层加 `role in ('user','assistant','tool','system')` 约束。
4. **写失败重试与补偿**：现在只记日志；应进 outbox，后台补写。
5. **分叉与重放**：从第 N 条消息分叉出新 thread，需要「消息 → 图状态」投影。
6. **大消息体**：单条超长文本要不要落盘引用而不是入库，需要配额策略。

每项都要有独立测试；当前空目录练习只完成消息仓储用例。

### 5.1 本章不做什么

- 不做消息表 → 图状态的重建；检查点仍是图恢复的唯一来源。
- 不做会话列表路由、不做导出；04.4 才谈分享导出。
- 不校验 `role` 合法性；由调用方保证。
- 不做写失败补偿，缺消息只体现在审计日志。

### 5.2 下一章依赖

01.3 的 system prompt 要在本轮消息前面临时插入；它不能写进消息表，也不能写进检查点历史，否则第二轮会多出一条 system 事实。
