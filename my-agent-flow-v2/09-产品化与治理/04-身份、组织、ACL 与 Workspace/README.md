# 第 09.4 章　把身份与会话归属接到 HTTP 入口

[学习卡 09.4](%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.4.md)

[本篇目录](../README.md#章节) · [接口权限与可观测评估](../../知识进阶/09-接口权限与可观测评估.md)

## 把访问范围放进列表查询

列表和按 ID 读取都要校验主体、工作区与访问范围。给同一页准备穿插的两种归属，检查查询先筛后分页。只在渲染层隐藏行会造成空页；同一资源的消息、产物和写入入口还需要复用归属约束。

## 1. 先跟一次请求

Alice 在工作区 red 的会话里问了一句，Bob 也在 red。列表应当只显示各自的会话。Alice 切换到 blue 后，即使还记得 red 中的会话 ID，也不能读历史、查看产物或追加消息。每个入口都要回答三个问题：凭证是谁签的？本次准许什么动作？数据库把该资源登记给哪个工作区的谁？

**先读 EvoFlow。** 在网关 `verify_bearer_token` 中跟到令牌仓储的 `verify_token`，再看 `get_caller_ctx` 如何从校验结果构建调用者。单独读 `can_access_ref` 如何结合资源引用和授权，再读 `workspace_path_visible_to_principal` 如何决定路径可见。这些函数分属不同入口；源码对照不意味着所有 EvoFlow 路由都走同一条链。[网关身份](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/app/gateway/auth.py#L48) · [资源授权](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/authz/acl_store.py#L213) · [工作区可见性](https://github.com/EvovexAI/EvoFlow/blob/400459d13ae1f0bde71dcb71276be983ffd59fbf/backend/packages/harness/evoflow/authz/workspace_visibility.py#L100)

**再回到仿写项目。** 第二工程 09.1 的会话目录与消息表按线程 ID 关联，检查点用同一 ID 读状态。本章的前置文件页创建可撤销的分享快照。09.1–09.3 的本地网关服务单个可信操作者。本章新增一个可独立启动的受保护模式，用 PyJWT 在本地验证事先签发的短期令牌。FastAPI 的 HTTPBearer 只拆出 Bearer 凭证；验证库固定算法、签发者、受众，要求有效期、主体、工作区和动作字段。通过校验后才构造 Principal。09.5 的手写字段练习不参与此入口。

**读写共有一个判断。** 工作区一致仅说明属于同一资源范围，还要比较会话属主。动作是第二道上限，只读凭证即使属于本人也不能发言。身份无效返回 401；只读凭证写入返回 403；不可见与不存在均返回 404。列表先在 SQL 内连接归属表并限定主体，再排序和分页。否则其他人的记录会挤掉本页条目。

**跟进一次列表查询。** 在 EvoFlow 的 [list_chat_sessions](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/chat_sessions.py#L445) 找到 `_session_acl_kwargs(request)`，再看无搜索词时传给 `list_sessions_for_ui` 的作用域、页长和偏移量。下面用私有会话练习这个约束。受保护的纯文本问答、整轮提交和下表的 502 约定属于课程扩展，不能据此推断上游的响应。

**写入有两个时间点。** 建会话时由服务端分配 ID，将目录行和归属行一起提交。聊天先判归属、读取历史，在事务外调用模型。只有拿到最终回答才进入写事务，复验归属和最后一条消息的 seq。另一轮抢先写入就返回 409，读者刷新再提交，库中不会只剩半轮问答。这个模式仅提供文本 JSON 问答，本地 SSE、共享长期记忆、宿主工具与后台 worker 留在本地路线。先预测[旧轮能否提交](#stale-turn)，再做[两个请求的实验](#stale-http)。随后验证[第二条写入失败时的整轮回滚](#rollback-lab)和[生成时失去归属](#owner-lab)，最后在[长会话](#window-lab)里区分窗口长度和末序号。

### 两个答案都合格，为什么只能收一个 {#stale-turn}

先完成 09.1 的消息排序和 09.3 的渠道实验，保留第二工程的 47 项渠道测试与累计 262 项。接下来用同一位 Alice、同一个 red 工作区和同一个已有问答的会话。两个窗口都读到“首问”和“答：首问”。左边问“旧问”，右边问“抢先问”。右边先拿到答案并提交。左边迟到的答案没有读过右边那一轮。把它排在右边后面，会让读历史的人误以为模型已经考虑了那次对话。

**先区分分配序号和检查版本。** 以下路径以各自仓库的 `backend/` 为起点，2027-01-01 核对 EvoFlow 的 `c09c3b8c`（提交日期 2026-12-17）。顺着同一条批量追加路径读到分配序号的位置，观察哪一层知道模型读过哪些消息。

| EvoFlow 已有的调用 | 手写工程的对应位置 | 本章取舍 |
| --- | --- | --- |
| [注册会话路由](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/router_registry.py#L100) → [chat_sessions.py 的 append_session_messages_batch](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/chat_sessions.py#L1409-L1426) 先检查会话访问权，再交给服务层 | `app/gateway/main.py` 的 `create_app` → `app/gateway/protected.py` 的 `create_protected_app`、`submit_turn` | 只接收会话 ID 和问题。上游这条批量追加路径接收消息，不能用它推断模型生成时机。 |
| [chat_session_service.py 的 append_messages_batch_and_touch_session](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_session_service.py#L1641-L1651) 将消息与连接交给仓储 | `packages/harness/myagentflow/authz/session_access.py` 的 `commit_turn` | 课堂扩展在一次写事务中复核属主与原序号，按用户、助手的顺序各插一行，省去批量用量登记。 |
| [chat_message_repositories.py 的 append_messages_batch](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L1092-L1107) → [append_message 中未传序号的分支](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L979-L989) → [_next_seq](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L87-L100) | `packages/harness/myagentflow/persistence/chat_message_repositories.py` 的 `list_messages`、`insert_message` 与 `_next_seq` | 课堂按 `thread_id` 排序，略去显式指定序号等分支。下一条能拿到 5，只代表有位置可写，仍需判断答案依据的历史是否有效。 |

**在手写工程画出事务边界。** `list_messages(limit=50)` 取最近 50 条，再恢复正序。最后一条的 `seq` 充当本次生成的版本，空历史记 0。这里没有单独的版本列，也不能用这一页的长度代替末序号。`submit_turn` 在短暂持锁期间读取 `rows`，退出锁后调用模型。代码虽然在回答通过校验后才取 `rows[-1]["seq"]`，取的仍是生成前那批行。此时再查一次最新值当作原版本，就丢失了比较依据。

模型可能很慢。若整个等待期间都占用写事务，第二个窗口也得等。这里允许两轮都生成，付出的代价是迟到的回答可能白算。回答通过终态校验后，`commit_turn` 在 `BEGIN IMMEDIATE` 后重新检查归属，比较当前 `MAX(seq)` 和传入的 `previous_seq`。归属不再有效时抛出权限异常，入口映射为 404。序号不等直接返回 `False`，入口映射为 409，响应只含刷新提示。两项都符合才写入完整问答。

| 依次发生的动作 | 本轮生成依据 | 返回给客户端 | 独立连接应读到的内容 |
| --- | --- | --- | --- |
| 首问完成 | 0 | 200 | 1、2 为首问和首答 |
| 左边进入模型，暂停返回 | 2 | 尚无响应 | 仍为 1、2，没有半条旧问 |
| 右边抢先完成 | 2 | 200 | 3、4 追加抢先问和回答 |
| 放行左边的合格回答 | 2，库中已到 4 | 409 | 1 到 4 的角色和原文完全不变 |
| 刷新消息后只发续问 | 4 | 读 200，写 200 | 5、6 是续问和续答 |

回看 [《18.2 多 Agent 通信模式》中的“共享状态的冲突解决”](../../../agent-learning/chapter_18_multi_agent/02_communication_patterns.md#共享状态的冲突解决)。这里选择版本号乐观并发。列表可以拼接，答案对历史的依赖却不能靠拼接补上。因此客户端先读最新历史，再决定要不要重新提问。409 不会撤回已经发生的推理，也不触发自动重试。这个判断依赖会话只追加消息，未覆盖改写原文后末序号相同、删尾再重用序号或跨进程重放。受保护问答的版本比较和 HTTP 409 都是课程扩展。

### 问题写好了，回答写不进去怎么办 {#rollback-principle}

首轮已经占了序号 1 和 2。第二轮通过了身份、回答和版本检查，写连接已经能读到序号 3 的问题。此时序号 4 的回答插入失败。刷新时会看见孤零零的问题吗？先把“语句执行过”和“事务提交了”分开。

**沿上表再读到提交处。** 在 EvoFlow 的同一固定版本，服务层把连接传给消息仓储，随后[更新会话的时间、消息数并提交](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_session_service.py#L1715-L1733)。留意 `conn=conn` 和 `conn.commit()` 的先后。这里借鉴共用连接的写入顺序。下面仅验证手写工程的受保护问答，未在上游注入故障。

**沿手写工程分三步推演。**

1. `submit_turn` 在事务外拿到合格文本，交给 `commit_turn`。后者持锁执行 `BEGIN IMMEDIATE`，复核归属和序号。锁限制谁能同时使用共享连接，事务决定哪些修改一起生效。
2. 两次 `insert_message` 都用同一连接。第一次返回 3，此时写连接可以看到问题。第二次准备写入 4 时，让 SQLite 触发器执行 `RAISE(ABORT, ...)`。它撤销出错的语句，之前的写入仍留在这个事务里。若此时吞掉异常，正常退出并提交，就可能留下半轮。
3. 本章的 `with db_connection_lock(), db:` 让未捕获的异常先退出连接上下文。当前连接有打开的事务，Python 回滚它，再释放锁。更新 `sessions.updated_at` 的语句排在两次插入之后，这次根本没有执行。独立连接应只看到原来的两行、末序号 2 和原更新时间。模型已经做过的生成无法回滚。

| 失败点 | 观察结果 | 到达了哪一步 |
| --- | --- | --- |
| 回答未完成 | 502 | 没有调用提交函数 |
| 生成后原归属失效 | 404 | 已进事务，复核未通过，未比较序号 |
| 归属有效但生成后序号已变化 | 409 | 已进事务，尚未插入用户行 |
| 助手行插入被拒绝 | 默认测试客户端抛出 `sqlite3.IntegrityError`。关闭异常传播后，本例实测 500 | 用户行已写入，异常退出后整轮回滚 |

`submit_turn` 只把提交中的权限异常映射成 404，把返回的 `False` 映射成 409。SQLite 异常继续向外传播。两个客户端设置决定测试能直接看到异常还是框架的错误响应。实验记录实际状态码，不给存储错误另定业务码。

再对照 [09.1 的两个提交点](../01-Gateway%20与聊天%20API/04-未完成轮次与幂等恢复.md#先画出两个库的提交点)。流式入口先保存问题和标记，`reject_answer` 后还能补交回答。本章只在拿到最终文本后一次归档问答，失败后刷新应回到上一个完整轮次。做完[写入失败实验](#rollback-lab)，回看[旧笔记“生产级沙箱的额外要求”](../../../agent-learning/chapter_21_security/03_permission_sandbox.md#生产级沙箱的额外要求)的“快照与回滚”。用故障前的状态判断恢复是否完整，测试只做比较，手工把快照写回去反而会掩盖错误。

2027-01-01 核对的官方说明包括 [SQLite 触发器与 RAISE](https://www.sqlite.org/lang_createtrigger.html)、[ABORT 与 ROLLBACK](https://www.sqlite.org/lang_conflict.html)、[Python 连接上下文](https://docs.python.org/3.12/library/sqlite3.html#how-to-use-the-connection-context-manager) 和 [Starlette 测试客户端](https://www.starlette.io/testclient/)。

### 末序号没变，为什么还要查一次归属 {#owner-principle}

Alice 在 red 工作区保存了首轮问答，接着发出“在途问”。模型根据首轮生成出了合格答案，但这期间会话的归属变了。消息表没有新行，末序号还是 2。只看序号会作出什么决定？

**从 EvoFlow 的入口往下读。** 沿前面批量追加的调用进入 [chat_sessions.py 的 _require_session_access](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/chat_sessions.py#L43-L51)。它先整理会话 ID，再调用 [http_guard.py 的 require_session_visible](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/authz/http_guard.py#L229-L269)。沿已解析主体、非管理员且表中有归属字段的分支，查看 [session_ownership.py 的 session_visible_to_principal](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/authz/session_ownership.py#L126-L153)。创建者、个人或组织作用域、群组或频道成员资格都可能影响可见性。不可见的记录与查不到的记录都能走到 404。这里只借鉴入口的可见性判断。

**把手写工程简化到一条私有会话。** 在 `session_access.py` 中，`owns_session` 先限制动作，再按会话 ID 和工作区查询归属，最后把属主交给 `acl.py` 的 `can`。这里传入的角色表为空。工作区相同但属主不同，能查到行却不能通过属主判断。只换工作区，即使主体相同也查不到匹配的归属行。下面两次实验各只改变一个值。

| 生成期间改变了什么 | 提交时检查到什么 | 旧请求的结果 |
| --- | --- | --- |
| red 中的属主从 Alice 变为 Bob | 有归属行，当前属主与 Alice 不同 | 404，末序号仍是 2 |
| Alice 的会话从 red 移至 blue | 旧凭证限定在 red，查不到匹配行 | 404，末序号仍是 2 |
| 对照 §3.4，归属不变，另一轮先提交 | 归属仍有效，历史从 2 变为 4 | 409，已有四行保留 |

**沿 `protected.py` 的 `submit_turn` 画两道检查。**

1. 读历史前，`require_session` 先检查写权限和当时的归属。若此刻无权访问，本次请求不会读取消息或调用模型。第一次放行后，读历史与生成之间没有跨越整个请求的写事务。
2. 生成结束，回答通过终态检查，才进入 `commit_turn`。`BEGIN IMMEDIATE` 成功后已经开启写事务，接下来按原请求的 `Principal` 重查数据库。复核失败抛出 `PermissionError`，退出事务，入口返回 404 和“会话不可见”。此时还没查询最新序号，也没执行两次插入和更新时间的语句。复核通过才比较版本。参阅 [SQLite 事务第 2.2 节](https://www.sqlite.org/lang_transaction.html)。

回读[最小权限原则](../../../agent-learning/chapter_21_security/03_permission_sandbox.md#最小权限原则)。写凭证限定了可做的动作，实际写入还要落在当时允许访问的资源上。这里的二次复核是课堂扩展。它只重查会话归属，不重新签发或校验令牌，也无法收回模型已读到的内容。接下来用[两组实验](#owner-lab)分别观察提交阶段拒绝和入口直接拒绝。

### 看见 50 条，为什么要拿 52 去提交 {#window-principle}

第 26 问和第 27 问都带着 50 条历史。假设没有别人写入，第 27 问会因版本冲突收到 409 吗？先把**本次读了多少条**和**读到了哪一条**分开。

**先读 EvoFlow 的两条读取路径。** 2027-01-01 核对固定提交 `c09c3b8c`。从 [chat_sessions.py 的 list_session_messages](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/chat_sessions.py#L1017-L1031) 进入。普通展示默认请求 40 条，[向前翻页](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/app/gateway/routers/chat_sessions.py#L1054-L1070) 调用 [list_messages_for_display_paginated](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L2406-L2432)，还会尝试把页首对齐到用户轮次。`for_model` 分支另调 [list_messages_for_model_input](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L2711-L2725)，这里看到的是调试接口的消息格式，不能由此推出实际推理的上下文长度。再读基础仓储 [list_messages](https://github.com/EvovexAI/EvoFlow/blob/c09c3b8cc9b534807cafaf8a2670eebb60324157/backend/packages/harness/evoflow/persistence/chat_message_repositories.py#L1146-L1187)，找出严格小于游标、倒序取最近记录、反转交回的三处代码。

**手写工程的简化。** 在 `app/gateway/protected.py` 中分开追两个调用。`submit_turn` 给 `list_messages` 固定传 `limit=50`。仓储先取最近 50 条消息，再按序号从小到大交回。入口将 `user`、`assistant` 映射为 `human`、`ai`，最后只加一次新问题。这里每轮恰有两条，50 条历史才正好等于 25 轮。模型消息只带角色和原文，本练习用唯一轮号把它们和库里的序号逐条对应。

| 送入的问题 | 生成前已存消息 | 模型收到的历史，再加本次问题 | 交给 `commit_turn` 的 `previous_seq` | 成功后新行 |
|---|---|---|---|---|
| 第 25 问 | 48 条 | 1–48 加第 25 问 | 48 | 49、50 |
| 第 26 问 | 50 条 | 1–50 加第 26 问 | 50 | 51、52 |
| 第 27 问 | 52 条 | 3–52 加第 27 问 | 52 | 53、54 |

另一条路径是 `GET /api/sessions/{thread_id}/messages`。它的 `limit` 默认也为 50，可单独改为 1–200。`count` 只数本页，满页时 `next_before_seq` 取页首序号。下次带上 `before_seq`（正整数），只取严格更早的行。刚好 50 条时，游标 1 仍会返回，往前翻才得到空页。写完 54 条后，默认页是 5–54，带 `before_seq=5` 读回 1–4。把 GET 的页长改成 200 能读全库中这个会话的记录，下一问照旧只取最近 50 条。

**本章扩展。** 在只追加的约定下，版本取生成前读到的末序号。第 27 问若传页长 50，事务查到 52，没人抢写也会误报 [409](#stale-turn)。传对 52 还要过[归属复核](#owner-principle)，写入失败仍须[整轮回滚](#rollback-principle)。这三个判断各有自己的依据。先预测第 27 问中消失的是哪一问一答，再做[长会话实验](#window-lab)。


### 哪些内容可以进入下一轮 {#final-answer}

假设 Alice 问“查到了吗”，模型返回“正在查资料”。相同的文字可能带一条待执行的工具调用，也可能带一条参数解析失败的调用。只查 `content` 的类型会漏掉两者。只查 `tool_calls` 也会漏掉后者。把过程文字写成历史，下一轮就会看到一问一答，误以为查询已经结束。

先回看[第二工程基线](../../03-工具与行动/03-stage-baseline.md)中 `packages/harness/myagentflow/runtime/streaming.py` 的 `final_text`。它检查一条完整的 `AIMessage`。两个调用列表都要为空，`content` 必须是字符串，且 `content.strip()` 不能是空串。判空后返回原文，避免误删缩进或换行。这个约束只判断回复的形态，无法判断事实是否正确。

下面让有写权限的属主向新会话提问。表中假定没有其他写者，`\n` 表示一个换行符。最后一列是同一会话再次提问时模型实际收到的消息。

| 第一次调用的返回 | HTTP | 新增消息 | 第二次调用的输入 |
| --- | --- | --- | --- |
| `"  完成\n"`，没有工具调用 | 200，原文 | 用户和助手各一行 | 首问、原答、下一问 |
| 文本块列表 | 502 | 0 | 仅下一问 |
| “正在查资料”带 `tool_calls` | 502 | 0 | 仅下一问 |
| 两个空格 | 502 | 0 | 仅下一问 |
| “正在查资料”带 `invalid_tool_calls` | 502 | 0 | 仅下一问 |

本入口不执行工具，也不把结构化内容强转成字符串。模型已经运行过，502 只能保证这次没有追加问答。已提交的历史保持原样。09.1 的本地流式入口需要先登记问题以便恢复，这里把问题和回答放在同一笔事务中，失败时两行一起舍弃。

**从旧笔记走到实测。** v1 的 Principal/ACL/Workspace 图给出了主体到资源的阅读顺序。旧笔记《敏感数据保护》的“数据最小化原则”在这里落到两个决定：健康检查只给存活状态，产物 API 只返回登记的元数据。权限测试再断言拒绝分支没有读取 saver、调用模型或工具、写入数据库。[旧版身份章](../../../my-agent-flow/11-身份组织与运维治理/01-Principal-ACL与Workspace.md) · [敏感数据保护](../../../agent-learning/chapter_21_security/04_data_protection.md)

原有资料核对日期为 2026-12-28，列表调用与教学工程终态约定复核于 2027-01-01。框架、校验库和事务语义分别见 [FastAPI HTTPBearer](https://fastapi.tiangolo.com/reference/security/#fastapi.security.HTTPBearer)、[PyJWT decode](https://pyjwt.readthedocs.io/en/stable/api.html#jwt.decode) 和 [SQLite 事务](https://www.sqlite.org/lang_transaction.html)。

## 2. 文件和实现顺序 {#implementation}

从上一章通过的第二工程开始，先按下面的文件页依次补齐本章使用的模块，再写本节后面的增量。

1. [准备分享快照和执行器](./01-受保护入口的共享依赖.md)


承接 09.3，在 `my-agent-flow/backend` 工作。目录按调用顺序阅读，实际保存按下面的步骤进行。

- `pyproject.toml` 加入凭证验证依赖。
- `packages/harness/myagentflow/authz/acl.py` 与 `session_access.py` 定义动作判断、归属和事务；`persistence/db.py` 装配表结构。
- 沿用 `packages/harness/myagentflow/runtime/streaming.py` 中的 `final_text`，无需新建流式接口。
- `app/gateway/entry_auth.py` 验证主体，`protected.py` 声明公开与私有入口，`main.py` 在启动时选择模式。
- `tests/chapters/test_ch11_01_acl.py` 保留组件断言，`test_entry_auth.py` 从 HTTP 入口贯穿上述层。

### 2.1 先让单资源动作可解释

先新建 ACL 模块。属主有资源动作权限；共享资源可查角色表。下面的私有会话入口只允许属主，因此调用 can 时角色表为空，还要独立核对工作区和凭证动作。

my-agent-flow/backend/packages/harness/myagentflow/authz/acl.py

```python
from __future__ import annotations

from dataclasses import dataclass

ROLES: dict[str, set[str]] = {
    "owner": {"read", "write", "delete", "share"},
    "member": {"read", "write"},
    "viewer": {"read"},
}

@dataclass(frozen=True)
class Resource:
    kind: str
    id: str
    owner: str

def can(principal: str, roles: dict[str, str], resource: Resource, action: str) -> bool:
    """判断某人能否对资源执行动作：属主直接放行，否则查角色权限表。"""
    if resource.owner == principal:
        return True                      # owner 永远有权
    role = roles.get(principal, "")
    return action in ROLES.get(role, set())
```

### 2.2 安装校验库，再登记归属

本章三处差异只展示局部片段，请按未改动的上下文定位，不要把片段行号当作全文件行号。先修改已有项目声明，保留原依赖。保存后在 backend 执行 `uv sync --group dev`。

`my-agent-flow/backend/pyproject.toml`

```diff
--- a/pyproject.toml
+++ b/pyproject.toml
@@ -1 +1 @@
-dependencies = ["myagentflow-harness", "fastapi>=0.115", "httpx>=0.28", "uvicorn>=0.34", "langchain-openai>=1.1"]
+dependencies = ["myagentflow-harness", "fastapi>=0.115", "httpx>=0.28", "uvicorn>=0.34", "langchain-openai>=1.1", "PyJWT>=2.12,<3"]
```

新建以下模块。先读 create_session 的两次 INSERT，再读列表的 WHERE 和 LIMIT。assign_legacy 的输入只能来自管理员核实的离线映射；原会话没有归属时不会出现在列表中。最后读 commit_turn 的版本比较，留意模型调用在事务之外。

`my-agent-flow/backend/packages/harness/myagentflow/authz/session_access.py`

```python
# my-agent-flow/backend/packages/harness/myagentflow/authz/session_access.py
"""一、文件说明
把已认证主体与一条会话绑定。没有归属记录的历史行默认不可见。

二、目录结构
authz/acl.py 提供单资源动作判断；本文件负责工作区、归属表和事务。

三、关键方法
create_session 同时登记两行，visible_sessions 先过滤后分页，
owns_session 检查具体资源，assign_legacy 只供离线管理员逐项迁移。
"""

import time
from dataclasses import dataclass
from uuid import uuid4

from myagentflow.authz.acl import Resource, can
from myagentflow.persistence.chat_message_repositories import insert_message
from myagentflow.persistence.db import db_connection_lock, get_db


@dataclass(frozen=True)
class Principal:
    """签发者确认的用户、当前工作区和本凭证允许的动作范围。"""

    subject: str
    workspace: str
    writable: bool


OWNERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS session_owners (
    session_key TEXT PRIMARY KEY NOT NULL,
    workspace TEXT NOT NULL,
    owner TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_session_owners_scope ON session_owners(workspace, owner);
CREATE TRIGGER IF NOT EXISTS session_owner_cleanup AFTER DELETE ON sessions
BEGIN
    DELETE FROM session_owners WHERE session_key = OLD.session_key;
END;
"""


def create_session(actor: Principal, title: str) -> str:
    """由服务端分配新 ID；第二次 INSERT 失败时，第一行也必须回滚。"""
    if not actor.writable:
        raise PermissionError("read-only")
    key, now = uuid4().hex, time.time()
    db = get_db()
    with db_connection_lock(), db:
        db.execute(
            "INSERT INTO sessions(session_key,title,created_at,updated_at) VALUES(?,?,?,?)",
            (key, title, now, now),
        )
        db.execute(
            "INSERT INTO session_owners(session_key,workspace,owner) VALUES(?,?,?)",
            (key, actor.workspace, actor.subject),
        )
    return key


def visible_sessions(actor: Principal, limit: int, offset: int) -> list[dict]:
    """JOIN 排除未迁移行；双重排序保证更新时间相同也有稳定顺序。"""
    with db_connection_lock():
        rows = (
            get_db()
            .execute(
                """
            SELECT s.session_key,s.title,s.created_at,s.updated_at
            FROM sessions s JOIN session_owners o USING(session_key)
            WHERE o.workspace=? AND o.owner=?
            ORDER BY s.updated_at DESC,s.session_key LIMIT ? OFFSET ?
        """,
                (actor.workspace, actor.subject, limit, offset),
            )
            .fetchall()
        )
    return [
        dict(zip(("session_key", "title", "created_at", "updated_at"), r)) for r in rows
    ]


def owns_session(actor: Principal, key: str, action: str) -> bool:
    """签名声明限定动作上限；同工作区内，私有会话只给资源属主。"""
    if action not in {"read", "write"} or (action == "write" and not actor.writable):
        return False
    with db_connection_lock():
        row = (
            get_db()
            .execute(
                """
            SELECT o.owner FROM sessions s JOIN session_owners o USING(session_key)
            WHERE s.session_key=? AND o.workspace=?
        """,
                (key, actor.workspace),
            )
            .fetchone()
        )
    return bool(
        row and can(actor.subject, {}, Resource("session", key, row[0]), action)
    )


def assign_legacy(mapping: dict[str, tuple[str, str]]) -> None:
    """离线导入已审定的 ID → (工作区, 用户)；冲突或缺行回滚整批，同一映射可重放。"""
    db = get_db()
    with db_connection_lock(), db:
        db.execute("BEGIN IMMEDIATE")
        for key, (workspace, owner) in mapping.items():
            if not all(
                isinstance(v, str) and v.strip() == v and v
                for v in (key, workspace, owner)
            ):
                raise ValueError("空或不规范的归属字段")
            row = db.execute(
                "SELECT 1 FROM sessions WHERE session_key=?", (key,)
            ).fetchone()
            if not row:
                raise ValueError("映射中的会话不存在")
            existing = db.execute(
                "SELECT workspace,owner FROM session_owners WHERE session_key=?", (key,)
            ).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO session_owners VALUES(?,?,?)", (key, workspace, owner)
                )
            elif existing != (workspace, owner):
                raise ValueError("已登记其他归属")


def commit_turn(
    actor: Principal, key: str, previous_seq: int, question: str, answer: str
) -> bool:
    """模型在事务外生成；事务内复验归属和历史版本，再一起保存问答。"""
    db = get_db()
    with db_connection_lock(), db:
        db.execute("BEGIN IMMEDIATE")
        if not owns_session(actor, key, "write"):
            raise PermissionError("session unavailable")
        latest = db.execute(
            "SELECT COALESCE(MAX(seq),0) FROM chat_messages WHERE thread_id=?", (key,)
        ).fetchone()[0]
        if latest != previous_seq:
            return False
        insert_message(db, key, "user", question)
        insert_message(db, key, "assistant", answer)
        db.execute(
            "UPDATE sessions SET updated_at=? WHERE session_key=?", (time.time(), key)
        )
        return True
```

把归属表和清理触发器接入建表过程。原会话和消息保留，旧库首次打开会创建一张空的归属表。

`my-agent-flow/backend/packages/harness/myagentflow/persistence/db.py`

```diff
--- a/packages/harness/myagentflow/persistence/db.py
+++ b/packages/harness/myagentflow/persistence/db.py
@@ -1 +1,2 @@
+    from myagentflow.authz.session_access import OWNERS_SCHEMA
     from myagentflow.persistence.chat_message_repositories import CHAT_MESSAGES_SCHEMA
@@ -4 +5 @@
-    conn.executescript(SESSIONS_SCHEMA + CHAT_MESSAGES_SCHEMA)
+    conn.executescript(SESSIONS_SCHEMA + CHAT_MESSAGES_SCHEMA + OWNERS_SCHEMA)
```

### 2.3 把已验证的令牌变成 Principal

新建认证模块。网关从自己的进程配置读取密钥。调用方只能提供身份凭证，无法用正文或自报身份头选择用户。学习环境使用同一个可信签发进程与校验端约定的 HS256 密钥，普通调用者只持有短期令牌。

`my-agent-flow/backend/app/gateway/entry_auth.py`

```python
# my-agent-flow/backend/app/gateway/entry_auth.py
"""一、文件说明
把 Bearer 凭证转换成可信主体，配置缺失或拼错时终止受保护启动。

二、目录结构
gateway/main.py 选择模式，protected.py 声明路由，authz/session_access.py 判断归属。

三、关键方法
gateway_mode 读取部署选择；signing_key 固定启动密钥；current_actor 验签并验证声明。
"""

import os
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from myagentflow.authz.session_access import Principal

ISSUER = "my-agent-flow-lab"
AUDIENCE = "my-agent-flow-gateway"
bearer = HTTPBearer(auto_error=False)


def gateway_mode() -> str:
    """只有缺省值进入本地路线；显式空串或拼错模式都应中止启动。"""
    mode = os.environ.get("MYAF_GATEWAY_MODE", "local")
    if mode not in {"local", "protected"}:
        raise ValueError("MYAF_GATEWAY_MODE 必须为 local 或 protected")
    return mode


def signing_key() -> bytes:
    """密钥由签发端和网关预先配置，调用方不能随请求选择密钥。"""
    key = os.environ.get("MYAF_GATEWAY_KEY", "").encode()
    if len(key) < 32:
        raise ValueError("受保护模式要求至少 32 字节的随机签名密钥")
    return key


def current_actor(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    """只使用经库校验且符合本服务形状的声明；请求体和其他请求头不参与。"""
    denied = HTTPException(
        401, "需要有效的访问凭证", headers={"WWW-Authenticate": "Bearer"}
    )
    if credentials is None:
        raise denied
    try:
        claims = jwt.decode(
            credentials.credentials,
            request.app.state.signing_key,
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "iss", "aud", "sub", "workspace", "access"]},
        )
        subject, workspace = claims["sub"], claims["workspace"]
        if not all(
            isinstance(v, str) and v and v == v.strip() for v in (subject, workspace)
        ):
            raise ValueError("invalid identity")
        if claims["access"] not in ("read", "write") or type(claims["exp"]) is not int:
            raise ValueError("invalid access or expiry")
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        raise denied from None
    return Principal(subject, workspace, claims["access"] == "write")
```

### 2.4 只挂载完成归属检查的能力

新建下面的文件，先写导入和只读路由，再写 `submit_turn`，最后接分享与工厂。用一笔 `POST /api/chat` 追踪三步。

1. 框架将 `thread_id` 和 `text` 解析成 `Turn`，由 `current_actor` 提供主体。`require_session` 先判写权限和归属，拒绝时不调模型。
2. 锁内取最近 50 条消息，锁外按角色恢复历史，把本次问题追加一次，调用 `invoke`。`final_text(reply)` 只校验这一次返回。只捕获校验的 `ValueError`，把它转为 502，立即退出。
3. 将生成前的末序号、原问题、通过校验的原文交给 `commit_turn`。归属变化返回 404，序号冲突返回 409。成功才返回含 `thread_id` 和 `text` 的 JSON。

产物入口在 require_session 后读取指定检查点。公开分享允许持链接者读取当时的快照；缺快照的旧链接返回 410，冻结的空数组仍然有效。这里关闭分享管理，已有链接由可信管理员离线撤销。

`my-agent-flow/backend/app/gateway/protected.py`

```python
# my-agent-flow/backend/app/gateway/protected.py
"""一、文件说明
只装配已定义边界的 HTTP 入口。写入采用文本问答，公开链接只读冻结快照。

二、目录结构
entry_auth.py 提供已验证的 Principal；仓储管理会话和消息；检查点提供产物元数据。

三、关键方法
require_session 在读历史或调用模型前判定；submit_turn 原子归档问答；
public_snapshot 校验分享状态，create_protected_app 决定实际路由集合。
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Response
from langchain_core.messages import AIMessage, HumanMessage
from myagentflow.agents.checkpointer import get_checkpointer
from myagentflow.agents.checkpointer.thread_state_reader import read_thread_state
from myagentflow.authz import session_access as access
from myagentflow.collab.export import render_json, render_markdown
from myagentflow.models.factory import create_chat_model
from myagentflow.persistence.chat_message_repositories import list_messages
from myagentflow.persistence.db import db_connection_lock
from myagentflow.runtime.streaming import final_text
from pydantic import BaseModel, ConfigDict, Field

from app.gateway.entry_auth import current_actor, signing_key
from app.gateway.routers.shares import get_share_store

router = APIRouter()
Actor = Annotated[access.Principal, Depends(current_actor)]


class NewSession(BaseModel):
    """创建者和会话 ID 由服务端提供；客户端只能指定标题。"""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=200)


class Turn(BaseModel):
    """受保护聊天只受理已创建会话中的一轮文本。"""

    model_config = ConfigDict(extra="forbid")
    thread_id: str
    text: str = Field(min_length=1, max_length=32768)


def require_session(actor: access.Principal, key: str, action: str) -> None:
    """先检查凭证动作，再以相同的 404 隐藏不存在和不可见的资源。"""
    if action == "write" and not actor.writable:
        raise HTTPException(403, "凭证只读")
    if not access.owns_session(actor, key, action):
        raise HTTPException(404, "会话不可见")


@router.post("/api/sessions", status_code=201)
def new_session(body: NewSession, actor: Actor) -> dict:
    """写凭证才能同时创建会话与归属；返回的新 ID 用于后续请求。"""
    if not actor.writable:
        raise HTTPException(403, "凭证只读")
    return {"thread_id": access.create_session(actor, body.title)}


@router.get("/api/sessions")
def sessions(
    actor: Actor, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)
) -> dict:
    """count 是本页可见条数，避免透露其他用户的会话总数。"""
    rows = access.visible_sessions(actor, limit, offset)
    return {"sessions": rows, "count": len(rows)}


@router.get("/api/sessions/{thread_id}/messages")
def messages(
    thread_id: str,
    actor: Actor,
    limit: int = Query(50, ge=1, le=200),
    before_seq: int | None = Query(None, ge=1),
) -> dict:
    """验证归属后沿用历史消息的 seq 游标。"""
    require_session(actor, thread_id, "read")
    # 共享连接可看到自己的未提交行，读者与写事务使用同一把锁。
    with db_connection_lock():
        rows = list_messages(thread_id, limit=limit, before_seq=before_seq)
    return {
        "thread_id": thread_id,
        "messages": rows,
        "count": len(rows),
        "next_before_seq": rows[0]["seq"] if len(rows) == limit else None,
    }


@router.get("/api/sessions/{thread_id}/artifacts")
def artifacts(thread_id: str, actor: Actor) -> dict:
    """先授权，再打开 saver；返回已登记的元数据，不打开文件。"""
    require_session(actor, thread_id, "read")
    state = read_thread_state(get_checkpointer(), thread_id) or {}
    entries = (state.get("values") or {}).get("artifacts") or {}
    items = list(entries.values()) if isinstance(entries, dict) else []
    return {"thread_id": thread_id, "artifacts": items, "count": len(items)}


@router.post("/api/chat")
def submit_turn(body: Turn, actor: Actor) -> dict:
    """从授权会话取最近 50 条消息；模型无工具绑定，也不读取公共长期记忆。"""
    require_session(actor, body.thread_id, "write")
    with db_connection_lock():
        rows = list_messages(body.thread_id, limit=50)
    roles = {"user": HumanMessage, "assistant": AIMessage}
    history = [
        roles[r["role"]](content=r["content"]) for r in rows if r["role"] in roles
    ]
    reply = create_chat_model().invoke([*history, HumanMessage(content=body.text)])
    # 只把终态校验失败映射为 502。模型调用和数据库错误各自处理。
    # final_text 拒绝空白、非文本和两种工具调用，成功时返回未裁剪的原文。
    try:
        answer = final_text(reply)
    except ValueError:
        raise HTTPException(502, "当前入口只接受已完成的非空文本回答") from None
    # 至此才能尝试整轮提交。事务内仍要核对归属和生成前读到的序号。
    seq = rows[-1]["seq"] if rows else 0
    try:
        committed = access.commit_turn(actor, body.thread_id, seq, body.text, answer)
    except PermissionError:
        raise HTTPException(404, "会话不可见") from None
    if not committed:
        raise HTTPException(409, "会话已更新，请刷新消息后重试")
    return {"thread_id": body.thread_id, "text": answer}


def public_snapshot(token: str) -> tuple[str, list]:
    """分享凭证独立于登录。无快照的历史链接关闭，禁止回退到实时消息表。"""
    store = get_share_store()
    result = store.resolve(token)
    if result.status == "missing":
        raise HTTPException(404, "分享不存在")
    if result.status != "ok":
        raise HTTPException(410, "分享已失效")
    snapshot = store.snapshot(token)
    if snapshot is None:
        raise HTTPException(410, "分享没有冻结快照")
    return result.thread_id, snapshot


@router.get("/api/shares/{token}")
def read_share(token: str) -> dict:
    """空数组也是有效快照；返回冻结时的条数。"""
    key, rows = public_snapshot(token)
    return {"thread_id": key, "snapshot": True, "messages": rows, "count": len(rows)}


@router.get("/api/shares/{token}/export")
def export_share(
    token: str, format: Literal["markdown", "json"] = "markdown"
) -> Response:
    """导出与查看使用同一快照判定，禁止通过切换格式读取更新内容。"""
    key, rows = public_snapshot(token)
    if format == "json":
        return Response(render_json(key, rows), media_type="application/json")
    return Response(render_markdown(key, rows), media_type="text/markdown")


def create_protected_app() -> FastAPI:
    """只挂载上面逐条登记的路由；本地 worker、调试文档和管理入口都不装配。"""
    app = FastAPI(title="my-agent-flow", openapi_url=None)
    app.state.signing_key = signing_key()
    app.include_router(router)

    @app.get("/health")
    def health() -> dict:
        """匿名探活只证明进程可响应，不公开配置、异常或存储路径。"""
        return {"status": "ok"}

    return app
```

在工厂开头添加选择分支。默认 local 保留原 lifespan 与路由；protected 返回另一组明确列出的路由，后续 09.7 的本地设置页面也不会被自动挂进来。

`my-agent-flow/backend/app/gateway/main.py`

```diff
--- a/app/gateway/main.py
+++ b/app/gateway/main.py
@@ -1,2 +1,9 @@
 def create_app() -> FastAPI:
+    from app.gateway.entry_auth import gateway_mode
+
+    if gateway_mode() == "protected":
+        from app.gateway.protected import create_protected_app
+
+        return create_protected_app()
+
     app = FastAPI(title="my-agent-flow", lifespan=_lifespan)
```

## 3. 逐步验收

先保存原组件测试，理解属主与角色两种判断。

`my-agent-flow/backend/tests/chapters/test_ch11_01_acl.py`

```python
"""一、文件说明
    11/01 ACL：属主与角色权限。

二、覆盖
    test_acl()  属主可删；viewer 不能写；member 能写；无角色连读都不行。

三、运行
    uv run pytest tests/chapters/test_ch11_01_acl.py -q
"""

from __future__ import annotations


def test_acl():
    """属主可删；viewer 不能写；member 能写；无角色连读都不行。"""
    from myagentflow.authz.acl import Resource, can

    r = Resource("workspace", "w1", "alice")
    assert can("alice", {}, r, "delete") is True
    assert can("bob", {"bob": "viewer"}, r, "write") is False
    assert can("bob", {"bob": "member"}, r, "write") is True
    assert can("carol", {}, r, "read") is False
```

再保存 HTTP 回归文件。先读 lab 如何隔离 SQLite、签发者和 saver，再跟 test_read_write_scope_and_artifacts 观察一次成功和三种拒绝。观察 denied 比较请求前后的数据库内容、写入次数、模型和工具调用、检查点读取，再看迁移与分页的独立反例。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python
# my-agent-flow/backend/tests/chapters/test_entry_auth.py
"""一、文件说明
用真实 create_app/TestClient 和临时 SQLite 验证受保护 HTTP 入口。

二、覆盖
凭证/工作区/属主/动作、先过滤再分页、旧数据整批迁移、快照分享与未挂载路由。
用计数模型、工具和真实内存 saver 观察是否提前执行下游。

三、运行
在 backend 执行 uv run pytest tests/chapters/test_entry_auth.py -q。
"""

import sqlite3
import time
from collections import Counter
from secrets import token_hex
from types import SimpleNamespace
from unittest.mock import Mock

import jwt
import pytest
from fastapi.openapi.utils import get_openapi
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.memory import InMemorySaver
from myagentflow.authz import session_access as access
from myagentflow.persistence.db import get_db, reset_db
from myagentflow.persistence.session_repositories import upsert_session_row
from myagentflow.tools.executor import ToolExecutor
from myagentflow.tools.registry import ToolRegistry

from app.gateway import protected
from app.gateway.entry_auth import AUDIENCE, ISSUER
from app.gateway.main import create_app
from app.gateway.routers.shares import get_share_store, reset_share_store


def headers(key, sub="alice", workspace="red", access_mode="write", **overrides):
    """测试签发者只签临时凭证，调用者据此分别扮演成员和只读访问者。"""
    claims = {
        "sub": sub,
        "workspace": workspace,
        "access": access_mode,
        "exp": int(time.time()) + 300,
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    claims.update(overrides)
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="HS256")}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """每例替换库、签发密钥、模型和 saver；退出后释放单例，避免污染本地路线。"""
    key = token_hex(32)
    monkeypatch.setenv("MYAF_GATEWAY_MODE", "protected")
    monkeypatch.setenv("MYAF_GATEWAY_KEY", key)
    monkeypatch.setenv("MYAF_DB_PATH", str(tmp_path / "app.sqlite"))
    monkeypatch.setenv("MYAF_DATA_DIR", str(tmp_path))
    reset_db()
    reset_share_store()
    calls = Counter()
    saver = InMemorySaver()
    read = Mock(wraps=protected.read_thread_state)
    monkeypatch.setattr(protected, "get_checkpointer", Mock(return_value=saver))
    monkeypatch.setattr(protected, "read_thread_state", read)

    def reply(messages):
        """记录模型调用次数，用末条消息生成可核对的本地回答。"""
        calls["model"] += 1
        return AIMessage(content="本地回答 " + messages[-1].content)

    def unexpected_tool(*args, **kwargs):
        """任何意外工具调用先计数再失败，不接触宿主或外部工具。"""
        calls["tool"] += 1
        raise AssertionError("受保护文本聊天不应执行工具")

    monkeypatch.setattr(
        protected, "create_chat_model", Mock(return_value=SimpleNamespace(invoke=reply))
    )
    monkeypatch.setattr(ToolExecutor, "execute", unexpected_tool)
    monkeypatch.setattr(ToolRegistry, "call", unexpected_tool)
    try:
        with TestClient(create_app()) as client:
            yield SimpleNamespace(
                client=client, key=key, calls=calls, saver=saver, read=read
            )
    finally:
        reset_share_store()
        reset_db()


def new(lab, title="样例", **identity):
    """经真实创建路由取服务端返回的 ID，后续用例不猜测线程名。"""
    r = lab.client.post(
        "/api/sessions", headers=headers(lab.key, **identity), json={"title": title}
    )
    assert r.status_code == 201, r.text
    return r.json()["thread_id"]


def snapshot(lab):
    """同时记录应用库内容/写次数、模型、工具和检查点读取次数。"""
    db = get_db()
    return (
        tuple(db.iterdump()),
        db.total_changes,
        lab.calls["model"],
        lab.calls["tool"],
        lab.read.call_count,
        protected.create_chat_model.call_count,
    )


def denied(lab, method, url, status, **kwargs):
    """同一请求必须返回指定错误、无私有文本且保持所有被观察状态不变。"""
    before = snapshot(lab)
    response = lab.client.request(method, url, **kwargs)
    assert response.status_code == status, response.text
    assert "detail" in response.json() and "私有样本" not in response.text
    after = snapshot(lab)
    assert after == before
    # 日志保留路径形状与计数差值；分享凭证和原始身份凭证不进入证据。
    safe_url = (
        "/api/shares/{token}" + ("/export" if "/export" in url else "")
        if url.startswith("/api/shares/")
        else url
    )
    print(
        method,
        safe_url,
        status,
        "数据库/模型/工具/saver读/模型工厂 Δ",
        tuple(b - a for a, b in zip(before[1:], after[1:])),
    )
    return response


def test_token_validation_and_mode(lab, monkeypatch):
    """缺凭证、错受众/签发者/密钥、过期或缺声明均拒绝，配置拼错也不能启动。"""
    assert lab.client.get("/health").json() == {"status": "ok"}
    response = denied(lab, "GET", "/api/sessions", 401, headers={"X-User": "alice"})
    assert response.headers["www-authenticate"] == "Bearer"
    for h in (
        headers(token_hex(32)),
        headers(lab.key, aud="other"),
        headers(lab.key, iss="other"),
        headers(lab.key, exp=1),
        headers(lab.key, workspace=""),
        headers(lab.key, access_mode="admin"),
        {
            "Authorization": "Bearer "
            + jwt.encode({"sub": "alice"}, lab.key, algorithm="HS256")
        },
    ):
        denied(lab, "GET", "/api/sessions", 401, headers=h)
    monkeypatch.delenv("MYAF_GATEWAY_KEY")
    with pytest.raises(ValueError):
        create_app()
    monkeypatch.setenv("MYAF_GATEWAY_MODE", "protec")
    with pytest.raises(ValueError):
        create_app()


def test_read_write_scope_and_artifacts(lab):
    """同一键贯通创建、聊天、消息和真实 saver；身份和工作区分别错配都无下游调用。"""
    owner = headers(lab.key)
    key = new(lab)
    body = {"thread_id": key, "text": "私有样本"}
    result = lab.client.post("/api/chat", headers=owner, json=body)
    assert result.status_code == 200 and result.json()["text"] == "本地回答 私有样本"
    assert lab.calls == {"model": 1}
    base = f"/api/sessions/{key}"
    msg = lab.client.get(base + "/messages", headers=owner).json()["messages"]
    assert [r["content"] for r in msg] == ["私有样本", "本地回答 私有样本"]
    assert [
        r["seq"]
        for r in lab.client.get(base + "/messages?before_seq=2", headers=owner).json()[
            "messages"
        ]
    ] == [1]
    # 把一个已知产物写入真实 saver，确保获准读取会走到正确的线程。
    checkpoint = empty_checkpoint()
    checkpoint["channel_versions"] = {"artifacts": 1}
    checkpoint["channel_values"] = {"artifacts": {"a": {"name": "私有样本"}}}
    lab.saver.put(
        {"configurable": {"thread_id": key, "checkpoint_ns": ""}},
        checkpoint,
        {},
        {"artifacts": 1},
    )
    assert lab.client.get(base + "/artifacts", headers=owner).json()["artifacts"] == [
        {"name": "私有样本"}
    ]
    for h, status in (
        ({}, 401),
        (headers(lab.key, sub="bob"), 404),
        (headers(lab.key, workspace="blue"), 404),
    ):
        h.update({"X-User": "alice", "X-Workspace": "red"})
        denied(lab, "GET", base + "/messages", status, headers=h)
        denied(lab, "GET", base + "/artifacts", status, headers=h)
        denied(lab, "POST", "/api/chat", status, headers=h, json=body)
    denied(
        lab,
        "POST",
        "/api/chat",
        404,
        headers=owner,
        json={"thread_id": "never-created", "text": "新建"},
    )
    reader = headers(lab.key, access_mode="read")
    assert lab.client.get(base + "/messages", headers=reader).json()["messages"] == msg
    denied(lab, "POST", "/api/chat", 403, headers=reader, json=body)
    denied(lab, "POST", "/api/sessions", 403, headers=reader, json={})
    for url, payload in (("/api/chat", body), ("/api/sessions", {})):
        denied(
            lab,
            "POST",
            url,
            422,
            headers=headers(lab.key, sub="bob"),
            json={**payload, "owner": "alice", "workspace": "red"},
        )


def test_list_filters_before_page(lab):
    """让不可见会话比可见会话更新，验证两个分页均取自正确的可见集合。"""
    first, second = new(lab, "较早"), new(lab, "较新")
    new(lab, "其他用户", sub="bob")
    new(lab, "其他工作区", workspace="blue")
    upsert_session_row("legacy")
    for offset, keys in enumerate(([second], [first], [])):
        r = lab.client.get(
            f"/api/sessions?limit=1&offset={offset}", headers=headers(lab.key)
        )
        assert r.status_code == 200 and r.json()["count"] == len(keys)
        assert [s["session_key"] for s in r.json()["sessions"]] == keys


def test_legacy_assignment_and_rollback(lab):
    """旧行默认隐藏，错误映射整批回滚；验证管理员可重放同一映射且不可改属主。"""
    upsert_session_row("old")
    owner = headers(lab.key)
    for path in ("messages", "artifacts"):
        denied(lab, "GET", "/api/sessions/old/" + path, 404, headers=owner)
    denied(
        lab,
        "POST",
        "/api/chat",
        404,
        headers=owner,
        json={"thread_id": "old", "text": "申请"},
    )
    with pytest.raises(ValueError):
        access.assign_legacy({"old": ("red", "alice"), "missing": ("red", "alice")})
    assert lab.client.get("/api/sessions", headers=owner).json()["count"] == 0
    access.assign_legacy({"old": ("red", "alice")})
    access.assign_legacy({"old": ("red", "alice")})
    with pytest.raises(ValueError):
        access.assign_legacy({"old": ("red", "bob")})
    assert (
        lab.client.get("/api/sessions/old/messages", headers=owner).status_code == 200
    )
    denied(
        lab,
        "GET",
        "/api/sessions/old/messages",
        404,
        headers=headers(lab.key, sub="bob"),
    )


def test_create_atomic_and_stale_turn(lab):
    """模拟归属 INSERT 失败及过期历史版本，分别证明无残行、无半轮消息。"""
    db = get_db()
    db.execute("""CREATE TRIGGER simulated_failure BEFORE INSERT ON session_owners
                  BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        new(lab)
    assert db.execute("SELECT COUNT(*) FROM sessions").fetchone() == (0,)
    db.execute("DROP TRIGGER simulated_failure")
    key = new(lab)
    actor = access.Principal("alice", "red", True)
    assert access.commit_turn(actor, key, 0, "甲", "乙")
    before = snapshot(lab)
    assert not access.commit_turn(actor, key, 0, "丙", "丁")
    assert snapshot(lab) == before


def test_public_shares_only_frozen(lab):
    """分享凭证只读冻结快照，覆盖空快照、导出、过期、吊销、未知和旧实时链接。"""
    key = new(lab)
    store = get_share_store()
    token = store.create(key, snapshot=[{"role": "user", "content": "曾经分享"}])
    lab.client.post(
        "/api/chat",
        headers=headers(lab.key),
        json={"thread_id": key, "text": "私有样本"},
    ).raise_for_status()
    for suffix in ("", "/export", "/export?format=json"):
        r = lab.client.get(f"/api/shares/{token}" + suffix)
        assert (
            r.status_code == 200 and "曾经分享" in r.text and "私有样本" not in r.text
        )
    empty = store.create(key, snapshot=[])
    assert lab.client.get("/api/shares/" + empty).json()["messages"] == []
    store.revoke(token)
    for bad, status in (
        (token, 410),
        (store.create(key, ttl_seconds=-1, snapshot=[]), 410),
        (store.create(key), 410),
        ("missing", 404),
    ):
        for suffix in ("", "/export"):
            denied(lab, "GET", "/api/shares/" + bad + suffix, status)


def test_private_mount_inventory(lab):
    """按 HTTP 方法和路径核验允许清单；本地管理路由及今后新增路由默认不挂载。"""
    schema = get_openapi(title="inventory", version="1", routes=lab.client.app.routes)
    actual = {(m, path) for path, methods in schema["paths"].items() for m in methods}
    assert actual == {
        ("get", "/health"),
        ("get", "/api/sessions"),
        ("post", "/api/sessions"),
        ("get", "/api/sessions/{thread_id}/messages"),
        ("get", "/api/sessions/{thread_id}/artifacts"),
        ("post", "/api/chat"),
        ("get", "/api/shares/{token}"),
        ("get", "/api/shares/{token}/export"),
    }
    for method, path in (
        ("POST", "/api/chat/cancel"),
        ("POST", "/v1/chat/completions"),
        ("POST", "/api/channels/feishu/events"),
        ("GET", "/api/approvals"),
        ("POST", "/api/approvals/one"),
        ("GET", "/api/settings"),
        ("PUT", "/api/settings"),
        ("GET", "/api/settings/view"),
        ("POST", "/api/cua/sessions"),
        ("POST", "/api/cua/sessions/one/act"),
        ("GET", "/api/cua/sessions/one/screen"),
        ("DELETE", "/api/cua/sessions/one"),
        ("POST", "/api/shares"),
        ("DELETE", "/api/shares/thread/one"),
        ("DELETE", "/api/shares/one"),
        ("GET", "/openapi.json"),
        ("GET", "/docs"),
    ):
        # Starlette 识别已挂载路径的其他 HTTP 方法时返回 405。
        status = 405 if (method, path) == ("DELETE", "/api/shares/one") else 404
        for h in ({}, headers(lab.key)):
            denied(lab, method, path, status, headers=h)


def test_pre_upgrade_database(lab, monkeypatch, tmp_path):
    """手建只有旧表的文件，再经 get_db 升级并用同一 HTTP 身份验证显式迁移。"""
    from myagentflow.persistence.chat_message_repositories import CHAT_MESSAGES_SCHEMA
    from myagentflow.persistence.session_repositories import SESSIONS_SCHEMA

    reset_db()
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as old:
        old.executescript(SESSIONS_SCHEMA + CHAT_MESSAGES_SCHEMA)
        old.execute("INSERT INTO sessions VALUES('before-upgrade','旧记录',1,1)")
        old.execute(
            "INSERT INTO chat_messages VALUES('before-upgrade',1,'user','私有样本',1)"
        )
        assert (
            old.execute(
                "SELECT name FROM sqlite_master WHERE name='session_owners'"
            ).fetchone()
            is None
        )
    monkeypatch.setenv("MYAF_DB_PATH", str(path))
    url = "/api/sessions/before-upgrade/messages"
    denied(lab, "GET", url, 404, headers=headers(lab.key))
    access.assign_legacy({"before-upgrade": ("red", "alice")})
    result = lab.client.get(url, headers=headers(lab.key))
    assert (
        result.status_code == 200
        and result.json()["messages"][0]["content"] == "私有样本"
    )
```

### 3.1 保住原有 9 项

在 `my-agent-flow/backend` 运行两个文件，预期 9 项通过。先确认身份、工作区、迁移和快照测试仍通过，仓储能拒绝旧序号。这一步使用正常的模型替身，还没有检查坏回答。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

### 3.2 保持合法身份，只换模型返回

在同一测试文件末尾追加下面的参数化测试，保留前面的夹具和断言。先让 `new(lab)` 经工厂创建真实会话，再用 `invoke` 记录两次输入。把历史接口看到的行和另一个只读 SQLite 连接看到的行分别与预期比较。只看 HTTP 状态会漏掉先写一半再报错的情形，只看库又不能证明下轮真的用了这些消息。

追加 `my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


@pytest.mark.parametrize(
    "reply, status",
    [
        pytest.param(AIMessage(content="  完成\n"), 200, id="valid"),
        pytest.param(
            AIMessage(content=[{"type": "text", "text": "部分"}]), 502, id="blocks"
        ),
        pytest.param(
            AIMessage(
                content="正在查资料",
                tool_calls=[{"name": "lookup", "args": {}, "id": "c1"}],
            ),
            502,
            id="pending",
        ),
        pytest.param(AIMessage(content="  "), 502, id="blank"),
        pytest.param(
            AIMessage(
                content="正在查资料",
                invalid_tool_calls=[{"name": "lookup", "args": "{", "id": "c2"}],
            ),
            502,
            id="invalid",
        ),
    ],
)
def test_protected_final_answer(lab, tmp_path, monkeypatch, reply, status):
    """每例新建一个会话。第一轮检验能否提交，第二轮检验模型真正读到了什么。"""
    from contextlib import closing

    key = new(lab)
    owner = headers(lab.key)
    inputs = []

    def invoke(messages):
        # 当场复制角色和正文，防止下一轮改动消息对象后掩盖首轮输入。
        inputs.append([(m.type, m.content) for m in messages])
        return reply if len(inputs) == 1 else AIMessage(content="第二轮完成")

    monkeypatch.setattr(protected.create_chat_model.return_value, "invoke", invoke)

    def send(text):
        return lab.client.post(
            "/api/chat", headers=owner, json={"thread_id": key, "text": text}
        )

    def check_rows(expected):
        # HTTP 检查读者能看到什么。另开只读连接确认真实提交，不能复用写连接。
        response = lab.client.get(f"/api/sessions/{key}/messages", headers=owner)
        assert response.status_code == 200
        rows = response.json()["messages"]
        assert [(r["seq"], r["role"], r["content"]) for r in rows] == expected
        uri = (tmp_path / "app.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            actual = db.execute(
                "SELECT seq, role, content FROM chat_messages "
                "WHERE thread_id = ? ORDER BY seq",
                (key,),
            ).fetchall()
        assert actual == expected

    check_rows([])
    first = send("首问")
    assert first.status_code == status
    assert inputs == [[("human", "首问")]]
    history = []
    context = []
    if status == 200:
        # 用常量核对首尾空白。若用模型返回值本身做期望，原地裁剪也可能漏检。
        assert first.json() == {"thread_id": key, "text": "  完成\n"}
        history = [(1, "user", "首问"), (2, "assistant", "  完成\n")]
        context = [("human", "首问"), ("ai", "  完成\n")]
    check_rows(history)
    assert lab.calls["tool"] == 0

    # 失败后继续问同一个会话，合法新轮应从序号 1 开始，成功对照则从 3 开始。
    second = send("下一问")
    assert second.status_code == 200 and second.json()["text"] == "第二轮完成"
    assert len(inputs) == 2 and inputs[1] == context + [("human", "下一问")]
    seq = len(history) + 1
    check_rows(
        history + [(seq, "user", "下一问"), (seq + 1, "assistant", "第二轮完成")]
    )
    assert lab.calls["tool"] == 0
```

### 3.3 逐层核对结果

1. 仍在 `my-agent-flow/backend`，先看 5 个样本名。每例都要走第二轮，工具调用总数始终为零。

```bash
uv run pytest tests/chapters/test_entry_auth.py::test_protected_final_answer -v
```

2. 重跑两个文件，预期原 9 项与新增 5 项合计 14 项。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

3. 追加并发用例前先回归当前手写工程，09.3 的 262 项加上本章 14 项，累计 276 项。固定篇分支另用配套正文。

```bash
uv run pytest -q
```

**做一次对照。** 临时把 `answer = final_text(reply)` 改成 `answer = final_text(reply).strip()`，重跑第 1 步。`valid` 应在响应原文比较处失败。还原后再确认五项通过。

**排错。** 若 `blank` 或 `invalid` 返回 200，先查受保护工厂和 `final_text`，尤其是是否仅检查了 `tool_calls`。若 502 后仍有消息，检查是否把写入提前到校验前。若两处回读都是空而下一轮多带了首问，查看构建 `history` 时是否混入上次请求对象。若第二轮只有新问题却从序号 3 开始，检查当前会话和实际写库路径。

### 3.4 让两个窗口真的走过聊天路由 {#stale-http}

保留 §3.3 的 14 项。先复看 `test_create_atomic_and_stale_turn`。它经 HTTP 创建会话，再直接用同一序号调用两次 `commit_turn`，验证仓储接受第一次、拒绝第二次。即使入口错误地把拒绝翻译成 200，该测试仍然会通过。下面继续在同一测试文件末尾分两次追加，保留 `lab`、`new`、`headers` 和前面的所有断言。

**第一步，独立查库。** `lab` 为本例指定临时的 `app.sqlite`。`get_db()` 会复用写连接，因此我们从文件地址新开只读连接，按同一个会话核对末序号、角色与内容。每次检查都打开新快照，避免上一次读取把后续提交挡在视野外。只读模式也能让拼错路径立刻暴露。

追加 `my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def _check_committed(tmp_path, key, expected_seq, expected):
    """另开只读连接，在同一个读事务中核对末序号和逐行问答。"""
    from contextlib import closing

    uri = (tmp_path / "app.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")  # 两次 SELECT 读取同一个快照，退出时关闭连接。
        latest = db.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM chat_messages WHERE thread_id = ?",
            (key,),
        ).fetchone()[0]
        actual = db.execute(
            "SELECT seq, role, content FROM chat_messages "
            "WHERE thread_id = ? ORDER BY seq",
            (key,),
        ).fetchall()
    assert latest == expected_seq  # 多写半轮或整轮都会推进末序号。
    assert actual == expected  # 序号不变也可能覆盖原文，所以逐行比较。
```

在 `my-agent-flow/backend` 先确认原仓储用例仍通过 1 项。此时只有辅助函数，尚未增加测试项。

```bash
uv run pytest tests/chapters/test_entry_auth.py::test_create_atomic_and_stale_turn -q
```

**第二步，把暂停点放在模型里。** `lab` 用 `TestClient(create_app())` 打开受保护应用。这里沿用临时身份，只改离线模型的 `invoke`。让工作线程发旧问，进入模型后发出 `entered` 信号。主线程收到信号才发抢先问，先确认 200 和独立连接上的四行，再用 `release` 放行。若把暂停点移到发请求之前，旧问可能读到新历史，实验就无法验证旧序号。

追加 `my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def test_stale_turn_http_409(lab, tmp_path, monkeypatch):
    """两次生成基于同一历史，晚提交者收到 409，刷新后只沿有效问答续写。"""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    key = new(lab)  # 真实 POST /api/sessions，复用夹具的受保护工厂。
    owner = headers(lab.key)
    entered, release = Event(), Event()
    inputs = []

    def invoke(messages):
        """按提问内容暂停旧轮，先复制每一轮模型真正收到的角色和原文。"""
        inputs.append([(m.type, m.content) for m in messages])
        question = messages[-1].content
        if question == "旧问":
            entered.set()  # 路由已读完历史，此时尚未交回合法答案。
            if not release.wait(timeout=10):
                raise TimeoutError("旧轮未等到放行")
        return AIMessage(content="答：" + question)

    monkeypatch.setattr(protected.create_chat_model.return_value, "invoke", invoke)

    def send(question):
        """所有写入均使用同一个会话、同一个属主和同一个 HTTP 入口。"""
        return lab.client.post(
            "/api/chat", headers=owner, json={"thread_id": key, "text": question}
        )

    def refresh(expected):
        """客户端刷新时核对会话和整页消息，避免只用条数推断内容。"""
        response = lab.client.get(f"/api/sessions/{key}/messages", headers=owner)
        assert response.status_code == 200
        page = response.json()
        assert page["thread_id"] == key and page["count"] == len(expected)
        rows = [(r["seq"], r["role"], r["content"]) for r in page["messages"]]
        assert rows == expected

    _check_committed(tmp_path, key, 0, [])
    first = send("首问")
    assert first.status_code == 200
    assert first.json() == {"thread_id": key, "text": "答：首问"}
    initial = [(1, "user", "首问"), (2, "assistant", "答：首问")]
    context = [("human", "首问"), ("ai", "答：首问")]
    _check_committed(tmp_path, key, 2, initial)

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(send, "旧问")
        try:
            assert entered.wait(timeout=5), "旧轮未进入模型"
            _check_committed(tmp_path, key, 2, initial)  # 旧问本身也不能提前落库。
            winner = send("抢先问")
            assert winner.status_code == 200
            assert winner.json() == {"thread_id": key, "text": "答：抢先问"}
            saved = initial + [(3, "user", "抢先问"), (4, "assistant", "答：抢先问")]
            _check_committed(tmp_path, key, 4, saved)
            assert not pending.done()  # 抢先轮已提交，旧轮仍在等待。
        finally:
            release.set()  # 中途断言失败也放行，随后退出线程池并回收工作线程。
        stale = pending.result(timeout=5)  # 将后台请求抛出的异常传回测试线程。

    assert stale.status_code == 409
    assert stale.json() == {"detail": "会话已更新，请刷新消息后重试"}
    _check_committed(tmp_path, key, 4, saved)  # 先查库，再刷新，不能靠刷新修复。
    refresh(saved)

    # 客户端只送新问题。模型历史应由服务端重新读取，不能夹带旧问或旧答。
    follow = send("续问")
    assert follow.status_code == 200
    assert follow.json() == {"thread_id": key, "text": "答：续问"}
    assert inputs == [
        [("human", "首问")],
        context + [("human", "旧问")],
        context + [("human", "抢先问")],
        context + [("human", "抢先问"), ("ai", "答：抢先问"), ("human", "续问")],
    ]
    final = saved + [(5, "user", "续问"), (6, "assistant", "答：续问")]
    _check_committed(tmp_path, key, 6, final)
    refresh(final)
    assert lab.calls["tool"] == 0
```

**第三步，在 `my-agent-flow/backend` 依次验收。**

1. 单跑并发用例，预期通过 1 项。对照[两个窗口的时间顺序](#stale-turn)，解释为什么先发出的请求后完成。工具调用保持零次。

```bash
uv run pytest tests/chapters/test_entry_auth.py::test_stale_turn_http_409 -v
```

2. 重跑本章两个文件，预期 15 项。原 9 项、五组模型返回和这 1 项冲突测试都要保留。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

3. 回归同一手写工程。09.3 的 262 项加本章 15 项，共 277 项。在这个状态完成两种反例并还原，再追加 §3.7 的实验。

```bash
uv run pytest -q
```

### 3.5 检查测试能否分清两种错误 {#stale-check}

只在临时复制的练习工程中做，每次改一处，保存原文件。用上面第 2 条命令检查，每次应有 14 项通过、仅新用例失败。还原后再确认 15 项通过，再做下一次实验。

1. 在 `my-agent-flow/backend/app/gateway/protected.py` 中，暂时将 `if not committed` 下抛出 409 的那一行改成 `return {"thread_id": body.thread_id, "text": answer}`。仓储仍拒写，但旧请求拿到 200，`stale.status_code` 的比较应失败。
2. 在 `my-agent-flow/backend/packages/harness/myagentflow/authz/session_access.py` 中，只在 `if latest != previous_seq` 分支的 `return False` 前加一层 `if previous_seq > 0:`，缩进一层执行 `insert_message(db, key, "user", question)`。这是模拟已有历史时误写半轮。原来从 0 开始的仓储用例仍会通过，新用例拿到 409 后立即查到末序号 5，预期为 4。还原后切回原练习工程。

**遇到失败时按先后查。** 旧轮没进入模型，先查受保护模式、身份和会话 ID。旧轮等不到放行，检查是否跨 `invoke` 持锁，或在发抢先问前就调用了 `pending.result()`。超时只用来暴露卡住的路径，先后顺序由两个事件控制。库里四行正确但续问输入错误时，核对 `list_messages` 的排序和角色映射。数据库的 `user/assistant` 在模型侧变成 `human/ai`。本例只覆盖进程内真实应用路由、临时文件库与离线模型，未验证外部网络、真实模型服务和多进程并发。

### 3.6 在成品工程中复验 {#stale-products}

按所在工程选择一条命令，各应通过 1 项。整合工程沿用 `final_text`，独立工程在 `submit_turn` 内直接校验回答。两者均以生成前的末序号提交。固定篇分支保留原测试集。

1. 整合工程在 `AgentFlowBot/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/../config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_stale_turn_http_409 -v
```

2. 独立工程在 `my-agent-flow/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_stale_turn_http_409 -v
```

### 3.7 在助手行插入时制造一次故障 {#rollback-lab}

沿用 §3.5 还原后的 15 项，在同一个测试文件末尾依次追加三段。只在 `lab` 为每例创建的临时文件库操作。勿把触发器装到日常使用的数据库。先说出[哪个动作会撤销用户行](#rollback-principle)，再按下面的顺序观察。

**第一步，给首轮留一份可比较的记录。** §3.4 的只读检查已经能核对序号和原文。这里还要检查原行的创建时间和会话更新时间，因此另外写一个返回快照的函数。三次查询都在同一个只读事务里，`closing` 在读完后关闭连接。这一例总是先写首轮，所以不用把空表的 `MAX` 换成零。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def _turn_state(tmp_path, key):
    """每次另开只读连接，在同一快照中读末序号、完整消息行和会话更新时间。"""
    from contextlib import closing

    uri = (tmp_path / "app.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as reader:
        reader.execute("BEGIN")
        latest = reader.execute(
            "SELECT MAX(seq) FROM chat_messages WHERE thread_id=?", (key,)
        ).fetchone()[0]
        rows = reader.execute(
            "SELECT seq, role, content, created_at FROM chat_messages "
            "WHERE thread_id=? ORDER BY seq",
            (key,),
        ).fetchall()
        updated = reader.execute(
            "SELECT updated_at FROM sessions WHERE session_key=?", (key,)
        ).fetchone()[0]
    return latest, rows, updated
```

**第二步，让数据库证明第一条已经写入。** 触发器会在每次尝试插入一行时检查条件，`NEW` 指向准备写入的行。使用 `TEMP` 将故障限于安装它的连接，所以要传入应用实际使用的 `get_db()`。在另一条只读连接上安装，应用写入就不会触发。

用 `create_function` 给这条连接注册两个供 SQL 调用的 Python 函数。第一个返回本例会话 ID，第二个把即将失败的序号放进列表。只有新行恰好是这次故障回答，且 `EXISTS` 查到了同一会话第 3 行的故障问题，才会留下记录并中止第 4 行。列表保存在 Python 里，回滚后还能读。这里选 `ABORT`，让外层连接上下文负责撤销第一条。若改用 `ROLLBACK`，触发器就替被测代码完成了整轮回滚。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def _reject_second_insert(db, key, seen):
    """仅在共享写连接上安装故障。先在事务内查到第三行，再拒绝第四行。"""
    db.create_function("target_thread", 0, lambda: key)
    # Python 列表不随 SQLite 回滚。记录触发器真正命中的序号，不能只看 HTTP。
    db.create_function("record_attempt", 1, seen.append)
    db.execute("""
        CREATE TEMP TRIGGER reject_second BEFORE INSERT ON main.chat_messages
        WHEN NEW.thread_id = target_thread() AND NEW.seq = 4
          AND NEW.role = 'assistant' AND NEW.content = '答：故障问'
          AND EXISTS (
              SELECT 1 FROM chat_messages WHERE thread_id = NEW.thread_id
              AND seq = 3 AND role = 'user' AND content = '故障问'
          )
        BEGIN
            SELECT record_attempt(NEW.seq);
            SELECT RAISE(ABORT, 'answer insert blocked');
        END
    """)
```

到这里还没调用新函数。在 `my-agent-flow/backend` 确认两段能随原文件导入，原 15 项仍应通过。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

**第三步，先留有效历史，再分别观察两次失败。** `lab` 调用真实的 `create_app`，`new` 通过受保护入口建会话。离线模型始终给出合格回答。两个故障请求各自触发一次插入，第二个客户端复用同一个应用。每次都先查触发记录和事务状态，再独立读库。两次都从相同的两行历史开始，因此各自都要尝试写第 4 行。

如果两次读取时钟落在同一刻，误更新也可能碰巧写回原值。这里让 `session_access` 单独读取测试时钟，首轮、故障期、续问依次是 100、200、300。只替换这个模块里的 `time` 引用，令牌校验和消息创建照用系统时钟。撤掉触发器再刷新，只发新问题，检查模型收到的全部角色和原文。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def test_protected_turn_rollback(lab, tmp_path, monkeypatch):
    """首轮已提交。分别观察异常和响应，再从同一条有效历史继续问答。"""
    key = new(lab)
    owner = headers(lab.key)
    db = get_db()
    inputs, seen = [], []
    # 只替换会话仓储所用的时钟，避免改变 JWT 有效期或消息的真实创建时间。
    stamp = 100.0
    monkeypatch.setattr(access, "time", SimpleNamespace(time=lambda: stamp))

    def invoke(messages):
        inputs.append([(m.type, m.content) for m in messages])
        return AIMessage(content="答：" + messages[-1].content)

    monkeypatch.setattr(protected.create_chat_model.return_value, "invoke", invoke)

    def send(client, text):
        return client.post(
            "/api/chat", headers=owner, json={"thread_id": key, "text": text}
        )

    def refresh(rows):
        response = lab.client.get(f"/api/sessions/{key}/messages", headers=owner)
        assert response.status_code == 200
        page = response.json()
        assert page["thread_id"] == key and page["count"] == len(rows)
        assert [
            (r["seq"], r["role"], r["content"], r["created_at"])
            for r in page["messages"]
        ] == rows

    first = send(lab.client, "首问")
    assert first.status_code == 200 and first.json()["text"] == "答：首问"
    latest, saved, updated = _turn_state(tmp_path, key)
    assert latest == 2 and updated == 100.0
    assert [row[:3] for row in saved] == [
        (1, "user", "首问"),
        (2, "assistant", "答：首问"),
    ]

    def check_rollback(attempts):
        # 先证明失败点确实到达，再从写连接之外验证结果，不能等刷新后才查。
        assert seen == [4] * attempts
        assert not db.in_transaction
        last, rows, touched = _turn_state(tmp_path, key)
        assert last == 2
        assert rows == saved
        assert touched == updated

    stamp = 200.0
    _reject_second_insert(db, key, seen)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="^answer insert blocked$"):
            send(lab.client, "故障问")
        check_rollback(1)

        # 换客户端观察同一应用的错误响应。记录当前状态码，不规定专用业务码。
        with TestClient(lab.client.app, raise_server_exceptions=False) as client:
            failure = send(client, "故障问")
            print("助手写入失败时的 HTTP 状态", failure.status_code)
            assert failure.is_server_error
        check_rollback(2)
    finally:
        db.execute("DROP TRIGGER temp.reject_second")
        db.create_function("record_attempt", 1, None)
        db.create_function("target_thread", 0, None)

    refresh(saved)
    stamp = 300.0
    follow = send(lab.client, "续问")
    assert follow.status_code == 200
    assert follow.json() == {"thread_id": key, "text": "答：续问"}
    context = [("human", "首问"), ("ai", "答：首问")]
    assert inputs == [
        [("human", "首问")],
        context + [("human", "故障问")],
        context + [("human", "故障问")],
        context + [("human", "续问")],
    ]
    last, rows, touched = _turn_state(tmp_path, key)
    assert last == 4 and touched == 300.0
    assert rows[:2] == saved
    assert [row[:3] for row in rows[2:]] == [
        (3, "user", "续问"),
        (4, "assistant", "答：续问"),
    ]
    refresh(rows)
    assert lab.calls["tool"] == 0
```

**按顺序验收。** 以下命令都在同一个 `my-agent-flow/backend` 运行。

1. 单跑新增的 1 项。`-s` 显示第二个客户端收到的状态码。第一个请求要匹配指定 SQLite 异常，第二次要收到服务端错误。两次触发记录依次为 `[4]`、`[4, 4]`。两次失败后均为原来的两行、末序号 2、更新时间 100。刷新后续问只带首问、首答和续问，最后两行序号为 3 和 4，更新时间为 300。

```bash
uv run pytest tests/chapters/test_entry_auth.py::test_protected_turn_rollback -v -s
```

2. 重跑本章两个文件，原 15 项与新 1 项合计 16 项。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

3. 回归本章全部依赖。09.3 的 262 项加上本章 16 项，累计 278 项。保留这个工程，完成反例还原后继续 §3.10。

```bash
uv run pytest -q
```

### 3.8 试着让两条断言分别失败 {#rollback-check}

只在临时练习副本修改 `my-agent-flow/backend/packages/harness/myagentflow/authz/session_access.py` 的 `commit_turn`。先备份原文件。每次只做一种改动，重跑 §3.7 第 2 条命令，预期均为 15 项通过，只有新测试失败。每次都要恢复原文件并确认 16 项通过。

1. 在用户行的 `insert_message` 后立即调用 `db.commit()`。助手行仍报同一异常，先前提交的问题却无法撤销。独立读回的末序号是 3，断言期望 2。
2. 另从原文件开始，把末尾更新 `updated_at` 的整条 `db.execute(...)` 复制到用户行插入之前，紧接着执行 `db.commit()`。这次两行历史都没变，但更新时间是 200，断言期望 100。解释只数消息为何会漏检。

**排错顺序。** 若没命中第 4 行，先查模式、身份、模型是否返回非空文本，再查临时触发器所在连接和 `EXISTS` 的会话、原文、序号。若默认客户端直接抛异常，核对 `pytest.raises` 的类型与消息。若只读结果正确而写连接仍在事务中，检查异常是否被提前捕获。若续问仍带着故障问，比较刷新结果与 `invoke` 收到的历史，定位读取或组装问题。

### 3.9 在成品工程复验回滚 {#rollback-products}

两份工程各跑 1 项，使用各自离线配置。整合工程通过 `final_text`，独立工程在路由里校验文本。两边都在校验成功后进入同一顺序的两次插入。本例未验证外部模型、跨进程写入或磁盘故障。

1. 整合工程在 `AgentFlowBot/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/../config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_protected_turn_rollback -v -s
```

2. 独立工程在 `my-agent-flow/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_protected_turn_rollback -v -s
```

### 3.10 在模型返回前改变归属 {#owner-lab}

按 §3.8 还原后保留 16 项和累计 278 项。先回看[两道检查](#owner-principle)。在 `my-agent-flow/backend` 沿用 `lab`、`new`、`headers` 和 §3.7 的 `_turn_state`，只在原测试文件末尾依次追加两段。不改路由、仓储或凭证。所有 SQL 只针对 `tmp_path` 创建的临时文件，应用没有提供这样的转让接口。`assign_legacy` 会拒绝覆盖已有归属。

**第一步，准备一次可观察的变更。** 服务端完成首轮后，让另一条写连接只匹配该 ID 和原归属。内层连接上下文负责结束事务，外层 `closing` 关闭连接。再从只读连接查新值，避免把尚未提交的结果当成有效变更。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def _change_owner(tmp_path, key, subject, workspace):
    """仅改临时库中指定会话的归属。用另一条连接确认变更已经提交。"""
    from contextlib import closing

    path = tmp_path / "app.sqlite"
    # 只匹配预期旧值。用独立写连接，不替应用提交事务，也不碰消息和会话时间。
    with closing(sqlite3.connect(path, timeout=3)) as writer, writer:
        result = writer.execute(
            "UPDATE session_owners SET owner=?, workspace=? "
            "WHERE session_key=? AND owner='alice' AND workspace='red'",
            (subject, workspace, key),
        )
        assert result.rowcount == 1

    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
        current = reader.execute(
            "SELECT owner, workspace FROM session_owners WHERE session_key=?", (key,)
        ).fetchone()
        assert current == (subject, workspace)
```

保存后跑原定向。辅助函数尚未被调用，应仍有 16 项通过。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

**第二步，固定先后顺序。** `invoke` 被调用时入口已放行，返回时路由才拿到回答。把变更放在这两点之间，就无需猜测线程调度。先记录模型收到的消息，改变归属后立刻核对原快照，再返回合格的 `AIMessage`。仓储的测试时钟依次取 100、200、300，若拒写时误改时间，即使三轮在同一秒内执行也能发现。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


@pytest.mark.parametrize(
    "subject, workspace",
    [
        pytest.param("bob", "red", id="owner"),
        pytest.param("alice", "blue", id="workspace"),
    ],
)
def test_protected_owner_recheck(lab, tmp_path, monkeypatch, subject, workspace):
    """生成期间只改变一个归属字段。旧请求不得归档，新归属能沿首轮续问。"""
    key = new(lab)
    old = headers(lab.key)
    current = headers(lab.key, sub=subject, workspace=workspace)
    url = f"/api/sessions/{key}/messages"
    inputs = []
    stamp = 100.0
    # 只替换仓储模块的时钟，三个阶段的错误更新时间即使在同一秒也能区分。
    monkeypatch.setattr(access, "time", SimpleNamespace(time=lambda: stamp))

    def send(identity, text):
        """只提交会话 ID 和问题，身份从服务端核验的凭证中取得。"""
        return lab.client.post(
            "/api/chat", headers=identity, json={"thread_id": key, "text": text}
        )

    def invoke(messages):
        """入口已经放行并读取历史。交回合格回答前，先让归属变更生效。"""
        inputs.append([(m.type, m.content) for m in messages])
        question = messages[-1].content
        if question == "在途问":
            assert not get_db().in_transaction
            _change_owner(tmp_path, key, subject, workspace)
            assert _turn_state(tmp_path, key) == saved  # 版本仍是 2。
        return AIMessage(content="答：" + question)

    def invisible(response):
        """初次拒绝和提交时拒绝应同样隐藏资源，响应体里也不能带出答案。"""
        assert response.status_code == 404
        assert response.json() == {"detail": "会话不可见"}

    def refresh(identity, expected):
        """比较 HTTP 读到的整页与独立读连接的快照，包括每条消息的创建时间。"""
        response = lab.client.get(url, headers=identity)
        assert response.status_code == 200
        page = response.json()
        assert page["thread_id"] == key and page["count"] == len(expected)
        assert [
            (r["seq"], r["role"], r["content"], r["created_at"])
            for r in page["messages"]
        ] == expected

    monkeypatch.setattr(protected.create_chat_model.return_value, "invoke", invoke)
    first = send(old, "首问")
    assert first.status_code == 200
    assert first.json() == {"thread_id": key, "text": "答：首问"}
    saved = _turn_state(tmp_path, key)
    latest, rows, updated = saved
    assert latest == 2 and updated == 100.0
    assert [row[:3] for row in rows] == [
        (1, "user", "首问"),
        (2, "assistant", "答：首问"),
    ]
    refresh(old, rows)
    invisible(lab.client.get(url, headers=current))

    stamp = 200.0
    rejected = send(old, "在途问")
    context = [("human", "首问"), ("ai", "答：首问")]
    assert inputs == [[("human", "首问")], context + [("human", "在途问")]]
    invisible(rejected)
    assert not get_db().in_transaction
    # 先查库再刷新。拒写必须保住原文、创建时间、末序号和会话时间。
    assert _turn_state(tmp_path, key) == saved
    invisible(lab.client.get(url, headers=old))
    invisible(send(old, "重试问"))
    assert len(inputs) == 2  # 这次在入口被拒，根本没有第三次生成。
    refresh(current, rows)
    assert _turn_state(tmp_path, key) == saved

    stamp = 300.0
    follow = send(current, "续问")
    assert follow.status_code == 200
    assert follow.json() == {"thread_id": key, "text": "答：续问"}
    assert len(inputs) == 3 and inputs[-1] == context + [("human", "续问")]
    last, final, touched = _turn_state(tmp_path, key)
    assert last == 4 and touched == 300.0
    assert final[:2] == rows
    assert [row[:3] for row in final[2:]] == [
        (3, "user", "续问"),
        (4, "assistant", "答：续问"),
    ]
    refresh(current, final)
    invisible(lab.client.get(url, headers=old))
    assert lab.calls["tool"] == 0
```

**第三步，按顺序验证。**

1. 定向运行两个参数。`owner` 只改属主，`workspace` 只改工作区。每个参数使用独立的临时库。

```bash
uv run pytest tests/chapters/test_entry_auth.py::test_protected_owner_recheck -v
```

两次旧请求都应返回 404。看 `inputs` 的第二条，证明“在途问”进入过模型。旧凭证随后刷新和重试也得到 404，这次输入数始终是 2。新归属刷新只看到首轮，续问时模型只收到首问、首答与续问，保存为序号 3、4。若只看 404，入口提前拒绝和提交时拒绝很容易混淆。

2. 合跑本章两个文件。原 16 项和新增 2 项共 18 项。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

3. 继续做累计回归。09.3 的 262 项加本章 18 项，累计 280 项。完成下面的反例并还原，继续 §3.13。

```bash
uv run pytest -q
```

### 3.11 分辨拒绝发生在哪一层 {#owner-check}

只在临时练习副本操作，先备份原文件。每次只改一处，按 §3.10 第三步第 2 条命令复测。每组应恰好两个新参数失败，原 16 项通过。每次恢复原文件后确认 18 项全过，再试下一组。

1. 在 `my-agent-flow/backend/packages/harness/myagentflow/authz/session_access.py` 的 `commit_turn` 内临时去掉 `if not owns_session(...)` 和对应的 `raise`。保留入口检查。末序号相同，旧请求会得到 200，`invisible` 的状态断言失败。
2. 在 `my-agent-flow/backend/app/gateway/protected.py` 中只把捕获 `PermissionError` 后的 404 改成 409。数据库仍然拒写，但客户端收到了错误的重试信号。
3. 回到第一个文件的 `commit_turn`，在归属复核失败的 `raise` 前故意用 `insert_message(db, key, "user", question)` 写入问题并调用 `db.commit()`。这次 404 看似正确，独立连接却会读到末序号 3。未提交的写入会随异常回滚，所以这个反例特意提前提交。

若变更前就失败，先查临时库路径、工作区和原属主。若提示写库被锁，检查是否把写事务提前到了生成之前。若末序号仍为 2 但快照不同，逐项对照原文、`created_at` 和 `updated_at`。若旧凭证重试又调用了模型，检查入口的 `require_session`。本实验只覆盖变更在提交前已生效并持续到复核的情况，未验证短暂变更后恢复、其他读写时序或跨进程竞态。

### 3.12 在成品工程复验归属变更 {#owner-products}

按所在目录选用对应命令，均应看到 `owner` 和 `workspace` 两项通过。两边沿用 §3.9 各自的回答校验方式，均在写事务内重查归属。固定篇分支仍保留原有测试。

1. 整合工程在 `AgentFlowBot/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/../config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_protected_owner_recheck -v
```

2. 独立工程在 `my-agent-flow/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_protected_owner_recheck -v
```

### 3.13 在同一会话中问到第 27 次 {#window-lab}

从 §3.11 还原后的 18 项继续。沿用 `lab` 创建的受保护应用、临时文件库和 `_turn_state`。只在下面这个测试文件末尾依次追加两段，不改路由和仓储。以下命令都在手写工程的 `my-agent-flow/backend` 运行。

**第一步，检查每页的实际内容。** 调用方给出独立算好的期望行和游标。函数把接口给的游标传回去，下一页请求真的用它。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def _history_page(lab, owner, key, expected, cursor, **params):
    """从消息接口核对整页原文和顺序，返回服务端给出的向前翻页游标。"""
    response = lab.client.get(
        f"/api/sessions/{key}/messages", headers=owner, params=params
    )
    assert response.status_code == 200
    page = response.json()
    assert page["thread_id"] == key and page["count"] == len(expected)
    assert [
        (row["seq"], row["role"], row["content"]) for row in page["messages"]
    ] == expected
    assert page["next_before_seq"] == cursor
    return page["next_before_seq"]
```

先复跑两个文件，仍应通过 18 项。刚写的是辅助函数。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

**第二步，用一份凭证发出 27 次请求。** 离线模型回显带轮号的问题。`rows` 记录按约定应落库的三元组，`history` 保存对应的模型角色与原文。先比模型输入和提交结果，再把本轮放入期望历史，避免把本轮问题算两次。`record` 保存调用者给的版本，调用事先留好的原函数，不能替它计算版本或返回成功。

`my-agent-flow/backend/tests/chapters/test_entry_auth.py`

```python


def test_protected_history_window(lab, tmp_path, monkeypatch):
    """第 26、27 问都带 50 条历史，但提交时应分别比较序号 50 和 52。"""
    owner = headers(lab.key)
    created = lab.client.post("/api/sessions", headers=owner, json={})
    assert created.status_code == 201
    key = created.json()["thread_id"]
    inputs, versions = [], []
    commit = access.commit_turn

    def record(actor, key, previous_seq, question, answer):
        """只旁听版本。真实事务决定是否提交，返回值和异常都原样传递。"""
        versions.append(previous_seq)
        return commit(actor, key, previous_seq, question, answer)

    def invoke(messages):
        """逐条记录真实模型输入，用不同轮号和空白检查遗漏、反序及裁剪。"""
        inputs.append([(m.type, m.content) for m in messages])
        return AIMessage(content="回答 " + messages[-1].content + "\n")

    monkeypatch.setattr(access, "commit_turn", record)
    monkeypatch.setattr(protected.create_chat_model.return_value, "invoke", invoke)
    # 期望值仅来自发出的轮号和约定的回答，不从数据库、HTTP 回包或模型输入反推。
    rows, history = [], []
    for turn in range(1, 28):
        question = f"问 {turn:02d} "
        answer = "回答 " + question + "\n"
        last = 2 * (turn - 1)
        response = lab.client.post(
            "/api/chat", headers=owner, json={"thread_id": key, "text": question}
        )
        assert len(inputs) == len(versions) == turn
        assert inputs[-1] == history[-50:] + [("human", question)]
        assert (versions[-1], response.status_code) == (last, 200)
        assert response.json() == {"thread_id": key, "text": answer}
        rows.extend([(last + 1, "user", question), (last + 2, "assistant", answer)])
        history.extend([("human", question), ("ai", answer)])

        if turn < 25:
            continue
        # 在刷新前另开只读连接。先核对 50、52、54 条完整记录，再比较HTTP 返回的切片。
        latest, saved, _ = _turn_state(tmp_path, key)
        assert latest == last + 2
        assert [row[:3] for row in saved] == rows
        cursor = _history_page(lab, owner, key, rows[-50:], latest - 49)
        _history_page(lab, owner, key, rows[:-50], None, before_seq=cursor)
        # 只改读取页长，下一问仍须按原来的 50 条历史生成。
        _history_page(lab, owner, key, rows, None, limit=200)

    assert versions[-2:] == [50, 52]
    assert lab.calls["tool"] == 0
```

**第三步，逐项核验。**

1. 先单跑新例，预期 1 项通过。对照[窗口表](#window-principle)，第 27 问的输入从“问 02 ”开始，经第 26 个回答，到“问 27 ”结束。提交应为 52 和 HTTP 200。独立读库应有 54 行，最后两行保留问题末尾的空格和回答末尾的换行。

```bash
uv run pytest tests/chapters/test_entry_auth.py::test_protected_history_window -v
```

2. 合跑原 18 项与新增 1 项，预期 19 项通过。

```bash
uv run pytest tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py -q
```

3. 从 09.3 的 262 项累建到这里，应有 281 项通过。

```bash
uv run pytest -q
```

回读旧笔记[《短期记忆》中的“策略二：滑动窗口”](../../../agent-learning/chapter_memory/02_short_term_memory.md#策略二-滑动窗口)和[固定版本的 _window 与 chat](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/02_short_term_memory.md#L80-L100)（2027-01-01 查阅）。旧例先把本次提问放进 `all_messages` 再切片，还会按 token 预算缩短输入。这里先切已提交历史，再加新问题，所以满窗时有 51 条模型输入。第一轮已从输入中移出，却能在刷新后翻回。若问题特别长，按条数截断仍可能超过模型预算。本实验未做 token 裁剪、摘要或工具消息配对。

### 3.14 让错误恰好暴露在窗口边界 {#window-check}

只在临时副本备份并修改 `my-agent-flow/backend/app/gateway/protected.py` 的 `submit_turn`。每次只改一处，运行 §3.13 第三步的第 2 条命令。每次应只有新增用例失败，旧 18 项仍通过。逐次恢复备份，核对文件摘要与改前相同、19 项重新通过，再做下一次。

1. 将 `seq = rows[-1]["seq"] if rows else 0` 换成 `seq = len(rows)`。第 26 问仍通过，第 27 问得到 `(50, 409)`，期望 `(52, 200)`。
2. 只在 `invoke` 参数中把 `*history` 换成 `*(history[::-1] if len(rows) == 50 else history)`。第 26 问的历史从第 25 个回答开头，输入断言报错，单看条数发现不了。
3. 同一处改为 `*(history[1:] if len(rows) == 50 else history)`。第 26 问缺失最早的用户提问，第一条变成首答。还原后带着 281 项进入 09.5。

### 3.15 在成品工程复验长会话 {#window-products}

选择对应成品的目录，各自预期 1 项通过。两者沿用 §3.9 各自的终态校验，输入窗口和提交依据相同。固定篇分支保持原样。

1. 整合工程在 `AgentFlowBot/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/../config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_protected_history_window -v
```

2. 独立工程在 `my-agent-flow/backend` 运行。

```bash
MYAGENTFLOW_CONFIG_PATH="$PWD/config.offline.yaml" uv run pytest tests/chapters/test_entry_auth.py::test_protected_history_window -v
```


## 4. 启用、迁移与使用边界

**本地学习。** 默认 local 仅供单个可信操作者在环回地址使用。受保护学习服务使用独立的数据库和数据目录，两种模式不同时开放同一份数据。启动前设置 `MYAF_GATEWAY_MODE=protected`，将本次练习生成的高熵签发密钥注入 `MYAF_GATEWAY_KEY`。可用 `secrets.token_urlsafe(32)` 在自己的练习进程生成；密钥不得发给调用者。签发端按照上面测试的 headers 函数设置 sub、workspace、read/write、短期 exp、固定 iss 和 aud，使用 PyJWT 签名，客户端仅在 Authorization Bearer 中携带所得令牌。真实项目选择 `config.offline.yaml`，逐章复建工程使用阶段基线的 stub 配置。设好独立的 `MYAF_DB_PATH`、`MYAF_DATA_DIR` 后，在 backend 用 `uv run uvicorn app.gateway.main:app --host 127.0.0.1` 启动。模式拼错或受保护模式缺密钥会在启动时失败。

**最短使用顺序。** 作者先送 `POST /api/sessions` 和空 JSON 对象，201 的 thread_id 决定资源。再向 `POST /api/chat` 提交 thread_id 和 text，200 的 text 是回答；用同一身份读取 messages 与 artifacts。其他用户或同用户在别的工作区读到 404。尝试把作者凭证换成只读凭证，列表仍能读，追加消息应变为 403。模型返回非文本、纯空白、待执行或解析失败的工具调用时，入口返回 502，不追加用户或助手消息，不执行工具。

**旧库练习。** 停止写入，在临时副本上核对会话 ID、工作区、原始所有者和数据来源。由管理员调用 `assign_legacy({"已核实的会话ID": ("工作区", "用户")})`；保留没有可靠归属的历史行。映射缺行或撞上已有不同归属会回滚整批，同一映射可重放。上线前需要独立备份和迁移审核；本章仅实际验证临时库。匿名分享凭证相当于读授权：只有有效且持有冻结快照的链接可读或导出；过期、吊销和未冻结的历史分享全部拒绝。

| HTTP 边界 | 受保护模式可观察结果 |
| --- | --- |
| 健康检查、会话列表、建会话 | 匿名仅能取得健康状态；列表按工作区与属主过滤再分页；写凭证才能新建 |
| 消息、产物、聊天 | 同一会话归属检查；读产物只读 saver 元数据；聊天只提交通过终态、归属和版本检查的完整问答。提交复核发现归属变化返回 404，归属有效但序号过期返回 409。助手写入异常时两行一起回滚，刷新后续问只带已提交历史 |
| 分享查看和导出 | 两处均调用 public_snapshot，仅持有效快照链接可读 |
| 本地聊天取消、兼容聊天、渠道、审批、设置与 CUA | 均未挂载，返回 404；本地与课程各阶段已有的接口见对应篇章 |
| 分享创建、按线程或凭证撤销 | 受保护 HTTP 未挂载；路径存在但方法未开放时返回 405 |

EvoFlow 的能力还包括组织授权和作用域可见性。本章落实的是单签发者、每凭证一个工作区的私有会话策略。OIDC 登录/发现、密钥轮换、实时撤权、跨组织角色、受保护流式工具聊天和远端服务联调留待后续验证。
