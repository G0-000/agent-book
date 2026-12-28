# 第 10.12 章　受信请求与持久恢复

[本篇目录](../README.md) · [10.11 同库登记](../11-业务幂等与崩溃重放/README.md) · [学习卡 10.12](学习卡-10.12.md)

用户把同一份登记发了两次。第一次请求刚写进数据库，连接便断开了。第二次是补发上一份，还是要再登记一次？名称相同不足以作决定。入口需要同时知道谁在什么工作区提交、客户端是否沿用原请求键，以及当时受理了哪些参数。

## 从上游会话列表读起

在 EvoFlow 固定提交 `c09c3b8`，沿 `list_chat_sessions` 找到 `_session_acl_kwargs`。它从 HTTP 请求解析授权上下文，把主体和管理员标志传给 `acl_session_list_filter_sql`。后者生成 SQL 与绑定参数，在指定条件下按创建者、个人作用域或组织成员关系筛选会话。阅读时圈出“请求里的主体”和“查询哪个资源”各在哪里决定。[网关列表与授权上下文](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/chat_sessions.py#L417) · [会话可见条件](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/authz/session_ownership.py#L15)

| 来源与职责 | 本章复用或扩展的文件（相对 my-agent-flow/backend） | 取舍 |
|---|---|---|
| EvoFlow 的 `app/gateway/routers/chat_sessions.py` 取请求身份，`authz/session_ownership.py` 构造资源过滤条件 | 复用 09.4 的 `app/gateway/entry_auth.py`，在新增的 `app/gateway/registration_requests.py` 用 workspace 与 subject 查作用域 | 简化为精确归属；组织成员与管理员授权没有移植 |
| 10.10 保存已执行工具调用，10.11 在业务库提交登记和回执 | `app/gateway/registration_graph.py` 重新构建真实图和请求专属的注册表 | 本地教学扩展。确定性模型只提出一次登记 |
| 本章新增受理与重投协议 | `app/gateway/registration_entry.py` 公开三个 HTTP 操作，`scripts/ch10_request_entry.py` 从环回地址调用 | ASGI 工厂独立启动，09.4 的原有受保护路由清单继续生效 |

旧笔记 22.8 的「注意事项与最佳实践」用任务幂等解释重复投递。邮件例子里可以按任务号查询是否发送；再追问一次，进程重启后从哪里取原任务号？本章先保存可找回的服务端请求号，再让图推进业务。这样丢掉 HTTP 响应的调用方能重送原键，而持有句柄的调用方只需重新认证。[22.8 任务队列与成本控制](../../../agent-learning/chapter_22_deployment/08_task_queue_cost.md)

## 三种身份，两份持久数据

从 [09.4 受信主体](../../09-产品化与治理/04-身份、组织、ACL%20与%20Workspace/README.md)、[10.10 图恢复](../10-每个用户请求的工具批次/README.md) 与 10.11 章末工程继续。

1. **谁有权访问**由 09.4 验证后的 workspace、subject、读写许可决定。服务端用两列映射到不透明的 caller，避免带分隔符的主体重名。只读凭证可查看自己的记录。
2. **哪次业务意图**由作用域和 client_key 标识。键限 1–128 个 ASCII 字母、数字、点、下划线或短横线，大小写有意义。label 去首尾空白、转 Unicode NFC，以 1–80 个码点为界，保留大小写和内部空白。命中原键时比较规范化值；冲突不生成新操作。新键即使同名也可独立登记。
3. **图从哪里继续**由服务端保存的 thread 决定。受理事务同时分配公开句柄（也用作业务请求号）、独立 operation 与独立 thread。模型调用号由图保存，用于让 ToolMessage 配对。它和业务登记号承担不同职责。

`requests.sqlite` 保存请求归属、参数、唯一身份、模拟业务行和面向客户端的结果。图检查点位于 `graph.sqlite`。每个请求另有一个只用于 SQLite 写锁的文件。操作系统释放已退出进程的锁；活进程即使很慢也继续持锁。保留同一路径及文件，在同一本地文件系统上运行所有参与者。

## 顺着一次恢复读输入输出

| 中断位置 | 此时可以从新连接读到什么 | 重新认证后的动作 |
|---|---|---|
| 受理事务提交、HTTP 响应未到 | 一份请求，尚无图和登记 | 重送同键找回句柄，继续时启动原线程 |
| 工具提交登记、图尚未见 ToolMessage | 原登记号，图中还有待执行的 tool_call | 仅传句柄，按原线程用空输入恢复；工具用原三元组取回同一行 |
| 图已经结束、结果尚未抄回请求表 | 配对回执与图的最终消息，请求仍为 pending | 从图读终态，与业务行比对后填入公开结果 |
| 请求已写回结果 | done、call_id、receipt | 重新授权，直接返回原结果 |

`POST /requests` 接收 client_key 和 label，返回 handle、status、label、call_id、receipt。初始状态 pending，后两个值为空。拿着凭证和句柄发 `POST /requests/{handle}/continue`，依次通过归属查询、该请求的运行锁、锁内重读、SqliteSaver、build_graph、ToolExecutor、ToolRegistry 和 10.11 的登记工具。最后核对图回执与业务行，把状态更新为 done。`GET /requests/{handle}` 只读取当前已发布结果。pending 的含义是公开回执尚未写回，此时业务可能已经提交。

## 顺序实现 {#implementation}

以下文件与命令均从 `my-agent-flow/backend` 开始。保留前章文件和测试。

1. [01-保存受理记录](01-保存受理记录.md)　画出唯一约束，确认重复投递会落到哪一行。
2. [02-重装配图](02-重装配图.md)　为一条记录创建执行器，按检查点选择首问、续跑或只读终态。
3. [03-受保护入口](03-受保护入口.md)　实现三个路由，从临时环回端口运行完整 HTTP 演示。
4. [04-验证作用域](04-验证作用域.md)　先测正常重投、异参、主体隔离和输入边界。
5. [05-故障与竞争](05-故障与竞争.md)　加入进程强制退出和并发握手，比较业务行、图和公开响应。

## 排错与完成标准

- 401 时核对签发者、受众、有效期及服务端配置。读凭证提交或继续返回 403。有效写凭证访问他人的句柄与访问未知句柄都返回 404。重新启动应继续使用同一专用目录及签发配置。
- 409 的 `request_conflict` 表示原键已经绑定不同参数。`request_in_progress` 表示另一个持锁者仍在推进；可以读取状态。不要删除锁文件，也不要依据经过的秒数接管。
- 若公开状态仍是 pending，分别核对数据库文件、已保存的线程、最后一次工具调用和业务行。图与业务回执不符时停止发布并排查，保留证据。不要换一个业务键来掩盖不一致。
- 完成标准是三个崩溃窗口均恢复到原登记号，图请求与回执的调用号相同，同键重投只产生一行，新键能独立登记，竞争请求得到明确结果。实验限单机、同一存储目录和单操作登记；文件损坏、多主机协调、外部动作及远端未知结果仍需独立处理。远端动作要用接收方支持的幂等键、查询或对账，确认结果前保留待核状态。

2026-12-29 核读 SQLite 的写事务与锁竞争，以及 LangGraph 按 thread 保存检查点的说明。表里的退出位置和恢复结果由本地实验核对。[SQLite 事务](https://www.sqlite.org/lang_transaction.html) · [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence)
