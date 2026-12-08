# 第 01.4 章　单轮 Agent 图

[章节目录](../README.md#章节) · [agent_learning · 图与停止条件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/04_conditional_routing.md)

**知识点**　节点处理状态，边决定下一步。条件边读取模型结果，就可以在「交付回答」和「执行工具」间切换。

**动手观察**　看本章测试：无 checkpointer 时验证单轮；带 `thread_id` 时验证历史累积；最后观察工厂模型如何接上 Prompt 和图。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 03.3 章建好 `backend/packages/harness/myagentflow/(未找到相对目标路径)`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：单轮调用返回新 `AIMessage`；同 thread 第二轮模型输入有 3 条（首轮 user、首轮 assistant、第二轮 user），图状态返回 4 条（再加第二轮 assistant）。随后用工厂创建的离线模型接入 Prompt 和图，验证完整调用链。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── agents/
    │               └── lead_agent/
    │                   └── graph.py    ← 本章新建/修改
    └── tests/
        └── agents/
            └── test_ch01_04_graph_minimal.py    ← 本章测试
```

## 1. 功能与知识点

### 功能

最小 Agent 图只有两个节点边界：入口 `START` 和一个模型节点 `call_model`，出边直接 `END`。

1. **无工具也能跑**：不传 `tools` 时不建 `tools` 节点，图只有一段。
2. **有记忆**：传 `checkpointer` 时同 `thread_id` 的第二轮能看到第一轮消息。
3. **有 system**：传 `system_prompt` 时每轮临时插在最前面。
4. **上下文策略**：基础图不自行裁剪；第02.2–02.3篇把 `prepare_context()` 和有限续写包成模型适配器后传入本图。

`/api/chat` 用的就是这个图：`build_graph(model, get_checkpointer(), tools=..., ...)`。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 图只负责编排 | 节点里只做「拼 system → 调模型」 | `call_model` 的全部逻辑 |
| 状态是消息列表 | `MessagesState` 的 `messages` 通道 | 节点返回 `{"messages": [reply]}` |
| 历史由 checkpointer 管 | 不传则无状态单轮 | `test_single_turn` 的消息只有 2 条 |
| system 不落历史 | 拼在局部变量 `messages`，不回写状态 | 第二轮 messages 里没有 system 累积 |
| 先建立最小闭环 | 本章先建立图与工厂模型接线 | 第02.3篇用适配器接入预算与续写 |

**最小验收**：单轮调用返回新 `AIMessage`；同 thread 第二轮模型输入有 3 条（首轮 user、首轮 assistant、第二轮 user），图状态返回 4 条（再加第二轮 assistant）。随后用工厂创建的离线模型接入 Prompt 和图，验证完整调用链。

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:agents/lead_agent/graph_cache.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/graph_cache.py)

先修知识与实验：[agent_learning · 图与停止条件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/04_conditional_routing.md) · [篇级代码](../../01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的图在 `call_model` 前后还有预算裁剪、工具路由、审批、记忆检索和事件发射。01.4只做「system + 模型调用」；01.5加入工具路由，01.6把图事件转成SSE，第02篇再加入上下文适配器。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[START] --> B[call_model]
    B --> C[可选 SystemMessage + history]
    C --> D[model.invoke]
    D --> E[返回 messages: AIMessage]
    E --> F[END]
```

### 3.1 节点函数

01.3 已安装 `langchain-core`、`langgraph` 并创建 Prompt。接续同一练习目录，在同一个 `graph.py` 中实现本章图；工厂返回的离线模型必须使用 LangChain 的 `AIMessage`，才能被 `MessagesState` 正确合并。
my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py

```python
# 文件：myagentflow/agents/lead_agent/graph.py
# 作用：最小单轮图 —— START -> call_model -> END。本章只验证「调一次模型并把回复写回状态」。
# 约束：01.3 的 build_graph 是参数 system_prompt="" 的版本；本章把它升级为可接 checkpointer。
from langchain_core.messages import SystemMessage
from langgraph.graph import END, START, MessagesState, StateGraph

def build_graph(model, checkpointer=None, system_prompt: str = ""):
    """编译并返回图。model 需实现 invoke(messages)->AIMessage；checkpointer 为空则不保存会话。"""
    graph = StateGraph(MessagesState)            # 状态只有 messages 一个 channel

    def call_model(state: MessagesState):
        messages = list(state["messages"])        # 复制，避免改动原始 state
        if system_prompt:
            # system prompt 只在本次调用前临时插入，不写回 state，因此不会进入会话历史
            messages = [SystemMessage(content=system_prompt), *messages]
        reply = model.invoke(messages)            # 真正的模型调用（或测试替身）
        # 只返回「新增」的消息；MessagesState 的 reducer 会负责追加到列表末尾
        return {"messages": [reply]}

    graph.add_node("call_model", call_model)
    graph.add_edge(START, "call_model")           # 入口边：一开始就进 call_model
    graph.add_edge("call_model", END)             # 出口边：调完即结束（单轮）
    return graph.compile(checkpointer=checkpointer)
```

这个闭环只要求传入对象实现 `invoke(messages)`。这里没有「读文件、查数据库、写日志」等副作用；工具节点和检查点由后续小节逐步增加。

### 3.2 无工具与有工具的分叉

下面只展示图边的变化，用于说明 01.5 会插入的位置；本章最小实现保持无工具，不要复制这段依赖 `tools`、`call_tools` 和 `route_after_model` 的片段。

my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py
```python
# 有工具时把图从「单节点」升级为「模型 <-> 工具」循环（完整版见 01.5）。
if tools is not None:
    graph.add_node("tools", call_tools)                                   # 工具节点：执行 tool_calls
    # 条件边：模型说完后由 route_after_model 决定去 tools 还是直接 END
    graph.add_conditional_edges("call_model", route_after_model, {"tools": "tools", END: END})
    graph.add_edge("tools", "call_model")                                  # 工具结果回灌给模型，形成循环
else:
    graph.add_edge("call_model", END)                                      # 无工具：单轮结束
```

单轮图不是「工具图的简化参数版」，而是编译时就不加节点：少一个节点就少一条边，路由逻辑不存在。

### 3.3 失败点

- 模型抛异常：图不吞异常，交给 `stream_graph` 转 error 事件。
- 空回复：`AIMessage(content="")` 照常入状态；是否算失败由路由层的 `_safe_append` 决定（空文本不写库）。
- checkpointer 打不开：图编译阶段失败，`/health` 也会报 degraded。

在与 01.1 相同的练习根目录创建测试目录：

```bash
mkdir -p backend/tests/agents
```

my-agent-flow/backend/tests/agents/test_ch01_04_graph_minimal.py
```python
# 文件：backend/tests/agents/test_ch01_04_graph_minimal.py
# 验证点：① 无 checkpointer 的单轮调用；② 同一 thread_id 第二次调用能看到历史（靠 checkpointer）；
#         ③ 01.1 的工厂 + 01.3 的 prompt + 本章的图能离线串起来。
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from myagentflow.agents.lead_agent.graph import build_graph

class EchoModel:
    """测试替身：记录每次收到的消息，回复「echo: + 最后一条用户消息」。"""

    def __init__(self):
        self.calls = []

    def invoke(self, messages):
        self.calls.append(list(messages))
        return AIMessage(content="echo: " + messages[-1].content)

def test_single_turn_without_checkpoint():
    model = EchoModel()
    graph = build_graph(model)                       # 不传 checkpointer
    result = graph.invoke({"messages": [HumanMessage(content="你好")]})
    assert result["messages"][-1].content == "echo: 你好"   # 回复已追加到状态
    assert len(model.calls[0]) == 1                         # 模型只收到 1 条（没有历史）

def test_same_thread_restores_dialogue_history():
    model = EchoModel()
    graph = build_graph(model, InMemorySaver())      # 内存 checkpointer：按 thread_id 保存状态
    config = {"configurable": {"thread_id": "t1"}}   # 两次调用用同一个 thread_id
    graph.invoke({"messages": [HumanMessage(content="一")]}, config)
    result = graph.invoke({"messages": [HumanMessage(content="二")]}, config)
    # 第二次模型收到 3 条：第一轮 user、第一轮 assistant、第二轮 user
    assert len(model.calls[1]) == 3
    assert [message.content for message in model.calls[1]] == ["一", "echo: 一", "二"]
    # 最终状态 4 条：再加第二轮 assistant 回复
    assert len(result["messages"]) == 4

def test_factory_prompt_and_graph_work_together_offline():
    # 章节串联测试：用 01.1 的离线模型 + 01.3 的 prompt 跑本章的图
    from langchain_core.messages import SystemMessage

    from myagentflow.agents.lead_agent.prompt import build_system_prompt
    from myagentflow.config.app_config import AppConfig
    from myagentflow.config.model_config import ModelConfig
    from myagentflow.models.factory import create_chat_model

    config = AppConfig(
        models=[ModelConfig(name="offline", model="offline", vendor="stub")],
        primary_model="offline",
    )
    model = create_chat_model(config=config)         # vendor=stub → 得到离线替身，不花 token
    seen = []
    original_invoke = model.invoke

    def record(messages):                            # 包一层，记录图实际传给模型的消息
        seen.append(list(messages))
        return original_invoke(messages)

    model.invoke = record
    prompt = build_system_prompt()
    graph = build_graph(model, system_prompt=prompt)
    result = graph.invoke({"messages": [HumanMessage(content="你好")]})

    assert isinstance(seen[0][0], SystemMessage)         # 第一条必须是 system
    assert "先给结论" in seen[0][0].content                # 且内容来自 01.3 的身份规则
    assert result["messages"][-1].content == "echo: 你好"  # 替身的回显作为最终回复
```

从与 01.1 相同的练习根目录运行；依赖已由 01.3 安装：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_04_graph_minimal.py -q
```

预期 `3 passed`。第三个用例从 01.1 的 `create_chat_model` 创建离线模型，经 01.3 的 `build_system_prompt` 注入 01.4 的图，再收到 `AIMessage` 回答；整个链路不访问网络。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `agents/lead_agent/graph.py` | 建图与模型节点 | `build_graph`、`call_model` |
| 2 | `runtime/streaming.py` | 把图事件转 SSE | `stream_graph` |
| 3 | `app/gateway/routers/chat.py` | 装配 checkpointer/system/context | `build_graph(...)` 调用处 |
| 4 | `backend/tests/agents/test_ch01_04_graph_minimal.py` | 单轮、同线程历史及工厂到图接线 | `test_single_turn_without_checkpoint`、`test_same_thread_restores_dialogue_history`、`test_factory_prompt_and_graph_work_together_offline` |

### 3.4 为什么用 `MessagesState` 而不是自定义状态

`MessagesState` 的 `messages` 通道带 `add_messages` reducer：节点返回一条 `AIMessage`，会被追加而不是覆盖。自定义状态要自己实现 reducer，容易写成「覆盖历史」。

### 3.5 编译时注入 checkpointer

my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py
```python
# compile 时把 checkpointer 绑进图；之后 invoke 时通过 config 里的 thread_id 读写检查点。
return graph.compile(checkpointer=checkpointer)
```

`checkpointer=None` 也能编译：LangGraph 允许无状态图。这个口子很重要——单元测试不该被迫建 SQLite 文件。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_single_turn_without_checkpoint` | 一轮 invoke 输入输出契约 |
| 接线 | `test_same_thread_restores_dialogue_history` | 模型输入 3 条历史消息，图状态含 4 条消息 |
| 工厂到图 | `test_factory_prompt_and_graph_work_together_offline` | 工厂模型接受 system/user 消息并返回可合并的 `AIMessage` |

### 4.2 运行

从与 01.1 相同的练习根目录运行：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_04_graph_minimal.py -q
```

本章代码和两个用例都写在正文中；不依赖仓库内端到端测试。

### 4.3 完整测试文件（可直接保存后运行）

`backend/tests/agents/test_ch01_04_graph_minimal.py` 不在 my-agent-flow 仓库中（审计登记的是练习目录里的最小测试，正文 §4 已给出代码）。

## 5. 验收

### 5.1 验收

从 01.1 建立的练习根目录运行；`PYTHONPATH` 和测试路径均相对于该目录：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_04_graph_minimal.py -q
```

预期：`3 passed`。失败时先查：`checkpointer` 是否传了同一个实例、`thread_id` 是否一致、模型替身是否实现 `invoke` 并返回 `AIMessage`。

### 5.2 空目录验收命令

```bash
cd <练习根目录>
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/agents/test_ch01_04_graph_minimal.py -q
```

预期：全部通过。失败先看 §4 的断言对应 §3 哪一行。

## 6. 完整化与边界

1. **错误/空回复策略**：空回复现在照常进状态；应区分「模型说完了」和「模型返回空」。
2. **多节点编排**：单轮图是基线；01.5 加工具节点，04.3 加事件与取消。
3. **图级超时**：整轮超时应在图外（路由/流）控制，节点内部不自设 timeout。
4. **状态快照 API**：`read_thread_state` 只给最小快照，前端要「图跑到哪一步」还需要节点级事件。
5. **并行工具**：`call_tools` 现在顺序执行，独立工具可并发。
6. **子图**：为后续多 Agent 预留 `subgraph` 入口，本章不做。

每项都要有独立测试；当前只完成最小单轮。

### 6.1 本章不做什么

- 不做工具循环（01.5 的 `tools` 节点才是）。
- 不做错误分类与重试；异常原样抛给流层。
- 不做图级超时、不做并行工具。
- 不做「消息表 → 图状态」重建。

### 6.2 下一章依赖

01.5 会在 `call_model` 与 `END` 之间插 `tools` 节点；`route_after_model` 的判断必须只看最后一条 `AIMessage` 的 `tool_calls`，不能看历史里有没有工具调用。
