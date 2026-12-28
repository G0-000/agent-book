# 10.14 未发出意图的受控封存

一次登记已经在发送方留下意图，进程随即退出。接收方两次都回答 unknown。此时再点一次“发送”有风险：接收方看到的空行，与旧请求仍在途中完全相容。完成本章后，你可以让有写权限的操作者选择封存这一代，也可以继续等待并查询。两条路径共用原业务键。

## 先沿发送路径辨认证据

从 EvoFlow 飞书渠道的 [_send_card_message_locked](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/feishu.py#L3500) 读起。它用线程、来源消息及正文指纹识别重复更新；命中时清理流状态，首次进入时推迟写指纹，给失败后的更新留出机会。顺着同一函数看到成功分支的[指纹写入](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/feishu.py#L3696)。这段上游代码解释发送侧为何要分辨意图和成功。两库、显式封存与两代预算是本课程的本地协议。

先完成 [10.13](../13-接收方查询与未知结果对账/README.md) 的两个服务，保留 08.6 的人工核证与 10.12 的请求作用域。在 10.13 基线中，发送方写入 apply 与 uncertain 后、发 HTTP 前退出 76。重启后推进两次，接收套接字收到 0 次 apply、2 次 query，业务表有 0 行登记。只有故障注入者知道“尚未发出”。面对相同的 unknown，普通调用者仍须考虑在途请求。

[旧笔记 22.8「注意事项与最佳实践」](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)把发送邮件与设置标记写成两个步骤。试着在两步之间画一条崩溃线：标记不足以独立证明外部效果。将同样的线画在 sender.sqlite 与 peer.sqlite 之间，只有掌管登记的接收方可以原子承诺“此代以后不能再写入”。SQLite 的 IMMEDIATE 写事务给两个竞争决定安排先后；HTTP 对自动重试的要求则取决于操作语义。资料核读于 2026-12-29。[SQLite 事务 §2.1–2.2](https://www.sqlite.org/lang_transaction.html) · [RFC 9110 §9.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2)

## 三处观察点与操作选择

| 你看见什么 | 能证明什么 | 下一动作 |
|---|---|---|
| sender.evidence 有 apply 意图 | 已提交要发送的身份、参数与代号 | 沿同一句柄查询，或由该请求的写入者显式封存 |
| 套接字收到 apply | 消息已抵达处理器，可能还没取得写锁 | 仍等待接收事务作决定 |
| peer.outcomes 有首次回执 | 登记已提交，封存同代也须返回原回执 | 校验后发布原登记号 |
| peer.outcomes 只有 sealed=n | 此业务键的第 n 代及更早尝试已被排除 | 第一代的有效证据开放第二代，第二代的有效证据使预算耗尽 |

查询读取现有事实。封存会在接收事务中产生一个新的约束。撤销已登记业务需要该业务另外定义补偿流程。若原 apply 先提交，操作者得到的仍是原登记。若 seal 先提交，迟到的旧代只能得到已封存或已存在的业务结果。

## 调用链和恢复时间线

1. 写凭证受理登记后产生公开 handle。GET /deliveries/{handle} 用工作区和主体查所属记录，允许只读凭证看当前 attempt、status、receipt。无投递意图时 attempt 为 0。
2. 操作者带写凭证调用 POST /deliveries/{handle}/seal，正文只含 expected_attempt（整数 1 或 2）。取得该句柄的跨进程锁后再比较代号，过期操作返回 409。服务端从持久记录取 caller、operation、规范化 label；只有配置好的本机地址和服务凭证能够用于对端调用。
3. 发送方先在 evidence 保存来源、操作者、作用域、业务键和代号，再发 /seal。接收方在一个写事务内比较参数，返回首次登记或持久封存；同键异参和跳代返回冲突。seal_decisions 与决议一起提交。
4. 回包的身份、参数、代号与格式均通过核对，发送方才把结果与证据一起提交。第一代 sealed → ready，下一次 advance 才发第二代；第二代 sealed → exhausted。applied 与 exhausted 重复推进均直接读本地终态。
5. 若接收方已提交但回包丢失，或发送方已校验证据却在本地提交前退出，重启的 advance 只发 query。查到权威封存后才能开放下一代。若只收到 unknown、超时或证据错配，保留 uncertain。操作者也可始终只查询，让原在途登记自然完成。

## 按数据流动手 {#implementation}

工作目录是 `my-agent-flow/backend`。只在完成 10.13 后应用下面两处局部更新。补丁中的减号行对应旧代码，加号行是新代码，上下文行用于定位。最后增加一个测试文件。

1. [01-在接收事务内封存](01-在接收事务内封存.md)　`my-agent-flow/backend/app/gateway/receipt_peer.py`。
2. [02-按所属请求与代号推进](02-按所属请求与代号推进.md)　`my-agent-flow/backend/app/gateway/receipt_sender.py`。
3. [03-用屏障观察提交次序](03-用屏障观察提交次序.md)　`my-agent-flow/backend/tests/chapters/test_intent_sealing.py`。

## 运行、预期与排错

在 `my-agent-flow/backend` 从写入意图的断点开始运行。12 项通过，其中 7 项分别注入 HTTP 404、超时、身份/参数/代号或格式错误。每一项都验证采信错误证据的次数为零。

```bash
uv run pytest tests/chapters/test_intent_sealing.py -q
```

[学习卡](学习卡-10.14.md)选取双端重启和提交次序。退出 76 位于发出前，78 位于接收方封存提交后，77 位于发送方校验成功但本地发布前。比较 wire 的到达次数、outcomes 的非空 receipt 和发送库 dispatch 的状态，不要用意图条数代替 HTTP 次数。

若收到 409，先 GET 同一句柄核对代号，再区分 request_in_progress、generation_mismatch 和接收方参数冲突。若状态持续 uncertain，按 caller、operation、attempt 对照两库；旧代放行后出现一笔登记时，用返回的 registration 与首次回执比对。对端不能给出可验证证据时，延续 08.6 人工核证路径。这里只演练保留记录的临时环回服务，真实供应商的保留期、键过期和跨机恢复仍待验证。[本篇验收](../README.md)
