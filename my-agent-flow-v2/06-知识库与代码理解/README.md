# 第 06 篇　知识库与代码理解

[上一篇](../05-长期记忆与资产/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../07-编排与多%20Agent/README.md)

## 本篇对应的代码

[分支 篇06-知识库与代码理解](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8706-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3) 保存 06.1–06.6 全部 6 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3) · [固定代码 26523799](https://github.com/G0-000/AgentFlowBot/tree/26523799c34799b8fa6e551d25b5f1dec507c427) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇06-知识库与代码理解
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。固定版为 256 项。

```sh
uv run --locked pytest -q
```

**当前正文补充**　[06.4 五时点练习](./04-Workspace%20代码索引/01-符号索引.md#freshness)可以直接在固定版运行。[新增的快照测试](./04-Workspace%20代码索引/02-测试-2个用例.md#freshness-test)只在当前正文中给出，固定分支未收录。只补这一项时篇末累计为 257 项。若从当前正文一路写来，还会保留 [04.4 的三项新增回归](../04-运行状态与持久化/04-分享、导出与一致性/README.md#implementation)、[05.2 的十项范围测试](../05-长期记忆与资产/02-召回、快照与注入/02-测试-3个用例.md#scope-test)和 [05.5 的十一项登记回归](../05-长期记忆与资产/05-产物、事项与反思/02-测试-3个用例.md#race)，以及[三十二项事务和状态测试](../05-长期记忆与资产/05-产物、事项与反思/02-测试-3个用例.md#transactions)。补入 [06.3 的十三项文件库测试](./03-Owned%20Knowledge%20与知识地图/02-测试-4个用例.md#transactions)后，篇末达到 326 项。继续补入 [06.5 的十五项返回证据检查](./05-检索标注与离线评估/02-测试-3个用例.md#real-search)后，篇末为 **341 项**。固定版仅保留原四项三元组测试，若练习跨表事务，请沿用 05.1 和 05.5 的当前正文。

**一句话**：先切块再检索：每块带原文位置；离线向量比较词项特征方向，BM25-lite 衡量字面命中，RRF 按名次融合；三元组记事实，ast 索引代码；用标准答案算 Hit@k / MRR。

本篇在 `AgentFlowBot` 新建 **3 个包**（`knowledge/` 6 个模块、`code_index/`、`eval/`），固定版从 213 项开始，新增 43 项。当前正文从 269 项开始，新增 72 项。

## 0. 前置与目录结构

**前置**：05.1 的写事务、05.5 的事项、05.2 的关键词打分思路；03.3 的 `Workspace`。

**本篇结束后你能**：

- 切块并验证 `text[char_start:char_end] == chunk`
- 用特征哈希嵌入 + 余弦相似度做 TopK，并说出它为什么不懂语义
- 写入三元组并按任意组合查询、扩展邻居
- 用 ast 构建符号表，按名查到定义位置，解释编辑后何时需要重建
- 核对返回的目标与原文，用 Hit@k、MRR 和 Precision@k 给排名打分，再单独核对必要证据
- 把词项路和向量路的结果用 RRF 合成一份

**本篇目录结构**（相对 `AgentFlowBot/`；⏩ 本篇新建，✏️ 本篇修改，✅ 已有）

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/
│   ├── ⏩ knowledge/
│   │   ├── limits.py                   06.1 预算与条数参数
│   │   ├── chunker.py                  06.1 切块 + offset
│   │   ├── vector.py                   06.2 特征哈希 / 余弦 / VectorIndex
│   │   ├── owned.py                    06.3 三元组
│   │   ├── lexical.py                  06.6 BM25-lite
│   │   └── fusion.py                   06.6 RRF
│   ├── ⏩ code_index/python_index.py    06.4 ast 符号索引
│   └── ⏩ eval/retrieval_eval.py        06.5 排名与单块原文验收
└── tests/{knowledge,code_index,eval}/   固定版 9 个文件，另加 1 个快照测试文件
```

## 1. 功能与知识点

| 章 | 功能 | 一句话知识点 |
|---|---|---|
| [06.1 文档解析与切块](./01-文档解析与切块/README.md) | `chunk_text()` 段落聚合 + 硬切 overlap | 每块 `char_start/char_end` 可切回原文 |
| [06.2 Embedding 与向量检索](./02-Embedding%20与向量检索/README.md) | `HashingEmbedder` / `cosine` / `VectorIndex.search` | 查「配置」命中配置段 |
| [06.3 Owned Knowledge 与知识地图](./03-Owned%20Knowledge%20与知识地图/README.md) | `TripleStore.upsert/query/neighbors` | 重复写保留首来源，外层决定提交或回滚 |
| [06.4 Workspace 代码索引](./04-Workspace%20代码索引/README.md) | `CodeIndex.build/lookup/search` | 构建读源码，查询读快照，编辑或删除后显式重建 |
| [06.5 检索标注与离线评估](./05-检索标注与离线评估/README.md) | `evidence_rank`、`evaluate` | 真实检索核对目标和原文，另查排名与必要证据 |
| [06.6 双路召回与名次融合](./06-双路召回与名次融合/README.md) | `LexicalIndex` + `rrf_fuse()` | 两路都在前列的排最前 |

## 2. 运行与验收

在自己的 `AgentFlowBot/backend/` 运行。下表并列固定版、只补 06.4 和从第一篇按当前正文累建的结果。代码风格检查应报告 `All checks passed!`。

**步骤 1 · 回归当前工程的所有用例**

```bash
make test
```

**步骤 2 · 检查代码风格**

```bash
make lint
```

| 章 | 验收看到什么 | 固定版累计 | 仅补 06.4 的累计 | 当前正文累计 |
|---|---|---|---|---|
| 06.1 | 切片等式成立；字符区间覆盖原文，硬切重叠可复算 | 220 | 220 | 276 |
| 06.2 | 同维有限值；失败替换保留旧原文及排序 | 230 | 230 | 286 |
| 06.3 | 重复返回 False，保留 doc-1。当前正文另验外层提交权 | 234 | 234 | 303 |
| 06.4 | 方法带所属类，能查两处同名定义。补充项核对改写和删除前后的快照 | 236 | 237 | 306 |
| 06.5 | k=1 → 1/3，k=2 → 2/3。当前正文另验查询回显与同 ID 原文篡改 | 248 | 249 | 333 |
| 06.6 | 同路取首次原始名次；跨路投票后切回原文 | 256 | 257 | 341 |

## 3. 与 EvoFlow 的差异（记账）

| 项 | EvoFlow（只读对照 c09c3b8cc） | 本篇 | 何时补 |
|---|---|---|---|
| 嵌入 | `knowledge/embedding/base.py` 与 `owned/vector_index.py` | 特征哈希 + 纯 Python | 换模型后从原文重建整份索引 |
| 切块 | `knowledge/chunker.py:37 chunk_text` 按 token 预算组织片段 | 按字符数 | 接分词器后重新定义预算测试 |
| 三元组抽取 | [kg_pipeline.run_kg_extract](./03-Owned%20Knowledge%20与知识地图/README.md#source) 可选模型和启发式抽取，交给 `kg.add_triples` | 手工写单表 | 需处理原文与多来源时再扩展 |
| 代码索引 | `code_index/symbols.py` 多语言 + `store.py` 落库 | Python 内存快照，手动全量重建 | 频繁编辑时再评估增量更新 |
| 评估 | [`eval/eval_engine.py` 调度知识场景](./05-检索标注与离线评估/README.md#source)，核对接口返回和异常 | `eval/retrieval_eval.py` 核对目标原文、按排名评分，测试另算必要证据覆盖 | 对比单路与融合时，沿用相同题目和块 ID |
