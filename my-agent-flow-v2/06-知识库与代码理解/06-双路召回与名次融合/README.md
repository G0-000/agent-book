# 第 06.6 章　双路召回与名次融合

[篇章目录](../README.md#_1-功能与知识点) · **开始学习从这里进 → [学习卡 06.6](./学习卡-06.6.md)** · 上一章：[06.5 检索标注与离线评估](../05-检索标注与离线评估/README.md) · [第二工程起点](../../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md#second-project)

词项路用文档频率、词频与长度计分，向量路用余弦计分，两种分数的单位不同。RRF 只使用原始名次。给每一路编号，从 0 开始；列表内名次从 1 开始。一条路线对同一块只计第一次出现的名次，另一条路线独立贡献。

## 0. 前置与目录结构

承接 06.1 的坐标和参数检查、06.2 的 VectorIndex 及 06.5 的排名评估。调用者为同一批文本提供相同 ID，例如“文档版本:起点:终点”；两个库可能都从 0 编号，跨库时须把库 ID 也纳入标识。 在自己的 `AgentFlowBot/backend/` 目录下依次创建以下文件。

```text
packages/harness/agentflowbot/knowledge/lexical.py
packages/harness/agentflowbot/knowledge/fusion.py
tests/knowledge/test_ch06_06_fusion.py
tests/knowledge/test_fusion_contract.py
```

## 1. 功能与知识点

先看词项分。文档频率 df 是含该词的文档数；相同词频下，罕见词更有区分度。词频 tf 上升时得分逐渐饱和，按文档长度调整可减少长文占优。再看余弦，它比较单位向量的方向。两路输出都投影为同一批块 ID 的有序列表。

对一份排名 `[a, a, b]`，保留 `a=1、b=3`。这是记录原始位置的规则。先删重复再重新编号会让 b 获得第 2 名，与返回给读者的原始名次不同。多个通道共同命中同一个 ID 时，从各自名次各取一项 `1/(k+rank)`，从同一份 ranks 计算 score，便于复算。

默认 k=60，越大则前后名次差距越小；k=0 直接取倒数。k 和 top_k 都须是非负整数，布尔值拒绝。top_k=0 返回空，超过候选数量就全部返回。融合用六位小数展示，排序用舍入前的分数，同分按 ID 升序。词项路只返回正分，向量路允许零分和负分；候选范围由调用者在打分前确定。

## 2. 最小实现 {#implementation}

按顺序打开文件页，同一路径的追加块接在上一块末尾。包目录中按前章约定保留空 `__init__.py`。

- [01-词项检索](./01-%E8%AF%8D%E9%A1%B9%E6%A3%80%E7%B4%A2.md) → `AgentFlowBot/backend/packages/harness/agentflowbot/knowledge/lexical.py`
- [02-名次融合](./02-%E5%90%8D%E6%AC%A1%E8%9E%8D%E5%90%88.md) → `AgentFlowBot/backend/packages/harness/agentflowbot/knowledge/fusion.py`
- [03-测试-4个用例](./03-%E6%B5%8B%E8%AF%95-4%E4%B8%AA%E7%94%A8%E4%BE%8B.md) → `AgentFlowBot/backend/tests/knowledge/test_ch06_06_fusion.py`
- [04-检验边界与回归](./04-%E6%A3%80%E9%AA%8C%E8%BE%B9%E7%95%8C%E4%B8%8E%E5%9B%9E%E5%BD%92.md) → `AgentFlowBot/backend/tests/knowledge/test_fusion_contract.py`

## 3. 内嵌测试

单路重复时先对照 ranks，看同一路是否覆盖了首名。遇到两条展示分数一样而顺序不同，重算未舍入的分数。融合前只传 ID 列表；查询、块 ID 或原文版本不一致时先定位到对应区间再比较。词项路无命中可返回空列表。

先做学习卡中的手算，再检查原测试与新增契约测试。

**步骤 1 · 运行本章定向用例**

```bash
uv run pytest -q tests/knowledge/test_ch06_06_fusion.py tests/knowledge/test_fusion_contract.py
```

**步骤 2 · 回归当前工程的所有用例**

```bash
make test
```

**步骤 3 · 检查代码风格**

```bash
make lint
```

定向 8 项。固定版累计从 248 到 256 项，保留 06.4 补充测试时从 249 到 257 项。按当前正文累建从 305 到 313 项。

## 4. 源码与阅读

2026-12-28 对照本地固定版本及对应官方源码。EvoFlow 的关键词、向量及加权融合有各自的入口。这里用 BM25-lite、离线词项特征向量和等权 RRF；原始名次去重、边界检查与引用回读是本章练习。[关键词检索](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L118) · [向量检索](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L204) · [RRF](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/knowledge/owned/retrieve.py#L308)

旧笔记的混合检索讨论保留为双通道动机；用排名手算取代未经校准的原始分数相加。[检索策略](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/04_retrieval_strategies.md#混合检索向量--关键词)
