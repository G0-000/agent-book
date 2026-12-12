# 04 临时注入 system

| 项 | 值 |
|---|---|
| 代码路径 | `backend/packages/harness/agentflowbot/agents/lead_agent/messages.py` |
| 文件角色 | 把拼好的 system prompt 插到本次调用的消息列表最前，不改历史 |
| 被谁调用 | 01.4 的单轮图（状态 → 模型入参）、01.6 的 HTTP 路由 |
| 依赖 | `langchain_core.messages` 的 `BaseMessage` / `SystemMessage` |
| 对应 EvoFlow | `agents/middlewares/dynamic_system_prompt_middleware.py` 的 `wrap_model_call` → `request.override(system_message=...)`（463） |
| 本章位置 | 第 4 个文件，最后接《05 测试八个用例》 |

## 1. 它解决什么问题

Agent 的 `state["messages"]` 在 LangGraph 里是累加的：每轮 `add_messages` 都把新消息接到尾部。如果 system 也进 `state`，第二轮历史里就有两条 system、第三轮三条，越聊越贵，而且系统提示词会被历史里的旧版本污染。

EvoFlow 的做法：system 不进 `AgentState`，在 `wrap_model_call` 里用 `request.override(system_message=...)` 临时替换——**模型看得到，检查点里没有**。

本章没有中间件，用一个纯函数模拟同样语义。

## 2. 完整代码

**完整文件，整段覆盖**：`backend/packages/harness/agentflowbot/agents/lead_agent/messages.py`

```python
"""把 system prompt 临时插到消息列表最前面：调用时给，不写进历史。

为什么单独成文件：
    「system 每轮加、但不存」这件事和 prompt 文案无关。放这里，01.4 的图、
    01.6 的 HTTP 路由都能直接复用；测试也能不起图就验证这条规则。

与 EvoFlow 的关系：
    EvoFlow 在 `agents/middlewares/dynamic_system_prompt_middleware.py` 的
    `wrap_model_call` 里 `request.override(system_message=SystemMessage(...))`——
    模型看到的是新 system，但 AgentState 的 messages 里没有它，所以历史不会累积。
    本章没有中间件，用一个纯函数模拟同样语义：返回新列表，不改入参。
"""

from __future__ import annotations

from collections.abc import Sequence

from langchain_core.messages import BaseMessage, SystemMessage


def messages_for_model(
    history: Sequence[BaseMessage],
    system_prompt: str,
) -> list[BaseMessage]:
    """返回本次调用要发给模型的消息列表：system 在最前，后面是历史。

    三条保证：
        1. 返回值是新列表，入参 history 不会被改（图/检查点里存的是原列表）。
        2. 一次调用只插入一条 SystemMessage，不会因为调用多次而叠加。
        3. system_prompt 为空时不插 SystemMessage，原样复制历史（stub/调试场景）。

    Args:
        history: 会话历史，通常是 [HumanMessage, AIMessage, ...]。
        system_prompt: 已经拼好的 system 文本。

    Returns:
        新的消息列表；元素仍是原来的对象引用，没有深拷贝。
    """
    if not system_prompt:
        return list(history)
    return [SystemMessage(content=system_prompt), *history]
```

## 3. 调用关系

```text
01.4 graph（下一章）
  ├── state["messages"] 里只有 Human/AI/Tool
  └── model.invoke( messages_for_model(state["messages"], system_prompt) )
                                    ↑ 本文件
                                    返回 [SystemMessage(system), *history]
```

| 入参 | 类型 | 说明 |
|---|---|---|
| `history` | `Sequence[BaseMessage]` | 会话历史，通常不含 system |
| `system_prompt` | `str` | `build_system_prompt()` 的输出；空串表示不加 |

返回：`list[BaseMessage]`，新列表，元素仍是原对象引用（不深拷贝）。

**顺序反了会怎样**：如果返回 `[*history, SystemMessage(...)]`，system 排在最后，多数模型会把最近的 system 当覆盖规则、但也有实现只认第一条；两种行为都不稳定。system 必须排在第 0 位。

## 4. 知识点

### 4.1 「临时插入」和「存进 state」差在哪

| | 临时插入（本章） | 存进 `state["messages"]` |
|---|---|---|
| 模型能看到 | 是 | 是 |
| 检查点里有 | 否 | 是 |
| 第 2 轮历史条数 | 原来的 + 1 条临时 | 2 条 system 累积 |
| 改 prompt 后旧会话 | 立刻生效 | 旧 system 还在历史里，与新的一份并存 |
| token 成本 | 每轮 1 份 | 每轮 N 份（N=轮数） |

第 3 行是最要命的：改 prompt 是为了修行为，但旧会话里的旧 system 还在，模型会收到互相矛盾的两套规则。

### 4.2 为什么 `return list(history)` 而不是直接返回 `history`

两个原因：

1. 调用方可能往里 append（比如拼 ToolMessage），直接返回入参会把 `state["messages"]` 原地改掉；
2. 测试要能断言「原列表长度不变」，这是「system 没写进历史」的证据。

注意：`list(history)` 是浅拷贝，消息对象本身共享。这没问题——`BaseMessage` 是不可变的（pydantic frozen），共享不会互相污染。

### 4.3 为什么空 prompt 要单独分支

如果无条件插 `SystemMessage(content="")`，模型会收到一条空 system。有些模型对此直接报错，有些会把它当成「没有规则」从而忽略后面的话。空串是 stub / 调试场景，显式处理成「不加」。

### 4.4 为什么不用 LangChain 的 `ChatPromptTemplate`

`ChatPromptTemplate` 也能拼 system + history，但它把「消息列表的构造」和「模板字符串」绑在一起，而且要在图里当 Runnable 串起来。本章只要能测的纯函数：进 `list[BaseMessage]`，出 `list[BaseMessage]`，不依赖 LCEL 的运行时。

等到 01.5 接真实模型、01.6 上 HTTP，再考虑要不要换成 `ChatPromptTemplate`——那时有真实的 `Runnable` 链需要它。

## 5. 自己动手验证

```bash
cd /Users/main/AgentFlowBot/backend
.venv/bin/python3.12 -c "
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from agentflowbot.agents.lead_agent.messages import messages_for_model
h = [HumanMessage(content='first'), AIMessage(content='ok')]
out = messages_for_model(h, 'SYSTEM')
print([m.type for m in out], len(h))
out2 = messages_for_model(h, 'SYSTEM')
print([m.type for m in out2], sum(isinstance(m, SystemMessage) for m in out2))
print([m.type for m in messages_for_model(h, '')])
"
```

期望：`['system','human','ai'] 2` → `['system','human','ai'] 1` → `['human','ai']`。

## 6. 常见错误

| 现象 | 原因 | 修法 |
|---|---|---|
| 第 5 轮时历史里 5 条 system | 把 system 塞进了 `state` | 只在调用前插，state 里不存 |
| `len(history)` 越调越大 | 返回了入参本身 | `return list(history)` |
| 模型第一句就答偏 | system 排在末尾 | 固定 `[SystemMessage, *history]` |
| 模型报「空消息」错误 | 空 prompt 也插了 SystemMessage | `if not system_prompt: return list(history)` |
| 改了 prompt 但老会话行为不变 | system 存在检查点里 | 同上，临时注入 |
