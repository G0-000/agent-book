# 10.13 接收方查询与未知结果对账

同学点了一次登记，服务端已经分配登记号，但连接在回答前断开。再次打开页面时，哪一份记录可以证明登记成功？本章在第二工程 `my-agent-flow/backend` 接续 08.5 的 uncertain、08.6 的人工核证与 10.12 的持久请求身份。完成后能用一次业务发送和两次独立查询，经发送方重启取回首次回执。

## 先划出提交边界

沿 EvoFlow 的 [_send_card_message_locked](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/channels/feishu.py#L3500) 读取最终卡片路径。它用线程、来源消息和正文指纹判断重复，命中后清理流状态；新的请求保留新的来源身份。代码特别推迟记录指纹，以免失败后的更新被误判为成功。这里观察的是渠道发送侧的短期状态。下文的两份数据库、封存凭据和查询接口都是教学扩展。

在 08.5 中，网络失败后入队方只知道缺少确认；08.6 允许操作者提供外部证据作决议。10.11 把业务行与回执写入同一事务，10.12 用已授权主体找回操作。现在操作跨两个服务：发送方的事务只能证明自己保存了意图，接收方的事务才覆盖实际登记。检查点和连接异常都不能替对方证明登记结果。

翻阅[旧笔记 22.8「注意事项与最佳实践」](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)的邮件例子，把进程退出标在发送邮件与设置 Redis 标记之间。这个间隙解释了为何本章把首次回执放在接收方的业务行内，并让发送方记录查询证据。HTTP 重试须考虑方法和应用语义，本地写事务可以序列化同键的决定。资料核读于 2026-12-29。[RFC 9110 §9.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2) · [SQLite 事务 §2.2](https://www.sqlite.org/lang_transaction.html)

## 可信查询与三种结果

调用者通过凭证取得主体和工作区，受理表分配 caller 与 operation。重复 client_key 在此主体内复用操作，label 去首尾空白并做 Unicode NFC 规范化。发送服务用独立服务凭证调用预配置的本机端口；操作参数不能选择 URL、主体或凭据。发送方对照持久请求验证查询外层的 caller、operation、label、attempt；已生效还需核对内层首次回执的归属、操作、内容和登记号格式。此协议假定已配置的本机接收方如实回答。

| 观察 | 接收方事实 | 发送方下一步 |
|---|---|---|
| applied | 同一行保存规范化参数和首次回执 | 证据与 applied 状态一起提交，后续推进读本地结果 |
| sealed | 接收方在持写锁时决定拒绝这一代，并持久记录封存代号 | 独立查询验证封存后，第一代可在下次推进时重试一次，保留原业务键；第二代封存则进入 exhausted |
| unknown、404、503、内容不匹配或断线 | 证据不足；查不到时原请求可能尚在网络或处理器中 | 保持 uncertain，再次推进只查询，也可转人工核证 |

尝试代号属于传输协议。同一操作的第二次投递仍用相同的业务键。接收方只接受封存代号加一的尝试：即使第一代迟到，也不能在它被封存后写入。任意查询空行不会封存一个仍可能在途的操作。

## 恢复时间线

1. 发送方持请求锁，把 apply 意图与 uncertain 提交到 sender.sqlite，随后才发 HTTP。若在发出前就退出，仍保守地查询，可能需要人工核证。
2. 接收方在独立 SQLite 写事务内保存效果与回执。提交后回包丢失，双方分别看到一条有效登记和一条未决记录。
3. 新进程用同一凭证作用域和公开句柄重读原操作；记录 query 后发送查询。若读到原回执却在本地提交前退出，下一进程仍只查询。证据与本地终态一起提交后就能直接读回。
4. 同句柄并发推进由 10.12 的文件数据库写锁串行化；竞争者收到 409。接收方同时收到同键时也在自己的事务内比较参数并返回首次回执。

## 按顺序实现 {#implementation}

从第二工程 backend 开始，保留 10.12 的文件。

1. [01-接收方的事务](01-接收方的事务.md)　`my-agent-flow/backend/app/gateway/receipt_peer.py`。
2. [02-发送方的证据](02-发送方的证据.md)　`my-agent-flow/backend/app/gateway/receipt_sender.py`。
3. [03-从环回入口登记](03-从环回入口登记.md)　`my-agent-flow/backend/scripts/ch10_receiver_demo.py`。
4. [04-故障与并发](04-故障与并发.md)　`my-agent-flow/backend/tests/chapters/test_receiver_reconciliation.py`。

## 运行与排错

先从 `my-agent-flow/backend` 运行正常登记，观察新进程取回同一登记号。

```bash
uv run python -m scripts.ch10_receiver_demo
```

再运行故障、并发、归属与协议边界。14 项通过；精读其中四项时使用[学习卡](学习卡-10.13.md)。

```bash
uv run pytest tests/chapters/test_receiver_reconciliation.py -q
```

收到 409 时区分请求锁竞争和同键异参。遇到 uncertain，按原句柄读 evidence 的动作、尝试代号和对端响应，按业务键对照接收库 outcomes 的 sealed 与 receipt。只看 evidence 的 apply 行会把发出前的退出也算成发送；计数实验在接收套接字另取实际次数。若回执不匹配，保留两份记录排查作用域与参数来源。没有权威查询能力的供应商仍需人工对账。

下一步可验证供应商公布的业务键保留期、查询一致性和鉴权。当前仅验证单机环回、单一可信接收服务和临时数据。生产凭据轮换、跨机故障、保存期限和证据归档均待验证。[本篇验收](../README.md)
