# 第 09 篇　产品化与治理

[上一篇](../08-%E8%87%AA%E5%8A%A8%E5%8C%96%E4%B8%8E%E4%B8%BB%E5%8A%A8%20Agent/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../10-%E7%BB%BC%E5%90%88%E9%9B%86%E6%88%90%E4%B8%8E%E9%AA%8C%E6%94%B6/README.md)

学习阶段为「接成产品」。给事件读取加工作区与所有者限制，再把事件编码成可从游标继续的 SSE 帧。

**本篇从哪里开始：** 打开 [09.1 Gateway 与聊天 API](01-Gateway%20%E4%B8%8E%E8%81%8A%E5%A4%A9%20API/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 给结果加权限和流式接口契约

先用身份检查工作区权限，再按所有者与运行读数据。SSE 用 id 表示游标，用 event 表示类型，JSON 编码能正确处理正文换行。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab09.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab09.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab09.py

看到 `OK 09:` 即通过文件中的断言。同一 run_id 用原用户、同工作区另一用户、无工作区权限的身份读取。预期分别得到内容、空列表和权限拒绝。

## 读 EvoFlow 源码

- **Gateway 与聊天 API**。[`create_app`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/app.py#L343) → [`g:router_registry.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/router_registry.py) → [`g:lazy_langgraph.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/lazy_langgraph.py)
- **身份、组织、ACL 与 Workspace**。[`h:authz/principals.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/principals.py) → [`h:authz/acl_store.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/acl_store.py) → [`h:authz/workspace_visibility.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/authz/workspace_visibility.py)
- **JWT／OIDC 与 Guardrails**。[`g:auth.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/auth.py) → [`h:webui/oidc.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/webui/oidc.py) → [`h:guardrails/middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/guardrails/middleware.py)
- **Web／桌面与产品体验**。[`evopanel/src/main.js`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src/main.js) → [`evopanel/src/router.js`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src/router.js) → [`evopanel/src/zcode-rpc`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src/zcode-rpc)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch09_03_channels.py tests/chapters/test_ch11_01_acl.py tests/chapters/test_ch11_02_jwt.py tests/chapters/test_ch11_05_eval.py -q
```

这个实验验证授权顺序、作用域以及 SSE 格式。实际的 HTTP、JWT/OIDC、IM 和桌面连接由相应测试或产品入口验证。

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
