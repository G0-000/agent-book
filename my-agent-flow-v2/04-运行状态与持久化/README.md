# 第 04 篇　运行状态与持久化

[上一篇](../03-工具与行动/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../05-长期记忆与资产/README.md)

## 本篇对应的代码

[分支 篇04-运行状态与持久化](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8704-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96) 保存 04.1–04.4 全部 4 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96) · [固定代码 8892775b](https://github.com/G0-000/AgentFlowBot/tree/8892775b711f5b199cdf6fef3152e4328cec6575) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇04-运行状态与持久化
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。固定版为 156 项。

```sh
uv run --locked pytest -q
```

**一句话**：把「内存里的东西」换成「表里的行」：消息按 seq 接续、轮次状态可续跑、运行有生命周期、会话能冻结成分享快照。

**当前正文**　在自己的 `AgentFlowBot` 练习副本中，新建轮次检查点、运行登记与分享模块，并在 [04.4](./04-分享、导出与一致性/README.md#implementation) 给会话仓储追加单行查询。第四篇固定版仍从侧栏第一页找标题，保留原有 3 项分享测试。按当前正文新增跨页等 3 项回归后，从第三篇的 143 项累计到 **159 项**。

## 0. 前置与目录结构

**前置**：03 篇全部；01.2 的 `db.py` / `chat_message_repositories.py` / `session_repositories.py`。

**本篇结束后你能**：

- 在同一进程重开连接，再用不同 PID 的解释器读回已提交的会话与消息
- 用 `message_to_dict` / `messages_from_dict` 存取消息，并说出为什么不能 `model_dump`
- 让一轮被中断的对话续跑且不重复写用户消息
- 说清检查点是轮次级：崩溃那一轮内部消息会丢、续跑会重做工具
- 用 `RunRegistry` 走完 running → finished / failed / cancelled 并读事件
- 让会话掉出侧栏第一页，核对导出原题与摘要，再读回创建时的分享快照

**本篇目录结构**（相对 `AgentFlowBot/`；⏩ 本篇新建，✏️ 本篇修改，✅ 已有）

```text
AgentFlowBot/backend/
├── packages/harness/agentflowbot/
│   ├── ✅ persistence/db.py               04.1 复用：路径优先级
│   ├── ✅ persistence/chat_message_repositories.py   04.1 复用：append / list
│   ├── ✏️ persistence/session_repositories.py       04.1 复用，04.4 追加按键查询
│   ├── ⏩ agents/checkpointer/state_store.py          04.2 轮次检查点 + run_resumable
│   ├── ⏩ runtime/runs.py                             04.3 运行生命周期与事件
│   └── ⏩ persistence/share.py                       04.4 导出 / 摘要 / 分享快照
└── tests/persistence/                                本篇新建 4 个测试文件，16 个用例
```

## 1. 功能与知识点

| 章 | 功能 | 一句话知识点 |
|---|---|---|
| [04.1 消息与会话持久化](./01-消息与会话持久化/README.md) | 沿用 01.2 仓储；对照连接重开与独立解释器读回 | seq 接续；内存库关闭即丢 |
| [04.2 Checkpoint 与恢复](./02-Checkpoint%20与恢复/README.md) | `TurnStateStore` + `run_resumable()` | 中断轮次续跑不重复 user 消息；finished 后开新一轮 |
| [04.3 运行生命周期与事件](./03-运行生命周期与事件/README.md) | `RunRegistry` 状态机 + `run_events` | running 可查；终态不可再变 |
| [04.4 分享、导出与一致性](./04-分享、导出与一致性/README.md) | `export_thread` / `export_digest` / `create_share` / `resolve_share` | 按键取标题，跨页不影响导出，分享冻结在创建时 |

## 2. 运行与验收

在读者工程 `AgentFlowBot/backend` 依次运行。

1. 检查当前正文篇末累计 159 项。

```bash
make test
```

2. 检查静态规则。

```bash
make lint
```

| 章 | 验收看到什么 | 状态 |
|---|---|---|
| 04.1 | 写方退出 0；异 PID 读回会话和两条消息，续写 seq=3；另一文件为空 | ✅ 146 passed |
| 04.2 | user 消息只有 1 条；新轮正常；状态再次 finished | ✅ 149 passed |
| 04.3 | status=finished；events 按 seq；status=failed 且异常抛出 | ✅ 153 passed |
| 04.4 | 第 20→21 位原题与摘要不变，新增消息只改变新导出，展示名独立 | ✅ 159 passed |

## 3. 与 EvoFlow 的差异（记账）

| 项 | EvoFlow（v1.3.70 / 1.4.0） | 本篇 | 何时补 |
|---|---|---|---|
| 检查点 | `agents/checkpointer/provider.py` 节点级 SqliteSaver | `state_store.py` 轮次级 | 需要节点级恢复时接 LangGraph checkpointer |
| 运行记录 | `runtime/`、`session_execution/`、`cancellation/` | `runs.py` 一张表 + 事件表 | 09 篇补取消信号 |
| 导出 | `organizations/export.py` | `share.py` 单会话导出 | 多会话/组织级导出时扩 |
