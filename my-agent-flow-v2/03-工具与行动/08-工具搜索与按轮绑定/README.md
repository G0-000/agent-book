# 第 03.8 章　工具搜索与按轮绑定

假设你注册了 100 个工具，但用户只想预览一份报表。模型第一步需要知道怎样找报表工具；到了填写参数时，它才需要看到该工具的参数声明。若每一轮都绑定全集，第一次搜索、工具结果回灌、最后回答都会携带相同的 100 份声明。可以直接在模型的 `bind_tools` 入口记录每次发送的名字和 JSON 字节数。

## 1. 从目录到执行

| 问题 | 谁负责 | 如何观察 |
|---|---|---|
| 服务端能路由哪些工具？ | 注册表保存声明、输入验证器和处理函数 | 完整目录包含报表，即使首轮没有它 |
| 此次运行找到了哪些工具？ | 本地搜索返回匹配名字，工具节点合并成功结果 | `loaded_tools` 从空列表变为报表名 |
| 这条模型请求收到了什么？ | 模型节点按核心集和已发现集导出 schema | `bound_tools` 与该次绑定的名称一致 |
| 能否真正执行这组参数？ | 工具节点先核对本次绑定，执行器处理权限，注册表校验参数 | 未批准、参数错误、同批猜名时，业务函数计数为零 |

沿 EvoFlow 的建图路径读三个位置。首先，`_refresh_deferred_registry_from_delta` 用完整目录减去已加载名构造延迟目录；然后 `_filter_tools` 在模型请求前筛选；搜索返回后，`_handle_tool_search_result` 解析命中、去重，并用 `Command(update=...)` 将新增名字交还给图。上游还区分主动运行、显式挂载的 MCP 工具，并能同步会话状态。核于 2026-12-28。[目录装配](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L407-L429) · [筛选与状态更新](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/agents/middlewares/deferred_tool_filter_middleware.py)

本课使用预注册工具的请求级筛选。读旧笔记《工具论文精读》中“大规模工具生态中意图感知的主动工具发现”一节，思考“先查到一个工具，再根据其产出找另一个”的依赖。教学实现选用可重放的词面匹配；其代价是同义词可能零命中，需要再查一次。官方文档也将预注册后的筛选与运行中引入新实现分开讨论。核于 2026-12-28。[工具笔记](../../../agent-learning/chapter_tools/06_paper_readings.md) · [LangChain 动态选择](https://docs.langchain.com/oss/python/langchain/tools#dynamic-tool-selection)

搜索回传名字，下一次模型请求获得参数声明。此过程只更新图状态，03.6 在注册表里保存的来源仍由 03.7 的策略读取。观察同一预览调用的三个时刻：搜索命中时客户端为 0 次，模型拿到声明并提出调用时仍为 0 次，批准并继续原运行后才变为 1 次。

## 前置与目录

接续 03.1 注册和参数校验、03.2 执行器、03.7 审批后的同一 `my-agent-flow/backend`。本章先在图内跑通。04.1 会把搜索入口装进聊天路由。普通 `ToolRegistry` 仍可用于小型静态工具图。

```text
my-agent-flow/backend/
├── packages/harness/myagentflow/
│   ├── tools/registry.py             修改，按名称导出
│   ├── tools/discovery.py            新建，目录与搜索
│   └── agents/lead_agent/
│       ├── state.py                 修改，加入运行级快照
│       └── graph.py                 修改，逐次绑定与执行核验
└── tests/chapters/test_ch03_08_discovery.py   新建，模型与处理函数记录器
```

## 2. 一次搜索如何抵达下一次绑定 {#implementation}

### 2.1 按名单导出声明

给原方法增加可选参数。省略名单可读取完整注册表，空集合导出零项。先过滤再复制 schema，避免为所有隐藏工具构造深拷贝。以下 diff 只改对应行，保留 03.1 的注册冲突和参数验证。

`my-agent-flow/backend/packages/harness/myagentflow/tools/registry.py`

```diff
--- a/packages/harness/myagentflow/tools/registry.py
+++ b/packages/harness/myagentflow/tools/registry.py
@@ -53,5 +53,5 @@
         self._tools.update(pending)

-    def schemas(self) -> list[dict[str, Any]]:
+    def schemas(self, names: set[str] | None = None) -> list[dict[str, Any]]:
         """给模型看的形状。字段名照 OpenAI function calling，别自创。"""
         return [
@@ -65,4 +65,5 @@
             }
             for s, _ in self._tools.values()
+            if names is None or s.name in names
         ]

```

### 2.2 搜索目录

新建下列模块。构造时先登记 `tool_search`，装配时用 `defer` 指定哪些工具先收起，其他工具属于核心集。查找仅读名字和描述，不调用匹配工具。查询限制为 96 个字符，默认取 3 项，最多 5 项；长度以输入原文计。同档用名字排序，使注册顺序和集合迭代顺序都不会改变排名。零命中返回空元组；无效输入回到图的普通工具错误通道。

`my-agent-flow/backend/packages/harness/myagentflow/tools/discovery.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/tools/discovery.py
"""工具装配保存目录；一次运行的发现名单由图持有。"""
from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass

from myagentflow.tools.registry import ToolRegistry, ToolSpec

SEARCH = "tool_search"
MAX_QUERY = 96
MAX_RESULTS = 5


@dataclass(frozen=True)
class SearchHits:
    """仅本地搜索入口返回此类型。给模型的是名字，图消费结构化结果。"""
    names: tuple[str, ...]

    def __str__(self) -> str:
        return json.dumps({"tools": self.names}, ensure_ascii=False)


class DiscoveryRegistry(ToolRegistry):
    """装配完成后共享只读目录。defer 只在建图前调用。"""

    def __init__(self) -> None:
        super().__init__()
        self._deferred: set[str] = set()
        # 先占用搜索名，后续同名注册仍由原注册表按整批重名处理。
        self.register(ToolSpec(SEARCH, "按名称或描述查找更多工具，下一轮可调用命中项。", {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {
                "type": "integer", "minimum": 1, "maximum": MAX_RESULTS,
            }},
            "required": ["query"], "additionalProperties": False,
        }, self.search))

    def defer(self, names: Iterable[str]) -> None:
        """收起一组已注册工具。先完整校验，避免无效名字只更新半个目录。"""
        group = set(names)
        if SEARCH in group or not group.issubset(self._tools):
            raise ValueError("延迟目录只能包含搜索入口以外的已注册工具")
        self._deferred.update(group)

    def search(self, query: str, limit: int = 3) -> SearchHits:
        """先匹配完整名字，再匹配名字子串、描述子串；同档按名字排序。"""
        if not isinstance(query, str) or len(query) > MAX_QUERY or not query.strip():
            raise ValueError(f"查询须为非空文本，最长 {MAX_QUERY} 个字符")
        if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ValueError(f"结果数须为 1 至 {MAX_RESULTS} 的整数")
        term = query.strip().casefold()
        ranked = []
        for name in self._deferred:
            spec, _ = self._tools[name]
            key = name.casefold()
            if term == key:
                rank = 0
            elif term in key:
                rank = 1
            elif term in spec.description.casefold():
                rank = 2
            else:
                continue
            ranked.append((rank, name))
        return SearchHits(tuple(name for _, name in sorted(ranked)[:limit]))

    def visible_schemas(self, loaded: Iterable[str]) -> list[dict]:
        """只深拷贝要发送的声明。保留注册顺序，便于比较相邻两轮的请求。"""
        visible = self._tools.keys() - self._deferred
        visible.update(self._deferred.intersection(loaded))
        return self.schemas(visible)
```

### 2.3 确定状态的寿命

把三个字段加入现有状态类型。消息仍按 reducer 追加；工具名按整份快照覆盖。图可以与其他线程共享，运行中的可见集只保存在本次图状态。即使沿用同一检查点，下一次从 START 进入也重置发现名单。

`my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/state.py`

```diff
--- a/packages/harness/myagentflow/agents/lead_agent/state.py
+++ b/packages/harness/myagentflow/agents/lead_agent/state.py
@@ -1,4 +1,4 @@
 """图状态：消息由 LangGraph reducer 追加，其他章节按需扩字段。"""
-from typing import Annotated, TypedDict
+from typing import Annotated, NotRequired, TypedDict

 from langchain_core.messages import BaseMessage
@@ -8,2 +8,6 @@
 class AgentState(TypedDict):
     messages: Annotated[list[BaseMessage], add_messages]
+    # 每项按整值覆盖；在同一线程开始下一次 invoke 时由起点重置。
+    loaded_tools: NotRequired[list[str]]
+    bound_tools: NotRequired[list[str]]
+    tool_batches: NotRequired[int]
```

### 2.4 在模型与工具之间交接名单

修改基线的图文件。按顺序追踪 START → 初始空名单 → `call_model` → `bind_tools` → `call_tools` → 下一次 `call_model`。假设模型在同一消息中给出“搜索 report”和“执行 report”。搜索执行完会得到候选名，但后一个调用来自搜索前的模型请求，仍须用那一轮的 `bound_tools` 判断。只有模型获得新声明并发起下一批调用时，执行器才会收到它。同步和异步共用已有工具批次驱动器；等待审批不会把执行器存入检查点。

`my-agent-flow/backend/packages/harness/myagentflow/agents/lead_agent/graph.py`

```diff
--- a/packages/harness/myagentflow/agents/lead_agent/graph.py
+++ b/packages/harness/myagentflow/agents/lead_agent/graph.py
@@ -12,4 +12,5 @@
 from myagentflow.agents.lead_agent.state import AgentState
 from myagentflow.runtime.tool_batch import tool_node
+from myagentflow.tools.discovery import SEARCH, DiscoveryRegistry, SearchHits

 logger = logging.getLogger(__name__)
@@ -28,10 +29,19 @@
     """构造单轮或工具循环图；工具回调是观察点，失败不能改变工具执行结果。"""
     graph = StateGraph(AgentState)
-    schemas = tools.schemas() if tools is not None else []
-    bound_model = model.bind_tools(schemas) if tools is not None else model
+    discovery = tools if isinstance(tools, DiscoveryRegistry) else None

     def call_model(state: AgentState) -> dict:
+        # 当前请求的声明同时交给预算检查和模型，工具回灌后会重新计算。
+        if discovery is not None:
+            schemas = discovery.visible_schemas(state.get("loaded_tools", []))
+        else:
+            schemas = tools.schemas() if tools is not None else []
+        bound_model = model.bind_tools(schemas) if tools is not None else model
         reply = invoke_for_turn(bound_model, state["messages"], with_tools=tools is not None, request_budget=request_budget, schemas=schemas)
-        return {"messages": [reply]}
+        update = {"messages": [reply]}
+        if discovery is not None:
+            # 保存本次请求的准确名单。接下来一个批次的所有调用都核对这一份快照。
+            update["bound_tools"] = [s["function"]["name"] for s in schemas]
+        return update

     def call_tools(state: AgentState, config: RunnableConfig):
@@ -41,4 +51,6 @@
         run_id = str(configurable.get("run_id") or "")
         approval_id = str(configurable.get("approval_id") or "")
+        bound = set(state.get("bound_tools", []))
+        loaded = set(state.get("loaded_tools", []))
         output_messages = []
         for call in getattr(last, "tool_calls", None) or []:
@@ -47,4 +59,6 @@
             call_id = str(call.get("id") or "")
             try:
+                if discovery is not None and name not in bound:
+                    raise KeyError("工具未绑定到本次模型请求")
                 if not isinstance(args, dict):
                     raise TypeError("工具调用 args 必须是对象")
@@ -62,4 +76,6 @@
                 read_result = yield invoke
                 output = read_result()
+                if discovery is not None and name == SEARCH and isinstance(output, SearchHits):
+                    loaded.update(output.names)
             except Exception as exc:
                 content = f"ERROR: {type(exc).__name__}: {exc}"
@@ -72,5 +88,9 @@
                         logger.exception("tool result observer failed: run=%s tool=%s", run_id, name)
             output_messages.append(ToolMessage(content=content, tool_call_id=call_id))
-        return {"messages": output_messages}
+        update = {"messages": output_messages}
+        if discovery is not None:
+            update["loaded_tools"] = sorted(loaded)
+            update["tool_batches"] = state.get("tool_batches", 0) + 1
+        return update

     def close_budget(state: AgentState) -> dict:
@@ -87,4 +107,6 @@
         if not isinstance(last, AIMessage) or not last.tool_calls:
             return END
+        if discovery is not None:
+            return "tools" if state.get("tool_batches", 0) < max_tool_rounds else "close_budget"
         turns = 0
         for message in reversed(state["messages"][:-1]):
@@ -96,5 +118,11 @@

     graph.add_node("call_model", call_model)
-    graph.add_edge(START, "call_model")
+    if discovery is None:
+        graph.add_edge(START, "call_model")
+    else:
+        # START 只在新调用时重置；工具回边和审批后继续原调用都保留本轮结果。
+        graph.add_node("begin_discovery", lambda state: {"loaded_tools": [], "bound_tools": [], "tool_batches": 0})
+        graph.add_edge(START, "begin_discovery")
+        graph.add_edge("begin_discovery", "call_model")
     if tools is None:
         graph.add_edge("call_model", END)
```

## 3. 记录真实的模型绑定和处理次数

新建以下测试文件。`Recorder` 在每次绑定时捕获一份名字元组，随后在真正调用模型时登记。最后一个测试用屏障固定两条线程都已进入首轮的时机。测试中的命令字符串仅交给策略判定，业务函数只追加内存记录。

`my-agent-flow/backend/tests/chapters/test_ch03_08_discovery.py`

```python
# my-agent-flow/backend/tests/chapters/test_ch03_08_discovery.py
"""模型记录每次实际绑定；计数只发生在工具函数内部。"""
import asyncio
from threading import Barrier

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from myagentflow.agents.lead_agent.graph import build_graph
from myagentflow.agents.middlewares.policy import PolicyMiddleware
from myagentflow.sandbox.approvals import ApprovalStore
from myagentflow.tools.discovery import SEARCH, DiscoveryRegistry
from myagentflow.tools.executor import ToolExecutor
from myagentflow.tools.registry import ToolSpec


def call(name, args, ident):
    return {"name": name, "args": args, "id": ident}


def search(query, ident="s", **kwargs):
    return call(SEARCH, {"query": query, **kwargs}, ident)


class Recorder:
    """每次 bind 都生成独立的绑定对象，并把名字传到实际 invoke 观察点。"""
    def __init__(self, reply):
        self.reply = reply
        self.bindings = []

    def bind_tools(self, schemas):
        names = tuple(s["function"]["name"] for s in schemas)
        owner = self

        class Bound:
            def invoke(self, messages):
                owner.bindings.append(names)
                return owner.reply(messages, names)

        return Bound()


def scripted(*batches):
    plan = iter(batches)

    def reply(messages, names):
        batch = next(plan, None)
        if batch is None:
            return AIMessage(content="终答 " + str(messages[-1].content))
        return AIMessage(content="", tool_calls=batch)

    return Recorder(reply)


def lab():
    """核心 echo 加两个延迟工具。query 不参与业务函数。"""
    reg, hits = DiscoveryRegistry(), []
    reg.register(ToolSpec("echo", "核心", {}, lambda: "echo"))
    schema = {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]}
    for name in ("report", "report_old"):
        def handle(count, label=name):
            hits.append((label, count))
            return f"{label}={count}"
        reg.register(ToolSpec(name, "报表", schema, handle))
    reg.defer(["report", "report_old"])
    return reg, hits


def exercise(reg, model, **kwargs):
    graph = build_graph(model, tools=reg, tool_executor=ToolExecutor(reg), **kwargs)
    return graph.invoke({"messages": [HumanMessage(content="报表")]}, {"configurable": {"run_id": "A"}})


def test_search_then_bind_and_execute():
    reg, hits = lab()
    model = scripted([search(" REPORT ", limit=1)], [call("report", {"count": 2}, "use")])
    out = exercise(reg, model)
    core = (SEARCH, "echo")
    assert model.bindings == [core, (*core, "report"), (*core, "report")]
    assert [m.tool_call_id for m in out["messages"] if isinstance(m, ToolMessage)] == ["s", "use"]
    assert hits == [("report", 2)]
    assert out["messages"][-1].content == "终答 report=2"
    assert len(reg.schemas()) == 4


def test_rank_and_cap_are_deterministic():
    reg = DiscoveryRegistry()
    names = ["z", "a", "f", "d", "e", "c", "b", "beta", "betamax"]
    for n in names:
        reg.register(ToolSpec(n, "beta", {}, lambda: None))
    reg.defer(reversed(names))
    assert reg.call(SEARCH, {"query": "beta", "limit": 5}).names == ("beta", "betamax", "a", "b", "c")
    assert reg.call(SEARCH, {"query": "BETA"}).names == ("beta", "betamax", "a")
    with pytest.raises(ValueError):
        reg.defer(["never_registered", SEARCH])


@pytest.mark.parametrize("args", [
    {"query": "absent"}, {"query": ""}, {"query": " "}, {"query": "x" * 97},
    {"query": 1}, {"query": "report", "limit": 6}, {"query": "report", "limit": 0},
    {"query": "report", "limit": True}, {"query": "report", "extra": True}, {},
])
def test_invalid_or_empty_search_keeps_visibility(args):
    reg, hits = lab()
    model = scripted([call(SEARCH, args, "bad")], [call("missing", {}, "unknown")])
    out = exercise(reg, model)
    results = [m for m in out["messages"] if isinstance(m, ToolMessage)]
    assert results[0].content == '{"tools": []}' if args == {"query": "absent"} else results[0].content.startswith("ERROR:")
    assert results[1].content.startswith("ERROR: KeyError")
    assert model.bindings == [(SEARCH, "echo")] * 3
    assert out["loaded_tools"] == [] and hits == []


def test_duplicate_search_and_same_batch_guess():
    reg, hits = lab()
    model = scripted([search("report", limit=1), call("report", {"count": 2}, "early")],
                     [search("report", "again", limit=1), call("report", {"count": "bad"}, "invalid")],
                     [call("report", {"count": 4}, "valid")])
    out = exercise(reg, model)
    assert out["loaded_tools"] == ["report"]
    results = {m.tool_call_id: m.content for m in out["messages"] if isinstance(m, ToolMessage)}
    assert results["early"].startswith("ERROR: KeyError")
    assert results["invalid"].startswith("ERROR: ToolArgumentError")
    assert model.bindings[1:] == [(SEARCH, "echo", "report")] * 3
    assert hits == [("report", 4)]


def test_search_exception_is_not_a_discovery():
    class Broken(DiscoveryRegistry):
        def search(self, query, limit=3):
            raise OSError("索引不可用")

    reg = Broken()
    reg.register(ToolSpec("target", "", {}, lambda: None))
    reg.defer(["target"])
    model = scripted([search("target")])
    out = exercise(reg, model)
    assert out["messages"][-2].content.startswith("ERROR: OSError")
    assert out["loaded_tools"] == [] and model.bindings == [(SEARCH,)] * 2


@pytest.mark.parametrize(("command", "expected"), [("tee sample", "ApprovalRequired"), ("mkfs demo", "PolicyDenied")])
def test_discovery_keeps_approval_and_deny(command, expected):
    reg, hits = DiscoveryRegistry(), []
    reg.register(ToolSpec("run_command", "演示策略", {}, lambda command: hits.append(command)))
    reg.defer(["run_command"])
    store = ApprovalStore()
    args = {"command": command}
    # 对 deny 分支预置内容完全匹配的批准单，仍必须在处理函数前拒绝。
    ticket = store.create("A", "run_command", args)
    if expected == "PolicyDenied":
        store.resolve(ticket.id, "approved")
    model = scripted([search("run_command")], [call("run_command", args, "cmd")])
    graph = build_graph(model, tools=reg, tool_executor=ToolExecutor(reg, [PolicyMiddleware(store)]))
    out = graph.invoke({"messages": [HumanMessage(content="检查")]},
                       {"configurable": {"run_id": "A", "approval_id": ticket.id}})
    assert f"ERROR: {expected}" in out["messages"][-2].content
    assert "run_command" in model.bindings[1] and hits == []


def test_checkpoint_and_new_invocation_reset():
    reg, hits = lab()
    model = scripted([search("report", limit=1)], [], [call("report", {"count": 9}, "guess")])
    graph = build_graph(model, tools=reg, checkpointer=InMemorySaver())
    for run, thread in [("A", "same"), ("B", "same")]:
        out = graph.invoke({"messages": [HumanMessage(content=run)], "loaded_tools": ["report"]},
                           {"configurable": {"run_id": run, "thread_id": thread}})
    assert model.bindings == [(SEARCH, "echo"), (SEARCH, "echo", "report"), (SEARCH, "echo"), (SEARCH, "echo")]
    assert out["messages"][-2].content.startswith("ERROR: KeyError") and hits == []


@pytest.mark.asyncio
async def test_parallel_runs_keep_each_others_tools_hidden():
    reg, hits = lab()
    barrier = Barrier(2)

    def reply(messages, names):
        last = messages[-1]
        query = next(m.content for m in messages if isinstance(m, HumanMessage))
        if isinstance(last, HumanMessage):
            barrier.wait(timeout=5)
            assert names == (SEARCH, "echo")
            return AIMessage(content="", tool_calls=[search(query, limit=1)])
        assert names == (SEARCH, "echo", query)
        if last.tool_call_id == "s":
            return AIMessage(content="", tool_calls=[call(query, {"count": 1}, "use")])
        return AIMessage(content=last.content)

    graph = build_graph(Recorder(reply), tools=reg, tool_executor=ToolExecutor(reg), checkpointer=InMemorySaver())
    async def run(query):
        return await graph.ainvoke({"messages": [HumanMessage(content=query)]},
                                   {"configurable": {"thread_id": query, "run_id": query}})
    outputs = await asyncio.gather(run("report"), run("report_old"))
    assert [out["messages"][-1].content for out in outputs] == ["report=1", "report_old=1"]
    assert sorted(hits) == [("report", 1), ("report_old", 1)]
```

## 4. 运行和排错

在 `my-agent-flow/backend` 运行全部发现用例。

```bash
uv run pytest tests/chapters/test_ch03_08_discovery.py -q
```

预期 18 项通过。在 `test_search_then_bind_and_execute` 中，三轮绑定数为 2、3、3，业务函数收到一次 `report(2)`，最后读到“终答 report=2”。把查询改成一个未注册的词，保留执行请求观察错误，再还原；第二轮应只有核心工具，处理次数为零。

| 现象 | 先看哪里 |
|---|---|
| 搜索回了名字，下一轮仍看不到 schema | 检查工具输出类型、节点返回的 loaded_tools，以及绑定是否在 call_model 内重新计算 |
| 同批搜索后猜名居然执行 | 检查批内守卫是否使用该 AI 消息绑定时的快照 |
| 同一线程下一次聊天仍可直接用上次的报表 | 检查 START 重置和工具回边是否指向不同节点 |
| 已看到工具但得到 ApprovalRequired | 观察原运行、名字、参数快照和批准状态。04.1 会沿真实 HTTP 暂停点继续 |
| 搜索次数多时仍收不到回答 | 核对工具批次上限与剩余请求预算；重复搜索也消耗一次批次 |

## 5. 读数与取舍

2026-12-28 的离线图使用 100 个同形状的本地样例工具，按 UTF-8 对 `json.dumps(schemas, ensure_ascii=False)` 计字节；旧图三轮均为 100 项、12,200 字节。本版额外注册搜索入口，首轮只发送核心样例和搜索工具（2 项、460 字节），命中一个工具后两轮各为 3 项、582 字节。这些是 schema 自身的序列化体积；真实请求另有历史、工具结果、服务端包装，模型质量与时延需要另测。

本地搜索遍历当前延迟目录，排序占用随匹配数增长；可扩展为索引加有界候选并单独评估漏选率。跨会话持久订阅、权限分层目录和外部 MCP 服务留给后续实现。当前运行可以看到工具名。聊天路由始终安装带策略的执行器；自己组图时只传注册表会直接走参数校验和处理函数。需要审批的工具应按 03.7 同时传入执行器。下一章从 [04.1 的聊天装配](../../04-运行状态与持久化/01-消息与会话持久化/README.md) 检查真实入口。
