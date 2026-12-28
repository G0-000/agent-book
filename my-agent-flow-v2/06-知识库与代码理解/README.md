# 第 06 篇　知识库与代码理解

[上一篇](../05-长期记忆与资产/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../07-编排与多 Agent/README.md)

**一句话**：先切块再检索：每块带原文位置；向量找意思相近的，词项找字面精确的，RRF 按名次融合；三元组记事实，ast 索引代码；用标准答案算 Hit@k / MRR。

本篇在 `AgentFlowBot` 新建 **2 个包**（`knowledge/` 5 个模块、`code_index/`、`eval/`），不改旧文件，收口线从 159 涨到 **179 passed**。

## 0. 前置与目录结构

**前置**：05.2 的关键词打分思路；03.3 的 `Workspace`。

**本篇结束后你能**：

- 切块并验证 `text[char_start:char_end] == chunk`
- 用特征哈希嵌入 + 余弦相似度做 TopK，并说出它为什么不懂语义
- 写入三元组并按任意组合查询、扩展邻居
- 用 ast 按符号名查到定义文件和行号
- 用 Hit@k / MRR 给检索打分
- 把词项路和向量路的结果用 RRF 合成一份

**本篇目录结构**（相对 `AgentFlowBot/`；⏩ 本篇新建，✏️ 本篇修改，✅ 已有）

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/
│   ├── ⏩ knowledge/
│   │   ├── chunker.py                  06.1 切块 + offset
│   │   ├── vector.py                   06.2 特征哈希 / 余弦 / VectorIndex
│   │   ├── owned.py                    06.3 三元组
│   │   ├── lexical.py                  06.6 BM25-lite
│   │   └── fusion.py                   06.6 RRF
│   ├── ⏩ code_index/python_index.py    06.4 ast 符号索引
│   └── ⏩ eval/retrieval_eval.py        06.5 Hit@k / MRR / Precision@k
└── tests/{knowledge,code_index,eval}/   6 个测试文件，20 个用例
```

## 1. 功能与知识点

| 章 | 功能 | 一句话知识点 |
|---|---|---|
| [06.1 文档解析与切块](./01-文档解析与切块/README.md) | `chunk_text()` 段落聚合 + 硬切 overlap | 每块 `char_start/char_end` 可切回原文 |
| [06.2 Embedding 与向量检索](./02-Embedding 与向量检索/README.md) | `HashingEmbedder` / `cosine` / `VectorIndex.search` | 查「配置」命中配置段 |
| [06.3 Owned Knowledge 与知识地图](./03-Owned Knowledge 与知识地图/README.md) | `TripleStore.upsert/query/neighbors` | 三元组可写可查，重复不重复写 |
| [06.4 Workspace 代码索引](./04-Workspace 代码索引/README.md) | `CodeIndex.build/lookup/search` | 按符号名查到文件和行号 |
| [06.5 检索标注与离线评估](./05-检索标注与离线评估/README.md) | `evaluate(qrels, results, k)` | Hit@k / MRR 数值正确 |
| [06.6 双路召回与名次融合](./06-双路召回与名次融合/README.md) | `LexicalIndex` + `rrf_fuse()` | 两路都在前列的排最前 |

## 2. 运行与验收

```bash
cd /Users/main/AgentFlowBot/backend
make test      # 179 passed（本篇开始时 159）
make lint      # All checks passed!
```

| 章 | 验收看到什么 | 状态 |
|---|---|---|
| 06.1 | 切片等式成立；index 连续；相邻块差 = overlap | ✅ 162 passed |
| 06.2 | 相等；长度 1；无词项零向量；1、0、0 | ✅ 166 passed |
| 06.3 | False；doc-1；各组合条数正确 | ✅ 170 passed |
| 06.4 | 5 个符号；invoke 是 method 且 parent=Registry；6 个符号；build 同名两条 | ✅ 172 passed |
| 06.5 | k=1 → 1/3，k=2 → 2/3；(0.5+1+0)/3 | ✅ 175 passed |
| 06.6 | ['用','uv','管理']、['a','1']；词项路第一条是 c | ✅ 179 passed |

## 3. 与 EvoFlow 的差异（记账）

| 项 | EvoFlow（v1.3.70 / 1.4.0） | 本篇 | 何时补 |
|---|---|---|---|
| 嵌入 | `knowledge/vector/` 真模型 + `sqlite_vec.py` | 特征哈希 + 纯 Python | 接模型时换 `embed` 函数 |
| 切块 | `knowledge/chunker.py:37 chunk_text` 含 token 计数与标题识别 | 按字符数 | 接 tokenizer 后改 |
| 三元组抽取 | `knowledge/owned/kg_pipeline.py` 用模型抽取 | 手工 / 规则写入 | 接模型 |
| 代码索引 | `code_index/symbols.py` 多语言 + `store.py` 落库 | 仅 Python、内存 | 需要时扩 |
| 评估 | 无独立模块 | `eval/retrieval_eval.py` | — |
