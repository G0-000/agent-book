# 第 06.1 章　文档解析与切块



[章节目录](../README.md#章节) · [agent_learning · 解析、切块与来源](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_rag/02_document_loading.md)

**知识点**　解析把文件变成文本，切块把文本变成检索单位。段落号、文件名或页码让引用可以回到原文。

**动手观察**　给 06 篇样本前面多插一段，核对命中的段落号变了、正文仍然正确。对照原仓解析器怎样传递文档元数据。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

把有标题和长段落的文档切成可还原来源的片段。

- 解析将文件转成文本。
- 分块要在语义边界和预算之间取舍。
- 重叠保留跨块上下文，标题和字符位置服务于引用与排错。

## 2. 最小调用链

EvoFlow 的知识库上传入口校验数据集和空文件，service 交给 process_file，再经 parse_file、分段与索引整理写入。processor 记录 parsing、chunking、embedding、ready 或 error。

**EvoFlow 阅读顺序**

1. [`upload_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/knowledge.py#L184)
2. [`process_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/processor.py#L40)
3. [`parse_file`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/parser.py#L61)
4. [`chunk_text`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/knowledge/chunker.py#L37)

### 本章实现：01-文档解析与切块 {#implementation}

按顺序完成：在 `my-agent-flow/backend/packages/harness/myagentflow/knowledge/chunker.py` 创建或修改 `_make_chunk`，将紧接着的代码写入该模块；从仓库根目录运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch05_01_chunker.py -q`，确认每块字符区间落在原文内；超长段落切出的块保留重叠。


my-agent-flow/backend/packages/harness/myagentflow/knowledge/chunker.py

```python
def _make_chunk(parts: list[str], char_start: int, char_end: int) -> dict:
    """把累计的段落拼成一个块，并补齐 token 与字符区间。"""
    content = "\n\n".join(part for part in parts if part).strip()
    return {
        "content": content,
        "token_count": _count_tokens(content),
        "char_start": max(0, int(char_start)),
        "char_end": max(0, int(char_end)),
    }
```

## 3. 仿写与练习

先跑仿写项目中的文本、Office 和切块用例。拿同一份双标题 Markdown 分别输入普通切块与 wiki 分块，记录标题、正文、字符范围。读 EvoFlow 的 chunk_text 并跟进超长段落分支，检查偏移是否可当成精确引用。

仿写代码对照见 [`h:knowledge/parser.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/parser.py)、[`h:knowledge/chunker.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/chunker.py)、[`h:knowledge/wiki_chunker.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/knowledge/wiki_chunker.py)、[`t:test_ch05_01_chunker.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_01_chunker.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch05_01_chunker.py -q
```

普通文本能复现分块，重叠和标题分别有断言。空文件、未知扩展名和超长段落需要各有预期。偏移若用于引用，取原文本对应区间复核。

## 5. 完整化

仿写覆盖解析、切块、索引元数据组件。本章用原仓上传入口学习状态流转，真实上传和格式降级需用各自的入口验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
