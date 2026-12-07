# 第 04.1 章　消息与会话持久化

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 会话读写契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md)

**知识点**　用户看到的会话及聊天记录需要一个稳定查询入口。运行时状态可能由另一套持久化层负责。

**动手观察**　用同一 session 读两轮会话，标记 transcript 行怎样记录用户和助手消息，再从原仓查这个 session 如何关联 thread。

> 历史状态（未由本轮复跑）：正文按六节写完；`/api/chat` 双写消息表与会话表（3 个仓储用例），并已实现聊天回读：检查点非空优先、为空时从消息表回填（`tests/chapters/test_ch04_01_readback.py` 4 个用例）。
> 当前重编排状态：章内知识/代码描述与下方测试结果属于历史记录，本轮未复跑本章测试；文章拆分和导航不代表本章已验收。当前统计见[覆盖矩阵](../../重编排框架与覆盖矩阵.md#四类进度账本)；本人学习进度待本人确认。
> 所属：第 04 篇　运行状态与持久化

## 1. 功能与知识点

### 功能

持久化的最小目标是「刷新、审计、导出都还能找回这段对话」：

1. **追加消息**：`append_message(thread_id, role, content)` → 返回 `seq`；不提供改正文的接口。
2. **顺序保证**：`seq = MAX(seq)+1` 与插入在同一把锁内，同一会话严格递增。
3. **读回**：`list_messages(thread_id, limit=N)` 取「最近 N 条」并按正序返回。
4. **会话行**：`upsert_session_row` 维护标题与 `updated_at`；标题只在非空时更新。
5. **清理**：`delete_messages_for_session` → 先删消息再删会话，返回删掉的行数。

`/api/chat` 先读后写：入口先 `_history_from_table` 读消息表历史（读失败降级为空历史，只记日志），再写本轮消息；起点由 `_initial_state` 决定——检查点有消息以检查点为准，检查点为空用消息表回填。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 追加而非覆盖 | 无 UPDATE 正文 API | 仓储只有 append/delete |
| 序号由库算 | 锁内 `MAX(seq)+1` | `test_append_and_list` 断言 1/2/3 |
| 会话独立编号 | 主键 `(thread_id, seq)` | 两个会话各自从 1 开始 |
| 最近 N 条要先倒序 | `ORDER BY seq DESC LIMIT ?` → `[::-1]` | limit=2 返回最新两条 |
| 标题不被覆盖 | `title if title else row[0]` | 第二轮不改成第二句 |
| 删除顺序 | 先消息后会话 | 不留下孤儿消息 |

**最小验收**：同会话追加 3 条 → `seq` 1/2/3、`count=3`、`limit=2` 取到第 2/3 条；删会话返回 3，重复删返回 0。

## 2. 最小调用链

```mermaid
flowchart TD
    A[/api/chat] --> H[_history_from_table 读消息表历史]
    H --> B[upsert_session_row]
    B --> C[append_message user]
    C --> D[图运行]
    D --> E[on_final append assistant]
    E --> F[list_messages 审计/导出]
    F --> G[delete_messages_for_session]
```

回读结果交给 `_initial_state`：检查点非空以检查点为准；检查点为空才用消息表回填本轮起点。先读后写，否则刚写入的 user 消息会被当成「上一轮」重复送给模型。

### 2.1 入库

**仿写/教学示例（非 EvoFlow 源码）：** 示意 SQL 只写五个字段并以应用锁分配 seq；EvoFlow append_message 写入完整消息元数据、执行多种去重，并在事务内维护关联。

**仿写/功能对照（非 EvoFlow 源码；对照位置：** `/Users/main/EvoFlow/backend/packages/harness/evoflow/persistence/chat_message_repositories.py`**）：** 示意 SQL 只写五个字段并以应用锁分配 seq；EvoFlow append_message 写入丰富消息元数据、执行多种去重并维护关联。

```python
# 目录：backend/packages/harness/myagentflow/persistence/；文件：backend/packages/harness/myagentflow/persistence/chat_message_repositories.py（阅读示意，不作整文件替换）
with db_connection_lock():
    seq = _next_seq(db, thread_id)
    db.execute("INSERT INTO chat_messages ... VALUES (?, ?, ?, ?, ?)",
               (thread_id, seq, role, content, time.time()))
    db.commit()
```

SQLite 单连接 + 应用锁：并发写被串行化。代价是写放大时吞吐有限，收益是「不会出现两个 seq=2」。

### 2.2 读取语义

**仿写/教学示例（非 EvoFlow 源码）：** 示意查询只展示按 seq 倒序分页；EvoFlow transcript/read APIs 还按 session、可见性和消息类型等规则组装记录，本片段不是原码。

**仿写/功能对照（非 EvoFlow 源码；对照位置：** `/Users/main/EvoFlow/backend/packages/harness/evoflow/persistence/chat_message_repositories.py`**）：** 示意查询只展示按 seq 倒序分页；EvoFlow transcript/read APIs 还按 session、可见性和消息类型等规则组装记录。

```python
# 目录：backend/packages/harness/myagentflow/persistence/；文件：backend/packages/harness/myagentflow/persistence/chat_message_repositories.py（阅读示意，不作整文件替换）
rows = db.execute("... ORDER BY seq DESC LIMIT ?", (thread_id, limit)).fetchall()[::-1]
```

先倒序取最近 N 条，再翻正序。直接 `ORDER BY seq ASC LIMIT N` 拿到的是最老的 N 条，前端会以为「对话没更新」。

### 2.3 失败点

- 内容为空：`_safe_append` 直接 return，不写空行。
- 读历史失败：`_history_from_table` 抛错时按空历史继续，回答不被阻断（只记日志）。
- 库被锁：`busy_timeout` 只对检查点库设置，应用库没有；高并发写会抛 `database is locked`。
- 进程崩溃在写 user 后、写 assistant 前：消息表会出现「只有用户问题」的半轮记录，这是可接受的审计事实，不需要回滚。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `persistence/db.py` | 连接与锁 | `get_db`、`db_connection_lock` |
| 2 | `persistence/chat_message_repositories.py` | 消息 CRUD | `append_message`、`list_messages` |
| 3 | `persistence/session_repositories.py` | 会话行 | `upsert_session_row`、`delete_sessions_by_thread_id` |
| 4 | `app/gateway/routers/chat.py` | 双写 + 回读 | `_safe_append`、`_history_from_table`、`_initial_state`、`_checkpoint_messages`、`_log_consistency` |
| 5 | `tests/chapters/test_ch01_03_messages.py` | 仓储行为 | 3 个用例 |
| 6 | `tests/chapters/test_ch04_01_readback.py` | 聊天回读 + 会话/消息只读接口 | 4 个用例 |

### 3.1 为什么 `seq` 不交给应用计数器

应用内计数器在「多 worker / 多线程」下必然重号；数据库 `MAX(seq)+1` 加上锁是唯一便宜的强一致来源。

### 3.2 取舍：消息表做主 vs 检查点做主

- 消息表做主：人读的事实源稳定，但要让图「重建状态」需要投影逻辑。
- 检查点做主：图恢复开箱即用，但消息表可能缺行，导出/审计不完整。

当前双写：检查点非空以检查点为准；检查点为空时从消息表回填；两源不一致由 `_log_consistency` 只告警、不自动修复（修复策略留给 04.2）。

### 3.3 上游对照

EvoFlow 还有：软删、按用户隔离、导出任务；会话列表与分页本章已补（`app/gateway/routers/sessions.py`）。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_append_and_list` | seq 连续、会话独立、最近 N 条、计数 |
| 边界 | `test_delete_messages_for_session` | 删除返回条数，重复删 0 |
| 接线 | `test_session_row_lifecycle` | upsert 不覆盖标题、倒序、删除后查不到 |
| 回读 | `test_chat_seeds_history_from_message_table` | 检查点为空时消息表回填，模型看到旧问题/旧回答，本轮 user 不重复 |
| 回读 | `test_history_limit_from_config` | `chat.history_limit` 进配置，缺省按配置条数回读 |
| 接线 | `test_consistency_mismatch_logs_but_does_not_block` | 两源不一致只告警，不阻断回答 |
| 接线 | `test_sessions_and_message_pagination` | 会话列表、`before_seq` 分页游标、会话不存在 404 |

仓储 3 例在 `tests/chapters/test_ch01_03_messages.py`；回读 4 例在 `tests/chapters/test_ch04_01_readback.py`（文件自述覆盖 04.1 / 01.2）。

### 4.2 运行

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch01_03_messages.py tests/chapters/test_ch04_01_readback.py -q
```

预期：`7 passed`（仓储 3 + 回读 4）。

## 5. 完整化

1. ~~聊天回读~~：已实现——`_history_from_table` 读表，`_initial_state` 检查点优先/空时回填，`_log_consistency` 只告警。
2. ~~会话列表 API~~：已实现——`GET /api/sessions` 走 `list_sessions_for_ui`（`app/gateway/routers/sessions.py`）。
3. ~~分页与游标~~：已实现——`before_seq` 游标 + `next_before_seq`（`list_session_messages`）。
4. **写补偿**：`_safe_append` 失败入 outbox，后台重试；当前缺行只进日志。
5. **应用库并发**：加 WAL 与 busy_timeout，或换连接池。
6. **导出**：Markdown/JSON 导出 + 脱敏规则，04.4 会接分享。

每项都要有独立测试；聊天回读、会话列表、分页已带测试完成，写补偿、并发、导出未做。

## 6. 边界与验收

### 本章不做什么

- 回读只还原 user/assistant 正文，不还原 tool 消息；两源不一致只告警、不自动修复。
- 不做写失败补偿，缺行只能查日志。
- 不做按用户隔离；`thread_id` 由客户端提供。
- 不做软删、不做导出任务（04.4 接分享）。

### 验收

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch01_03_messages.py tests/chapters/test_ch04_01_readback.py -q
```

预期：`7 passed`（仓储 3 + 回读 4）。失败时先查：`MYAF_DB_PATH` 是否指到旧库、是否忘了 `db.reset_db()`、`limit=None` 是否被误传成 0。

### 下一章依赖

04.2 的检查点恢复要能回答「消息表与检查点谁缺了」；本章只做不一致告警，自动修复仍归 04.2，否则恢复后仍会出现「图记得、表里没有」的对话。
