# 第 03 篇　工具与行动

[上一篇](../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据) · [下一篇](../04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96/README.md)

学习阶段为「逐个加功能」。给 read_note 加工作区和允许列表，分别记录读取成功、拒绝、文档不可用。

**本篇从哪里开始：** 打开 [03.1 工具协议与注册](01-%E5%B7%A5%E5%85%B7%E5%8D%8F%E8%AE%AE%E4%B8%8E%E6%B3%A8%E5%86%8C/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 给工具加执行边界

模型请求表达意图。执行器根据允许列表和真实路径判断能否读取，并记录决策。正常与失败都走同一个入口。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab03.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab03.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab03.py

看到 `OK 03:` 即通过文件中的断言。新增一份临时 draft.txt，保持允许列表不变。draft 仍应拒绝，audit 顺序保持 allowed、denied、unavailable。

## 读 EvoFlow 源码

- **工具协议与注册**。[`h:tools/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tools.py) → [`h:tools/tool_catalog.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_catalog.py) → [`h:tools/minimal_schema.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/minimal_schema.py)
- **工具分发与中间件**。[`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:persistence/audit_log.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/persistence/audit_log.py) → [`h:tools/tool_result_shaper.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/tool_result_shaper.py)
- **宿主边界与直接执行**。[`h:sandbox/tools.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/sandbox/tools.py) → [`h:sandbox/security.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/sandbox/security.py) → [`h:tools/arg_coerce.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/tools/arg_coerce.py)
- **权限、沙箱与审批**。[`h:sandbox/middleware.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/sandbox/middleware.py) → [`h:agents/tool_approval_service.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/tool_approval_service.py) → [`h:agents/tool_approval_resume.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/tool_approval_resume.py)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch03_02_executor.py tests/chapters/test_ch03_03_host_tools.py tests/chapters/test_ch03_06_mcp_assembly.py tests/chapters/test_ch03_07_policy.py -q
```

这个实验验证临时目录中的只读工具边界。真实 MCP、后台进程、浏览器操作和审批恢复各有原仓入口。

## 章节

| 章节 | 对应知识 |
|---|---|
| [03.1 工具协议与注册](./01-%E5%B7%A5%E5%85%B7%E5%8D%8F%E8%AE%AE%E4%B8%8E%E6%B3%A8%E5%86%8C/README.md) | [agent_learning · 可发现的工具契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_tools/03_custom_tools.md) |
| [03.2 工具分发与中间件](./02-%E5%B7%A5%E5%85%B7%E5%88%86%E5%8F%91%E4%B8%8E%E4%B8%AD%E9%97%B4%E4%BB%B6/README.md) | [agent_learning · 中间件的进入与退出](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langchain/08_production_patterns.md) |
| [03.3 宿主边界与直接执行](./03-%E5%AE%BF%E4%B8%BB%E8%BE%B9%E7%95%8C%E4%B8%8E%E7%9B%B4%E6%8E%A5%E6%89%A7%E8%A1%8C/README.md) | [agent_learning · 工作区和动作权限](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/03_permission_sandbox.md) |
| [03.4 后台任务与输出快照](./04-%E5%90%8E%E5%8F%B0%E4%BB%BB%E5%8A%A1%E4%B8%8E%E8%BE%93%E5%87%BA%E5%BF%AB%E7%85%A7/README.md) | [agent_learning · 后台状态与输出引用](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) |
| [03.5 浏览器与 Computer-Use](./05-%E6%B5%8F%E8%A7%88%E5%99%A8%E4%B8%8E%20Computer-Use/README.md) | [agent_learning · 观察、动作、再观察](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_25_multimodal/05_computer_use_agent.md) |
| [03.6 MCP、插件与 Skills](./06-MCP%E3%80%81%E6%8F%92%E4%BB%B6%E4%B8%8E%20Skills/README.md) | [agent_learning · 工具协议、技能和插件](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_19_protocol/01_mcp_protocol.md) |
| [03.7 权限、沙箱与审批](./07-%E6%9D%83%E9%99%90%E3%80%81%E6%B2%99%E7%AE%B1%E4%B8%8E%E5%AE%A1%E6%89%B9/README.md) | [agent_learning · 审批与恢复](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md) |

## v1 参考

- [03-工具深化与上下文控制](../../my-agent-flow/03-工具深化与上下文控制/README.md)
- 用法：v1 第 03 部分：工具宿主、中间件、后台命令、浏览器桥。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
