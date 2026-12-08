# 第 03.1 章　工具协议与注册

[章节目录](../README.md#章节) · [agent_learning · 可发现的工具契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/03_custom_tools.md)

**知识点**　注册表把工具名称、参数规范和执行入口绑在一起。描述帮助模型选择，应用仍需校验参数。

**动手观察**　对比同一个工具在注册表与模型请求里的名称和必填字段，跑 schema 相关测试并记下参数缺失落在哪层。

## 0. 前置与目录结构

**前置**：读本章前，你应当已经按第 01.1 章建好 `backend/packages/harness/myagentflow/context/budget.py`、`backend/packages/harness/myagentflow/context/tool_tokens.py`、`backend/packages/harness/myagentflow/tools/tool_output_truncation.py`、`backend/packages/harness/myagentflow/tools/large_result_store.py`。本章在这些文件旁新增或修改，不会从零重写它们。

**本章结束后你能**：注册 `echo`，把 registry 传给01.5的工具图；模型发出 `echo` tool_call 后收到 `ToolMessage("hello")`，随后得到最终回复。未知工具仍以 `KeyError` 显式失败。

**本章目录结构**（相对练习根目录；带「←」的是本章要动的文件）：

```text
└── backend/
    ├── packages/
    │   └── harness/
    │       └── myagentflow/
    │           └── tools/
    │               └── registry.py    ← 本章新建/修改
    └── tests/
        └── chapters/
            └── test_ch03_01_registry_body.py    ← 本章测试
```

> **复现状态**：正文注册表与echo测试2项通过；本页再加入一项01.5图集成测试。测试都在第01篇已创建的同一练习项目中运行。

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

## 2. EvoFlow 对照

先打开下面的 EvoFlow 入口（固定提交 `ad05f276`），沿调用链读一遍，再回来写 §3：

[`h:tools/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tools.py) → [`h:tools/tool_catalog.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_catalog.py) → [`h:tools/minimal_schema.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/minimal_schema.py)

先修知识与实验：[agent_learning · 可发现的工具契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/03_custom_tools.md) · [篇级代码](../../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md#章节)

**与 EvoFlow 的差异**：

EvoFlow 的工具声明还带：side effects 标注、幂等键、超时、权限级别、结果 schema。本章只保留「名字/描述/入参 schema/函数」，其余交给执行器与策略层。

| 本项目符号 | EvoFlow 对应 | 保留 | 砍掉及原因 |
|---|---|---|---|
| 见 §3 代码与上表入口 | 见上表 | — | 按本章 §6 边界填写 |

## 3. 最小实现 {#implementation}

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

### 3.1 schema 生成

my-agent-flow/backend/packages/harness/myagentflow/tools/registry.py
```python
from dataclasses import dataclass
from typing import Any, Callable

@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    fn: Callable[..., Any]

class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"工具重名：{spec.name}")
        self._tools[spec.name] = spec

    def schemas(self) -> list[dict[str, Any]]:
        return [{"type": "function", "function": {
            "name": s.name, "description": s.description, "parameters": s.input_schema
        }} for s in self._tools.values()]

    def call(self, name: str, args: dict[str, Any]) -> Any:
        spec = self._tools.get(name)
        if spec is None:
            raise KeyError(f"未注册的工具：{name}")
        return spec.fn(**args)

```

不做「从函数签名自动推断 schema」：推断出来的 `required`、枚举、范围往往不准，宁可手写。

### 3.2 本章实现步骤

按 2.1 在 `tools/registry.py` 新建 `ToolSpec` 与 `ToolRegistry`，包含注册、schema 转换和调用。再创建 echo 模块目录和 `tools/builtins/echo.py`，让 `register_echo` 把 schema 与执行函数注册到 registry：

```bash
mkdir -p backend/packages/harness/myagentflow/tools/builtins backend/tests/tools
touch backend/packages/harness/myagentflow/tools/__init__.py backend/packages/harness/myagentflow/tools/builtins/__init__.py backend/tests/tools/__init__.py
```

保存下面两段代码后，在练习根目录运行正文测试。测试直接验证 schema、echo 调用、未知名称和重复注册，不依赖仓库内的测试文件。

### 3.3 调用

`**args` 直接展开：参数名必须和 schema 一致，多一个少一个都由 Python 抛 `TypeError`，不静默忽略。

my-agent-flow/backend/packages/harness/myagentflow/tools/builtins/echo.py
```python
from myagentflow.tools.registry import ToolRegistry, ToolSpec

def register_echo(registry: ToolRegistry) -> None:
    registry.register(ToolSpec(
        name="echo", description="原样返回文本",
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        fn=lambda text: text,
    ))
```

把下方代码放入本章测试文件。除schema和调用边界外，再用01.5的 `build_graph` 验证模型工具请求确实经过registry并回到模型：

my-agent-flow/backend/tests/tools/test_ch03_01_registry_body.py
```python
import pytest
from myagentflow.tools.registry import ToolRegistry, ToolSpec
from myagentflow.tools.builtins.echo import register_echo

def test_echo_schema_and_call():
    registry = ToolRegistry()
    register_echo(registry)
    schema = registry.schemas()[0]["function"]
    assert schema["name"] == "echo"
    assert schema["parameters"]["required"] == ["text"]
    assert registry.call("echo", {"text": "hi"}) == "hi"

class ScriptedModel:
    def __init__(self, responses): self.responses, self.calls = list(responses), []
    def bind_tools(self, schemas): self.schemas = schemas; return self
    def invoke(self, messages): self.calls.append(list(messages)); return self.responses.pop(0)

def test_unknown_and_duplicate_tools_fail():
    registry = ToolRegistry()
    register_echo(registry)
    with pytest.raises(KeyError):
        registry.call("missing", {})
    with pytest.raises(ValueError):
        register_echo(registry)

def test_echo_runs_through_the_01_5_graph():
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
    assert any(isinstance(m, ToolMessage) and m.content == "hello" for m in result["messages"])
    assert result["messages"][-1].content == "hello"
```

`ScriptedModel` 是本测试文件中的离线替身，不需要API密钥。

从 `my-agent-flow` 运行：`PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_01_registry_body.py -q`，预期 `3 passed`。

### 3.4 失败点

- schema 与函数签名不一致：调用时 `TypeError`，图回灌成 `ERROR`。
- 工具返回非字符串：图里 `str(output)` 归一，结构化结果会丢类型（在 03.2 讨论）。
- 工具内阻塞：同步工具会卡住整个图；长任务应走 03.4 后台任务。

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `tools/registry.py` | 声明 + 注册 + 调用 | `ToolSpec`、`ToolRegistry` |
| 2 | `tools/builtins/echo.py` | 最小工具样例 | `echo`、`register_echo` |
| 3 | `agents/lead_agent/graph.py` | 复用01.5工具请求与ToolMessage回灌 | `build_graph(model, tools=registry)` |
| 4 | `backend/tests/tools/test_ch03_01_registry_body.py` | registry单测与图集成 | 正文提供的3个用例 |

### 3.5 echo 为什么值得留着

第三项正文测试实际跑通 ToolRegistry → `bind_tools` → tool_call → registry.call → ToolMessage → 下一轮模型回复。该例只测echo，不包含执行器中间件；中间件在03.2加入。

### 3.6 取舍：一张全局表 vs 每会话一张

现在 `/api/chat` 每个请求新建 `ToolRegistry`：工具集合可以按请求裁剪（比如只给只读工具），代价是注册开销重复。全局表单例省开销，但做不到「按用户/场景限权」。

## 4. 内嵌测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 正常 | `test_echo_schema_and_call` | function schema 形状、required、调用返回 |
| 失败 | `test_unknown_and_duplicate_tools_fail` | 未注册与重复注册均失败 |
| 集成 | `test_echo_runs_through_the_01_5_graph` | tool_call经registry执行并回灌，模型返回最终答复 |

### 4.2 运行

从 `my-agent-flow` 运行正文测试：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_01_registry_body.py -q
```

正文复现：`3 passed`。

## 5. 验收

### 5.1 验收

从 `my-agent-flow` 运行正文测试：

```bash
PYTHONPATH=backend/packages/harness uv run pytest backend/tests/tools/test_ch03_01_registry_body.py -q
```

预期：`3 passed`。失败时先查schema的required字段、是否注册了echo，以及图调用后是否按相同tool_call_id回灌ToolMessage。

### 5.2 空目录验收命令

空目录复现仍从01.1创建的统一练习根目录执行上述命令；不要改用仓库内 `tests/chapters` 的旧用例代替正文测试。

## 6. 完整化与边界

1. **入参校验**：按 `input_schema` 在执行前校验，返回结构化错误而不是 `TypeError`。
2. **结果 schema**：声明 `output_schema`，让模型知道结果是文本还是 JSON。
3. **副作用标级**：只读/可写/危险，策略层按级别定 allow/ask/deny，不靠命令字符串正则。
4. **超时声明**：每个工具自带默认超时，执行器统一施加。
5. **版本与弃用**：同名工具升级要能标记 deprecated，并在 schema 描述里提示替代工具。
6. **按场景裁剪**：同一张表按 agent/用户过滤可见工具，避免「全能助手」暴露危险命令。

每项都要有独立测试；当前只完成协议最小面。

### 6.1 本章不做什么

- 不做参数校验、不做结果 schema、不做超时声明。
- 不做工具版本管理与弃用提示。
- 不做按用户/场景限权；策略在 03.7。
- 不承诺「注册即安全」：名字和描述都可能被模型误用。

### 6.2 下一章依赖

03.2 要把 `registry.call` 包进中间件链；如果执行器绕过 registry 直接调函数，03.1 的「一张表是唯一事实」就失效了。

## 审计补充：工具全集与延迟发现 {#audit-deferred-tools}

上游 `agents/lead_agent/agent.py::_refresh_deferred_registry_from_delta(all_tools, loaded_tools)` 刷新全量工具和已加载工具间的发现增量；`DeferredToolFilterMiddleware._filter_tools(ModelRequest)` 决定本次模型请求可见的 schema；`_handle_tool_search_result(ToolCallRequest, result)` 可返回 `Command` 更新图状态。注册存在、schema 对模型可见、发现后状态更新是三个不同观察点。搜索失败仍是工具失败，不可记作发现成功。仿写 `ToolRegistry.schemas()` 只列静态注册工具，没有延迟发现或 Command 更新；不加仿写实现。详见[覆盖矩阵 03.1](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。

源码锚点：[延迟注册表刷新](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L406)、[请求 schema 过滤](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/deferred_tool_filter_middleware.py#L113)、[发现结果处理](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/deferred_tool_filter_middleware.py#L192)。
