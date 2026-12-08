# 第 10.1 章　用户任务全链路



[章节目录](../README.md#章节) · [agent_learning · 端到端任务的观测点](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/05_practice_production_agent.md)

**知识点**　全链路练习需要有输入、可跟踪执行、交付物和失败回执。最终文本只是其中一项。

**动手观察**　运行 10 篇，逐项写出访问校验、认领、检索、编排、持久化和回读的证据；再用仿写 HTTP 用例检查跨过入口之后的范围。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

用一条用户任务检验各能力接到了真实入口。

- 端到端证据来自同一个入口、执行标识和结果链。
- 组件串联检查部件协作，入口测试检查实际装配。

## 2. 最小调用链

在 EvoFlow 先沿网关执行路径和 Agent 装配读取一轮，再读 cross_module_saga 了解跨模块场景如何搭测试。

**EvoFlow 阅读顺序**

1. [`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py)
2. [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021)
3. [`h:eval/scenarios/cross_module_saga.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/scenarios/cross_module_saga.py)

### 本章实现：01-用户任务全链路 {#implementation}

在 `my-agent-flow/backend/tests/chapters/test_ch13_01_e2e.py` 先定义固定回复的 `ScriptedModel`，再按顺序测试计划解析、图回复、消息与记忆落库、SSE 输出。运行 `uv --directory my-agent-flow/backend run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q`，检查同一回复能从消息表、任务记忆和 SSE 读回。


my-agent-flow/backend/tests/chapters/test_ch13_01_e2e.py

```python
class ScriptedModel:
    """返回固定文本，避免链路测试调用真实模型。"""

    def invoke(self, messages, *_args, **_kwargs):
        from langchain_core.messages import AIMessage
        return AIMessage(content="done")


def test_full_chain(monkeypatch, tmp_path):
    """计划依赖、图回复、消息落库、记忆与 SSE 全链路成立。"""
    from myagentflow.agents.lead_agent.graph import build_graph
    from myagentflow.agents.memory.agent_memory import AgentMemoryManager
    from myagentflow.persistence.chat_message_repositories import (
        append_message, list_messages,
    )
    from myagentflow.plans.parser import parse
    from myagentflow.runtime.events import EventStream

    plan = parse("- [ ] 读代码\n- [ ] 写实现 depends: 读代码")
    assert plan[1].depends == [plan[0].id]

    graph = build_graph(ScriptedModel())
    question = plan[0].title
    out = graph.invoke({"messages": [{"role": "user", "content": question}]})
    answer = out["messages"][-1].content
    assert answer == "done"

    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "m.sqlite"))
    from myagentflow.persistence import db

    db.reset_db()
    append_message("t1", "user", question)
    append_message("t1", "assistant", answer)
    saved = list_messages("t1")
    assert [(row["role"], row["content"]) for row in saved] == [("user", question), ("assistant", answer)]

    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path / "data"))
    from myagentflow.config.paths import reset_paths_cache

    reset_paths_cache()
    mem = AgentMemoryManager("planner")
    mem.add_to_task_history("t1", "assistant", saved[-1]["content"])
    remembered = mem.load_task_memory("t1")["conversation_history"][-1]
    assert remembered == {"role": "assistant", "content": answer}

    import json

    frame = EventStream().emit("done", text=remembered["content"]).to_sse()
    event_id, event_type, payload = frame.strip().splitlines()
    assert (event_id, event_type) == ("id: 1", "event: done")
    assert json.loads(payload.removeprefix("data: ")) == {"seq": 1, "text": answer}
```

## 3. 仿写与练习

用两节点任务约定依赖与授权，给模型替身一条工具请求，保存入口请求、运行 ID、同线程消息和结果。将取消、重连和失败复跑记录在同一张验证表。

仿写代码对照见 [`g:routers/chat.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/chat.py)、[`t:test_ch01_02_r0_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch01_02_r0_e2e.py)、[`t:test_ch13_01_e2e.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/tests/chapters/test_ch13_01_e2e.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py -q
```

现有 test_full_chain 串起图、消息表、记忆与 SSE 组件。完整验收还要从同一个 HTTP 请求观察工具调用、持久化和可读取的结果。

## 5. 完整化

仿写已有组件串联和单独的 HTTP 流式用例。跨 IM、工作流、知识库、网页与桌面的一体化还需真实入口证据。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
