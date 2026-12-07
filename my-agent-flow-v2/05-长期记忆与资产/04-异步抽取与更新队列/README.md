# 第 05.4 章　异步抽取与更新队列

[本篇可运行代码](../README.md#篇级最小闭环) · [agent_learning · 异步队列和重试](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md)

**知识点**　请求结束后可把抽取交给后台；队列和 worker 决定如何隔离失败、重试和收尾。

**动手观察**　运行 worker 用例并挑一个失败断言，画出入队、认领、处理、回写各步。标出哪一步失败后允许重试。

> 历史状态（未由本轮复跑）：聊天成功结束后已接入队列，应用生命周期启动和停止后台 worker。
> 当前重编排状态：章内知识/代码描述与下方测试结果属于历史记录，本轮未复跑本章测试；文章拆分和导航不代表本章已验收。当前统计见[覆盖矩阵](../../重编排框架与覆盖矩阵.md#四类进度账本)；本人学习进度待本人确认。
> 所属：第 05 篇　长期记忆与资产

本章 EvoFlow 源码阅读顺序为 [`h:agents/memory/queue.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/memory/queue.py)、[`h:agents/memory/updater.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/memory/updater.py)、[`h:agents/middlewares/memory_middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/middlewares/memory_middleware.py)。[仿写文件与测试索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md#按章对照源码与仿写证据)

## 1. 功能与知识点

### 功能

记忆不该在回答链路上同步抽取，否则首字延迟翻倍；队列做三件事：

1. **防抖合并**：同 `namespace + thread` 的多次入队合成一条，`due_at` 顺延（默认 3 秒）。
2. **到期出队**：`due(now)` 只取到期项，**不出队**；`ack()` 才删，失败还能重试。
3. **抽取**：`extract_atoms(model, text)` 让模型只输出 JSON 数组，代码做字段校验。
4. **写回**：`apply_atoms()` 逐条 `facade.remember`，低置信度由门面丢弃。
5. **失败退避**：`fail()` 计数 + `retry_later()` 重排，不丢任务。

### 知识点如何体现

| 知识点 | 在本功能里体现为 | 可观察证据 |
|---|---|---|
| 防抖不是节流 | 同键入队只追加内容并顺延 due_at | `test_debounce_merges_same_thread` |
| 出队要显式 ack | `due` 不删，`ack` 才删 | `test_ack_and_retry` |
| 模型只产 JSON | 抽取 prompt 固定字段，代码校验 | `validate_atom` |
| 容错优先级 | JSON 围栏/裸数组都能解，失败返回 [] | `test_extract_empty_and_bad_json` |
| 单条失败不拖批次 | `flush_queue` 逐条 try，失败只影响自己 | `test_flush_failure_keeps_item` |
| 写回可观测 | `apply_atoms` 返回真实落库 id | `test_flush_writes_atoms_and_recallable` |

**最小验收**：同 thread 两次入队 → 一条 item、`due_at` 顺延；到期后 `flush_queue` 抽 2 条、只写 1 条（一条空内容被丢），且可用关键词召回。

## 2. 最小调用链

```mermaid
flowchart TD
    A[聊天/工具写入点] --> B[queue.enqueue namespace text thread]
    B --> C{同键已存在?}
    C -- 是 --> D[追加文本 + due_at 顺延]
    C -- 否 --> E[新建 PendingUpdate]
    D --> F[worker/tick]
    E --> F
    F --> G[queue.due now]
    G --> H[extract_atoms model]
    H --> I{异常?}
    I -- 是 --> J[fail + retry_later]
    I -- 否 --> K[validate/apply_atoms]
    K --> L[ack]
```

### 2.1 防抖合并

```python
# 目录：backend/packages/harness/myagentflow/memory/；文件：backend/packages/harness/myagentflow/memory/queue.py（阅读示意，不作整文件替换）
item = self._items.get(key)
if item is None:
    item = PendingUpdate(key=key, namespace=ns, thread_id=thread_id, text=body)
    self._items[key] = item
else:
    item.text = f"{item.text}\n{body}" if item.text else body
    item.rounds += 1
item.due_at = now + self.debounce_seconds
```

每次新消息都把到期时间往后推：连续对话期间不抽取，等用户停一下再一次性处理。

### 2.2 抽取协议

```python
# 目录：backend/packages/harness/myagentflow/memory/；文件：backend/packages/harness/myagentflow/memory/updater.py（阅读示意，不作整文件替换）
reply = model.invoke([
    SystemMessage(content=_EXTRACT_PROMPT),
    HumanMessage(content=f"对话记录：\n{body}"),
])
atoms = [a for a in (validate_atom(r) for r in _parse_json_array(str(content))) if a]
```

`_parse_json_array` 先找 ```json 围栏，再退化到首个 `[...]`；两次都失败返回空列表，不抛异常——抽取失败不等于系统失败。

### 2.3 失败点

- 队列在进程内：重启丢未处理项；要做持久化得落表。
- `debounce_seconds=0`：每次入队立即可取，测试方便，线上会造成每轮一次抽取。
- 抽取模型和主模型共用：主模型限流时抽取也失败，任务会一直退避。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 3. 代码创建

| 顺序 | 文件 | 本章职责 | 关键符号 |
|---|---|---|---|
| 1 | `memory/queue.py` | 防抖队列 | `PendingUpdate`、`MemoryUpdateQueue` |
| 2 | `memory/updater.py` | 抽取、校验、写回 | `extract_atoms`、`validate_atom`、`flush_queue` |
| 3 | `memory/facade.py` | 落库与噪声过滤 | `remember` |
| 4 | `tests/chapters/test_ch05_04_updater.py` | 队列与抽取 | 5 个用例 |

### 3.1 为什么队列不直接写库

写库是「模型产出 → 代码校验 → 存储」三级；队列只负责调度。把写库放进队列会让「抽取失败」和「写库失败」混在一起，退避策略也没法分开。

### 3.2 取舍：内存队列 vs 持久化队列

内存队列零依赖、延迟低；重启丢任务，也无法多 worker 消费。当前选内存，持久化列进完整化。

### 3.3 上游对照

EvoFlow 的 MemoryUpdater 链还包含：会话结束触发、抽取去重、冲突写回、任务状态表、多 worker 租约、失败告警。本章只做「防抖 + 抽取 + 写回 + 退避」。

## 4. 测试

### 4.1 覆盖矩阵

| 类型 | 用例 | 验证什么 |
|---|---|---|
| 防抖 | `test_debounce_merges_same_thread` | 同键合并、due_at 顺延、到期前不可取 |
| 出队 | `test_ack_and_retry` | due 不删、fail 计数、retry_later 重排、ack 清理 |
| 端到端 | `test_flush_writes_atoms_and_recallable` | 抽取 2 条、写 1 条、可召回 |
| 容错 | `test_extract_empty_and_bad_json` | `[]` 与非 JSON 都返回空 |
| 失败 | `test_flush_failure_keeps_item` | 模型抛错时任务保留并计数 |

### 4.2 运行

工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch05_04_updater.py tests/chapters/test_ch05_04_worker.py -q
```

抽取、更新与 worker 测试合计 10 项。

## 5. 完整化

`/api/chat` 成功收尾时将用户消息和回答交给 `enqueue_exchange`。应用 lifespan 启停 `MemoryWorker`，按配置 `memory.worker_interval` 轮询，默认 5 秒。队列在进程内合并同一 subject 的上下文，worker 提取到期项、写入 atom 并确认处理。

持久化与跨进程认领、模型额度隔离和队列指标可以沿相同链路扩展。当前跨轮偏好的课堂用例使用替身和临时目录。

## 6. 边界与验收

运行 §4 的两组测试，核对成功回调入队、空输入跳过、写入与确认、重复启动和停止，以及配置间隔注入。进程重启后仍保留未处理队列的能力需要额外的持久化方案和测试。

### 下一章依赖

05.5 的产物与事项会被抽取成记忆；如果抽取把「事项 ID」当事实写进 atom，巩固时会被合并掉。
