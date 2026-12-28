# 第 03.1 章　工具协议与注册

[章节目录](../README.md#章节) · [agent_learning · 可发现的工具契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/03_custom_tools.md)

**知识点**　注册表把工具名称、参数规范和执行入口绑在一起。描述帮助模型选择，注册表在执行前按声明验证参数。

**动手观察**　对比同一个工具在注册表与模型请求里的名称和必填字段，跑 schema 相关测试并记下参数缺失落在哪层。

注册目录还要回答“谁装进了这个处理函数”。随声明保存一个来源字段，本地工具取默认值；03.6 的本地 MCP 桥在成功注册时填写外部来源。模型只接收名称、描述和参数声明。

## 0. 前置与目录结构

**前置/工程切换**：01–02 在 `AgentFlowBot/backend`（包 `agentflowbot`）完成后，03–10 改用独立 `my-agent-flow/backend`（包 `myagentflow`）。在空目录按[03篇阶段基线](/my-agent-flow-v2/03-工具与行动/03-stage-baseline)创建全部共享文件，再执行 `uv sync --group dev`、复制 `config.example.yaml` 为 `config.yaml` 并运行基线自检。不从 AgentFlowBot 或现成 my-agent-flow checkout 复制实现/配置/测试。命令均从 `my-agent-flow/backend` 执行。本章随后新建 `ToolSpec` 与 `ToolRegistry`。

**本章结束后你能**：注册 `echo`，把 registry 传给 03 篇阶段基线中的工具循环；模型发出 `echo` tool_call 后收到 `ToolMessage("hello")`，随后得到最终回复。未知工具仍以 `KeyError` 显式失败。

**本章文件**（相对 `my-agent-flow/backend`，其余文件沿用前章）

- `packages/harness/myagentflow/tools/` 中的 `input_schema.py`、`registry.py`、`__init__.py`。
- `packages/harness/myagentflow/tools/builtins/` 中的 `echo.py`、`__init__.py`。
- `tests/tools/` 中的 `test_ch03_01_registry_body.py`、`test_ch03_01_graph_boundaries.py`、`__init__.py`。

- `tests/chapters/test_ch03_01_arguments.py` 覆盖参数、声明和副作用。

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

先读 EvoFlow 的 platform 工具：装饰器把参数模型和函数绑定，运行时还要补调用标识。旧笔记《自定义工具》的“输入必须验证”提醒我们，描述只能指导模型。教学版沿用声明与执行分工，选择本地 JSON Schema 验证器，错误参数就算遇上接受任意关键字的函数，也进不了函数体。

**输入和输出。** 模型提供名称、调用 ID 和参数对象。注册时复制 schema、检查声明并保存验证器；调用时查名、验证最终参数、再展开成函数关键字参数。查名失败抛 `KeyError`，参数失败给出 `ToolArgumentError.path` 和 `.rule`，图把错误与原调用 ID 一并返回。业务权限在 03.7 检查。

| 声明 | 实际执行语义 | 可以怎样验证 |
|---|---|---|
| `type`、`enum` | 采用 Draft 2020-12 语义；数值字符串不会转数字，布尔值不属于整数；数学意义的整数包括 1.0 | 给计数传 true 或字符串 |
| `properties`、`required` | 前者描述已有字段，后者要求字段出现。若允许 null，出现且值为 null 仍算出现 | 分别省略数组和传入错误元素 |
| `additionalProperties` | 缺省允许额外字段，false 关闭，子 schema 校验每个额外字段 | 对开放、封闭对象各加同一字段 |
| `items`、`minimum`、`maximum` | 逐项检查数组；数值上下限含端点。在适用类型上生效，需要排除其他类型时同时写 type | 试嵌套的 0、1、3、4 |
| `description`、`title`、`$schema` | 前两者只说明含义；若指定方言，只接受 Draft 2020-12 的规范 URI | 注册写错方言的声明 |

根声明必须是字典，实际参数必须是 JSON 对象。子 schema 可为对象或布尔值。声明中出现 `$ref`、`format`、`oneOf` 或其他未列关键字，注册即失败。字段名本身可叫 format；所以检查器只递归进入 properties 的值、items 和 additionalProperties。额外字段通过开放 schema 后仍须符合 Python 函数签名。声明不会填默认值、执行授权或验证返回值。

再读[工具契约与异步执行](../../知识进阶/03-工具契约与异步执行.md)，跟踪中间件改写参数后的验证位置。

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
    H -- 是 --> V{最终参数符合声明?}
    V -- 否 --> X[ToolArgumentError]
    V -- 是 --> J[fn kwargs 调用]
```

### 2.1 先检查声明，再检查一次请求

从 `my-agent-flow/backend` 创建 `packages/harness/myagentflow/tools`。先保存下面的验证模块。元 schema 检查参数声明是否合法；关键字清单进一步限定本课程能够解释的语言。调用阶段只检查数据，返回第一个失败位置和规则。

`my-agent-flow/backend/packages/harness/myagentflow/tools/input_schema.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/tools/input_schema.py
"""一、文件说明
    在注册时检查工具声明，在调用时验证最终参数；业务函数只接收已通过校验的数据。
    字段名属于业务数据，只有 schema 位置的键才按约束关键字解释。

二、目录结构
    packages/harness/myagentflow/tools/
    ├── input_schema.py  ← 本文件：受限 JSON Schema 和参数错误
    ├── registry.py      保存声明快照并在执行前调用验证器
    └── executor.py      将中间件处理后的请求交给注册表

三、关键方法
    ToolArgumentError   保存失败字段位置与规则，不保存参数值。
    require_json        拒绝非 JSON 值，包括非有限浮点数和非字符串字典键。
    compile_schema      验证声明形状及支持范围，返回可重复使用的验证器。
    validate_arguments  要求对象入参并报告首个约束失败；成功时返回 None。
"""
from __future__ import annotations

import math
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError


class ToolArgumentError(ValueError):
    """给调用者字段位置和失败的规则，避免把参数值写入日志或回灌消息。"""

    def __init__(self, path: str, rule: str):
        """保存定位信息；消息只含字段路径和规则，便于图回灌错误。"""
        self.path = path
        self.rule = rule
        super().__init__(f"工具参数 {path} 未满足 {rule}")


def require_json(value: Any, path: str = "$") -> None:
    """调用方也可能来自 Python；在空 schema 或开放字段里同样要求合法 JSON 值。"""
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float) and math.isfinite(value):
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            require_json(item, f"{path}[{i}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ToolArgumentError(path, "字符串键")
            require_json(item, f"{path}[{key!r}]")
        return
    raise ToolArgumentError(path, "JSON 值")


_DIALECT = Draft202012Validator.META_SCHEMA["$id"]
_KEYWORDS = {
    "$schema", "type", "properties", "required", "additionalProperties", "items",
    "minimum", "maximum", "enum", "description", "title",
}


def _check_keywords(schema: dict | bool) -> None:
    # 布尔子 schema 是合法的，true 接受所有 JSON 值，false 拒绝所有值。
    """递归检查 schema 节点；properties 的键是字段名，不按约束名检查。"""
    if isinstance(schema, bool):
        return
    unknown = set(schema) - _KEYWORDS
    if unknown:
        raise ValueError(f"不支持的工具 schema 关键字：{sorted(unknown)}")
    if schema.get("$schema", _DIALECT) != _DIALECT:
        raise ValueError("工具 schema 仅支持 Draft 2020-12")
    for child in schema.get("properties", {}).values():
        _check_keywords(child)
    for key in ("items", "additionalProperties"):
        if key in schema:
            _check_keywords(schema[key])


def compile_schema(schema: dict) -> Draft202012Validator:
    """注册时先验声明的形状，再拒绝本地不实施的约束，最后缓存验证器。"""
    if not isinstance(schema, dict):
        raise TypeError("工具 schema 根节点须为对象")
    require_json(schema)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError(f"工具 schema 声明无效：{exc.json_path}") from None
    _check_keywords(schema)
    return Draft202012Validator(schema)


def validate_arguments(validator: Draft202012Validator, args: dict) -> None:
    # 形参按名称展开，根节点必须是对象，即使工具声明用了空 schema。
    """校验最终入参；拒绝时抛 ToolArgumentError，通过时不修改数据。"""
    if not isinstance(args, dict):
        raise ToolArgumentError("$", "object")
    require_json(args)
    error = next(validator.iter_errors(args), None)
    if error is not None:
        raise ToolArgumentError(error.json_path, str(error.validator or "false schema"))
```

接下来保存注册表。同一份私有快照用于模型导出和执行校验。单个工具通过 register 注册；03.6 发现整组工具时，register_many 校验完所有声明后才让它们可见。


`my-agent-flow/backend/packages/harness/myagentflow/tools/registry.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/tools/registry.py
"""一、文件说明
    工具注册表：一个数据结构 + 三个方法。
    为什么要 ToolSpec 而不是裸函数：模型要的是 name/description/JSON Schema，
    执行要的是可调用对象，两者必须绑在一起，否则迟早对不上。

二、目录结构
    packages/harness/myagentflow/tools/
    ├── __init__.py
    └── registry.py  ← 本文件

三、关键方法
    ToolSpec      一个工具的完整声明：名字、描述、JSON Schema、可调用对象。
    ToolRegistry  工具注册表：注册、查找、调用；重名直接拒绝。
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Any

from jsonschema import Draft202012Validator

from myagentflow.tools.input_schema import compile_schema, validate_arguments


@dataclass(frozen=True)
class ToolSpec:
    """一个工具的完整声明：名字、描述、JSON Schema、可调用对象。"""
    name: str
    description: str
    input_schema: dict[str, Any]
    fn: Callable[..., Any]
    # 由本地装配代码填写，随声明快照原子提交；不进入公开参数或模型 schema。
    from_mcp: bool = False


class ToolRegistry:
    """工具注册表：注册、查找、调用；重名直接拒绝。"""
    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSpec, Draft202012Validator]] = {}

    def register(self, spec: ToolSpec) -> None:
        self.register_many([spec])

    def register_many(self, specs: Iterable[ToolSpec]) -> None:
        """装配时整批提交；一个远端的末项不合规时，前面的工具也不会泄入目录。"""
        pending = {}
        for spec in specs:
            if spec.name in self._tools or spec.name in pending:
                raise ValueError(f"工具重名：{spec.name}")
            snapshot = replace(spec, input_schema=deepcopy(spec.input_schema))
            pending[spec.name] = (snapshot, compile_schema(snapshot.input_schema))
        self._tools.update(pending)

    def schemas(self) -> list[dict[str, Any]]:
        """给模型看的形状。字段名照 OpenAI function calling，别自创。"""
        return [
            {
                "type": "function",
                "function": {
                    "name": s.name,
                    "description": s.description,
                    "parameters": deepcopy(s.input_schema),
                },
            }
            for s, _ in self._tools.values()
        ]

    def is_mcp_tool(self, name: str) -> bool:
        """从已提交的声明读来源。未注册工具没有来源，无法命中远端函数。"""
        entry = self._tools.get(name)
        return entry is not None and entry[0].from_mcp

    def call(self, name: str, args: dict[str, Any]) -> Any:
        entry = self._tools.get(name)
        if entry is None:
            raise KeyError(f"未注册的工具：{name}")
        spec, validator = entry
        # 直接调用和经过中间件的调用汇合于此，校验最后一版参数。
        validate_arguments(validator, args)
        return spec.fn(**args)
```

不做「从函数签名自动推断 schema」：推断出来的 `required`、枚举、范围往往不准，宁可手写。

### 2.2 本章实现步骤

按 2.1 在 `tools/registry.py` 新建 `ToolSpec` 与 `ToolRegistry`，包含注册、schema 转换和调用。再创建 echo 模块目录和 `tools/builtins/echo.py`，让 `register_echo` 把 schema 与执行函数注册到 registry：

```bash
# 创建或准备本节目录与文件，然后再写入实现。
mkdir -p packages/harness/myagentflow/tools/builtins tests/tools tests/chapters
```

保存下面两段代码后，在 my-agent-flow/backend 运行正文测试。测试直接验证 schema、echo 调用、未知名称和重复注册，不依赖仓库内的测试文件。

### 2.3 调用

echo 只接收 text，因此声明 required 并关闭额外字段。试传入整数 7，再传字符串“7”，前者触发 type 错误，后者原样返回。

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
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"],
                      "additionalProperties": False},
        fn=lambda text: text,          # 形参名 text 与 schema 的 properties 键一致，才能被 **args 展开
    ))
```

把下方代码放入本章测试文件。除schema和调用边界外，再用03篇阶段基线的 `build_graph` 验证模型工具请求确实经过registry并回到模型：

注册表的测试在需要时才用到 ToolSpec。让该符号只有一个导入来源，以便单独运行本文件时也能看出依赖。

my-agent-flow/backend/tests/tools/test_ch03_01_registry_body.py
```python
# 文件：backend/tests/tools/test_ch03_01_registry_body.py
# 验证点：schema 形状与必填项；重名/未注册两条失败路径；echo 能真正走通 03 篇阶段基线的工具循环图。
import pytest
from myagentflow.tools.builtins.echo import register_echo
from myagentflow.tools.registry import ToolRegistry, ToolSpec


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
    from myagentflow.tools.registry import ToolRegistry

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

### 2.7 用写入次数验证参数边界

新建以下测试。函数接受任意字段；如果漏掉验证步骤，它就会写入列表。用路径、规则、写入次数同时区分入参错误与业务异常。

`my-agent-flow/backend/tests/chapters/test_ch03_01_arguments.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch03_01_arguments.py
"""一、文件说明
    验证工具执行契约；使用本地替身和列表记录副作用。

二、覆盖
    test_invalid_arguments_never_reach_the_function：非法参数必须在写入前被拒绝；随后合法请求仍可执行一次。
    test_an_invalid_declaration_never_becomes_visible：无效或不支持的声明不能进入模型可见的工具目录。
    test_open_fields_schema_valued_extras_and_schema_snapshot：验证开放字段、额外字段子规则，以及注册与导出快照的隔离。
    test_even_open_fields_are_json_values：即使没有字段约束，也拒绝 NaN、非字符串键和元组等非 JSON 值。

三、运行
    uv run pytest tests/chapters/test_ch03_01_arguments.py -q
"""
import pytest
from myagentflow.tools.input_schema import ToolArgumentError
from myagentflow.tools.registry import ToolRegistry, ToolSpec

SCHEMA = {
    "type": "object", "required": ["rows"], "additionalProperties": False,
    "properties": {"rows": {"type": "array", "items": {
        "type": "object", "required": ["count"], "additionalProperties": False,
        "properties": {"count": {"type": "integer", "minimum": 1, "maximum": 3},
                       "mode": {"enum": ["copy", "read"]}},
    }}},
}


@pytest.mark.parametrize(("args", "path", "rule"), [
    ({}, "$", "required"),
    ({"rows": [], "extra": 0}, "$", "additionalProperties"),
    ({"rows": "bad"}, "$.rows", "type"),
    ({"rows": [{}]}, "$.rows[0]", "required"),
    ({"rows": [{"count": 1, "extra": 0}]}, "$.rows[0]", "additionalProperties"),
    ({"rows": [{"count": True}]}, "$.rows[0].count", "type"),
    ({"rows": [{"count": 0}]}, "$.rows[0].count", "minimum"),
    ({"rows": [{"count": 4}]}, "$.rows[0].count", "maximum"),
    ({"rows": [{"count": 1, "mode": "write"}]}, "$.rows[0].mode", "enum"),
    ([], "$", "object"),
])
def test_invalid_arguments_never_reach_the_function(args, path, rule):
    """非法参数必须在写入前被拒绝；随后合法请求仍可执行一次。"""
    writes = []
    registry = ToolRegistry()
    registry.register(ToolSpec("save", "写入", SCHEMA, lambda **kw: writes.append(kw)))
    with pytest.raises(ToolArgumentError) as error:
        registry.call("save", args)
    assert (error.value.path, error.value.rule) == (path, rule)
    assert writes == []
    valid = {"rows": [{"count": 3, "mode": "read"}]}
    registry.call("save", valid)
    assert writes == [valid]


@pytest.mark.parametrize("bad", [
    {"items": {"format": "date"}}, {"properties": {"field": {"$ref": "#/other"}}},
    {"additionalProperties": {"minLength": 2}}, {"required": "name"},
    {"$schema": "https://json-schema.org/draft-07/schema"},
])
def test_an_invalid_declaration_never_becomes_visible(bad):
    """无效或不支持的声明不能进入模型可见的工具目录。"""
    registry = ToolRegistry()
    with pytest.raises(ValueError):
        registry.register(ToolSpec("save", "写入", bad, lambda: None))
    assert registry.schemas() == []


def test_open_fields_schema_valued_extras_and_schema_snapshot():
    # 默认开放额外字段。属性名可以与未支持的关键字同名，应按字段名解释。
    """验证开放字段、额外字段子规则，以及注册与导出快照的隔离。"""
    spec = {"properties": {"format": {"type": "string"}}}
    registry = ToolRegistry()
    registry.register(ToolSpec("open", "", spec, lambda **args: args))
    spec["properties"].clear()
    registry.schemas()[0]["function"]["parameters"]["properties"].clear()
    assert registry.call("open", {"extra": 1}) == {"extra": 1}
    with pytest.raises(ToolArgumentError):
        registry.call("open", {"format": 1})
    registry.register(ToolSpec("map", "", {"additionalProperties": {"type": "boolean"}},
                               lambda **args: args))
    assert registry.call("map", {"x": False}) == {"x": False}
    with pytest.raises(ToolArgumentError):
        registry.call("map", {"x": 1})


@pytest.mark.parametrize("bad", [float("nan"), {1: "x"}, (1, 2)])
def test_even_open_fields_are_json_values(bad):
    """即使没有字段约束，也拒绝 NaN、非字符串键和元组等非 JSON 值。"""
    registry = ToolRegistry()
    registry.register(ToolSpec("open", "", {}, lambda **args: pytest.fail("进入函数")))
    with pytest.raises(ToolArgumentError):
        registry.call("open", {"field": bad})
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
uv run pytest tests/tools/test_ch03_01_registry_body.py tests/tools/test_ch03_01_graph_boundaries.py tests/chapters/test_ch03_01_arguments.py -q
```

### 4.1 验收

§3.2 的注册表基础用例预期 4 项通过；§4 合并运行预期 25 项通过。失败时先查 schema 的 required 字段、是否注册了 echo，以及图调用后是否按相同 `tool_call_id` 回灌 `ToolMessage`。

### 4.2 空目录验收命令

空目录复现仍从03篇阶段基线创建的统一练习根目录执行上述命令；不要改用仓库内 `tests/chapters` 的旧用例代替正文测试。

## 5. 完整化与边界

1. **已实现的入参边界**：§1 表列关键字均在本地实施。更复杂的方言、组合和引用需扩展声明检查及对应反例。
2. **结果 schema**：声明 `output_schema`，让模型知道结果是文本还是 JSON。
3. **副作用标级**：只读/可写/危险，策略层按级别定 allow/ask/deny，不靠命令字符串正则。
4. **超时声明**：每个工具自带默认超时，执行器统一施加。
5. **版本与弃用**：同名工具升级要能标记 deprecated，并在 schema 描述里提示替代工具。
6. **按场景裁剪**：同一张表按 agent/用户过滤可见工具，避免「全能助手」暴露危险命令。

后五项是扩展方向。

### 5.1 本章不做什么

- 输入验证截至 §1 的子集；结果 schema 与超时声明仍是扩展。
- 不做工具版本管理与弃用提示。
- 不做按用户/场景限权；策略在 03.7。
- 不承诺「注册即安全」：名字和描述都可能被模型误用。

### 5.2 下一章依赖

03.2 要把 `registry.call` 包进中间件链；如果执行器绕过 registry 直接调函数，03.1 的「一张表是唯一事实」就失效了。

## 审计补充：工具全集与延迟发现 {#audit-deferred-tools}

上游 `agents/lead_agent/agent.py::_refresh_deferred_registry_from_delta(all_tools, loaded_tools)` 刷新全量工具和已加载工具间的发现增量；`DeferredToolFilterMiddleware._filter_tools(ModelRequest)` 决定本次模型请求可见的 schema；`_handle_tool_search_result(ToolCallRequest, result)` 可返回 `Command` 更新图状态。注册存在、schema 对模型可见、发现后状态更新是三个不同观察点。搜索失败仍是工具失败，不可记作发现成功。本章先实现完整注册目录；[03.8 工具搜索与按轮绑定](../08-工具搜索与按轮绑定/README.md) 接续实现按运行发现、可见集更新与执行校验。详见[覆盖矩阵 03.1](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
