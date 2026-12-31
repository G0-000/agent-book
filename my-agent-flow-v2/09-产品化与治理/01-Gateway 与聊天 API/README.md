# 第 09.1 章　Gateway 与聊天 API

[学习卡 09.1](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.1.md)

[章节目录](../README.md#章节) · [agent_learning · Gateway 组装与契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md)

同一线程先问 `ping`，再问“再来”。如果第二轮答了“回答2”，能证明模型看见了上一轮吗？替身只要把调用次数加一就能生成这个答案。要验证历史传递，得检查它第二次收到的消息。

## 0. 前置与目录结构

从 [08.7 章末工程](../../08-自动化与主动%20Agent/07-时隙与持久运行交接/README.md)继续手写，累计 177 项。保留 `packages/harness/myagentflow/automation/slot_runs.py`、`tests/chapters/test_slot_runs.py` 和既有模型工厂。以下目录和命令均从 `my-agent-flow/backend` 开始。缺少的目录随文件创建。

| 步骤 | 目录 | 按保存顺序列出文件，未标操作的均为新建 |
| --- | --- | --- |
| 1 | `packages/harness/myagentflow/config/` | `storage_config.py`、`checkpointer_config.py`、局部更新 `app_config.py` |
| 1 | `packages/harness/myagentflow/persistence/` | `db.py`、`chat_message_repositories.py`、`session_repositories.py` |
| 2 | `packages/harness/` | 局部更新 `pyproject.toml` |
| 2 | `packages/harness/myagentflow/agents/checkpointer/` | `omit_transcript.py`、`provider.py`、`thread_state_reader.py`、`__init__.py` |
| 3 | `packages/harness/myagentflow/session_execution/` | `lifecycle.py` |
| 3 | `app/gateway/` | `routers/chat.py`、整份替换 `main.py` |
| 3 | `tests/chapters/` | 先保存 `test_ch01_02_r0_e2e.py`，再保存 `test_ch09_01_http_boundaries.py` |
| 4 | `packages/harness/myagentflow/persistence/` | `turn_journal.py` |
| 4 | `app/gateway/routers/` | 局部更新第三步的 `chat.py` |
| 4 | `tests/chapters/` | `test_turn_recovery.py`，继续使用第三步的替身 |

## 1. 沿一次请求找三份证据

1. **客户端收到什么？** `create_app()` 挂载路由。测试通过 `TestClient` 把 `thread_id` 和 `text` 发到 `POST /api/chat`。从 `token` 帧拼回文本，再查 `done`。响应头发出后仍可能出现 `error` 或 `cancelled`，仅看 HTTP 200 无法判断成功。
2. **模型收到什么？** 路由调用 `factory.create_chat_model()`。测试只替换这个函数，保留实际路由、图和存储。图有检查点消息时，`initial_state` 只传入新问题。检查点没有消息时，先用 `list_messages` 按序回填可见历史。读 `StreamingE2EModel.calls[1]`，检查里面有没有第一问和回答。
3. **关库后留下什么？** `upsert_session_row` 登记会话，`chat_messages` 按线程和序号保存正文。第三步在选好历史后写问题，`stream_graph` 的 `final` 回调写完助手回答才允许发 `done`。第四步再处理图已有回答、应用库却写入失败的情况。

**源码对照**　2027-01-01 核对 [EvoFlow 的应用工厂](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/app.py#L343)和[路由注册](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/router_registry.py#L42)。上游可在启动期间分批挂载路由。本章简化为本地单用户工厂直接挂载聊天路由。对照[旧笔记的流式响应](../../../agent-learning/chapter_22_deployment/04_streaming_concurrency.md#在-fastapi-中实现流式-sse)，笔记用 JSON 的 `type` 表达进度，本章用 SSE 的 `event` 区分帧。共享替身和第四步的补交实验用于离线教学。

## 2. 依次保存四步文件 {#implementation}

1. [建立会话与有序消息表](./01-会话表与消息顺序.md)。沿同一线程的序号追踪写入和读回。
2. [装配检查点](./02-检查点与恢复来源.md)。保存完这一页再同步依赖。
3. [接入请求和流终态](./03-请求和流的终态.md)。写完入口就保存[共享 HTTP 测试](./03-请求和流的终态.md#shared-http)，再建导入它的边界测试。先验 4 项，累计 181 项。
4. [补交失败轮次](./04-未完成轮次与幂等恢复.md)。用同一个替身核对补交前后的调用次数。恢复测试 8 项通过后回到下方验收。

## 3. 章末验收 {#acceptance}

四步都完成后，在 `my-agent-flow/backend` 运行三个文件的定向全集，再回归当前手写工程。

```bash
uv run pytest tests/chapters/test_ch09_01_http_boundaries.py tests/chapters/test_turn_recovery.py tests/chapters/test_ch01_02_r0_e2e.py -q
uv run pytest -q
```

预期定向 12 项（第三步 4 项和第四步 8 项），累计 189 项。[学习卡选例](./学习卡-09.1.md)只选其中的两轮对话用例。核对第二轮的模型输入、两次回复和四条归档，再解释为什么补交旧回答不应增加模型调用次数。

若收集时找不到 `tests.chapters.test_ch01_02_r0_e2e`，回到[第三步的完整文件](./03-请求和流的终态.md#shared-http)核对目录与文件名。若归档有历史而模型没收到，检查两次请求的线程键、检查点和冷读时的消息顺序。

本章只练习本地 SSE。工作区与用户归属见 [09.4 会话入口授权](../04-身份、组织、ACL%20与%20Workspace/README.md)。

[进入 09.2 兼容协议、语音与代理](../02-兼容协议、语音与代理/README.md) · [接口权限与可观测评估](../../知识进阶/09-接口权限与可观测评估.md)

## 4. 历史实现对照（只读）

历史仿写项目 [`my-agent-flow@f528881`](https://github.com/G0-000/my-agent-flow/blob/f5288819e39b5bf20af4f9b5ed63caf03c5df8cf/backend/app/gateway/routers/chat.py#L55) 把从表中回填历史的逻辑拆成了独立函数。下方片段只供对照，不复制进工程。第三步的 `initial_state` 已在路由内完成回填。

`my-agent-flow/backend/app/gateway/routers/chat.py`

```python
def _history_from_table(thread_id: str, limit: int | None = None):
    """把消息表里的 user/assistant 还原成 LangChain 消息。

    只还原对话正文，不还原 tool 消息：工具结果属于图状态，消息表只归档
    「用户看到的内容」。这也意味着重建历史时不能声称与检查点逐字节一致。
    limit 缺省读 config.yaml 的 ``chat.history_limit``：回读条数是部署可调
    参数，不硬编码在路由里。
    """
    from langchain_core.messages import AIMessage, HumanMessage
    from myagentflow.config.app_config import get_app_config
    from myagentflow.persistence.chat_message_repositories import list_messages

    if limit is None:
        limit = get_app_config().chat.history_limit
    messages = []
    for row in list_messages(thread_id, limit=limit):
        if row["role"] == "user":
            messages.append(HumanMessage(content=row["content"]))
        elif row["role"] == "assistant":
            messages.append(AIMessage(content=row["content"]))
    return messages
```

## 审计补充：过载车道分类（只读扩展） {#audit-overload-lanes}

上游 `app/gateway/traffic_lanes.py::classify_path(path, method=...)` 将路径和方法映射为车道决策，`overload_action(lane)` 返回该车道的过载动作。输入是路径、HTTP 方法及车道，输出是分类/策略；规则分类并不证明压力下容量或延迟。仿写 `app/gateway/main.py::create_app` 装配路由，没有实现上游的车道策略，因此只读扩展，不新增功能。按样例比较普通数据请求与低优先级请求的分类和动作；本轮未跑压力测试。详见[覆盖矩阵 09.1](../../00-总览/过程记录/重编排框架与覆盖矩阵.md)。
