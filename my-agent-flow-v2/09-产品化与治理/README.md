# 第 09 篇　产品化与治理

[上一篇](../08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../10-%E7%BB%BC%E5%90%88%E9%9B%86%E6%88%90%E4%B8%8E%E9%AA%8C%E6%94%B6/README.md)

## 本篇对应的代码

[分支 篇09-产品化与治理](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8709-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86) 保存 09.1–09.7 全部 7 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86) · [固定代码 4d840d29](https://github.com/G0-000/AgentFlowBot/tree/4d840d292a2eae7136e2a103519c2c820b0aa9ac) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇09-产品化与治理
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。本次 602 项通过。

```sh
uv run --locked pytest -q
```

**当前正文与固定版**　以上 602 项属于固定篇分支。按它学习时请配套使用固定正文。当前 [09.3 发送回包](03-渠道适配器与消息总线/README.md#send-receipt) 另有 30 项测试。按第二工程基线手写至 09.3，定向 47 项、累计 262 项，含[工具对照](03-渠道适配器与消息总线/README.md#tool-lab)新增的 2 项，已包含 07.4 新增的 3 项、07.7 新增的 4 项、08.2 新增的 13 项与 [09.2 交接确认](02-兼容协议、语音与代理/02-归档待办与工作线程.md#write-check)新增的 8 项。完整整合工程可在 `AgentFlowBot/backend` 运行 `uv run python -m tests.examples.09_3`。手写时直接复制[交互示例](03-渠道适配器与消息总线/README.md#receipt-lab)，无需另建示例文件。

**09.3 成品工程**　整合工程和独立工程已同步工具对照测试。按[各自的运行入口](03-渠道适配器与消息总线/README.md#product-tools)复验 2 项，对照登记名单和实际调用次数。固定篇分支不含该文件。

**09.4 旧序号冲突**　读完[生成与提交的边界](04-身份、组织、ACL%20与%20Workspace/README.md#stale-turn)，在[同一会话中并发提问](04-身份、组织、ACL%20与%20Workspace/README.md#stale-http)。抢先轮应为 200，旧轮为 409。用独立连接复查问答，刷新后续问。此时定向 15 项、累计 277 项。[成品工程命令](04-身份、组织、ACL%20与%20Workspace/README.md#stale-products)可分别复验。

**09.4 整轮回滚**　沿[事务边界](04-身份、组织、ACL%20与%20Workspace/README.md#rollback-principle)追到[助手行写入失败](04-身份、组织、ACL%20与%20Workspace/README.md#rollback-lab)。确认问题和回答都没留下，原时间未变，刷新后能继续问答。此时定向 16 项、累计 278 项。[成品回滚复验](04-身份、组织、ACL%20与%20Workspace/README.md#rollback-products)

**09.4 提交时复核归属**　先读[两道检查](04-身份、组织、ACL%20与%20Workspace/README.md#owner-principle)，再做[生成期间改变归属](04-身份、组织、ACL%20与%20Workspace/README.md#owner-lab)的实验。比较旧凭证收到的两次 404，核对新归属看到的历史和续问。此时定向 18 项、累计 280 项。[成品归属复验](04-身份、组织、ACL%20与%20Workspace/README.md#owner-products)

**09.4 长会话**　对照[模型窗口与消息游标](04-身份、组织、ACL%20与%20Workspace/README.md#window-principle)，再[问到第 27 次](04-身份、组织、ACL%20与%20Workspace/README.md#window-lab)。检查模型收到 3–52 对应的历史和本次提问，提交使用 52，独立读库看到 53、54。章末定向 19 项、累计 281 项。[成品长会话复验](04-身份、组织、ACL%20与%20Workspace/README.md#window-products)

从空目录手写时，在 `my-agent-flow/backend` 运行当前正文命令。使用篇分支时，在 `AgentFlowBot/backend` 运行固定正文的命令。分支里的两个包共用 Python 环境，累计数包含前六篇及跨篇检索工作流。

学习阶段为「接成产品」。给事件读取加工作区与所有者限制，再把事件编码成可从游标继续的 SSE 帧。

**本篇从哪里开始：** 打开 [09.1 Gateway 与聊天 API](01-Gateway%20%E4%B8%8E%E8%81%8A%E5%A4%A9%20API/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。09.1 在开始下一轮前补交旧回答，09.2 用实际工具回执核对恢复只写一次。再[分开验收兼容路由和应用工厂](02-兼容协议、语音与代理/README.md#compat-tests)，核对单独路由回显、工厂拒绝请求、工作线程启停和未完成回复。按[章末命令](02-兼容协议、语音与代理/README.md#acceptance)运行定向 26 项、累计 215 项。

## 先学原理，再写代码

先读[《接口权限与可观测评估》](../知识进阶/09-接口权限与可观测评估.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

按当前正文手写到 09.7，累计 415 项。以下篇末分组练习选中 191 项。逐章累建时，请查[本篇各章的定向全集、卡片选例与累计回归](../00-总览/过程记录/逐章验证入口.md#stage-09-1)。

1. 在按当前正文手写的 `my-agent-flow/backend` 运行篇末分组测试。使用本地替身与测试数据。

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch09_03_channels.py tests/chapters/test_channel_receipt_window.py tests/chapters/test_channel_send_receipt.py tests/chapters/test_ch11_01_acl.py tests/chapters/test_entry_auth.py tests/chapters/test_ch11_02_jwt.py tests/chapters/test_guardrail_graph.py tests/chapters/test_async_guardrail.py tests/chapters/test_guardrail_budget.py tests/chapters/test_ch11_05_eval.py tests/chapters/test_trace_integrity.py tests/chapters/test_rpc_dispatch_errors.py tests/chapters/test_rpc_boundary.py -q
```

09.3 先分清[模型回显与工具执行](03-渠道适配器与消息总线/README.md#reply-path)，再读发送判定，写完渠道实现、集成测试和[完整的基础测试](03-渠道适配器与消息总线/README.md#channel-tests)，再单跑基础文件的 8 项。接着跟踪初发和补发收到空回包时的落件数、原文和确认，再在本地回读全库确认数，观察 B 的投递何时会挤出 A 的旧回执。最后新建并追加两项工具对照，核对请求号、函数返回、最终归档与发送，做完反例还原图。本地 SSE 和受保护文本聊天分别验收。后者通过真实 HTTP 工厂检查主体、工作区、归属和快照。用 [09.4 五组模型返回](04-身份、组织、ACL%20与%20Workspace/README.md#final-answer) 核对合法原文保真、错误问答拒写和下一轮输入。在 [09.5 异步策略实验](./05-JWT／OIDC%20与%20Guardrails/02-等待异步策略与取消.md) 中，等策略进入等待点再取消，核对工具零次。还原混合批后，先跑两文件 33 项和[第二步累计回归](./05-JWT／OIDC%20与%20Guardrails/02-等待异步策略与取消.md#async-regression) 315 项。继续[策略等待预算](./05-JWT／OIDC%20与%20Guardrails/03-给策略判断设置等待预算.md)，确认过期许可无法写入，慢审批和慢工具仍可完成。还原后再做[四文件定向与章末累计](./05-JWT／OIDC%20与%20Guardrails/README.md#acceptance)。09.6 用受控时钟核对阶段毫秒数，以同一 run_id 回读固定模型、工具及归档的状态；按用例分别验收质量。09.7 的两种 RPC 入口另用调用计数验收单请求、通知及错误响应。外部 OIDC、IM 服务和桌面连接仍须独立联调。

## 章节

| 章节 | 对应知识 |
|---|---|
| [09.1 Gateway 与聊天 API](./01-Gateway%20%E4%B8%8E%E8%81%8A%E5%A4%A9%20API/README.md) | [agent_learning · Gateway 组装与契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md) |
| [09.2 兼容协议、语音与代理](./02-%E5%85%BC%E5%AE%B9%E5%8D%8F%E8%AE%AE%E3%80%81%E8%AF%AD%E9%9F%B3%E4%B8%8E%E4%BB%A3%E7%90%86/README.md) | [agent_learning · 协议适配与语音管道](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_25_multimodal/03_voice_interaction.md) |
| [09.3 渠道适配器与消息总线](./03-%E6%B8%A0%E9%81%93%E9%80%82%E9%85%8D%E5%99%A8%E4%B8%8E%E6%B6%88%E6%81%AF%E6%80%BB%E7%BA%BF/README.md) | [agent_learning · 渠道适配和消息总线](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/04_message_passing.md) |
| [09.4 身份、组织、ACL 与 Workspace](./04-%E8%BA%AB%E4%BB%BD%E3%80%81%E7%BB%84%E7%BB%87%E3%80%81ACL%20%E4%B8%8E%20Workspace/README.md) | [agent_learning · 身份与资源作用域](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md) |
| [09.5 JWT／OIDC 与 Guardrails](./05-JWT%EF%BC%8FOIDC%20%E4%B8%8E%20Guardrails/README.md) | [agent_learning · 鉴权与运行时约束](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/07_guardrails_runtime.md) |
| [09.6 Trace、Eval 与成本](./06-Trace%E3%80%81Eval%20%E4%B8%8E%E6%88%90%E6%9C%AC/README.md) | [agent_learning · 链路追踪、评估与成本](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md) |
| [09.7 Web／桌面与产品体验](./07-Web%EF%BC%8F%E6%A1%8C%E9%9D%A2%E4%B8%8E%E4%BA%A7%E5%93%81%E4%BD%93%E9%AA%8C/README.md) | [agent_learning · 客户端壳、路由和后端](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md) |

## v1 参考

- [10-HTTP网关与渠道](../../my-agent-flow/10-HTTP网关与渠道/README.md)
- 用法：v1 第 09/10/11/12 部分：外部生态、网关、身份、Web/桌面。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。

## 逐章学习卡

- [09.1　Gateway 与聊天 API](01-Gateway%20%E4%B8%8E%E8%81%8A%E5%A4%A9%20API/%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.1.md)
- [09.2　兼容协议、语音与代理](02-%E5%85%BC%E5%AE%B9%E5%8D%8F%E8%AE%AE%E3%80%81%E8%AF%AD%E9%9F%B3%E4%B8%8E%E4%BB%A3%E7%90%86/%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.2.md)
- [09.3　渠道适配器与消息总线](03-%E6%B8%A0%E9%81%93%E9%80%82%E9%85%8D%E5%99%A8%E4%B8%8E%E6%B6%88%E6%81%AF%E6%80%BB%E7%BA%BF/%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.3.md)
- [09.4　身份、组织、ACL 与 Workspace](04-%E8%BA%AB%E4%BB%BD%E3%80%81%E7%BB%84%E7%BB%87%E3%80%81ACL%20%E4%B8%8E%20Workspace/%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.4.md)
- [09.5　JWT／OIDC 与 Guardrails](05-JWT%EF%BC%8FOIDC%20%E4%B8%8E%20Guardrails/%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.5.md)
- [09.6　Trace、Eval 与成本](06-Trace%E3%80%81Eval%20%E4%B8%8E%E6%88%90%E6%9C%AC/%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.6.md)
- [09.7　Web／桌面与产品体验](07-Web%EF%BC%8F%E6%A1%8C%E9%9D%A2%E4%B8%8E%E4%BA%A7%E5%93%81%E4%BD%93%E9%AA%8C/%E5%AD%A6%E4%B9%A0%E5%8D%A1-09.7.md)
