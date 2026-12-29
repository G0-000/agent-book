# 第 04.4 章　分享、导出与一致性

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 04.4](./学习卡-04.4.md)** · 上一章：[04.3 运行生命周期与事件](../03-运行生命周期与事件/README.md) · 下一章：[05.1 长期记忆写入：atom 与 namespace](../../05-长期记忆与资产/01-长期记忆写入：atom%20与%20namespace/README.md)

**一句话**：导出会话得到不含时间戳的字典，算 sha256 摘要可判「内容有没有变」；分享链接存的是冻结快照，后续对话不影响它。

本章**新建 1 个模块**，收口线从 141 涨到 **144 passed**。

## 0. 前置与目录结构

**前置**：04.1 的 `list_messages` / `upsert_session_row`。

**本章结束后你能**：

- 用 `export_thread()` 导出并解释为什么去掉时间戳
- 用 `export_digest()` 判断两份导出是否相同
- 创建分享后继续对话，解析分享仍是旧内容

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/persistence/
└── ⏩ share.py                    shares 表 / export_thread / export_digest / create_share / resolve_share
tests/persistence/
└── ⏩ test_ch04_04_share.py       3 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `share.py` | `shares` 表、导出、摘要、分享创建与解析 | `organizations/export.py` |
| 2 | `test_ch04_04_share.py` | 3 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 导出去时间戳 | 只取 role/content/seq | 时间戳每次导出都不同，摘要就失去「内容是否变化」的意义 |
| 摘要稳定 | `json.dumps(sort_keys=True)` | 字典键顺序不影响 sha256 |
| 快照冻结 | `snapshot` 存导出结果 | 分享后对话继续，链接内容不变 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 存快照 vs 存 thread_id 引用 | 快照 | 占空间 | 需要「活链接」时改引用 |
| 连接无 row_factory | 按位置取列 | 列顺序变了会错 | 改为命名索引 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `export_thread` | 不含 created_at；空会话返回空 messages | `organizations/export.py` |
| 2 | `export_digest` | 键顺序不同摘要相同 | — |
| 3 | `create_share` | 空会话 ValueError；token 唯一 | — |
| 4 | `resolve_share` | 返回冻结时的 snapshot | — |
| 5 | 3 个用例 | 144 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `share.py` | [01 导出与分享](./01-导出与分享.md) | `export_thread`、`export_digest`、`create_share`、`resolve_share`、`create_share_table` |
| `test_ch04_04_share.py` | [02 测试-3个用例](./02-测试-3个用例.md) | 3 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（3 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_export_is_idempotent_and_detects_change` | 两次导出摘要不同；内容变了摘要不变 | 两次相同；追加一条后不同 |
| 2 | `test_share_is_a_frozen_snapshot` | 分享内容随后续对话变化 | 追加后解析仍是旧内容 |
| 3 | `test_digest_is_stable_across_key_order` | 键顺序影响摘要 | 两种顺序摘要相同 |

**141 + 3 = 144 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（04.4 收口时 144）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `export_thread` | ✅ | 不含 created_at；空会话返回空 messages |
| 2 `export_digest` | ✅ | 键顺序不同摘要相同 |
| 3 `create_share` | ✅ | 空会话 ValueError；token 唯一 |
| 4 `resolve_share` | ✅ | 返回冻结时的 snapshot |
| 5 3 个用例 | ✅ | 144 passed |

## 5. 完整化与边界

### 5.1 坑：导出里带了 `created_at`

两次导出的摘要永远不同，「幂等」测试直接失败。**规则**：导出的是「内容」，不是「内容 + 发生时间」。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 分享过期 | token 永久有效 | 需要时加过期列 |
| 权限 | 有 token 即可读 | 09 篇 |

### 5.3 下一章依赖

05 篇的表（`atoms` / `recall_snapshots` 等）同样建在 `db.get_db()` 的连接上。
