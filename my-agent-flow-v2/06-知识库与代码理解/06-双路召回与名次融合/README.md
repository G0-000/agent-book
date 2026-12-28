# 第 06.6 章　双路召回与名次融合

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.6](./学习卡-06.6.md)** · 上一章：[06.5 检索标注与离线评估](../05-检索标注与离线评估/README.md)

**一句话**：词项路查字面（错误码、函数名），向量路查意思；两路分数不可比，所以按名次用 RRF 融合。

本章**新建 2 个模块**，收口线从 175 涨到 **179 passed**。

## 0. 前置与目录结构

**前置**：06.2 `VectorIndex`；06.1 切块。

**本章结束后你能**：

- 说出 BM25 的三个成分：idf、tf 饱和、长度归一化
- 解释为什么不能把 BM25 分数和余弦分数直接相加
- 用 `rrf_fuse()` 融合两路并看 `ranks`

**本章目录结构**（相对 `AgentFlowBot/backend/`；⏩ 新建，✏️ 修改，✅ 已有）

```text
packages/harness/agentflowbot/knowledge/
├── ⏩ lexical.py                  tokenize / LexicalIndex
└── ⏩ fusion.py                   rrf_fuse / RRF_K
tests/knowledge/
└── ⏩ test_ch06_06_fusion.py      4 个用例
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 01 | `lexical.py` | BM25-lite 打分与索引 | `knowledge/` 的关键词检索 |
| 02 | `fusion.py` | RRF：多路 id 列表 → 融合排序 | `knowledge/owned/retrieve.py` 的融合思路 |
| 3 | `test_ch06_06_fusion.py` | 4 个用例 | 无 |

## 1. 功能与知识点

### 知识点

| 知识点 | 体现在 | 为什么 |
|---|---|---|
| 分数不可比 | BM25 可到几十，余弦在 ±1 | 按名次融合免去归一化 |
| RRF 公式 | `Σ 1/(k+rank)` | k=60 让名次差距平缓 |
| 精确命中交给词项 | `KeyError data` 向量几乎无效 | 两路互补 |

### 两个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| RRF vs 加权分数 | RRF | 无法强调某一路 | 需要时换加权 |
| k=60 | 经验值 | — | 可调 |

## 2. 最小实现 {#implementation}

### 2.1 步骤

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `tokenize` | 英文按词、中文二元组、单字成词 | — |
| 2 | `LexicalIndex` | df / tf / 长度归一化 | — |
| 3 | `rrf_fuse` | 两路都在前列的排最前 | `knowledge/owned/retrieve.py` |
| 4 | 4 个用例 | 179 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `lexical.py` | [01 词项检索](./01-词项检索.md) | `tokenize`、`LexicalIndex.add/remove/score/search`、`K1`、`B` |
| `fusion.py` | [02 名次融合](./02-名次融合.md) | `rrf_fuse`、`RRF_K` |
| `test_ch06_06_fusion.py` | [03 测试-4个用例](./03-测试-4个用例.md) | 4 个用例 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（4 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_tokenize_mixed_language` | 分词口径错 | ['用','uv','管理']、['a','1'] |
| 2 | `test_lexical_exact_hit_beats_vector_for_error_codes` | 错误码查不到 | 词项路第一条是 c |
| 3 | `test_rrf_fuses_ranks_not_scores` | 融合顺序错 | a 第一，score = 1/62+1/61 |
| 4 | `test_two_route_pipeline_end_to_end` | 双路没接起来 | pytest 查询第一条是 a |

**175 + 4 = 179 passed**。

## 4. 验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（06.6 收口时 179）
make lint
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 `tokenize` | ✅ | 英文按词、中文二元组、单字成词 |
| 2 `LexicalIndex` | ✅ | df / tf / 长度归一化 |
| 3 `rrf_fuse` | ✅ | 两路都在前列的排最前 |
| 4 4 个用例 | ✅ | 179 passed |

## 5. 完整化与边界

### 5.1 坑：测试里 `lex.search(...)[0]` 没判空

替换文档内容后 `make test` 查不到任何文档，`IndexError`。**规则**：对可能为空的结果先判断长度。

### 5.2 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 语义重排 | 只做召回融合 | 按需接模型 |
| 持久化索引 | 内存 | 接 sqlite |

### 5.3 下一章依赖

本章的 RRF 结果仍留在 AgentFlowBot。下一篇解析 Markdown 计划，不读取本章索引。按 [07.1 的切换步骤](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project) 在新目录创建 my-agent-flow，已有的 backend 和测试继续保留。
