# 第 06 篇　知识库与代码理解

[上一篇](../05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md)

学习阶段为「逐个加功能」。将发布说明切成带段落号的片段，检索相关文本并保留原文引用。

**本篇从哪里开始：** 打开 [06.1 文档解析与切块](01-%E6%96%87%E6%A1%A3%E8%A7%A3%E6%9E%90%E4%B8%8E%E5%88%87%E5%9D%97/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

## 先学原理，再写代码

先读[《从切块到检索评估》](../知识进阶/06-从切块到检索评估.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

1. 按正文逐章创建的学习工程，在 `my-agent-flow/backend` 运行本篇测试。

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/knowledge/test_ch06_01_chunker_minimal.py tests/knowledge/test_cached_dimension.py tests/chapters/test_ch05_02_vector.py tests/chapters/test_ch05_03_owned.py tests/chapters/test_ch05_04_code_index.py tests/chapters/test_retrieval_eval.py tests/chapters/test_hybrid_retrieval.py tests/chapters/test_embedding_config_error.py tests/chapters/test_index_transactions.py -q
```

本篇分别检查切块坐标、向量排序、Owned 库可见性、代码索引，以及按身份区分的检索指标。

2. 对照现有仿写项目时，在该仓库的 `backend` 目录运行对应测试。该仓库把切块测试放在 `tests/chapters/`。

```bash
uv run pytest tests/chapters/test_ch05_01_chunker.py tests/chapters/test_ch05_02_vector.py tests/chapters/test_ch05_03_owned.py tests/chapters/test_ch05_04_code_index.py tests/chapters/test_retrieval_eval.py tests/chapters/test_hybrid_retrieval.py tests/chapters/test_embedding_config_error.py tests/chapters/test_index_transactions.py -q
```

3. 在任一工程的 `backend` 目录重放验收题，检查 5 道可答题与 3 道无答案题的独立分母。

```bash
uv run python -m myagentflow.knowledge.retrieval_eval --split accept --min-score 0.4
```

4. 重放冻结配置，逐题比较两个候选池、三路最终排名与权限。

```bash
uv run python -m myagentflow.knowledge.hybrid_eval --dataset v2 --split accept --keyword-min 0.15
```

## 章节

| 章节 | 对应知识 |
|---|---|
| [06.1 文档解析与切块](./01-%E6%96%87%E6%A1%A3%E8%A7%A3%E6%9E%90%E4%B8%8E%E5%88%87%E5%9D%97/README.md) | [agent_learning · 解析、切块与来源](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/02_document_loading.md) |
| [06.2 Embedding 与向量检索](./02-Embedding%20%E4%B8%8E%E5%90%91%E9%87%8F%E6%A3%80%E7%B4%A2/README.md) | [agent_learning · Embedding 和相似度](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md) |
| [06.3 Owned Knowledge 与知识地图](./03-Owned%20Knowledge%20%E4%B8%8E%E7%9F%A5%E8%AF%86%E5%9C%B0%E5%9B%BE/README.md) | [agent_learning · 知识库隔离与检索策略](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/04_retrieval_strategies.md) |
| [06.4 Workspace 代码索引](./04-Workspace%20%E4%BB%A3%E7%A0%81%E7%B4%A2%E5%BC%95/README.md) | [agent_learning · 代码符号与增量索引](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_23_coding_agent/02_code_understanding.md) |
| [06.5 检索标注与离线评估](./05-检索标注与离线评估/README.md) | 标注理由、可见性、Recall@k、MRR@k、无答案空返与引用支持 |
| [06.6 双路召回与名次融合](./06-双路召回与名次融合/README.md) | 倒排词项、可见库内向量召回、RRF 手算、候选池与拒答 |

## v1 参考

- [05-知识库与代码理解](../../my-agent-flow/05-知识库与代码理解/README.md)
- 用法：v1 第 05 部分：切块、向量、owned knowledge、代码索引。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
