# 03 篇练习工程阶段基线

> **第二工程起点**　完成 AgentFlowBot 06.6 后，在另一个空目录开始本页，按 1–6 节保存配置、骨架和测试，然后进入 [07.1 计划解析](../07-编排与多%20Agent/01-Plan%20解析与目标图/README.md)。文件名保留历史编号。

本页提供 my-agent-flow 的独立运行骨架。从两个包的入口、状态和配置约定入手，每个文件都可按下文创建。保留原 AgentFlowBot 及其测试，分别在两个 backend 中运行。

## 进入第二个工程前

01–06 在 AgentFlowBot 学过 CLI、消息、工具和知识检索。这里重建配置、应用工厂与异步图：导入根是 myagentflow，命令行换成 HTTP 工厂，图状态独立于第一工程的 CLI 历史。07.1 的计划解析只接收 Markdown 字符串；前一工程的 SQLite 或向量索引不需要迁移。

调用没有 `yield` 的 `async def` 函数会得到协程，用 `await` 等它完成。本页的 `stream_graph` 含有 `yield`，调用得到异步生成器，用 `async for` 逐帧读取。同步阻塞操作仍会占用事件循环。取消通常在等待点传播，应在`finally`中释放资源，并继续传播`CancelledError`。把同步工作放入线程可避免阻塞事件循环，但取消等待不保证线程已经停下。对照 [Python 协程与任务文档](https://docs.python.org/3.12/library/asyncio-task.html)，先读本页 `history.py` 的 `invoke_for_turn`：`pending` 记录尚未配对的工具调用 ID。再读 `stream_graph`：它在取得图事件后及图耗尽时读取业务取消位。这个函数产出 SSE 帧；提前关闭响应迭代器和释放线程资源属于消费方。资料查阅于2026-12-28。

后续以块前路径为准。完整文件包含该阶段需要的全部导入，整文件替换时一起更新；diff 块只在已有文件的对应上下文增删行，不能把两个阶段的顶部导入拼在一起。注明追加的片段只接在指定文件末尾。六个篇级脚本均用 `uv run python scripts/…` 运行，按普通源码文件创建即可。

## 1. 从空目录初始化

在任意新目录创建 `my-agent-flow/backend`，目录结构如下。每个代码块都是该路径的完整初始文件；章节明确说“替换”时才整文件替换，明确说“追加/插入”时才按标注改动。

```text
my-agent-flow/
└── backend/
    ├── pyproject.toml
    ├── config.example.yaml
    ├── packages/harness/
    │   ├── pyproject.toml
    │   └── myagentflow/
    │       ├── __init__.py
    │       ├── agents/lead_agent/{__init__.py,state.py,history.py,graph.py}
    │       ├── context/model_request_token_estimate.py
    │       ├── config/{__init__.py,app_config.py}
    │       ├── models/{__init__.py,factory.py,providers/stub.py}
    │       └── runtime/{__init__.py,events.py,tool_batch.py,streaming.py}
    ├── app/gateway/main.py
    └── tests/{__init__.py,test_stage_baseline.py,test_stage_admission.py,chapters/}
```

历史工具实验使用 jsonschema。先保存下方全部文件和 §6 的两份自检，再在 my-agent-flow/backend 安装依赖、复制练习配置并验证基础模块：

```bash
uv sync --group dev
cp config.example.yaml config.yaml
PYTHONPATH=packages/harness uv run pytest tests/test_stage_baseline.py -q
```

`my-agent-flow/backend/pyproject.toml`

```toml
[project]
name = "my-agent-flow"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["myagentflow-harness", "fastapi>=0.115", "httpx>=0.28", "uvicorn>=0.34", "langchain-openai>=1.1"]

[dependency-groups]
dev = ["pytest>=8", "pytest-asyncio>=0.24", "ruff>=0.14"]

[tool.uv.workspace]
members = ["packages/harness"]

[tool.uv.sources]
myagentflow-harness = { workspace = true }

[tool.pytest.ini_options]
pythonpath = ["."]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

`my-agent-flow/backend/packages/harness/pyproject.toml`

```toml
[project]
name = "myagentflow-harness"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["langchain-core>=1.0", "langgraph>=1.0,<2", "pyyaml>=6", "jsonschema>=4.26,<5"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["."]
include = ["myagentflow*"]
```

`my-agent-flow/backend/config.example.yaml`

```yaml
# 离线阶段基线。03–10 的测试使用各章显式提供的假模型和 tmp_path。
app:
  name: my-agent-flow
  workspace: ./.workspace
chat:
  history_limit: 40
models:
  - name: offline
    provider: stub
    model: offline
```

## 2. 配置、离线模型与应用入口

这些公共模块是 03–10 测试装配用的基础。章节可以按本章知识点替换或扩展；测试默认只用 stub/fake，不需要 API key。

`my-agent-flow/backend/packages/harness/myagentflow/config/__init__.py`

```python
"""课程配置类型。"""
```

`my-agent-flow/backend/packages/harness/myagentflow/config/app_config.py`

```python
"""读取 YAML 配置；外部章节可以扩展 AppConfig 字段。"""
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class ChatConfig(BaseModel):
    history_limit: int = 40


class ModelEntry(BaseModel):
    name: str = "offline"
    provider: str = "stub"
    model: str = "offline"
    api_key: str = ""
    base_url: str = ""


class AppConfig(BaseModel):
    app: dict[str, Any] = Field(default_factory=dict)
    chat: ChatConfig = Field(default_factory=ChatConfig)
    models: list[ModelEntry] = Field(default_factory=lambda: [ModelEntry()])
    mcp: dict[str, Any] = Field(default_factory=dict)


def load_app_config(path: str | Path = "config.yaml") -> AppConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(raw)


_CONFIG: AppConfig | None = None


def get_app_config() -> AppConfig:
    """惰性加载 config.yaml；文件缺失时返回安全默认值。"""
    global _CONFIG
    if _CONFIG is None:
        import os
        path = Path(os.getenv("MYAGENTFLOW_CONFIG_PATH", "config.yaml"))
        _CONFIG = load_app_config(path) if path.is_file() else AppConfig()
    return _CONFIG


def set_app_config(config: AppConfig) -> None:
    global _CONFIG
    _CONFIG = config


def reset_app_config() -> None:
    """清除进程内覆盖/缓存；下次 getter 从当前路径重读或回到默认值。"""
    global _CONFIG
    _CONFIG = None
```

`my-agent-flow/backend/tests/test_stage_baseline.py`

```python
"""阶段基线自检：验证默认值、注入和重置后的惰性重读。"""
from myagentflow.config.app_config import (
    AppConfig,
    get_app_config,
    reset_app_config,
    set_app_config,
)


def test_config_reset_reloads_file_and_missing_file_uses_defaults(tmp_path, monkeypatch):
    """reset 后 getter 不返回 None；配置文件变化能在下一次读取时生效。"""
    config_path = tmp_path / "config.yaml"
    monkeypatch.setenv("MYAGENTFLOW_CONFIG_PATH", str(config_path))
    try:
        reset_app_config()
        assert get_app_config().chat.history_limit == 40

        config_path.write_text("chat:\n  history_limit: 12\n", encoding="utf-8")
        reset_app_config()
        assert get_app_config().chat.history_limit == 12

        set_app_config(AppConfig())
        assert get_app_config().chat.history_limit == 40
    finally:
        reset_app_config()
```

该测试既覆盖重置后的惰性重读，也覆盖配置文件尚不存在时返回有效默认 `AppConfig`。每个测试结束清空缓存，避免跨测试污染。

`my-agent-flow/backend/packages/harness/myagentflow/models/__init__.py`

```python
"""离线和在线模型工厂。"""
```

`my-agent-flow/backend/packages/harness/myagentflow/models/providers/stub.py`

```python
"""离线模型：将最后一条用户输入回显，供 smoke test 使用。"""
from langchain_core.messages import AIMessage


class StubChatModel:
    def bind_tools(self, _schemas):
        return self

    def invoke(self, messages):
        prompt = next((str(m.content) for m in reversed(messages)
                       if getattr(m, "type", "") == "human"), "")
        return AIMessage(content=f"echo: {prompt}")
```

`my-agent-flow/backend/packages/harness/myagentflow/models/factory.py`

```python
"""按配置名构造聊天模型；stub 保证离线可运行。"""
from typing import Any

from myagentflow.models.providers.stub import StubChatModel


def create_chat_model(config: Any = None, model_name: str | None = None, **_kwargs):
    from myagentflow.config.app_config import get_app_config

    entries = (config or get_app_config()).models
    entry = next((item for item in entries if getattr(item, "name", "") == model_name), None)
    if entry is None and entries:
        entry = entries[0]
    if entry is None or getattr(entry, "provider", "stub") == "stub":
        return StubChatModel()
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=entry.model,
        api_key=entry.api_key or None,
        base_url=entry.base_url or None,
    )
```

`my-agent-flow/backend/app/gateway/main.py`

```python
"""FastAPI app 工厂；章节依次注册自己的 router。"""
from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="my-agent-flow")
    app.get("/health")(lambda: {"ok": True})
    return app


app = create_app()
```

`backend/app/__init__.py` 与 `backend/app/gateway/__init__.py` 都保存一行包说明 docstring。

`my-agent-flow/backend/app/__init__.py`

```python
"""阶段包入口。"""
```

`my-agent-flow/backend/app/gateway/__init__.py`

```python
"""阶段包入口。"""
```

`my-agent-flow/backend/tests/__init__.py`

```python
"""阶段包入口。"""
```

`my-agent-flow/backend/tests/chapters/__init__.py`

```python
"""阶段包入口。"""
```

## 3. 共享包与状态图 {#stage-graph}

`my-agent-flow/backend/packages/harness/myagentflow/__init__.py`

```python
"""课程用最小 Agent runtime 包。"""
```

`my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/__init__.py`

```python
"""单次 Agent 图及其消息状态。"""
```

`my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/state.py`

```python
"""图状态：消息由 LangGraph reducer 追加，其他章节按需扩字段。"""
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
```

### 在真正发送前检查请求 {#request-admission}

构造预算时先检查配置。窗口取正整数，输出预留可以为零；配置中的布尔开关不具备 token 数量的含义。有效配置可以复用，每一份请求再单独计算能否放入窗口。

本基线从空目录开始。先在 `my-agent-flow/backend/packages/harness/myagentflow/context/` 保存下面的模块。图读取一次 schema，绑定模型；每个模型节点先修整旧检查点缺失的工具结果，然后把这份最终输入连同绑定的 schema 交给 `RequestBudget.check`。若把检查放在修整之前，补出的工具回执或后续 05.2 加入的记忆块就会漏算。首次发送与工具回灌遵循同一入口，图状态保留原历史。

调用方按所选模型显式传 `build_graph(model, tools=registry, request_budget=RequestBudget(4096, 512))`。示例中的 4096 与 512 是教学参数，输出预留须匹配模型实际输出设置；未提供 `request_budget` 的旧调用继续使用原接口。本阶段的图没有自动续写，01–02 独立工程在自己的适配器里逐次检查。默认计数器用聊天格式粗估；对于模型专用格式、图片或特殊参数应注入相应计数器。[压缩与容量原理](../02-上下文与短期记忆/01-Context%20Window%20与预算/01-预算规则.md#request-admission)

`my-agent-flow/backend/packages/harness/myagentflow/context/model_request_token_estimate.py`

```python
"""一、文件说明
    在发送前核对一份完整请求和输出预留。计数器可以按实际模型适配。

二、目录结构
    context/model_request_token_estimate.py ← 本文件，最终请求检查
    agents/lead_agent/history.py 在工具回执配对后调用检查。

三、关键方法
    estimate_request_tokens 序列化聊天消息和工具定义，估计输入开销。
    RequestBudget.check 检查输入加输出预留，超窗或计数失败立即报错。
"""
from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from langchain_core.messages import BaseMessage, convert_to_openai_messages


class RequestBudgetError(ValueError):
    """最终请求超出本地预算，或输入开销无法可靠取得。"""


def estimate_request_tokens(messages: Sequence[BaseMessage], schemas: Sequence[dict]) -> int:
    """按聊天格式序列化角色、内容块、工具调用和回执 ID，再连同 schema 粗估。"""
    request = {"messages": convert_to_openai_messages(list(messages))}
    if schemas:
        request["tools"] = list(schemas)
    text = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    wide = sum(ord(char) > 0x2E80 for char in text)
    return wide + (len(text) - wide + 2) // 3


@dataclass(frozen=True)
class RequestBudget:
    """显式配置本地窗口与输出预留；计数器只返回整份输入的 token 数。"""

    context_length: int
    output_tokens: int
    counter: Callable[[Sequence[BaseMessage], Sequence[dict]], int] = estimate_request_tokens

    def __post_init__(self) -> None:
        """构造预算时检查窗口为正整数、输出预留为非负整数，计数器必须可调用。

        bool 是 int 的子类，True 和 False 不能表示 token 配额，因此这里检查精确类型。
        配置错误在模型调用前抛出；具体输入加预留能否装入窗口，由 check 逐次判断。"""
        if type(self.context_length) is not int or self.context_length < 1:
            raise ValueError("context_length must be a positive integer")
        if type(self.output_tokens) is not int or self.output_tokens < 0:
            raise ValueError("output_tokens must be a nonnegative integer")
        if not callable(self.counter):
            raise TypeError("counter must be callable")

    def check(self, messages: Sequence[BaseMessage], schemas: Sequence[dict] = ()) -> None:
        """等于窗口可发送。失败只报告计数，不把系统提示或工具数据写进错误。"""
        try:
            used = self.counter(messages, schemas)
        except Exception as exc:
            raise RequestBudgetError("request token counter failed") from exc
        if type(used) is not int or used < 0:
            raise RequestBudgetError("request token counter must return a nonnegative integer")
        if used + self.output_tokens > self.context_length:
            raise RequestBudgetError(
                f"input={used} + output={self.output_tokens} exceeds window={self.context_length}"
            )
```

先保存模型调用适配。旧版检查点可能留有坏参数或仅有请求 ID 的工具调用。恢复时只调整送入模型的消息副本，原始 SQLite 审计记录仍可读取。新轮次的坏参数在节点写回之前报错。

`my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/history.py`

```python
"""适配前一轮未闭合的工具消息，保留原始检查点供回读。"""
from langchain_core.messages import AIMessage, ToolMessage


def invoke_for_turn(model, messages, *, with_tools: bool, request_budget=None, schemas=()):
    """只修整模型输入副本。旧检查点里缺少结果的请求，其执行结果未知。"""
    def send(candidate):
        """核对将交给模型的实际列表，包括补出的工具回执。"""
        if request_budget is not None:
            request_budget.check(candidate, schemas)
        return model.invoke(candidate)

    if not with_tools:
        return send(messages)

    history = []
    pending = {}
    for message in messages:
        if isinstance(message, ToolMessage):
            pending.pop(message.tool_call_id, None)
        else:
            for call_id in pending:
                history.append(ToolMessage(content="ERROR: 历史中缺少工具结果，执行状态未知",
                                           tool_call_id=call_id, status="error"))
            pending.clear()
        if isinstance(message, AIMessage):
            if message.invalid_tool_calls:
                # 旧版可能存下坏参数。保留能配到真实结果的合法调用，清除原始坏参数。
                if not message.tool_calls:
                    continue
                kwargs = {k: v for k, v in message.additional_kwargs.items() if k != "tool_calls"}
                message = message.model_copy(update={"invalid_tool_calls": [], "additional_kwargs": kwargs})
            pending.update({call["id"]: None for call in message.tool_calls if call.get("id")})
        history.append(message)
    reply = send(history)
    if isinstance(reply, AIMessage) and reply.invalid_tool_calls:
        raise ValueError("工具调用参数无法解析，本轮结束")
    return reply
```

工具注册表和执行器都可调用用户提供的函数。一次调用失败仍要用原 call_id 生成 ToolMessage，供模型结束或纠正本轮；观察器只在工具成功后调用。错误已投递给调用方，另记同一堆栈会重复记录工具数据。

### 让一个工具批次可以停下来

同一条模型消息可以含多个工具。执行到第二个工具时，前一个结果只保存在节点的局部变量里。从头重跑这个节点会再次执行第一个工具。先创建驱动器：节点每次 `yield` 一个仍待调用的函数，驱动器用 `send` 交回一个取结果的函数，节点在原来的异常处理范围内调用它；同步入口直接执行，异步入口在线程中执行阻塞函数。到 03.7，HTTP 任务会安装自己的等待器，暂停时释放工作线程并保留生成器位置。

`my-agent-flow/backend/packages/harness/myagentflow/runtime/tool_batch.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/runtime/tool_batch.py
"""一、文件说明
    逐个驱动图节点产生的工具调用。等待期间保留生成器位置和先前结果。
二、目录结构
    runtime/tool_batch.py（本文件），runtime/streaming.py（可见事件）。
三、关键方法
    tool_node 为 LangGraph 提供同步、异步两个入口。异步 HTTP 调用可以安装审批等待器。
"""
import asyncio
from contextvars import ContextVar

from langchain_core.runnables import RunnableConfig, RunnableLambda

# 每个图任务继承自己的上下文；不把执行器、协程或回调写进检查点。
approval_waiter = ContextVar("approval_waiter", default=None)


turn_events = ContextVar("turn_events", default=None)


def tool_node(make_batch):
    """驱动同一个生成器；业务层在 yield 处接收结果，或按原约定处理工具异常。"""
    def sync(state, config: RunnableConfig):
        batch = make_batch(state, config)
        try:
            call = next(batch)
            while True:
                # 交回可调用对象，节点在自己的 try 内取值并处理异常。
                call = batch.send(call)
        except StopIteration as end:
            return end.value
        finally:
            batch.close()

    async def asynchronous(state, config: RunnableConfig):
        batch = make_batch(state, config)
        try:
            call = next(batch)
            while True:
                waiter = approval_waiter.get()
                task = asyncio.create_task(waiter(call) if waiter else asyncio.to_thread(call))
                # result() 在原节点内解包成功值或抛出原异常；外层取消仍传给子任务。
                await asyncio.gather(task, return_exceptions=True)
                call = batch.send(task.result)
        except StopIteration as end:
            return end.value
        finally:
            # 取消直接退出。已经运行的同步工具按原工具契约收尾。
            batch.close()

    return RunnableLambda(sync, afunc=asynchronous)
```

然后创建图。把执行器调用包在局部函数里，在每项成功后再登记产物和工具结果，最后让两个入口共用同一批次循环。

`my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py`

```python
"""最小工具图；每个工具结果可选通知宿主，run_id 由 RunnableConfig 提供。"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from myagentflow.agents.lead_agent.history import invoke_for_turn
from myagentflow.agents.lead_agent.state import AgentState
from myagentflow.runtime.tool_batch import tool_node

logger = logging.getLogger(__name__)


def build_graph(
    model: Any,
    checkpointer: Any = None,
    *,
    tools: Any = None,
    tool_executor: Any = None,
    max_tool_rounds: int = 4,
    request_budget=None,
    on_tool_result: Callable[[str, dict[str, Any], Any, RunnableConfig], None] | None = None,
):
    """构造单轮或工具循环图；工具回调是观察点，失败不能改变工具执行结果。"""
    graph = StateGraph(AgentState)
    schemas = tools.schemas() if tools is not None else []
    bound_model = model.bind_tools(schemas) if tools is not None else model

    def call_model(state: AgentState) -> dict:
        reply = invoke_for_turn(bound_model, state["messages"], with_tools=tools is not None, request_budget=request_budget, schemas=schemas)
        return {"messages": [reply]}

    def call_tools(state: AgentState, config: RunnableConfig):
        last = state["messages"][-1]
        configurable = (config or {}).get("configurable", {})
        thread_id = str(configurable.get("thread_id") or "")
        run_id = str(configurable.get("run_id") or "")
        approval_id = str(configurable.get("approval_id") or "")
        output_messages = []
        for call in getattr(last, "tool_calls", None) or []:
            name = str(call.get("name") or "")
            args = call.get("args", {})
            call_id = str(call.get("id") or "")
            try:
                if not isinstance(args, dict):
                    raise TypeError("工具调用 args 必须是对象")

                def invoke(grant=approval_id, *, resumed=False, name=name, args=args, call_id=call_id):
                    """再次进入时使用原工具、参数和调用编号，仅由服务器补上批准单号。"""
                    if tool_executor is not None:
                        return tool_executor.execute(
                            name, args, thread_id=thread_id, run_id=run_id,
                            tool_call_id=call_id,
                            metadata={"approval_id": grant, "resumed": resumed} if grant else None,
                        )
                    return tools.call(name, args)

                read_result = yield invoke
                output = read_result()
            except Exception as exc:
                content = f"ERROR: {type(exc).__name__}: {exc}"
            else:
                content = str(output)
                if on_tool_result is not None:
                    try:
                        on_tool_result(name, args, output, config)
                    except Exception:
                        logger.exception("tool result observer failed: run=%s tool=%s", run_id, name)
            output_messages.append(ToolMessage(content=content, tool_call_id=call_id))
        return {"messages": output_messages}

    def close_budget(state: AgentState) -> dict:
        # 将每个尚未执行的请求与错误结果配对，便于下一轮从检查点恢复。
        calls = state["messages"][-1].tool_calls
        return {"messages": [
            ToolMessage(content="ERROR: 本轮工具预算已用完，未执行此调用",
                        tool_call_id=str(call.get("id") or ""), status="error")
            for call in calls
        ]}

    def route(state: AgentState) -> str:
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or not last.tool_calls:
            return END
        turns = 0
        for message in reversed(state["messages"][:-1]):
            if isinstance(message, HumanMessage):
                break
            if isinstance(message, AIMessage) and message.tool_calls:
                turns += 1
        return "tools" if turns < max_tool_rounds else "close_budget"

    graph.add_node("call_model", call_model)
    graph.add_edge(START, "call_model")
    if tools is None:
        graph.add_edge("call_model", END)
    else:
        graph.add_node("tools", tool_node(call_tools))
        graph.add_node("close_budget", close_budget)
        graph.add_conditional_edges("call_model", route, {"tools": "tools", "close_budget": "close_budget", END: END})
        graph.add_edge("close_budget", END)
        graph.add_edge("tools", "call_model")
    return graph.compile(checkpointer=checkpointer)
```

预算用完时，对本轮未执行的每个调用写回明确的错误 ToolMessage，保留其调用 ID，再结束图。SSE 将这一轮报告为 error，下一轮从检查点读到完整配对的历史。

上面是本基线完整的 graph.py。它保留历史工具图的回调契约，on_tool_result 只在成功结果后运行，run/thread id 从 config 取；07.1 的计划实验不调用该钩子。

## 4. SSE 事件和取消接口

`my-agent-flow/backend/packages/harness/myagentflow/runtime/__init__.py`

```python
"""运行时事件与流式响应。"""
```

`my-agent-flow/backend/packages/harness/myagentflow/runtime/events.py`

```python
"""单调递增的 SSE 事件序号与序列化。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Event:
    seq: int
    name: str
    data: dict[str, Any]

    def to_sse(self) -> str:
        body = json.dumps({**self.data, "seq": self.seq}, ensure_ascii=False, separators=(",", ":"))
        return f"id: {self.seq}\nevent: {self.name}\ndata: {body}\n\n"


class EventStream:
    def __init__(self) -> None:
        self._seq = 0

    def emit(self, name: str, **data: Any) -> Event:
        self._seq += 1
        return Event(self._seq, name, data)
```

读 `stream_graph` 时分两步。先决定这次图迭代应如何结束，再通知负责落库的调用方。收到业务取消信号时跳出事件循环；即使最后一次等待直接耗尽，也要再看一次取消位。取消回调成功才能发 `cancelled`，归档回调成功才能发 `done`。如果收尾抛错，只通知一次 `on_error`。它也失败时记录第二个异常，响应仍保留触发错误通知的原因。响应头一旦发送，这些信息要从 SSE 终帧读取。

本页的教学策略在普通图异常处复查取消位，同时发生时走取消。项目的 `runtime/streaming.py` 直接报告图错误；两者都让协程的 `CancelledError` 继续传播。到 09.1，HTTP 路由在生成器的 `finally` 中检查尚在运行的 run，并关闭线程租约。项目的审批生产者还在 `_Turn.produce` 的 `finally` 中对传入的流调用 `aclose()`。因此客户端收到错误帧、run 已收尾、回答已归档要分别观察。

`my-agent-flow/backend/packages/harness/myagentflow/runtime/streaming.py`

```python
"""把图事件转成 SSE；取消时先调用 on_cancel，再发 cancelled 并结束。"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from typing import Any

from langchain_core.messages import AIMessage

from myagentflow.runtime.events import EventStream
from myagentflow.runtime.tool_batch import turn_events

logger = logging.getLogger(__name__)


def final_text(message: Any) -> str:
    """用户可见的完成态必须是非空文本，且没有待执行或解析失败的工具调用。"""
    if (not isinstance(message, AIMessage) or message.tool_calls or message.invalid_tool_calls
            or not isinstance(message.content, str) or not message.content.strip()):
        raise ValueError("本轮图未产生最终文本")
    return message.content


async def stream_graph(
    graph: Any,
    payload: dict,
    config: dict,
    *,
    on_final: Callable[[str], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    on_cancel: Callable[[], None] | None = None,
) -> AsyncIterator[str]:
    events = turn_events.get() or EventStream()
    final_message = None
    cancelled = False
    preceding_error = None

    def error_frame(message: str) -> str:
        """只通知一次。收尾钩子出错时记录堆栈，客户端仍收到原来的失败原因。"""
        if on_error is not None:
            try:
                on_error(message)
            except Exception:
                logger.exception("on_error callback failed")
        return events.emit("error", message=message).to_sse()

    try:
        async for raw in graph.astream_events(payload, config=config, version="v2"):
            if should_cancel is not None and should_cancel():
                cancelled = True
                break
            if raw.get("event") == "on_chat_model_stream":
                chunk = raw.get("data", {}).get("chunk")
                text = getattr(chunk, "content", "") or ""
                if isinstance(text, str) and text:
                    yield events.emit("token", text=text).to_sse()
            elif raw.get("event") == "on_chain_end" and not raw.get("parent_ids"):
                result = raw.get("data", {}).get("output") or {}
                messages = result.get("messages", [])
                if messages:
                    final_message = messages[-1]
            elif raw.get("event") == "on_tool_end":
                yield events.emit("tool", name=raw.get("name"),
                                  output=str(raw.get("data", {}).get("output"))[:500]).to_sse()
        if not (cancelled or (should_cancel is not None and should_cancel())):
            final = final_text(final_message)
            if on_final is not None:
                on_final(final)
            yield events.emit("done", text=final).to_sse()
            return
    except Exception as exc:
        if should_cancel is None or not should_cancel():
            yield error_frame(str(exc))
            return
        preceding_error = str(exc)

    # 决定取消后才调用收尾钩子。它的异常不能再进入上面的取消分支。
    try:
        if on_cancel is not None:
            on_cancel()
    except Exception as exc:
        logger.exception("on_cancel callback failed")
        message = str(exc)
        if preceding_error is not None:
            message = f"{preceding_error}; cancel callback failed: {exc}"
        yield error_frame(message)
        return
    yield events.emit("cancelled").to_sse()
```

## 5. 工具输出支撑模块

03.4 的 shell 命令需要有限回灌和大结果落盘。它们位于 `myagentflow` 包内，不从 AgentFlowBot 导入。

`my-agent-flow/backend/packages/harness/myagentflow/tools/tool_output_truncation.py`

```python
"""保留头尾文本，避免命令输出无限进入模型上下文。"""
def formatted_truncate_tool_output(text: str, max_tokens: int) -> str:
    limit = max(1, int(max_tokens)) * 4
    if len(text) <= limit:
        return text
    head = limit // 2
    tail = limit - head
    return f"{text[:head]}\n…[truncated]…\n{text[-tail:]}"
```

`my-agent-flow/backend/packages/harness/myagentflow/tools/large_result_store.py`

```python
"""把长输出写到 workspace，并返回可回读的文件引用。"""
import os
from pathlib import Path


def maybe_persist(text: str, tool_name: str, call_id: str, *, threshold: int = 10_000) -> str:
    if len(text) <= threshold:
        return text
    root = Path(os.getenv("MYAF_WORKSPACE") or ".myaf/workspace") / ".myaf" / "outputs"
    root.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(ch for ch in (call_id or "result") if ch.isalnum() or ch in "-_")[:80]
    path = root / f"{safe_id or 'result'}.txt"
    path.write_text(text, encoding="utf-8")
    return f"<persisted-output tool={tool_name} path={path} chars={len(text)}>"
```

## 6. 基线验收

在这个全新工程执行基础测试及发送前检查。两份测试合计 4 项。完成后进入 07.1 创建 parser.py、router.py 与计划测试；07–08 的累计回归只统计这里创建的文件。09.1 需要另补旧线聊天路由、消息仓储与检查点，当前阶段不能验证这些入口。

### 独立验收发送前检查

新建以下测试，沿用本页建成的图。Recorder 在 invoke 入口记一笔，所以工具回执变长后，调用数可直接说明第二次发送是否发生。Registry 固定工具行为，让用例只改变回执长度。最后一项特意以不完整的旧检查点开始，确认计数器收到补全回执后的消息，拒绝时模型记录仍为空。

`my-agent-flow/backend/tests/test_stage_admission.py`

```python
"""一、文件说明
    从基线正常图入口核对容量等号和工具回灌。

二、覆盖
    test_graph_budget 边界内请求成功；结果增长时下一次调用被拒绝。
    test_history_repair 核对补出的缺失结果先进入计数器。

三、运行
    uv run pytest tests/test_stage_admission.py -q
"""
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.context.model_request_token_estimate import (
    RequestBudget,
    RequestBudgetError,
)


class Recorder:
    """记录实际请求，返回一批工具调用或最终答复。"""

    def __init__(self):
        """建立空调用列表并清空已绑定定义，首调被拒绝时 calls 仍为空。"""
        self.calls = []
        self.schema = None

    def bind_tools(self, schemas):
        """保存传入的 schema 对象供计数器核对，并返回可调用的替身。"""
        self.schema = schemas
        return self

    def invoke(self, messages):
        """每次保存消息副本，首次要求调用 echo，第二次返回最终答复。"""
        self.calls.append(list(messages))
        if len(self.calls) == 1:
            return AIMessage(content="", tool_calls=[{"name": "echo", "id": "c", "args": {}}])
        return AIMessage(content="ok")


class Registry:
    """固定工具定义并允许调节回执长度。"""

    def __init__(self, output):
        """保存测试给定的回执，用其长度控制工具后请求的大小。"""
        self.output = output

    def schemas(self):
        """返回描述为 echo 的单项定义，在字符计数器中占四个字符。"""
        return [{"description": "echo"}]

    def call(self, name, args):
        """收到工具名和参数后返回预设回执，使边界测试只需改变回执长度。"""
        return self.output


@pytest.mark.parametrize("size,expected", [(1, 2), (2, 1)])
def test_graph_budget(size, expected):
    """系统 1、用户 1、schema 4、预留 3；工具回执长度 1 恰好达到窗口 10。"""
    model = Recorder()

    def counter(messages, schemas):
        """确认计数用的正是模型绑定的定义，再把各条正文长度和工具描述长度相加。"""
        assert schemas is model.schema
        return sum(len(m.content) for m in messages) + len(schemas[0]["description"])

    graph = build_graph(model, tools=Registry("x"*size), request_budget=RequestBudget(10, 3, counter))
    state = {"messages": [SystemMessage(content="s"), HumanMessage(content="q")]}
    if expected == 2:
        assert graph.invoke(state)["messages"][-1].content == "ok"
        assert model.calls[1][-2].tool_calls[0]["id"] == model.calls[1][-1].tool_call_id
    else:
        with pytest.raises(RequestBudgetError):
            graph.invoke(state)
    assert len(model.calls) == expected


def test_history_repair():
    """补齐回执增加输入，计数失败时没有首次模型调用。"""
    model = Recorder()
    def count(messages, schemas):
        """先断言缺失的回执已补齐，再固定返回 10。加上预留即超窗，外层检查模型零调用。"""
        assert any(isinstance(m, ToolMessage) and m.tool_call_id == "c" for m in messages)
        return 10

    graph = build_graph(model, tools=Registry(""), request_budget=RequestBudget(10, 1, count))
    with pytest.raises(RequestBudgetError, match="input=10"):
        graph.invoke({"messages": [AIMessage(content="", tool_calls=[{"name": "echo", "id": "c", "args": {}}]),
                                   HumanMessage(content="next")]})
    assert model.calls == []
```

在 `my-agent-flow/backend` 运行，预期 3 项通过。若第二次调用仍然发生，检查 `invoke_for_turn` 中调用模型的两个分支是否都经过 `send`。

```bash
uv run pytest tests/test_stage_admission.py -q
```

### 独立验收取消收尾失败

在 `my-agent-flow/backend` 中运行下面的离线实验。图交出第一个事件时取消位已经置起。让取消回调抛错，再检查调用顺序和唯一终帧。预期打印 `cancel → error`，没有成功帧。

```bash
uv run python - <<'PYTHON'
import asyncio
from myagentflow.runtime.streaming import stream_graph

class Graph:
    async def astream_events(self, *args, **kwargs):
        yield {"event": "on_tool_end", "data": {}}

async def check():
    calls = []

    def cancel():
        calls.append("cancel")
        raise RuntimeError("cancel cleanup failed")

    frames = [frame async for frame in stream_graph(
        Graph(), {}, {}, should_cancel=lambda: True, on_cancel=cancel, on_error=calls.append
    )]
    assert calls == ["cancel", "cancel cleanup failed"]
    assert len(frames) == 1 and "event: error" in frames[0] and "cancel cleanup failed" in frames[0]
    print("cancel → error")

asyncio.run(check())
PYTHON
```
