# 第 03.8 章　工具搜索与按轮绑定

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 03.8](./学习卡-03.8.md)** · 上一章：[03.7 权限、沙箱与审批](../07-权限、沙箱与审批/README.md) · 下一章：[04.1 消息与会话持久化](../../04-运行状态与持久化/01-消息与会话持久化/README.md)

**一句话**：工具太多时不再全量绑定：模型先 `search_tools`，命中的工具下一轮才出现在 schema 里；猜名调用直接回灌提示。

本章**新建 1 个模块、改 `graph.py`**，收口线从 130 涨到 **132 passed**。

## 0. 前置与目录结构

**前置**：03.1 `set_visible()`；01.5 `build_graph` 的 `bind_tools`。

**本章结束后你能**：

- 说清「搜索成功 → 下一轮才绑定」为什么不是当轮绑定
- 解释索引为什么对中文做二元组
- 在图里看到猜名调用被 `PermissionError` 回灌而处理函数执行 0 次

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/
├── ⏩ tools/discovery.py          ToolDiscovery / make_search_tools / ALWAYS_VISIBLE
└── ✏️ agents/lead_agent/graph.py   discovery 每轮 schemas_for_turn；tools 节点传 call_id；PermissionError 回灌
tests/tools/
└── ⏩ test_ch03_08_discovery.py   2 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `discovery.py` | 工具名/描述的倒排索引、按轮可见集合、`search_tools` 工具 | `tools/builtins/tool_search.py:57 DeferredToolEntry`、`:65 DeferredToolRegistry`、`:153 _regex_score` |
| 02 | `graph.py` | 模型节点按轮拿 schema；tools 节点传 `call_id`；不可见工具回灌提示 | `agents/` 中按轮绑定工具清单的节点 |
| 3 | `test_ch03_08_discovery.py` | 2 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 下一轮才绑定 | `schemas_for_turn()` 在模型调用前读可见集合 | 当轮 schema 在请求发出前就定了，搜索结果只能影响下一次请求 |
| 中文二元组 | 「工具搜索」→ 工具/具搜/搜索 | 中文没空格，单字太泛，二元组能命中词内片段 |
| 索引自动重建 | 注册新工具后 `_build_index()` | 插件运行时注册也能被搜到 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 关键词索引 vs 向量 | 关键词 | 不懂同义词 | 06 篇有向量索引可换 |
| TOP_K=3 | 少而准 | 候选多时漏 | 按需调 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `_tokens` 分词 | 中文二元组命中「搜索工具」 | `tool_search.py:153 _regex_score` |
| 2 | `ToolDiscovery.search` | 分数 = 命中词项/查询词项 | `tool_search.py:65` |
| 3 | `schemas_for_turn` | reveal 后下一轮 schema 变化 | `tool_search.py:57` |
| 4 | 接图 | 猜名 → PermissionError 回灌 | — |
| 5 | 2 个用例 | 132 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `discovery.py` | [01 工具搜索](./01-工具搜索.md) | `ALWAYS_VISIBLE`、`DEFAULT_TOP_K`、`SearchHit`、`ToolDiscovery`、`make_search_tools` |
| `graph.py` | [02 图接搜索](./02-图接搜索.md) | `build_graph`、`_make_model_node`、`_make_tools_node`、`route_after_model`、`route_after_tools` |
| `test_ch03_08_discovery.py` | [03 测试-2个用例](./03-测试-2个用例.md) | 2 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（2 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_search_scores_and_reveals_next_turn` | 搜索当轮就绑定 | `schemas_for_turn()` 第一次不含、第二次含 |
| 2 | `test_graph_binds_next_turn_and_blocks_guessing` | 猜名调用执行了函数 | 处理函数 0 次；回灌含「search_tools」 |

**130 + 2 = 132 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（03.8 收口时 132）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `_tokens` 分词 | ✅ | 中文二元组命中「搜索工具」 |
| 2 `ToolDiscovery.search` | ✅ | 分数 = 命中词项/查询词项 |
| 3 `schemas_for_turn` | ✅ | reveal 后下一轮 schema 变化 |
| 4 接图 | ✅ | 猜名 → PermissionError 回灌 |
| 5 2 个用例 | ✅ | 132 passed |

## 5. 完整化与边界

### 5.1 坑：中文查询一个都搜不到

索引按空格分词，「搜索工具」整段成一个词项，和「工具搜索」对不上。**规则**：中文整段 + 二元组都入索引，查询也按同样规则切。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 语义搜索 | 关键词够用 | 06 篇 |
| 按角色隐藏 | 只有可见/不可见 | 09 篇 |

### 5.3 下一章依赖

04 篇不再改工具层；05.2 的召回和本章搜索都是「关键词打分 → top_k」，可对照阅读。
