# 第 06.2 章　Embedding 与向量检索

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.2](./学习卡-06.2.md)** · 上一章：[06.1 文档解析与切块](../01-文档解析与切块/README.md) · 下一章：[06.3 Owned Knowledge 与知识地图](../03-Owned%20Knowledge%20与知识地图/README.md)

将每个块映射到同一坐标空间，再比较方向。非零向量的余弦是点积除以两个长度之积。提前缓存单位向量后，查询只需做一次归一化，再对每个文档求点积。同向得 1，正交得 0，反向得 −1。零向量没有数学上的方向，本章约定它参与的每次比较都得 0。

## 0. 前置与目录结构

承接 06.1 的切块、原文 ID 与 limits.py。调用者提供 `doc_id → 原文块` 和同一个文本嵌入函数。一个索引实例对应一个模型、分词规则及版本。 在自己的 `AgentFlowBot/backend/` 目录下依次创建以下文件。

```text
packages/harness/agentflowbot/knowledge/vector.py
tests/knowledge/test_ch06_02_vector.py
tests/knowledge/test_vector_contract.py
```

## 1. 功能与知识点

可注入函数接收文本，返回非空一维数值序列。分量须为可表示成有限浮点数的实数，排除布尔值、嵌套序列、NaN 与无穷。先缩放再平方，可避免极大值的平方溢出或极小值的平方变零。HashingEmbedder 在固定维度累计词项特征，是离线字面近似。它适合验证调用链；同义改写的召回质量需用真实模型和标注数据单独评价。

首个成功的 add 固定维度。先运行回调，检查数值和长度，复制为不可变元组，再一起替换该 ID 的原文与向量。失败时旧记录仍可查。查询使用相同校验，空索引查询不会锁定维度。维度相同也可能坐标含义完全不同。更换模型或预处理时建新索引，将同一批 ID 和原文重新编码，验证示例命中后由调用者切换实例。

## 2. 最小实现 {#implementation}

按顺序打开文件页，同一路径的追加块接在上一块末尾。包目录中按前章约定保留空 `__init__.py`。

- [01-向量索引](./01-%E5%90%91%E9%87%8F%E7%B4%A2%E5%BC%95.md) → `AgentFlowBot/backend/packages/harness/agentflowbot/knowledge/vector.py`
- [02-测试-4个用例](./02-%E6%B5%8B%E8%AF%95-4%E4%B8%AA%E7%94%A8%E4%BE%8B.md) → `AgentFlowBot/backend/tests/knowledge/test_ch06_02_vector.py`
- [03-检验边界与回归](./03-%E6%A3%80%E9%AA%8C%E8%BE%B9%E7%95%8C%E4%B8%8E%E5%9B%9E%E5%BD%92.md) → `AgentFlowBot/backend/tests/knowledge/test_vector_contract.py`

## 3. 内嵌测试

同 ID 替换失败后，分别检查 text(id)、len(index) 和一次正常 search。遇到维度错误先核对查询与建库的嵌入版本；删分量或补零会改变含义。分数全零时检查输入是否只有标点、查询是否有可匹配词项。向量路保留零分及负分，分数相同按 ID 升序。

先做学习卡中的手算，再检查原测试与新增契约测试。

**步骤 1 · 运行本章定向用例**

```bash
uv run pytest -q tests/knowledge/test_ch06_02_vector.py tests/knowledge/test_vector_contract.py
```

**步骤 2 · 回归当前工程的所有用例**

```bash
make test
```

**步骤 3 · 检查代码风格**

```bash
make lint
```

定向 10 项，固定版累计从 220 到 230 项。按当前正文累建从 276 到 286 项。

## 4. 源码与阅读

2026-12-28 对照本地固定版本及对应官方源码。EvoFlow 提供嵌入接口，并以知识库、模型和维度组织向量表。本章用内存字典和线性扫描，只能验证调用与排序。检验有限数、复制输入和失败后保留旧 ID 是本章的接口保证。[EmbeddingProvider](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/embedding/base.py#L157) · [ensure_table](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/vector_index.py#L40)

旧笔记的模型选择讨论用于设计“同维换模型也要重建”的练习。[向量嵌入模型选择](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md#向量嵌入模型选择)
