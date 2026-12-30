# 第 10.10 章　每个用户请求的工具批次

[本篇目录](../README.md) · [10.9 章末工程](../09-知识库删除与活动索引/README.md) · [学习卡 10.10](学习卡-10.10.md)

同一线程先后问五个问题，每问都需要查一次记录。若上限是每问四批，第五问还应能查询。再把上限设为二：模型先要求同时登记 a、b，读回结果后才要求登记 c。执行轨迹应为三次写入、两次批次提交。用这两道题可以判断一个上限究竟扣在什么地方。

## 从 EvoFlow 的模型出口读起

沿 lead agent 的中间件装配找到 `AutomationRunGuardMiddleware`。它的同步与异步模型后置钩子都进入 `_apply`，先筛选无人值守任务，再在指定消息窗口统计工具回执。普通无人值守分支达到硬上限时移除下一次工具请求，并给出停机文字。主动任务还有自己的软阈值与收尾路径。阅读时分别圈出启用条件、计数表达式和最后返回的消息。[装配位置](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L871) · [后置判断](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/middlewares/automation_run_guard_middleware.py#L583) · [硬上限出口](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/agents/middlewares/automation_run_guard_middleware.py#L644)

本章借用模型输出入图前可以裁决的时机，为教学图定义另一项契约：每个外部用户请求最多完成 N 批。普通注册表和可发现工具共用这个口径。搜索本身也消耗一批。上游无人值守策略中的窗口、提醒和主动任务调度不在练习范围。上游源码在本地固定提交 `c09c3b8` 核对，日期为 2026-12-29。

| 观察量 | 看哪里 | 第一批 a、b 完成，第二批 c 等待批准时 |
|---|---|---|
| 工具回执 | 每个已完成调用的 `tool_call_id` | a、b 各有一条 |
| 已完成批数 | 父图的 `tool_batches` | 1；c 批完成才变成 2 |
| 用户请求 | 外部入口合并后的新 HumanMessage ID | 审批决定继续使用原请求 |
| 线程 | 检查点的 `thread_id` | 同一线程可以依次承载多个独立额度 |

## 从入口跟到终态

1. `build_graph` 校验上限，默认 4，0 表示仍可回答文本。负数、布尔值、小数、字符串和空值在建图时抛出 `ValueError`。
2. `START → begin_turn → call_model`。新用户消息建立自己的计数和可见工具名单，检查点保留历次消息。工具回边直接回模型。模型因长度截断临时构造的 HumanMessage 只进入下一次模型输入。用户发送与续写提示相同的文字仍是一个新问题。
3. 模型读到最后一批回执后仍有机会作答。如果再次要求工具，`admit_reply` 在消息提交前返回带 `tool_round_limit` 原因的文本。从完整历史出发，正常完成的批次中每个调用都能按 ID 配对，未获准的提议不会多出工具回执。该消息也可用于流式收尾和归档。
4. `tools → 批内子图 → finish_batch`。子图每步处理一个调用，提交该项的回执；父图等到整批收齐才加 1。若第二项要审批，恢复从它所在的步骤重新进入。批准判断必须放在它自己的不可逆操作之前。

阅读笔记 13.5「核心思路」的状态保存与恢复两步：把“同一次暂停的运行”和“同一线程的下一问”画成两条箭头。笔记举例的静态断点用 `invoke(None)`；本章动态 `interrupt()` 的决定通过 `Command(resume=...)` 送回。LangGraph 会重新进入暂停节点，默认子图在单次父节点调用内继承检查点。官方页于 2026-12-29 核对。[13.5 人机协作](../../../agent-learning/chapter_langgraph/05_human_in_the_loop.md) · [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) · [Subgraphs](https://docs.langchain.com/oss/python/langgraph/use-subgraphs)

## 顺序实现 {#implementation}

从 [03 第二工程基线](../../03-工具与行动/03-stage-baseline.md) 起，按 07.1 至 10.9 的正文完成已有工程。工作目录均为 `my-agent-flow/backend`。已有图提供模型调用、最终请求窗口检查、工具回调和策略等待。下面仅在 10.10 加入按请求计批与批内检查点。

1. [01-请求与计数](01-请求与计数.md) 写状态和模型出口。用两张纸分别记录消息 ID 和已完成批数。
2. [02-执行与检查点](02-执行与检查点.md) 接注册表、发现名单和批内子图。观察哪一层保存单项，哪一层提交整批。
3. [03-接回图入口](03-接回图入口.md) 把这两层接到已有模型和观测回调，保留历史修整与请求窗口检查。
4. [04-验证写入与恢复](04-验证写入与恢复.md) 运行两条反例、真实动态中断、续写和流式收尾。再做[旧检查点对照](04-验证写入与恢复.md#legacy-budget)。同样显示达到上限，为什么有时写了 c，有时没写？分别核对估算值、回执 ID 和实际写入。

旧检查点缺少 `tool_batches` 时，教学图按回执是否出现估算用量。即使只收到 a，估算也可能与收齐 a、b 时相同。当前图在 `finish_batch` 收齐本批回执后才增加计数。按请求计批和兼容旧历史都是本章的教学扩展。

## 排错与范围

第五问少一次写入，先看 `tool_turn_id` 与该问的消息 ID；a、b 用掉两批，检查计数是否移到了单项循环里。恢复后二次出现 a，读批内子图已完成项，并确认批准调用使用原 `thread_id`。流结束仍显示工具请求，检查写进根图的最后一条 AI 消息、原始工具字段与归档文字。

这些本地实验保证已提交回执的单项在指定中断恢复路径只执行一次。工具若先写外部系统、再在回执持久化前崩溃，仍需业务幂等键或外部事务。内存检查点的寿命是当前进程；真实远端工具、持久化服务故障和人工审批时延留给部署验证。
