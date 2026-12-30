# 第 04.4 章　分享、导出与一致性

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 04.4](./学习卡-04.4.md)** · 上一章：[04.3 运行生命周期与事件](../03-运行生命周期与事件/README.md) · 下一章：[05.1 长期记忆写入：atom 与 namespace](../../05-长期记忆与资产/01-长期记忆写入：atom%20与%20namespace/README.md)

**把“导出测试”从侧栏第 20 位挤到第 21 位。** 你没有改它的标题，也没有往里写消息。这时点导出，应当拿到和刚才逐字段相同的结果。接着追加一条消息，新导出应该变，刚才分享出去的内容应该保持原样。

## 0. 前置与目录结构

沿用 [04.1 会话表](../01-消息与会话持久化/03-会话表.md) 和 [消息表](../01-消息与会话持久化/02-消息表.md)。先确定查询范围，再决定要冻结的字段。本章沿用 04.3 结束时的工程，无需往运行登记表写数据。

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/persistence/
│   ├── db.py                         沿用连接与写锁
│   ├── chat_message_repositories.py   沿用按序读消息
│   ├── session_repositories.py        追加按键读一行
│   └── share.py                       新建导出、摘要与分享
└── tests/persistence/
    └── test_ch04_04_share.py          新建六项回归
```

## 1. 功能与知识点

### 从 EvoFlow 的分享入口读起

1. 从[路由登记](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/router_registry.py#L104)进入 [`POST /api/share`](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/share.py#L54-L86)。`create_share` 先检查会话可见性，再传入 `session_key` 读取会话行。缺行时返回 404。
2. 到[会话仓储](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/session_repositories.py#L1357-L1379)找 `get_session_row_for_ui` 的查询条件。它用键取行，还会排除已删除会话。回到入口，跟读可展示消息的筛选和空结果拒绝。
3. 在[分享仓储](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_share_repositories.py#L121-L146)找写入时保存的标题、消息，再看[读回时如何检查撤销和过期](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_share_repositories.py#L227-L258)。

### 列表能回答什么

| 要回答的问题 | 第一工程的读取方法 | 查不到意味着什么 |
|---|---|---|
| 侧栏最近有哪些会话？ | `list_sessions_for_ui` 按更新时间倒排，默认从第 1 条取 20 条 | 目标可能排在下一页 |
| 要导出的会话叫什么？ | `get_session_row_for_ui` 按主键 `thread_id` 取一行 | 会话元数据缺失，导出标题回退为空串 |
| 这个会话说过什么？ | `list_messages` 用同一键按 `seq` 升序读全部消息 | 可以导出空列表，创建分享会抛出 `ValueError` |

第一工程保留已有的缺行回退。即使标题暂缺，已经写入的消息也要导出。只要用第一页寻找标题，插入一条无关会话就可能触发错误回退。把页长调大只会把问题推迟到下一条边界。

## 2. 最小实现 {#implementation}

1. 在 [01 导出与分享](./01-导出与分享.md#lookup) 中给会话仓储追加单行查询，再写 `share.py`。沿用同一个 `conn` 读取两张表，核对两处传入的 `thread_id`。
2. 得到导出字典后可以单独调用 `export_digest` 比较内容。创建分享时，`create_share` 调用 `export_thread` 并保存快照和展示名。`resolve_share` 只读分享表。
3. 按 [02 分页边界与分享快照测试](./02-测试-3个用例.md#boundary) 做对照，先改变别的会话，再改变目标消息。回看 [agent-learning《短期记忆：对话历史管理》](../../../agent-learning/chapter_memory/02_short_term_memory.md) 中的“策略二：滑动窗口”。窗口决定本轮给模型看什么，侧栏页决定屏幕列出什么。导出已指定的会话时，仍要到仓储取完整内容。

## 3. 内嵌测试

| 只改变什么 | 应观察到什么 |
|---|---|
| 连续读两次，再追加消息 | 前两次摘要相同，追加后改变 |
| 分享后继续聊 | 旧消息冻结，未知分享返回 `None`，无消息时拒绝分享 |
| 字典键的插入顺序 | 摘要相同 |
| 无关会话把目标挤出第一页 | 原行、两条消息、完整导出和摘要都相同 |
| 第 21 位时指定展示名，再追加目标消息 | 新连接读到三份旧快照，原题相同，只有指定的展示名不同 |
| 先写消息，分享后再登记标题 | 新导出有标题，旧分享仍是空标题 |

## 4. 验收

从正文逐章写到这里，在 `AgentFlowBot/backend` 运行。

1. 只测本章，预期 6 项通过。

```bash
.venv/bin/python3.12 -m pytest tests/persistence/test_ch04_04_share.py -q
```

2. 检查累计回归，04.3 的 153 项加上本章 6 项，共 159 项。

```bash
make test
```

3. 检查静态规则。

```bash
make lint
```

[第四篇固定版本](../README.md)保留原有 3 项，本篇累计 156 项。要在该版本练习本章，先在自己的练习副本里完成上面三步实现。

## 5. 完整化与边界

本章的单会话导出、内容摘要和自选展示名是教学实现。范围限于顺序读写，不保证两次查询之间没有并发修改，不处理权限、过期和历史错误快照迁移。05.1 将继续练习由调用方传入数据库连接。
