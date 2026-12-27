# 第 01.6 章　流式输出、重试与中断

[章节目录](../README.md#章节) · **开始学习从这里进 → [学习卡 01.6](./学习卡-01.6.md)** · 上一章：[01.5 工具调用循环](../05-工具调用循环/README.md) · 下一章：[第 02 篇](../../02-上下文与短期记忆/README.md)

**一句话**：图还是那张图，外面加三样东西——把「吐了一个字」变成事件、把「瞬时失败」重试、把「用户点了停止」变成一次干净的收尾。

本章**新建 4 个代码文件**（三个 `.py` 加一个空的 `runtime/__init__.py`）**+ 2 个测试文件**，另改 `cli/main.py`、`Makefile`、`tests/config/test_ch01_04_06_cli.py`，收口线原门槛为 48 项，含同步 2 项、流式 10 项回归，累计 **60 passed**。

## 0. 前置与目录结构

**前置**：01.5 的 `build_graph()`（签名不变）、01.4 的 `fakes.py`（加一个 `StreamingModel`）。

**本章结束后你能**：

- `make stream q="你好"` 打出 `event: start` / `event: delta` / `event: end` 三条 SSE 报文
- 说清「模型不支持流式时，为什么仍然要有一条 delta」
- 说清「中断时为什么不能用最终答案冒充已吐出的部分」
- 说清「哪些错能重试、哪些错一重试就是烧钱」

**本章目录结构**（相对 `AgentFlowBot/`；✅ 已有，⏩ 新建，✏️ 追加）

```text
AgentFlowBot/
└── backend/
    ├── packages/harness/agentflowbot/
    │   ├── runtime/
    │   │   ├── ⏩ __init__.py
    │   │   ├── ⏩ events.py         StreamEvent + to_sse（四种事件）
    │   │   ├── ⏩ retry.py          瞬时错误 + 指数退避
    │   │   └── ⏩ stream.py         run_stream：双订阅 + 退化 + 中断
    │   └── cli/
    │       └── ✏️ main.py           加 stream 子命令与 run_stream_cli
    ├── Makefile                     ✏️ 加 stream 目标
    └── tests/
        ├── runtime/
        │   ├── ⏩ test_ch01_06_stream.py     9 个用例
        │   └── ⏩ test_ch01_06_stream_terminal.py  10 项终态回归
        ├── agents/fakes.py          ✅ 复用 01.4 的 StreamingModel
        └── config/
            └── ✏️ test_ch01_04_06_cli.py    stream 用例 1 个
```

| # | 文件 | 干什么 | 对应 EvoFlow |
|---|---|---|---|
| 1 | `runtime/events.py` | `StreamEvent`：start/delta/end/error + `to_sse()` | `app/gateway/routers/events.py` 的 `StreamingResponse`（事件协议） |
| 2 | `runtime/retry.py` | `invoke_with_retry`：只重试 `TransientError`，指数退避 | `models/` 的 fallback / 凭证池（第 09 篇） |
| 3 | `runtime/stream.py` | `run_stream`：`stream_mode=["messages","updates"]`，退化与中断 | `astream` / `astream_events` + 网关翻译 |
| 4 | `cli/main.py` 的 `stream` | 把事件打成 SSE 到 stdout | 网关的 `text/event-stream` 响应 |
| 5 | `tests/runtime/test_ch01_06_stream.py` | 9 个用例 | 无 |

## 1. 功能与知识点

### 1.1 三种能力，三个不变量

| 能力 | 不变量 | 违反的后果 |
|---|---|---|
| 流式 | 成功为 start → delta* → end；运行失败由 CLI 发 error 并返回 1 | 前端先收到 delta 再收到 start，气泡顺序全乱 |
| 退化 | 最终模型轮不吐块时，从有效终答补发一条 delta | 上层要写两套读法；某天换模型时 UI 空白 |
| 中断 | `end` 里的 `text` 只能是**已经吐出去的部分** | 用户点了停止，界面上突然跳出一大段没见过的文字 |

### 1.2 SSE 报文长什么样

```text
event: start
data: {"prompt": "你好"}

event: delta
data: {"text": "你"}

event: end
data: {"text": "你好呀", "stopped": false}

```

三条规则：`event:` 一行、`data:` 一行、**空行结尾**。客户端靠空行判断「这条收完」。`ensure_ascii=False` 让中文原样出现，日志可读。

### 1.3 为什么双订阅 `["messages","updates"]`

| 只订 messages | 只订 updates | 两个都订（本章） |
|---|---|---|
| 模型不支持流式 → 一块都收不到，拿不到全文 | 节点整段返回 → 前端等整轮跑完才见字 | 有块就用块；没块用 updates 的最终文本退化成一条 |

### 1.4 为什么中断不用「杀线程」

`should_stop` 是一个无参回调，在发出文本后检查。返回 `True` 就发出带 `stopped=True` 的 `end` 并结束本层迭代。本章只验证已显示文本与终态，不保证阻塞中的远端模型立即停止，也没有验证所有底层资源回收；03篇异步基线与03.4再学习取消、关闭和进程回收。

### 1.5 哪些错误能重试

| 能重试（`TransientError`） | 不能重试 |
|---|---|
| 网络抖动、429 限流、502 网关 | 密钥错、参数非法、模型名不存在、schema 不合法 |

全都重试等于「把配置错误延迟 30 秒再报」，而且每次重试都真花钱。所以默认 `retry_on=(TransientError,)`，要重试别的错，调用方自己包一层再抛——「哪些错能重试」因此是可 review 的代码，不是猜的。

## 2. 最小实现 {#implementation}

**顺序不许换**：先有事件对象 → 再写流式 → 再写重试 → 最后接 CLI。

### 2.1 六步

| 步 | 写什么 | 写完能验证什么 | 读 EvoFlow 哪段 |
|---|---|---|---|
| 1 | `runtime/events.py` | `StreamEvent.delta("你").to_sse()` 格式对 | 网关 `StreamingResponse` 的事件名 |
| 2 | `runtime/retry.py` | 前两次失败第三次成功 | `models/` 的 fallback 分支 |
| 3 | `runtime/stream.py` | 三条事件、多块 delta | `astream_events` 的 `on_chat_model_stream` |
| 4 | 退化分支 | 不流式的模型也有一条 delta | 网关对「非流式」的兜底 |
| 5 | 中断分支 | `should_stop` 后 `end.stopped=True` | 前端 stop 按钮 → 后端 cancel |
| 6 | CLI `stream` + 测试 | `make test` 60 passed | — |

### 2.2 文件页

| 文件 | 页 | 关键符号 |
|---|---|---|
| `runtime/events.py` | [01 事件与 SSE](./01-事件与SSE.md) | `StreamEvent`、`to_sse`、四个类方法 |
| `runtime/stream.py` | [02 流式跑图](./02-流式跑图.md) | `run_stream`、`should_stop` |
| `runtime/retry.py` | [03 重试与退避](./03-重试与退避.md) | `invoke_with_retry`、`TransientError`、`RetryExhausted` |
| `cli/main.py` | [04 命令行-stream](./04-命令行-stream.md) | `run_stream_cli`、完整 CLI 文件 |
| `tests/runtime/test_ch01_06_stream.py` | [05 测试-十个用例](./05-测试-十个用例.md) | 9 + 1（CLI） |

### 2.3 三个取舍

| 取舍 | 本章选择 | 代价 | 什么时候换 |
|---|---|---|---|
| 事件协议自己定四个 | start/delta/end/error | 前端得跟着改 | 02 篇定协议后加 `tool_call` / `usage` |
| 重试用同步 `sleep` | `time.sleep` | 阻塞线程 | 接 async 时换 `await asyncio.sleep`（03 篇） |
| 中断靠轮询回调 | `should_stop()` | 只在块之间响应，长块无法打断 | 加 `CancellationToken`（03 篇） |

## 3. 内嵌测试

### 3.1 覆盖矩阵（9 + 1 个用例）

| 组 | # | 用例 | 挡什么错 |
|---|---|---|---|
| 事件 | 1 | `test_sse_frame_format` | 报文漏空行 / 中文被转义 / data 不是 JSON |
| 事件 | 2 | `test_stream_order_start_first_end_last` | 顺序错乱 |
| 流式 | 3 | `test_streaming_model_emits_multiple_deltas` | 把整段当一块吐 |
| 流式 | 4 | `test_non_streaming_model_degrades_to_one_delta` | 不流式时零 delta |
| 流式 | 5 | `test_should_stop_cuts_the_stream` | 中断后 `end` 冒充全文 |
| 重试 | 6 | `test_retry_succeeds_after_transient_failures` | 退避不是指数 / 次数不对 |
| 重试 | 7 | `test_retry_exhausted_keeps_last_error` | 丢原始异常，无法定位根因 |
| 重试 | 8 | `test_retry_does_not_swallow_other_errors` | 把配置错误也重试（烧钱） |
| 重试 | 9 | `test_retry_rejects_zero_attempts` | `max_attempts=0` 进死循环 |
| CLI | 10 | `test_stream_prints_sse_frames` | 命令行打不出 SSE / 退出码不对 |

**原门槛 38 + 10 = 48；加同步 2 项、流式 10 项回归，累计 60 passed**。

## 4. 验收

```bash
cd AgentFlowBot/backend
make test                        # 60 passed
make lint                        # All checks passed!
make stream q="你好"              # 三条 SSE 报文（stub 走退化路径）
```

期望（stub 不支持流式，所以只有一条 delta）：

```text
event: start
data: {"prompt": "你好"}

event: delta
data: {"text": "echo: 你好"}

event: end
data: {"text": "echo: 你好", "stopped": false}
```

### 4.1 施工进度

| 步 | 状态 | 证据 |
|---|---|---|
| 事件对象 + SSE | ✅ | `events.py`；用例 1、2 |
| 流式 + 退化 | ✅ | `stream.py`；用例 3、4 |
| 中断 | ✅ | 用例 5 |
| 重试 + 退避 | ✅ | `retry.py`；用例 6–9 |
| CLI `stream` | ✅ | 用例 10 |
| Makefile | ✅ | `make stream` |

## 5. 完整化与边界

### 5.1 坑：`stream_mode` 是列表时，每项产出的是 `(mode, payload)` 二元组

写成 `for chunk in graph.stream(...)` 直接取 `chunk.content` 会报「tuple 没有 content」。必须 `for mode, payload in ...` 再分派。

### 5.2 坑：`messages` 模式的 payload 是 `(chunk, metadata)`

不是 chunk 本身。`metadata["langgraph_node"]` 用来判断「这块是谁吐的」：tools 节点不产文本，但别的实现里可能产，不过滤就会把工具输出当回答流给用户。

### 5.3 坑：成功、停止、失败各看什么

成功时从最后一个模型节点读取可显示的正文。用户停止时把已发出的 delta 拼回并标记 stopped。工具达到上限或最终回复为空时，CLI 以 error 收尾并返回 1。

### 5.4 本章不做

| 不做 | 为什么 | 谁做 |
|---|---|---|
| 异步流式（`astream`） | CLI 是同步的，async 要整条链都改 | 03 篇（如果有 HTTP 入口） |
| 工具调用的流式事件 | 本章只验文本流 | 02 篇 |
| token / 用量事件 | 协议还没定 | 02 篇 |
| 重试时换模型 / 换凭证 | 需要多模型配置 | 09 篇 |

### 5.5 与 EvoFlow 的差异（记账）

| 项 | EvoFlow | 本章 | 何时补齐 |
|---|---|---|---|
| 事件协议 | 网关定名，前端约定 | 四个自定事件 | 02 篇定协议 |
| 流式入口 | `astream_events` + `StreamingResponse` | 同步 `graph.stream` + `print` | 03 篇 |
| 重试 | fallback 链 + 凭证池 + 超时 | 固定次数 + 指数退避 | 09 篇 |
| 中断 | 前端 stop → 后端 cancel | `should_stop` 回调 | 03 篇 |

### 5.6 最小闭环收口

六章结束后，`AgentFlowBot` 具备：配置与模型调用（01.1）、会话落库（01.2）、结构化 prompt（01.3）、图（01.4）、工具循环（01.5）、流式/重试/中断（01.6）。**60 passed**，`make run` / `make stream` / `make ask-t` 三条入口都能跑。

第 02 篇从这里往上加：记忆要跨轮（`ThreadState` 的 `ui_messages`、检查点）、会话要真的按 thread 隔离、prompt 要按记忆预算裁剪。
