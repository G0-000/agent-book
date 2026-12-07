# 第 06.4 章　Workspace 代码索引



[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 代码符号与增量索引](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_23_coding_agent/02_code_understanding.md)

**知识点**　函数名、类型和导入关系适合结构化索引。文件变化后应更新受影响符号，并移除已删除的旧条目。

**动手观察**　跑代码索引用例，找出符号增加、更新或删除对应的断言；在原仓定位建索引与查询的入口。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

在一个小工作区找定义和调用方，并验证重建后旧符号消失。

- AST 或语法树生成结构化符号。
- 声明、引用和 import binding 是三类证据。
- 增量索引依靠文件变更判断并清除旧索引项。

## 2. 最小调用链

原仓从 store.build_index 追到文件索引和 extract_symbols，再看 search_index。读 watcher 了解目录变化从哪里进入。

**EvoFlow 阅读顺序**

1. [`build_index`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/code_index/store.py#L3771)
2. [`extract_symbols`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/code_index/symbols.py#L158)
3. [`search_index`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/code_index/store.py#L4761)
4. [`h:code_index/watcher.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/code_index/watcher.py)

## 动手复刻

1. 打开 `my-agent-flow/backend/packages/harness/myagentflow/code_index/symbols.py`，找到 `extract_symbols`；保留文件其余内容，按本章对应代码小节实现函数。
2. 依照「3. 代码创建」中的文件顺序完成其余相关改动。
3. 在 `my-agent-flow/backend` 目录执行「4. 测试」中的命令，核对：索引后按符号名能拿到准确的 path/line/kind。
## 3. 仿写与练习

用两个 Python 文件定义并调用一个函数，跟跑仿写的定义、引用和增量用例。把定义重命名，比较改名前后索引；给依赖目录放同名符号验证排除。

仿写代码对照见 [`h:code_index/symbols.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/symbols.py)、[`h:code_index/store.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/store.py)、[`h:code_index/internal_refs.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/code_index/internal_refs.py)、[`t:test_ch05_04_code_index.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch05_04_code_index.py)。

## 4. 测试

工作目录：现有仿写项目 `my-agent-flow/backend`。

执行目录：`my-agent-flow/backend`

```bash
uv --directory "my-agent-flow/backend" run pytest tests/chapters/test_ch05_04_code_index.py -q
```

搜索结果含路径或符号，调用方可定位；重建后无旧符号，依赖目录的内容不会干扰结果。

## 5. 完整化

仿写仓覆盖 Python 组件。EvoFlow 的 Tree-sitter 多语言、LSP、混合检索、异步构建与索引租约可以在 store 和测试目录继续追。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
