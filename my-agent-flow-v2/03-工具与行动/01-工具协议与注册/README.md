# 第 03.1 章　工具协议与注册

[章节目录](../README.md#章节) · [agent_learning · 可发现的工具契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/03_custom_tools.md)

**知识点**　注册表把工具名称、参数规范和执行入口绑在一起。描述帮助模型选择，应用仍需校验参数。

**动手观察**　对比同一个工具在注册表与模型请求里的名称和必填字段，跑 schema 相关测试并记下参数缺失落在哪层。

## 0. 前置与目录结构

**前置/工程切换**：01–02 在 `AgentFlowBot/backend`（包 `agentflowbot`）完成后，03–10 改用独立 `my-agent-flow/backend`（包 `myagentflow`）。在空目录按[03篇阶段基线](/my-agent-flow-v2/03-工具与行动/03-stage-baseline)创建全部共享文件，再执行 `uv sync --group dev`、复制 `config.example.yaml` 为 `config.yaml` 并运行基线自检。不从 AgentFlowBot 或现成 my-agent-flow checkout 复制实现/配置/测试。命令均从 `my-agent-flow/backend` 执行。本章随后新建 `ToolSpec` 与 `ToolRegistry`。

**本章结束后你能**：注册 `echo`，把 registry 传给01.5的工具图；模型发出 `echo` tool_call 后收到 `ToolMessage("hello")`，随后得到最终回复。未知工具仍以 `KeyError` 显式失败。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/tools/` 中的 `registry.py`、`__init__.py`。
- `packages/harness/myagentflow/tools/builtins/` 中的 `echo.py`、`__init__.py`。
- `tests/tools/` 中的 `test_ch03_01_registry_body.py`、`test_ch03_01_graph_boundaries.py`、`__init__.py`。

> **复现起点**　先完成本篇独立阶段基线。先按本章正文保存实现和测试，在 backend 运行定向用例，再运行 `uv run pytest -q` 回归已有章节。

## 1. 功能与知识点

### 功能

把一个 Python 函数变成模型能调用的工具，只有三件事：

1. **声明**：`ToolSpec(name, description, input_schema, fn)` —— 名称、描述、JSON Schema、可调用对象绑在一起。
2. **注册**：`ToolRegistry.register()` —— 重名直接拒绝，不做「后者覆盖前者」。
3. **出库**：`schemas()` 产出 OpenAI function calling 形状；`call(name, args)` 按名调用。

图里通过 `model.bind_tools(tools.schemas())` 把工具清单交给模型。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 声明与执行必须绑定 | `ToolSpec` 同时带 schema 和 fn | 少一个就无法既给模型看又执行 |
| schema 用业界形状 | `{"type":"function","function":{...}}` | 直接可喂 OpenAI 兼容模型 |
| 重名是错误不是覆盖 | `raise ValueError("工具重名")` | 两个插件注册同名工具时启动即失败 |
| 未知工具显式报错 | `KeyError("未注册的工具")` | 图里转成 `ERROR` 回灌模型 |
| 描述是给模型看的 | `description` 写「什么时候用」，不是实现细节 | 影响模型选工具 |

**最小验收**：注册 `echo` → `schemas()[0].function.name == "echo"`、`required == ["text"]`、`call("echo", {"text":"hi"}) == "hi"`；调未知工具抛 `KeyError`。

### 声明与校验分开看

类型注解帮助读代码，JSON Schema 帮助模型构造参数；两者都不等于本地执行器已验证输入。本章注册器只按名调用函数，03.7 再接权限判断。调试时依次检查模型收到的 schema、实际 args、执行器入口和返回的 tool_call_id，不能把模型填了合法 JSON 当作业务校验通过。

### 原理与调用逻辑：声明、验证、执行的三个对象

ToolSpec 保存模型可见的描述与本地执行函数，ToolRegistry 保证查名唯一。先对比 schema 中的字段与函数签名，再追 schemas → bind_tools → tool_call → call → ToolMessage；其中 tool_call_id 必须原样关联。JSON 可解析不代表满足 schema，满足 schema 也不代表通过业务授权。

**带着问题实现：** 故意传入缺字段、额外字段和错误类型，确认函数是否被调用。注册失败应在启动阶段暴露；调用失败应能定位到查名、参数或函数本身，不能统一写成“模型失败”。

跨章节原理见[《工具契约与异步执行》](../../知识进阶/03-工具契约与异步执行.md)。下面按既有文件步骤实现，扩展设计不自动计入已实现范围。

## 2. 最小实现 {#implementation}

```mermaid
flowchart TD
    A[register_echo] --> B[ToolRegistry.register]
    B --> C{ToolSpec 合法?}
    C -- 重名 --> D[ValueError]
    C -- 正常 --> E[存进 _tools]
    E --> F[schemas 给模型 bind_tools]
    E --> G[call name+args 执行]
    G --> H{名字存在?}
    H -- 否 --> I[KeyError]
    H -- 是 --> J[fn kwargs 调用]
```

### 2.1 schema 生成

my-agent-flow/backend/packages/harness/myagentflow/tools/registry.py
```python
# 文件：myagentflow/tools/registry.py
# 作用：工具的「声明 + 注册 + 调用」三件事，全部集中在这一个类里。
# 为什么要声明（ToolSpec）：模型只认识 JSON Schema，不认识 Python 函数；
#   所以每个工具都要同时给出「给模型看的说明」和「真正执行用的函数」。
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Any, Callable

@dataclass
class ToolSpec:
    """一个工具的完整声明。"""
    name: str                                  # 工具名，模型用它发起调用，全局唯一
    description: str                           # 给模型看的描述，直接决定模型会不会选它
    input_schema: dict[str, Any]                # JSON Schema：参数名、类型、必填项
    fn: Callable[..., Any]                     # 真正执行的函数，参数名必须与 schema 的 properties 对上

class ToolRegistry:
    """工具注册表：注册、导出 schema、按名调用。"""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        """注册一个工具；重名直接报错，避免后注册的静默覆盖前一个。"""
        if spec.name in self._tools:
            raise ValueError(f"工具重名：{spec.name}")
        # 拷贝参数声明，保留原可调用对象；注册方随后调整嵌套字典不会改变工具协议。
        self._tools[spec.name] = replace(spec, input_schema=deepcopy(spec.input_schema))

    def schemas(self) -> list[dict[str, Any]]:
        """导出 OpenAI function-calling 格式的 schema 列表，交给 bind_tools 用。"""
        return [{"type": "function", "function": {
            "name": s.name, "description": s.description, "parameters": deepcopy(s.input_schema)
        }} for s in self._tools.values()]

    def call(self, name: str, args: dict[str, Any]) -> Any:
        """按名执行工具。未注册 → KeyError（由上层决定是回灌给模型还是中断）。

        spec.fn(**args)：把模型给的 dict 直接展开成关键字参数，所以 schema 的字段名必须与函数形参同名。
        """
        spec = self._tools.get(name)
        if spec is None:
            raise KeyError(f"未注册的工具：{name}")
        return spec.fn(**args)
```

不做「从函数签名自动推断 schema」：推断出来的 `required`、枚举、范围往往不准，宁可手写。

### 2.2 本章实现步骤

按 2.1 在 `tools/registry.py` 新建 `ToolSpec` 与 `ToolRegistry`，包含注册、schema 转换和调用。再创建 echo 模块目录和 `tools/builtins/echo.py`，让 `register_echo` 把 schema 与执行函数注册到 registry：

```bash
# 创建或准备本节目录与文件，然后再写入实现。
mkdir -p backend/packages/harness/myagentflow/tools/builtins backend/tests/tools
touch backend/packages/harness/myagentflow/tools/__init__.py backend/packages/harness/myagentflow/tools/builtins/__init__.py backend/tests/tools/__init__.py
```

保存下面两段代码后，在练习根目录运行正文测试。测试直接验证 schema、echo 调用、未知名称和重复注册，不依赖仓库内的测试文件。

### 2.3 调用

`**args` 直接展开：参数名必须和 schema 一致，多一个少一个都由 Python 抛 `TypeError`，不静默忽略。

my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/echo.py
```python
# 文件：myagentflow/tools/builtins/echo.py
# 作用：最小的内置工具——原样返回文本，用来验证「注册 → 模型调用 → 执行」整条链。
# 真实工具（读文件、查库、调 HTTP）都放在这个 builtins 目录下，写法完全一样。
from myagentflow.tools.registry import ToolRegistry, ToolSpec

def register_echo(registry: ToolRegistry) -> None:
    """把 echo 工具注册进给定注册表。

    写法约定：每个工具一个 register_xxx(registry) 函数，装配时统一调用，
    这样新增工具不需要改注册表的实现。
    """
    registry.register(ToolSpec(
        name="echo", description="原样返回文本",
        # input_schema 是标准 JSON Schema：properties 声明字段，required 声明必填
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        fn=lambda text: text,          # 形参名 text 与 schema 的 properties 键一致，才能被 **args 展开
    ))
```

把下方代码放入本章测试文件。除schema和调用边界外，再用03篇阶段基线的 `build_graph` 验证模型工具请求确实经过registry并回到模型：

my-agent-flow/backend/tests/tools/test_ch03_01_registry_body.py
```python
# 文件：backend/tests/tools/test_ch03_01_registry_body.py
# 验证点：schema 形状与必填项；重名/未注册两条失败路径；echo 能真正走通 03 篇阶段基线的工具循环图。
import pytest
from myagentflow.tools.registry import ToolRegistry, ToolSpec
from myagentflow.tools.builtins.echo import register_echo

def test_echo_schema_and_call():
    registry = ToolRegistry()
    register_echo(registry)
    schema = registry.schemas()[0]["function"]
    assert schema["name"] == "echo"
    assert schema["parameters"]["required"] == ["text"]     # 必填项如实导出
    assert registry.call("echo", {"text": "hi"}) == "hi"    # 调用结果就是原样返回

class ScriptedModel:
    """按剧本回复的模型替身，并记录绑定到的 schema。"""
    def __init__(self, responses): self.responses, self.calls = list(responses), []
    def bind_tools(self, schemas): self.schemas = schemas; return self
    def invoke(self, messages): self.calls.append(list(messages)); return self.responses.pop(0)

def test_unknown_and_duplicate_tools_fail():
    registry = ToolRegistry()
    register_echo(registry)
    with pytest.raises(KeyError):
        registry.call("missing", {})        # 未注册 → KeyError
    with pytest.raises(ValueError):
        register_echo(registry)             # 同名注册第二次 → ValueError

def test_echo_runs_through_the_01_5_graph():
    # 跨章串联：本章的注册表直接作为 03 篇阶段基线 build_graph 的 tools 参数
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from myagentflow.agents.lead_agent.graph import build_graph

    registry = ToolRegistry()
    register_echo(registry)
    model = ScriptedModel([
        AIMessage(content="", tool_calls=[{
            "name": "echo", "args": {"text": "hello"}, "id": "call-1", "type": "tool_call",
        }]),
        AIMessage(content="hello"),
    ])
    result = build_graph(model, tools=registry).invoke(
        {"messages": [HumanMessage(content="复述 hello")]}
    )
    # 图里应出现一条 ToolMessage（工具真的被执行了），最终回复是工具结果驱动的文本
    assert any(isinstance(m, ToolMessage) and m.content == "hello" for m in result["messages"])
    assert result["messages"][-1].content == "hello"


def test_tool_schema_is_a_snapshot_in_both_directions():
    """注册方和模型适配器都可以调整自己的 schema，下一次调用仍应看到注册时的约定。"""
    from myagentflow.tools.registry import ToolRegistry, ToolSpec

    original = {"type": "object", "properties": {"text": {"type": "string"}}}
    registry = ToolRegistry()
    registry.register(ToolSpec("echo", "回显", original, lambda text: text))
    original["properties"].clear()
    exported = registry.schemas()[0]["function"]["parameters"]
    assert exported["properties"] == {"text": {"type": "string"}}
    exported["properties"].clear()
    assert "text" in registry.schemas()[0]["function"]["parameters"]["properties"]
```

`ScriptedModel` 是本测试文件中的离线替身，不需要API密钥。

测试只在§3.2运行一次，命令和预期见该小节。

### 2.4 失败点

- schema 与函数签名不一致：调用时 `TypeError`，图回灌成 `ERROR`。
- 工具返回非字符串：图里 `str(output)` 归一，结构化结果会丢类型（在 03.2 讨论）。
- 工具内阻塞：同步工具会卡住整个图；长任务应走 03.4 后台任务。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `tools/registry.py` | 声明 + 注册 + 调用 | `ToolSpec`、`ToolRegistry` |
| 2 | `tools/builtins/echo.py` | 最小工具样例 | `echo`、`register_echo` |
| 3 | `agents/lead_agent/graph.py` | 复用03篇阶段基线的工具请求与ToolMessage回灌 | `build_graph(model, tools=registry)` |
| 4 | `backend/tests/tools/test_ch03_01_registry_body.py` | registry单测与图集成 | 正文提供的4个用例 |

### 2.5 echo 为什么值得留着

第三项正文测试实际跑通 ToolRegistry → `bind_tools` → tool_call → registry.call → ToolMessage → 下一轮模型回复。该例只测echo，不包含执行器中间件；中间件在03.2加入。

### 2.6 取舍：一张全局表 vs 每会话一张

现在 `/api/chat` 每个请求新建 `ToolRegistry`：工具集合可以按请求裁剪（比如只给只读工具），代价是注册开销重复。全局表单例省开销，但做不到「按用户/场景限权」。

### 按顺序保存本章文件

额外回归覆盖带工具的中间文本、无 token 事件的模型和跨用户轮次的工具预算。注册表的 3 项原断言仍保留，另新增一次嵌套 schema 快照检查。

`my-agent-flow/backend/tests/tools/test_ch03_01_graph_boundaries.py`

```python
import asyncio
from langchain_core.messages import AIMessage, HumanMessage

from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.runtime.streaming import stream_graph
from myagentflow.tools.builtins.echo import register_echo
from myagentflow.tools.registry import ToolRegistry


class Model:
    def __init__(self, *replies):
        self.remaining = iter(replies)

    def bind_tools(self, schemas):
        return self

    def invoke(self, messages):
        return next(self.remaining)


def tool(request):
    return AIMessage(content="正在查询", tool_calls=[
        {"id": request, "name": "echo", "args": {"text": "hello"}}])


def build(*replies, **kwargs):
    tools = ToolRegistry()
    register_echo(tools)
    return build_graph(Model(*replies), tools=tools, **kwargs)


def events(graph):
    async def collect():
        return "".join([part async for part in stream_graph(
            graph, {"messages": [HumanMessage(content="hi")]}, {})])
    return asyncio.run(collect())


def test_only_final_ai_is_reported_as_done():
    assert "event: error" in events(build(tool("one"), AIMessage(content="")))
    assert "event: done" not in events(build(tool("one"), max_tool_rounds=0))
    assert '"text":"最终回答"' in events(build(tool("one"), AIMessage(content="最终回答")))


def test_budget_resets_on_new_user_turn():
    from langgraph.checkpoint.memory import InMemorySaver
    graph = build(tool("one"), AIMessage(content="一"), tool("two"), AIMessage(content="二"),
                  checkpointer=InMemorySaver(), max_tool_rounds=1)
    config = {"configurable": {"thread_id": "thread"}}
    for answer in ["一", "二"]:
        state = graph.invoke({"messages": [HumanMessage(content="hi")]}, config)
        assert state["messages"][-1].content == answer
```

### 按顺序保存本章文件

目录首次出现时保存下列包入口，测试目录与实现目录分别初始化。

`my-agent-flow/backend/packages/harness/myagentflow/tools/__init__.py`

```python
"""本章包入口。"""
```

`my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/__init__.py`

```python
"""本章包入口。"""
```

`my-agent-flow/backend/tests/tools/__init__.py`

```python
"""本章包入口。"""
```

## 3. 内嵌测试

本节测试命令均在 `my-agent-flow/backend` 执行。

### 3.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_echo_schema_and_call` | function schema 形状、required、调用返回 |
| 失败 | `test_unknown_and_duplicate_tools_fail` | 未注册与重复注册均失败 |
| 集成 | `test_echo_runs_through_the_01_5_graph` | tool_call经registry执行并回灌，模型返回最终答复 |

### 3.2 运行

从 `my-agent-flow/backend` 运行正文测试：

```bash
# 运行本节给出的正文测试，确认当前步骤的行为。
uv run pytest tests/tools/test_ch03_01_registry_body.py -q
```

正文复现：`4 passed`。

## 4. 验收

本章定向回归（工作目录为 `my-agent-flow/backend`）：

```bash
uv run pytest tests/tools/test_ch03_01_registry_body.py tests/tools/test_ch03_01_graph_boundaries.py -q
```

### 4.1 验收

按§3.2运行正文测试；预期 `4 passed`。失败时先查 schema 的 required 字段、是否注册了 echo，以及图调用后是否按相同 `tool_call_id` 回灌 `ToolMessage`。

### 4.2 空目录验收命令

空目录复现仍从03篇阶段基线创建的统一练习根目录执行上述命令；不要改用仓库内 `tests/chapters` 的旧用例代替正文测试。

## 5. 完整化与边界

1. **入参校验**：按 `input_schema` 在执行前校验，返回结构化错误而不是 `TypeError`。
2. **结果 schema**：声明 `output_schema`，让模型知道结果是文本还是 JSON。
3. **副作用标级**：只读/可写/危险，策略层按级别定 allow/ask/deny，不靠命令字符串正则。
4. **超时声明**：每个工具自带默认超时，执行器统一施加。
5. **版本与弃用**：同名工具升级要能标记 deprecated，并在 schema 描述里提示替代工具。
6. **按场景裁剪**：同一张表按 agent/用户过滤可见工具，避免「全能助手」暴露危险命令。

每项都要有独立测试；当前只完成协议最小面。

### 5.1 本章不做什么

- 不做参数校验、不做结果 schema、不做超时声明。
- 不做工具版本管理与弃用提示。
- 不做按用户/场景限权；策略在 03.7。
- 不承诺「注册即安全」：名字和描述都可能被模型误用。

### 5.2 下一章依赖

03.2 要把 `registry.call` 包进中间件链；如果执行器绕过 registry 直接调函数，03.1 的「一张表是唯一事实」就失效了。

## 审计补充：工具全集与延迟发现 {#audit-deferred-tools}

上游 `agents/lead_agent/agent.py::_refresh_deferred_registry_from_delta(all_tools, loaded_tools)` 刷新全量工具和已加载工具间的发现增量；`DeferredToolFilterMiddleware._filter_tools(ModelRequest)` 决定本次模型请求可见的 schema；`_handle_tool_search_result(ToolCallRequest, result)` 可返回 `Command` 更新图状态。注册存在、schema 对模型可见、发现后状态更新是三个不同观察点。搜索失败仍是工具失败，不可记作发现成功。仿写 `ToolRegistry.schemas()` 只列静态注册工具，没有延迟发现或 Command 更新；不加仿写实现。详见[覆盖矩阵 03.1](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
