# 04 命令行-stream

| 项 | 值 |
|---|---|
| 代码路径 | `backend/packages/harness/agentflowbot/cli/main.py`（`stream` 子命令，**也是 CLI 的最终完整版**） |
| 文件角色 | 四个子命令的总入口：`ask` / `run` / `stream` / `history` |
| 被谁调用 | `__main__.py`（`raise SystemExit(main())`）；`tests/config/test_ch01_04_06_cli.py` |
| 依赖 | 配置、工厂、prompt、图、事件、流式、持久化 |
| 对应 EvoFlow | 网关的 chat / events 两个路由（HTTP 版）；本章是 CLI 版 |
| 本章位置 | 第 4 个文件；01.2 起四章累加，这里一次性给全 |

## 1. 它解决什么问题

`run` 只能拿到「最终答案」，看不到「正在生成」。`stream` 子命令把 `run_stream()` 的每条事件原样打成 SSE：在终端里能看见逐字滚出，接 HTTP 时把 `print` 换成 `yield` 就完事。

## 2. 完整代码

**完整文件，整段覆盖**：`backend/packages/harness/agentflowbot/cli/main.py`（含 01.1 的 `ask`、01.2 的 `history`、01.4 的 `run`、01.6 的 `stream`）

```python
"""命令行入口：读配置 → 造模型 → 问一句 → 打印；01.2 起可落库、可回读。

用法：
    agentflowbot ask "你好"                       不落库，只打印（01.1 的行为）
    agentflowbot ask "你好" --thread t1           本轮 user/assistant 写进消息表
    agentflowbot ask "你好" --model gpt-4o-mini   指定模型条目
    agentflowbot ask "你好" --config ../config.yaml
    agentflowbot history t1                       按 seq 回读某个会话
    agentflowbot history t1 --limit 2             只看最近两条
    agentflowbot run "你好"                       走 Agent 图（01.4 起，01.5 起可调工具）
    agentflowbot stream "你好"                    流式跑一轮，按 SSE 行打印事件（01.6 起）

设计原则：
    - 不传 --thread 时，行为与 01.1 完全一致：新功能不能改变老语义
    - 每加一个能力加一个子命令或一个可选参数，不重载已有参数的含义
    - 使用者能自己修的错（路径、vendor、条目名）打一行中文进 stderr，不抛调用栈
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from langchain_core.messages import HumanMessage

from agentflowbot.agents.lead_agent.graph import build_graph, run_once
from agentflowbot.agents.lead_agent.prompt import build_system_prompt
from agentflowbot.config.app_config import load_app_config
from agentflowbot.models.factory import create_chat_model
from agentflowbot.persistence import (
    append_message,
    init_schema,
    list_messages,
    upsert_session_row,
)
from agentflowbot.runtime.events import StreamEvent
from agentflowbot.runtime.stream import run_stream
from agentflowbot.tools.registry import default_registry


def build_parser() -> argparse.ArgumentParser:
    """构造参数解析器：四个子命令 ask / run / stream / history。

    每加一个能力就加子命令，不去改 ask 已经有的语义：
        ask     —— 01.1 的裸调用（不经图）
        run     —— 01.4 走图；01.5 起图里带工具
        stream  —— 01.6 流式，按 SSE 打印事件
        history —— 01.2 按 seq 回读会话
    """
    parser = argparse.ArgumentParser(
        prog="agentflowbot",
        description="AgentFlowBot 最小可运行 Agent（按章节逐章长成）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ask = sub.add_parser("ask", help="问一句，打印一条回答")
    ask.add_argument("prompt", help="要发给模型的话")
    ask.add_argument(
        "--model",
        default=None,
        help="用哪个模型条目；不填按 config.yaml 的 primary_model",
    )
    ask.add_argument(
        "--config",
        default=None,
        help="配置文件路径；不填按四级查找（参数 → 环境变量 → cwd → 上一级）",
    )
    ask.add_argument(
        "--thread",
        default=None,
        help="会话 id；传入则把本轮 user/assistant 写进消息表，不传就只打印",
    )

    run = sub.add_parser("run", help="走单轮 Agent 图，打印回答（01.4 起）")
    run.add_argument("prompt", help="要发给模型的话")
    run.add_argument("--model", default=None, help="用哪个模型条目；不填按 primary_model")
    run.add_argument("--config", default=None, help="配置文件路径；不填按四级查找")

    stream = sub.add_parser("stream", help="流式跑一轮，按 SSE 行打印事件（01.6 起）")
    stream.add_argument("prompt", help="要发给模型的话")
    stream.add_argument("--model", default=None, help="用哪个模型条目；不填按 primary_model")
    stream.add_argument("--config", default=None, help="配置文件路径；不填按四级查找")

    history = sub.add_parser("history", help="按 seq 打印某个会话的消息")
    history.add_argument("thread", help="会话 id")
    history.add_argument(
        "--limit",
        type=int,
        default=None,
        help="只看最近 N 条；不填打全部",
    )
    return parser


def run_ask(
    prompt: str,
    model_name: str | None,
    config_path: str | None,
    thread_id: str | None = None,
) -> int:
    """执行一次问答，把回答打到 stdout。

    顺序不能换：先读配置、造模型，再落库 user，最后才调模型。
    配错了就不写库，避免「用户问了一句、库里却多了一条模型从没见过的消息」。

    返回码：
        0  成功
        1  配置或调用出错（信息进 stderr，不抛栈）
    """
    try:
        config = load_app_config(config_path)
        model = create_chat_model(config=config, name=model_name)
        if thread_id:
            # 先建表再写：ask 和 history 谁先跑，都不依赖对方
            init_schema()
            # 第一句决定会话标题；后续轮次传进去也不会覆盖（仓储内部判断）
            upsert_session_row(thread_id, title=prompt)
            append_message(thread_id, "user", prompt)
        reply = model.invoke([HumanMessage(content=prompt)])
    except (FileNotFoundError, RuntimeError, StopIteration, IndexError) as exc:
        # 这四类是使用者能自己修的错（路径、vendor、条目名、空清单），
        # 所以打一行中文提示就退出，不把调用栈糊到屏幕上。
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    # reply.content 可能是 str，也可能是分块列表（多模态模型会这样）。
    # 本章只处理 str，其余情况退回 str(reply.content)。
    content = reply.content if isinstance(reply.content, str) else str(reply.content)
    if thread_id:
        # 落库失败不能把已经拿到的回答整轮作废，所以单独兜一层，
        # 只警告不返回 1：用户确实收到了回答。
        try:
            append_message(thread_id, "assistant", content)
        except Exception as exc:  # noqa: BLE001 - 记录并继续
            print(f"警告：回答未能落库（{exc}）", file=sys.stderr)
    print(content)
    return 0


def run_agent(prompt: str, model_name: str | None, config_path: str | None) -> int:
    """走图跑一轮问答。

    和 `run_ask` 的区别只有一个：这里经过 `build_graph()`，不是直接 `model.invoke()`。
    01.5 之后「调工具」就发生在图里，`ask` 那条裸调用路径永远不会调工具。

    返回码同 `run_ask`：0 成功，1 配置或调用出错。
    """
    try:
        config = load_app_config(config_path)
        model = create_chat_model(config=config, name=model_name)
        # 每轮重拼 system（01.3 的约定）；图的节点在调用前临时插进去
        # 01.5 起带工具：notes/ 目录下的 read_note
        graph = build_graph(model, system_prompt=build_system_prompt(), tools=default_registry())
        answer = run_once(graph, prompt)
    except (FileNotFoundError, RuntimeError, StopIteration, IndexError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(answer)
    return 0


def run_stream_cli(prompt: str, model_name: str | None, config_path: str | None) -> int:
    """流式跑一轮，把每条事件按 SSE 报文打到 stdout。

    出错也要发一条 error 事件而不是只写 stderr：流式客户端只读事件流，
    它不会去看 stderr。同时返回码给 1，脚本仍能判断失败。
    """
    try:
        config = load_app_config(config_path)
        model = create_chat_model(config=config, name=model_name)
        graph = build_graph(model, system_prompt=build_system_prompt(), tools=default_registry())
        for event in run_stream(graph, prompt):
            print(event.to_sse(), end="")
    except (FileNotFoundError, RuntimeError, StopIteration, IndexError, ValueError) as exc:
        print(StreamEvent.error(f"错误：{exc}").to_sse(), end="")
        return 1
    return 0


def run_history(thread_id: str, limit: int | None = None) -> int:
    """打印某个会话的消息。没有消息时返回 1，让脚本能判断。

    只读 sqlite：不需要 --config，也不需要模型。
    """
    init_schema()
    rows = list_messages(thread_id, limit=limit)
    if not rows:
        print(f"没有找到会话 {thread_id} 的消息", file=sys.stderr)
        return 1
    for row in rows:
        print(f"seq={row['seq']}\t{row['role']}\t{row['content']}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 总入口。argv 传 None 时读 sys.argv，测试里可以直接传列表。"""
    args = build_parser().parse_args(argv)
    if args.command == "ask":
        # 第 4 个形参叫 thread_id，而 argparse 生成的属性叫 thread，名字不一样，
        # 所以这里用关键字传，避免「谁是谁」看不出来。
        return run_ask(args.prompt, args.model, args.config, thread_id=args.thread)
    if args.command == "run":
        return run_agent(args.prompt, args.model, args.config)
    if args.command == "stream":
        return run_stream_cli(args.prompt, args.model, args.config)
    if args.command == "history":
        return run_history(args.thread, args.limit)
    return 2  # argparse 的 required=True 已经挡住这种情况，留着兜底
```

配套的 `backend/packages/harness/agentflowbot/__main__.py`（一行逻辑，不随章节变）：

```python
from agentflowbot.cli.main import main

raise SystemExit(main())
```

`Makefile` 里本章新增的两行目标（其余目标 01.1–01.2 已有）：

```make
# 走图：01.4 的单轮图，01.5 起带工具。
run:
	$(PY) -m agentflowbot run "$(q)" --config $(config)

# 流式：按 SSE 报文逐条打印事件（start / delta / end）。
stream:
	$(PY) -m agentflowbot stream "$(q)" --config $(config)
```

## 3. 调用关系

```text
python -m agentflowbot stream "你好"
  └── __main__.py → main(["stream", "你好"])
        └── build_parser() → args.command == "stream"
              └── run_stream_cli(prompt, model, config)
                    ├── load_app_config / create_chat_model
                    ├── build_system_prompt()                 01.3
                    ├── build_graph(..., tools=default_registry())   01.4/01.5
                    ├── for event in run_stream(graph, prompt):       01.6
                    │     └── print(event.to_sse(), end="")
                    └── 异常 → StreamEvent.error(...).to_sse() + return 1
```

| 子命令 | 起于 | 走图 | 落库 | 输出 |
|---|---|---|---|---|
| `ask` | 01.1 | ❌ 裸 invoke | `--thread` 时落 | 纯文本 |
| `run` | 01.4 | ✅ | ❌ | 纯文本 |
| `stream` | 01.6 | ✅ | ❌ | SSE 报文 |
| `history` | 01.2 | ❌ | 只读 | `seq/role/content` |

**顺序反了会怎样**：`run_stream_cli` 里若先建图再读配置，配置错会晚一步暴露；若把 `print` 写在 `try` 外面，异常时既有半截 SSE 又有 traceback，客户端解析不了。

## 4. 知识点

### 4.1 为什么 `stream` 出错也发 `error` 事件

流式客户端**只读事件流**，不会去读 stderr。只在 stderr 打一行，前端就表现为「流突然断了、没有任何提示」。发一条 `error` 事件，前端能显示「出错了：配置路径不存在」。

### 4.2 为什么 `run` 和 `stream` 都各写一个函数

`run` 要「一次拿到全文」，`stream` 要「边跑边给」。合成一个函数就要在里面 `if stream:` 分两套逻辑，测试也得跟着分支。多一个 20 行的函数，换来两条互不干扰的路径。

### 4.3 `main()` 里的 `thread_id=args.thread`

argparse 的属性名是 `thread`（因为 `add_argument("--thread")`），而函数形参叫 `thread_id`。用关键字传参，读代码时不会把两个名字对错。

### 4.4 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | 使用者错误（配置 / 条目名 / 图没产出） |
| 2 | argparse 参数错误（含 `required=True` 兜底） |

## 5. 自己动手验证

```bash
cd /Users/main/AgentFlowBot/backend
make stream q="你好"                      # 三条 SSE（stub 走退化，只有一条 delta）
make stream q="你好" | grep -c '^event:'  # 3
.venv/bin/python3.12 -m agentflowbot stream "x" --config /nope.yaml; echo "exit=$?"   # 一条 error 事件 + exit=1
```

## 6. 常见错误

| 现象 | 原因 | 修法 |
|---|---|---|
| 只看到 `event: start` 就断 | 异常被抛出且没转成 error 事件 | 异常也要 `print(error.to_sse())` |
| SSE 粘成一行 | `print` 没加 `end=""`，多打了换行 | `print(frame, end="")` |
| 事件之间少空行 | `to_sse` 尾部只有一个 `\n` | 双换行 |
| `ask` 的行为变了 | 改动了共用分支 | 每个子命令一个函数 |
