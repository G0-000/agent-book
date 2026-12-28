# 第 04 篇　运行状态与持久化

[上一篇](../03-%E5%B7%A5%E5%85%B7%E4%B8%8E%E8%A1%8C%E5%8A%A8/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../05-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E4%B8%8E%E8%B5%84%E4%BA%A7/README.md)

学习阶段为「逐个加功能」。将一轮 answer、done 放进 SQLite，用新对象从指定游标读出剩余事件。

**本篇从哪里开始：** 打开 [04.1 消息与会话持久化](01-%E6%B6%88%E6%81%AF%E4%B8%8E%E4%BC%9A%E8%AF%9D%E6%8C%81%E4%B9%85%E5%8C%96/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

## 先学原理，再写代码

先读[《事务检查点与恢复边界》](../知识进阶/04-事务检查点与恢复边界.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

1. 工作目录：现有仿写项目 `my-agent-flow/backend`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch04_01_readback.py tests/chapters/test_ch02_01_checkpointer.py tests/chapters/test_ch02_02_lifecycle.py tests/chapters/test_ch04_04_shares_api.py tests/chapters/test_checkpoint_read_error.py -q
```

这个实验验证已提交事件的重开与回放。实时写入、取消和图节点恢复由相应的原仓或仿写测试覆盖。

2. 在同一个 `my-agent-flow/backend` 目录运行 HTTP 审批回归。先到的继续请求执行一次，后到者收到冲突，取消的请求只留下用户消息。

```bash
uv run pytest tests/chapters/test_http_approval_continue.py tests/chapters/test_approval_backpressure.py -q
```

## 章节

| 章节 | 对应知识 |
|---|---|
| [04.1 消息与会话持久化](./01-%E6%B6%88%E6%81%AF%E4%B8%8E%E4%BC%9A%E8%AF%9D%E6%8C%81%E4%B9%85%E5%8C%96/README.md) | [agent_learning · 会话读写契约](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/02_api_service.md) |
| [04.2 Checkpoint 与恢复](./02-Checkpoint%20%E4%B8%8E%E6%81%A2%E5%A4%8D/README.md) | [agent_learning · Checkpoint 与继续执行](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_langgraph/05_human_in_the_loop.md) |
| [04.3 运行生命周期与事件](./03-%E8%BF%90%E8%A1%8C%E7%94%9F%E5%91%BD%E5%91%A8%E6%9C%9F%E4%B8%8E%E4%BA%8B%E4%BB%B6/README.md) | [agent_learning · 状态机和事件序号](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/05_observability.md) |
| [04.4 分享、导出与一致性](./04-%E5%88%86%E4%BA%AB%E3%80%81%E5%AF%BC%E5%87%BA%E4%B8%8E%E4%B8%80%E8%87%B4%E6%80%A7/README.md) | [agent_learning · 分享读模型与撤销](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_21_security/04_data_protection.md) |

## v1 参考

- [02-持久化与运行生命周期](../../my-agent-flow/02-持久化与运行生命周期/README.md)
- 用法：v1 第 02 部分：checkpointer、生命周期、CLI、share。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
