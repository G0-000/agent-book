# 第 01.5 章　工具调用循环

[章节目录](../README.md#章节) · **开始学习从这里进 → [学习卡 01.5](./学习卡-01.5.md)** · 上一章：[01.4 单轮 Agent 图](../04-单轮%20Agent%20图/README.md) · 下一章：[01.6 流式输出、重试与中断](../06-流式输出、重试与中断/README.md)

**一句话**：模型说「我要读 release.md」，图就去执行、把结果塞回去、再问模型一次；重复到模型不再要工具为止，最多 4 轮。

本章**改 3 个文件**（`agents/state.py`、`agents/lead_agent/graph.py`、`cli/main.py`）、**新建 4 个代码文件 + 2 个测试文件**，收口线原门槛为 38 项，另加 2 项同步终态回归，累计 **40 passed**。

## 0. 前置与目录结构

**前置**：01.4 的 `build_graph()` / `run_once()`（本章整体覆盖 `graph.py`）、01.4 的 `fakes.py`。

**本章结束后你能**：

- 说清 ReAct 循环的三条不变量：只认最后一条 AI 的 `tool_calls`、每条 call 必须有配对的 `ToolMessage`、工具异常不炸图
- 看着图跑完 `ai → tool → ai` 三条消息，能指出哪条是模型要工具、哪条是工具结果
- 用 `read_note` 读到文件，并知道为什么 `../` 读不出去
- 造一个死循环的模型，看它 2 轮后被 `max_steps` 拦下

**本章目录结构**（相对 `AgentFlowBot/`；✅ 已有，⏩ 新建，✏️ 追加/覆盖）

```text
AgentFlowBot/
└── backend/
    ├── packages/harness/agentflowbot/
    │   ├── agents/
    │   │   ├── ✏️ state.py                    加 tool_rounds / stopped 两个字段
    │   │   └── lead_agent/
    │   │       └── ✏️ graph.py                整体覆盖：双节点 + 两条条件边
    │   ├── tools/
    │   │   ├── ⏩ __init__.py                  空（包标记）
    │   │   ├── ⏩ registry.py                  ToolSpec / ToolRegistry / default_registry
    │   │   └── builtin/
    │   │       ├── ⏩ __init__.py
    │   │       └── ⏩ read_note.py             make_read_note：带边界检查的读文件
    │   └── cli/
    │       └── ✏️ main.py                      run_agent 传 tools=default_registry()
    └── tests/
        └── agents/
            ├── ⏩ test_ch01_05_tools.py         6 个用例
            └── ⏩ test_ch01_05_final_answer.py  2 项终态回归
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 1 | `tools/registry.py` | 名字 → 描述 → schema → 实现的表；`schemas()` 给 `bind_tools` | `tools/__init__.py` 的 `get_available_tools(...)`（汇总 `BaseTool`） |
| 2 | `tools/builtin/read_note.py` | 第一个工具：读笔记 + 目录穿越防护 + 截断 | `tools/builtins/*` 的文件类工具（resolve + root 校验 + 读取上限） |
| 3 | `agents/lead_agent/graph.py`（覆盖） | model ↔ tools 双节点、两条条件边、`DEFAULT_MAX_STEPS=4` | `agents/lead_agent/agent.py:1517` 的 `create_agent(...)` 内部那张 ReAct 图 |
| 4 | `agents/state.py`（+2 字段） | `tool_rounds`、`stopped` | `agents/thread_state.py::ThreadState` 里的控制字段 |
| 5 | `tests/agents/test_ch01_05_tools.py` | 6 个用例，一条不变量一个 | 无 |

## 1. 功能与知识点

### 1.1 循环长什么样

```text
invoke({"messages":[Human("现在什么版本")]})
        │
        ▼
   ┌─────────┐  最后一条 AI 没有 tool_calls
   │  model  │ ──────────────────────────────→ END
   └─────────┘
        │ 最后一条 AI 有 tool_calls
        ▼
   ┌─────────┐  逐条执行 → 每条一个 ToolMessage
   │  tools  │ ──→ model（除非 stopped）
   └─────────┘
```

一次带工具的完整对话，state 里长这样：

```text
['human', 'ai', 'tool', 'ai']
  问题     要工具   工具结果  最终回答
```

### 1.2 三条不变量（本章真正的考点）

| # | 不变量 | 违反的后果 | 本章对应 |
|---|---|---|---|
| 1 | 只看**最后一条**消息、且必须是 `AIMessage` | 拿「任意一条 AI 有 tool_calls」判断 → 早先已应答的调用被当成新请求，图反复进 tools | `route_after_model` |
| 2 | 每条 `tool_call` 都要有一条 `ToolMessage`，`tool_call_id` 逐字对齐 | 厂商 400：`tool_call_id` 未配对；本地版直接报错 | `_tool_message`、上限分支也要应答 |
| 3 | 工具异常转成错误文本，不抛出去 | 一个工具 bug 让整个请求 500；堆栈泄漏本地路径 | `call_tools` 的 `except` |

### 1.3 工具 schema 长什么样

```json
{
  "name": "read_note",
  "description": "读取笔记目录下某个 .md 文件的全文。需要查资料、引用笔记内容时用。",
  "parameters": {
    "type": "object",
    "properties": {"path": {"type": "string", "description": "相对笔记目录的文件名，例：release.md；不要传绝对路径"}},
    "required": ["path"]
  }
}
```

模型只看这三样，看不到 Python 函数。

### 1.4 为什么错误也要回灌给模型

工具失败有三种：点名不存在、参数不对、实现抛异常。三种都**不是程序 bug**，是模型该知道的事实：

- 「没有 read_note 这个工具，可用的是 X、Y」→ 模型换工具
- 「文件不存在：chapter9.md」→ 模型换文件名或直接答
- 「已达最大工具轮次 4」→ 模型收手，给结论

如果直接抛异常终止，前两种模型永远学不会；第三种直接超时。

## 2. 最小实现 {#implementation}

**顺序不许换**：先加状态字段 → 再写工具表 → 再写一个工具 → 再改图 → 最后测试。

### 2.1 六步

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `state.py` 加 `tool_rounds` / `stopped` | `graph.invoke` 不报 schema 错 | `agents/thread_state.py:77`（控制类字段怎么放） |
| 2 | `tools/registry.py` | `registry.schemas()` 返回三个键 | `tools/__init__.py::get_available_tools` |
| 3 | `tools/builtin/read_note.py` | 读得到文件、`../` 读不到 | `tools/builtins/` 的文件类工具 |
| 4 | `graph.py` 加 `tools` 节点 | 一轮工具后 state 是 human/ai/tool/ai | `create_agent` 内部的 tools 节点 |
| 5 | 加两条条件边 | 不要工具时第一轮就结束 | `create_agent` 内部的 `should_continue` 判定 |
| 6 | 6 个用例 | `make test` 40 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `tools/registry.py` | [01 工具表](./01-工具表.md) | `ToolSpec`、`ToolRegistry`、`default_registry` |
| `tools/builtin/read_note.py` | [02 读笔记工具](./02-读笔记工具.md) | `make_read_note`、`MAX_NOTE_CHARS` |
| `agents/state.py` + `graph.py` | [03 图加工具分支](./03-图加工具分支.md) | `build_graph`、两个路由、`DEFAULT_MAX_STEPS` |
| `tests/agents/test_ch01_05_tools.py` | [04 测试-六个用例](./04-测试-六个用例.md) | 6 个用例 |

### 2.3 三个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 工具定义用 dataclass + dict vs `BaseTool` | dataclass + dict | 少了 `args_schema` 的类型校验、异步、回调 | 03 篇做真工具生态时换 `BaseTool` |
| 轮次上限 4 | 硬编码常量 | 复杂任务不够用 | 02 篇做预算时按 token 动态算 |
| 错误回灌成文本 | 文本 | 模型可能把错误当成「事实」引用 | 03 篇加 `error_recovery` 中间件 |

## 3. 内嵌测试

### 3.1 覆盖矩阵（6 个用例）

| # | 用例 | 挡什么错 | 关键断言 |
|---|---|---|---|
| 1 | `test_tool_result_returns_to_model` | 工具结果没回灌 / id 没对齐 | `types == ['human','ai','tool','ai']`、`tool_call_id == 'call_1'`、内容含 `v1.3.70` |
| 2 | `test_no_tool_call_ends_immediately` | 无工具时也走 tools 节点（空转） | 只有两条消息 |
| 3 | `test_unknown_tool_becomes_error_message` | 点名不存在的工具就崩 | 错误文本以「错误：没有注册工具」开头，且列出 `read_note` |
| 4 | `test_tool_exception_becomes_error_not_crash` | 工具抛异常炸图 / 泄漏堆栈 | 含 `执行失败`、`RuntimeError`；不含 `Traceback` |
| 5 | `test_max_steps_stops_loop_with_answers` | 死循环 / 上限后有不配对的调用 | 执行恰好 2 轮；最后一条是「已达最大工具轮次 2」；ai_calls == tool 消息数 |
| 6 | `test_schemas_are_bound_without_func` | 把 `func` 也绑给模型 / schema 键多 | `set(bound[0]) == {'name','description','parameters'}` |

**原门槛 32 + 6 = 38；另加 2 项同步终态回归，累计 40 passed**。

## 4. 验收

```bash
cd AgentFlowBot/backend
make test                                   # 本章累计 40 passed
make lint                                   # All checks passed!
make run q="你好"                            # echo: 你好（默认 stub 不点工具）
```

手工走一次真工具（stub 不会点工具，所以用脚本驱动）：

```bash
cd AgentFlowBot/backend
mkdir -p notes && printf 'v1.3.70\n' > notes/release.md
.venv/bin/python3.12 -c "
import sys; sys.path.insert(0, 'tests')
from pathlib import Path
from langchain_core.messages import AIMessage, HumanMessage
from agents.fakes import ScriptedModel
from agentflowbot.agents.lead_agent.graph import build_graph
from agentflowbot.tools.builtin.read_note import make_read_note
from agentflowbot.tools.registry import ToolRegistry
reg = ToolRegistry(); reg.register(make_read_note(Path('notes')))
m = ScriptedModel([AIMessage(content='', tool_calls=[{'name':'read_note','args':{'path':'release.md'},'id':'c1'}]), AIMessage(content='版本 v1.3.70')])
g = build_graph(m, tools=reg)
s = g.invoke({'messages':[HumanMessage(content='什么版本')]})
print([x.type for x in s['messages']]); print(s['messages'][2].content)
"
```

期望：`['human', 'ai', 'tool', 'ai']` / `v1.3.70`。

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 1 状态字段 | ✅ | `state.py` 三个键 |
| 2 工具表 | ✅ | `registry.py`；用例 6 |
| 3 read_note | ✅ | `read_note.py`；用例 1、3、4 |
| 4 tools 节点 | ✅ | `graph.py`；用例 1 |
| 5 条件边 + 上限 | ✅ | 用例 2、5 |
| 6 测试 | ✅ | 6 passed |

## 5. 完整化与边界

### 5.1 坑：状态里没声明的键会被静默丢掉

第一版 `call_tools` 返回 `{"messages": [...], "stopped": True}`，但 `AgentState` 里没有 `stopped`。图不报错，`route_after_tools` 里 `state.get("stopped")` 永远 `None` → 永远回 model → 无限循环，直到 `GraphRecursionError`（上限 10000）。

这条坑的修法只有一句：**return 里出现的每个键，先回 state.py 声明**。

### 5.2 坑：`add_messages` 按 id 去重，同一条消息不能重发 {#audit-receipt-pairs}

`ScriptedModel.repeat_last` 第一版直接返回 `self.replies[0]`（同一个 `AIMessage` 对象）。`add_messages` 认为「这是对已有消息的更新」，state 不增长 → `last` 永远是那条旧的 → 路由一直判「要工具」→ 同样跑到递归上限。修法：每次都新建 `AIMessage`。

### 5.3 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 工具并发执行 | 单工具单线程够验证循环 | 03 篇 |
| 工具结果落库 | state 只留内存 | 02 篇（持久化） |
| `bind_tools` 失败重试 | 配置错误该早暴露 | 01.6（重试只覆盖瞬时错误） |
| 中间件（权限、日志、预算） | 循环骨架都还没有 | 03.2 |
| 非 `read_note` 的工具 | 一个就够证明循环 | 03 篇 |

### 5.4 与 EvoFlow 的差异（记账）

| 项 | EvoFlow | 本章 | 何时补齐 |
|---|---|---|---|
| 图的装配 | `create_agent()` 预置（`agent.py:1517`） | 手写 `StateGraph` | 不补：本机 `langchain.agents` 导入失败（缺 `langgraph.runtime.ExecutionInfo`） |
| 工具类型 | `BaseTool`（带 `args_schema`、可 `ainvoke`） | `dataclass` + dict schema | 03 篇 |
| 工具数量 | 几十个，按能力分文件 | 1 个 `read_note` | 03 篇 |
| 上限控制 | 中间件 + 预算 + 检查点 | `max_steps=4` | 01.6 只做重试；预算在 02 篇 |
| 图缓存 | `graph_cache.py`（LRU 12） | 每次 `build_graph` | 09 篇 |
| 状态字段 | `ThreadState` 十几个 | 三个（messages/tool_rounds/stopped） | 02 篇逐章加 |

### 5.5 下一章依赖

01.6 需要：`build_graph(...)` 能在「两个节点 + 条件边」上跑（流式事件要从这里冒出来）、`ScriptedModel`（要造「先要工具再答」的剧本）、`max_steps`（中断要能验证「停在半路」）。
