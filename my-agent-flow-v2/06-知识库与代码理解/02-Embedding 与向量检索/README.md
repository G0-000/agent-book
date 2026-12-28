# 第 06.2 章　Embedding 与向量检索

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.2](./学习卡-06.2.md)** · 上一章：[06.1 文档解析与切块](../01-文档解析与切块/README.md) · 下一章：[06.3 Owned Knowledge 与知识地图](../03-Owned Knowledge 与知识地图/README.md)

**一句话**：文本变成定长向量，查询也变成向量，余弦相似度取最高的几条；本章用特征哈希代替模型，接口不变。

本章**新建 1 个模块**，收口线从 162 涨到 **166 passed**。

## 0. 前置与目录结构

**前置**：06.1 切块。

**本章结束后你能**：

- 说清 embed → add → search 三步
- 解释特征哈希为什么只懂字面重合
- 用自定义 `embed` 函数替换默认嵌入

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/knowledge/
└── ⏩ vector.py                   HashingEmbedder / cosine / VectorIndex
tests/knowledge/
└── ⏩ test_ch06_02_vector.py      4 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `vector.py` | 嵌入、余弦、内存向量索引 | `knowledge/vector/sqlite_vec.py` |
| 2 | `test_ch06_02_vector.py` | 4 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 确定性 | 同文本同向量 | 索引不必重算 |
| 归一化 | 长度 1 后点积即余弦 | 省一次除法 |
| 只懂字面 | 词项哈希到同一维 | 同义词落在不同维 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 哈希 vs 模型 | 哈希 | 无语义 | 接模型换 embed |
| 线性扫描 vs 近邻索引 | 线性 | 数据量大时慢 | 用 sqlite-vec / faiss |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `_terms` | 英文按词、中文二元组 | — |
| 2 | `HashingEmbedder.embed` | 确定性、长度 1 | `knowledge/vector/` |
| 3 | `cosine` | 同向 1、正交 0、零向量 0 | — |
| 4 | `VectorIndex.search` | 查配置命中 d2 | `sqlite_vec.py` |
| 5 | 4 个用例 | 166 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `vector.py` | [01 向量索引](./01-向量索引.md) | `HashingEmbedder`、`cosine`、`VectorIndex`、`hits_with_text`、`DEFAULT_DIM` |
| `test_ch06_02_vector.py` | [02 测试-4个用例](./02-测试-4个用例.md) | 4 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（4 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_embedder_is_deterministic_and_normalized` | 向量不确定或未归一化 | 相等；长度 1；无词项零向量 |
| 2 | `test_cosine_bounds` | 余弦算错 | 1、0、0 |
| 3 | `test_topk_hits_expected_paragraph` | TopK 命中错段 | d2 第一 |
| 4 | `test_custom_embed_function_is_pluggable` | 换不了嵌入函数 | 查询也经过 embed |

**162 + 4 = 166 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（06.2 收口时 166）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `_terms` | ✅ | 英文按词、中文二元组 |
| 2 `HashingEmbedder.embed` | ✅ | 确定性、长度 1 |
| 3 `cosine` | ✅ | 同向 1、正交 0、零向量 0 |
| 4 `VectorIndex.search` | ✅ | 查配置命中 d2 |
| 5 4 个用例 | ✅ | 166 passed |

## 5. 完整化与边界

### 5.1 坑：期望 `"12345"` 是零向量

数字也是词项。**规则**：无词项的测试用纯标点。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 持久化 | 内存索引 | 接 sqlite-vec |
| 批量嵌入 | 逐条 | 按需 |

### 5.3 下一章依赖

06.6 把 `VectorIndex.search()` 的 id 列表作为 RRF 的一路输入。
