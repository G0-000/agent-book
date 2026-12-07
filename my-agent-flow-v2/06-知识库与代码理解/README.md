# 第 06 篇　知识库与代码理解

[上一篇](../05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../07-%E7%BC%96%E6%8E%92%E4%B8%8E%E5%A4%9A%20Agent/README.md)

学习阶段为「逐个加功能」。将发布说明切成带段落号的片段，检索相关文本并保留原文引用。

**本篇从哪里开始：** 打开 [06.1 文档解析与切块](01-%E6%96%87%E6%A1%A3%E8%A7%A3%E6%9E%90%E4%B8%8E%E5%88%87%E5%9D%97/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 让回答附上文档出处

检索链分为解析、切块、索引、召回、引用。示例用英文词重叠给出可手算的分数，产品向量检索另有 embedding 与相似度。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab06.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab06.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab06.py

看到 `OK 06:` 即通过文件中的断言。在 release.md 的样本插入新段，再查询 tests。预期同一正文仍命中，段落号随新位置变化。查询未出现的词返回 None。

## 读 EvoFlow 源码

- **文档解析与切块**。[`upload_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/knowledge.py#L184) → [`process_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/processor.py#L40) → [`parse_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/parser.py#L61)
- **Embedding 与向量检索**。[`process_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/processor.py#L40) → [`h:knowledge/embedding/registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/embedding/registry.py) → [`VectorStore`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/vector/sqlite_vec.py#L83)
- **Owned Knowledge 与知识地图**。[`create_base`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/knowledge_owned.py#L161) → [`kb_visible_to_principal`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L575) → [`ask`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/owned/service.py#L2250)
- **Workspace 代码索引**。[`build_index`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/code_index/store.py#L3771) → [`extract_symbols`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/code_index/symbols.py#L158) → [`search_index`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/code_index/store.py#L4761)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch05_01_chunker.py tests/chapters/test_ch05_02_vector.py tests/chapters/test_ch05_03_owned.py tests/chapters/test_ch05_04_code_index.py -q
```

这个实验验证英文样本的候选和来源。向量相似度、知识库可见性与代码索引由原仓和仿写组件分别核对。

## 章节

| 章节 | 对应知识 |
|---|---|
| [06.1 文档解析与切块](./01-%E6%96%87%E6%A1%A3%E8%A7%A3%E6%9E%90%E4%B8%8E%E5%88%87%E5%9D%97/README.md) | [agent_learning · 解析、切块与来源](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/02_document_loading.md) |
| [06.2 Embedding 与向量检索](./02-Embedding%20%E4%B8%8E%E5%90%91%E9%87%8F%E6%A3%80%E7%B4%A2/README.md) | [agent_learning · Embedding 和相似度](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/03_embeddings_vectordb.md) |
| [06.3 Owned Knowledge 与知识地图](./03-Owned%20Knowledge%20%E4%B8%8E%E7%9F%A5%E8%AF%86%E5%9C%B0%E5%9B%BE/README.md) | [agent_learning · 知识库隔离与检索策略](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/04_retrieval_strategies.md) |
| [06.4 Workspace 代码索引](./04-Workspace%20%E4%BB%A3%E7%A0%81%E7%B4%A2%E5%BC%95/README.md) | [agent_learning · 代码符号与增量索引](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_23_coding_agent/02_code_understanding.md) |

## v1 参考

- [05-知识库与代码理解](../../my-agent-flow/05-知识库与代码理解/README.md)
- 用法：v1 第 05 部分：切块、向量、owned knowledge、代码索引。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
