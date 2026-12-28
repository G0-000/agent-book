# 第 03 篇　工具与行动

[上一篇](../02-%E4%B8%8A%E4%B8%8B%E6%96%87%E4%B8%8E%E7%9F%AD%E6%9C%9F%E8%AE%B0%E5%BF%86/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96/README.md)

学习阶段为「逐个加功能」。先让 echo 的错误参数在写入前停止，再将同一校验接入中间件与 MCP 工具，最后区分参数合法和策略允许。

**本篇从哪里开始：** 打开 [03.1 工具协议与注册](01-%E5%B7%A5%E5%85%B7%E5%8D%8F%E8%AE%AE%E4%B8%8E%E6%B3%A8%E5%86%8C/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

## 先学原理，再写代码

先读[《工具契约与异步执行》](../知识进阶/03-工具契约与异步执行.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

1. 工作目录：现有仿写项目 `my-agent-flow/backend`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch03_01_arguments.py tests/chapters/test_ch03_02_argument_boundary.py tests/chapters/test_ch03_03_host_tools.py tests/chapters/test_ch03_06_mcp_assembly.py tests/chapters/test_ch03_06_schema_batch.py tests/chapters/test_ch03_07_policy.py tests/chapters/test_ch03_08_discovery.py tests/chapters/test_plugin_entry.py -q
```

分别核对输入错误时函数调用次数、图回灌的 ID、MCP 假客户端的调用记录以及临时工作区的文件行为。03.7 先核对原动作快照，再沿 [04.1 聊天接线](../04-运行状态与持久化/01-消息与会话持久化/README.md) 和 [04.3 取消与并发](../04-运行状态与持久化/03-运行生命周期与事件/README.md) 验证同一工具批次继续执行。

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
| [03.8 工具搜索与按轮绑定](./08-工具搜索与按轮绑定/README.md) | 运行级发现、下一次绑定、批内猜名和审批 |

## v1 参考

- [03-工具深化与上下文控制](../../my-agent-flow/03-工具深化与上下文控制/README.md)
- 用法：v1 第 03 部分：工具宿主、中间件、后台命令、浏览器桥。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
