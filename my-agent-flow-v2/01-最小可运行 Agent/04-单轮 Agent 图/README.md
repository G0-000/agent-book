# 第 01.4 章　单轮 Agent 图

[章节目录](../README.md#章节) · **开始学习从这里进 → [学习卡 01.4](./学习卡-01.4.md)** · 上一章：[01.3 Prompt 组装与指令层级](../03-Prompt%20组装与指令层级/README.md) · 下一章：[01.5 工具调用循环](../05-工具调用循环/README.md)

**一句话**：一条消息进图，过一个 `model` 节点，一次模型调用，出一条回答。system 仍然只在调用时临时插，state 里永不出现。

本章新建 **2 个代码文件 + 3 个测试文件**（替身、本章用例、CLI 用例），改 `cli/main.py` 加 `run` 子命令，收口线 `make test` 从 25 涨到 **32 passed**。

## 0. 前置与目录结构

**前置**：01.1 的工厂（`create_chat_model`）、01.3 的 `build_system_prompt()` 与 `messages_for_model()`。

**本章结束后你能**：

- `make run q="你好"` 走图打印回答，输出与 01.1 的 `ask` 一样
- 能说清 State / 节点 / 边 / reducer 各是什么，`END` 从哪来
- 能证明「跑两轮不会累积 system」——用测试，不靠肉眼
- 知道为什么 model 对象放在闭包里，而不是塞进 state

**本章目录结构**（相对 `AgentFlowBot/`；✅ 已有，⏩ 新建，✏️ 追加）

```text
AgentFlowBot/
└── backend/
    ├── packages/harness/agentflowbot/
    │   ├── agents/
    │   │   ├── ⏩ state.py                      图的状态：只放 messages
    │   │   └── lead_agent/
    │   │       ├── ✅ messages.py               01.3：临时插 system
    │   │       └── ⏩ graph.py                  图的装配 + run_once
    │   └── cli/
    │       └── ✏️ main.py                       加 run 子命令
    └── tests/
        ├── agents/
        │   ├── ⏩ fakes.py                      三个测试替身（01.4 起共用）
        │   └── ⏩ test_ch01_04_graph.py         6 个用例
        └── config/
            └── ⏩ test_ch01_04_06_cli.py        run / stream 的入口验收
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 1 | `agents/state.py` | `AgentState`：`messages` + `add_messages` reducer | `agents/thread_state.py::ThreadState`（继承 `AgentState`，字段多十几个） |
| 2 | `agents/lead_agent/graph.py` | `build_graph()` / `run_once()` | `agents/lead_agent/agent.py:1517` 的 `create_agent(...)` |
| 3 | `tests/agents/fakes.py` | Recording / Scripted / Streaming 三个替身 | 无（EvoFlow 用它自己的 mock 层） |
| 4 | `tests/agents/test_ch01_04_graph.py` | 6 个用例 | 无 |
| 5 | `cli/main.py` 的 `run` | 命令行走图 | `app/gateway` 的 chat 入口 |

## 1. 功能与知识点

### 1.1 图里只有五个词

| 词 | 是什么 | 本章对应 |
|---|---|---|
| State | 一个 TypedDict，声明图能读写哪些键 | `AgentState`（只有 `messages`） |
| reducer | 某个键「怎么合并」的规则 | `add_messages`：追加，不是覆盖 |
| Node | 一个函数：读 state，返回要写的键 | `model` 节点 |
| Edge | 节点之间的走向 | `model → END`（直边） |
| compile | 把声明变成可 `invoke` 的对象 | `graph.compile()` |

`END` 是 LangGraph 的保留节点名，表示「没有下一步」。

两个词要先分清：`Annotated[T, f]` 是「类型 T + 附注 f」，运行时 f 不校验任何东西；LangGraph 只约定一件事——键写成 `Annotated[T, f]` 时 `f` 是 reducer，写成裸 `T` 就没 reducer、节点返回值直接覆盖。`add_messages` 就是 `messages` 的 reducer，签名 `(旧值, 更新) -> 新值`：新 id 追加、已存在的 id 原地替换。详见 §4.1。


### 1.2 本章的图

```text
invoke({"messages":[Human("你好")]})
        │
        ▼
   ┌─────────┐
   │  model  │  messages_for_model() → model.invoke() → AIMessage
   └─────────┘
        │  直边
        ▼
       END
返回 {"messages": [Human, AI]}
```

### 1.3 四个知识点

| 知识点 | 在本章体现为 | 可观察证据 |
|---|---|---|
| 状态是显式声明的 | `AgentState` 只有 `messages` | 节点返回别的键会被**静默丢弃**（见 §5.1 的坑） |
| 追加而非覆盖 | `Annotated[list, add_messages]` | 两次节点返回会累加，不是互相替换 |
| system 不属于会话 | 节点调 `messages_for_model()` 临时插 | `state["messages"]` 里查不到 `SystemMessage` |
| 依赖不进 state | `model`、`system_prompt` 用闭包捕获 | 检查点里没有不可序列化的对象 |

### 1.4 为什么 system 不能写进 state

01.3 已经证明「临时插」是对的；这一章要在图上再验一次，因为图会**自动追加**：

```python
state["messages"].append(SystemMessage(...))   # 错：第 2 轮就两条 system
```

`add_messages` 只负责追加，不负责去重语义。一旦 system 进了 state，第 N 轮就是 N 条 system，而且改 prompt 后旧 system 还留在历史里，模型收到两套矛盾规则。

## 2. 最小实现 {#implementation}

**顺序不许换**：先声明状态 → 再写节点 → 再装配图 → 最后接 CLI 与测试。

### 2.1 六步

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `state.py` 的 `AgentState` | `graph.invoke({"messages": [...]})` 不报 schema 错 | `agents/thread_state.py:77` 的 `ThreadState(AgentState)` |
| 2 | `graph.py` 的 `_make_model_node()` | 节点函数返回 `{"messages": [reply]}` | `create_agent` 内部 `call_model`（`agent.py:1517` 调用处） |
| 3 | `build_graph()` | `compile()` 成功，图能跑 | `graph_cache.py`：为什么编译结果要缓存 |
| 4 | `run_once()` | 拿到最后一条 AI 的文本 | 网关 chat 入口的「取回答」逻辑 |
| 5 | CLI `run` 子命令 | `make run q="你好"` 打印 | — |
| 6 | 6 个用例 | `make test` 32 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `agents/state.py` | [01 状态-只放消息](./01-状态-只放消息.md) | `AgentState`、`add_messages` |
| `agents/lead_agent/graph.py` | [02 单轮图](./02-单轮图-一个节点一条边.md) | `build_graph`、`run_once` |
| `tests/agents/fakes.py` | [03 测试替身](./03-测试替身-三个假模型.md) | `RecordingModel`、`ScriptedModel`、`StreamingModel` |
| `tests/agents/test_ch01_04_graph.py` | [04 测试-六个用例](./04-测试-六个用例.md) | 6 个用例 |
| `cli/main.py` 的 `run` | [05 命令行-run](./05-命令行-run.md) | `run_agent` |
| `tests/config/test_ch01_04_06_cli.py` | 同上第 05 页 | `test_run_goes_through_graph` |

### 2.3 节点只有三行

```python
def call_model(state):
    reply = model.invoke(messages_for_model(state["messages"], system_prompt))
    return {"messages": [reply]}
```

第一行把 system 拼在**调用前**，第二行只说「新增了一条消息」。没有第三行——写 state 是图的活。

### 2.4 三个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| model 放闭包 vs 放 state | 闭包 | 图对象与 model 绑定，换模型要重建图 | 第 09 篇做 graph_cache 时按 model 名做 key |
| system_prompt 图级固定 vs 每轮回调 | 图级固定 | 一个图只服务一种 prompt | 02 篇记忆每轮变，改成 `prompt_provider()` |
| 不接检查点 | 不接 | 进程重启丢历史 | 04 篇接 SqliteSaver |

## 3. 内嵌测试

### 3.1 覆盖矩阵（7 个用例）

| 类型 | 用例 | 挡什么错 |
|---|---|---|
| 正常 | `test_single_run_returns_answer` | 图装错、边连错 |
| 接线 | `test_system_prompt_reaches_model_first` | system 没插、插错位置 |
| 边界 | `test_state_keeps_only_human_and_ai` | 把 system 写进 state |
| 回归 | `test_two_runs_do_not_accumulate_system` | 每轮 system 累积（最贵的错） |
| 边界 | `test_empty_system_prompt_is_allowed` | 空 prompt 仍插空 SystemMessage |
| 类型 | `test_ai_message_type_is_preserved` | 节点返回字符串而不是消息，01.5 就读不到 `tool_calls` |
| 入口 | `test_run_goes_through_graph`（CLI） | `run` 实际走了裸 invoke，绕过图 |

合计 7 个；25 + 7 = **32 passed**。

### 3.2 怎么跑

```bash
cd /Users/main/AgentFlowBot/backend
make test                                        # 现在整仓 48 passed（含 01.5、01.6）；只验本章用下一行
make lint                                        # All checks passed!
.venv/bin/python3.12 -m pytest tests/agents/test_ch01_04_graph.py -q   # 6 passed
```

## 4. 验收

### 4.1 三条命令

```bash
cd /Users/main/AgentFlowBot/backend
make test
make run q="你好"
make lint
```

期望：`make test` 现在是 **48 passed**（01.4 收口时为 32，之后 01.5 加 6、01.6 加 10）；`make run` 打 `echo: 你好`；`make lint` 打 `All checks passed!`。只验本章：`.venv/bin/python3.12 -m pytest tests/agents/test_ch01_04_graph.py tests/config/test_ch01_04_06_cli.py -q` → 8 个里 7 个属本章（另一个 `test_stream_prints_sse_frames` 属 01.6）。

### 4.2 手工看 state

```bash
.venv/bin/python3.12 -c "
from langchain_core.messages import HumanMessage
from agentflowbot.agents.lead_agent.graph import build_graph
from agentflowbot.models.factory import StubChatModel
g = build_graph(StubChatModel(), system_prompt='SYSTEM')
s = g.invoke({'messages': [HumanMessage(content='你好')]})
print([m.type for m in s['messages']])
print('system 在 state 里吗:', any(m.type=='system' for m in s['messages']))
"
```

期望：`['human', 'ai']` / `system 在 state 里吗: False`。

### 4.3 施工进度（2026-12-13）

| 文件 | 状态 | 证据 |
|---|---|---|
| `agents/state.py` | ✅ | 图能跑；`tool_rounds/stopped` 是 01.5 追加（见该章） |
| `agents/lead_agent/graph.py` | ✅ | 单轮版已被 01.5 覆盖为工具循环版 |
| `tests/agents/fakes.py` | ✅ | 3 个替身，01.5/01.6 复用 |
| `tests/agents/test_ch01_04_graph.py` | ✅ | 6 passed |
| CLI `run` | ✅ | `make run` 打印 `echo: 你好` |

## 5. 完整化与边界

### 5.1 本章不做，以及一个必须知道的坑

**坑：state 里没声明的键会被静默丢掉。**

节点 `return {"messages": [...], "foo": 1}`，`AgentState` 里没有 `foo`，图不报错、也不存它——下一个节点读 `state.get("foo")` 永远是 `None`。01.5 我第一次写 `stopped` 时没声明，结果路由永远判「没停」，图跑到递归上限 10000 才报 `GraphRecursionError`。**新增控制字段，第一件事是回 `state.py` 声明。**

本章不做：

- 不接检查点：01.2 的 `thread_state_reader` 只做了快照函数，图还没用 saver
- 不做 middleware：没有动态 prompt、没有工具权限、没有截断
- 不做缓存：每个 `build_graph()` 都重新编译（EvoFlow 有 `graph_cache`，LRU 12 条）
- 不做多轮：一次 `invoke` 只处理一条 human，历史靠调用方自己传

### 5.2 与 EvoFlow 的差异记账

| 项 | EvoFlow | AgentFlowBot | 差异原因 |
|---|---|---|---|
| 建图方式 | `create_agent(model, tools, middleware, system_prompt, state_schema=ThreadState)` | `StateGraph` + 手写节点 | ① 学一遍 create_agent 内部那一圈；② 本机 `langchain.agents` 导入即失败（`langchain` 1.x 要 `langgraph.runtime.ExecutionInfo`，本机 langgraph 1.0.9 没有这个符号），想用也用不了 |
| 状态字段 | `ThreadState`：sandbox / thread_data / artifacts / todos / viewed_images… | `AgentState`：只有 messages（01.5 加两个控制字段） | 会话资产是 04 篇之后的事 |
| 编译缓存 | `graph_cache.py`：按 (model, agent, thinking…) 做 LRU，环境变量开关 | 无 | 09 篇 |
| 预热 | `warm.py` 启动时预编译 | 无 | 09 篇 |
| middleware | 40+ 个，`wrap_model_call` 里改 prompt | 无 | 03.2 |

### 5.3 下一章依赖

01.5 会把 `model → END` 这条直边换成 `route_after_model` 条件边，并加 `tools` 节点。`graph.py` 会被整体覆盖；`state.py` 只加两个字段（`tool_rounds`、`stopped`）。`run_once()` 的签名不变，CLI 只需在 `build_graph()` 里多传 `tools=`。

