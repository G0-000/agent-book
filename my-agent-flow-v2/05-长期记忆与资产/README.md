# 第 05 篇　长期记忆与资产

[上一篇](../04-%E8%BF%90%E8%A1%8C%E7%8A%B6%E6%80%81%E4%B8%8E%E6%8C%81%E4%B9%85%E5%8C%96/README.md) · [学习路线](../README.md#学习路线) · [下一篇](../06-%E7%9F%A5%E8%AF%86%E5%BA%93%E4%B8%8E%E4%BB%A3%E7%A0%81%E7%90%86%E8%A7%A3/README.md)

学习阶段为「逐个加功能」。加入工作区、用户、字段名组成的记忆键，保存偏好值和出处。

**本篇从哪里开始：** 打开 [05.1 长期记忆写入：atom 与 namespace](01-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E5%86%99%E5%85%A5%EF%BC%9Aatom%20%E4%B8%8E%20namespace/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

## 先学原理，再写代码

先读[《记忆的生命周期与知识治理》](../知识进阶/05-记忆的生命周期与知识治理.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

1. 工作目录：现有仿写项目 `my-agent-flow/backend`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch04_01_memory.py tests/chapters/test_ch05_02_injection.py tests/chapters/test_ch05_04_worker.py tests/chapters/test_ch04_03_assets.py tests/chapters/test_ch05_05_artifacts.py tests/chapters/test_snapshot_failure.py -q
```

2. 在同一目录对照 05.1 的读取者隔离与 05.2 的 HTTP 观察，预期 6 项通过。

```bash
uv run pytest tests/chapters/test_snapshot_ownership.py tests/chapters/test_snapshot_in_chat.py -q
```

临时 SQLite 保存可更新的 atom。进程内快照保存最近一次候选摘要。观察模型的系统背景，可以看到更新后的偏好，也可以发现预算裁掉的候选。

3. 在同一目录运行归档、时间与分页实验，预期 14 项通过。观察 2000 条 pin 之后的老行在第一次结算降为 0.4，同一时刻重跑保持 0.4。从 05.1 的三个分数，走到 05.2 的可见性，再到 05.3 的幂等结算。

```bash
uv run pytest tests/chapters/test_memory_archive.py tests/chapters/test_memory_decay.py tests/chapters/test_decay_pagination.py -q
```

## 章节

| 章节 | 对应知识 |
|---|---|
| [05.1 长期记忆写入：atom 与 namespace](./01-%E9%95%BF%E6%9C%9F%E8%AE%B0%E5%BF%86%E5%86%99%E5%85%A5%EF%BC%9Aatom%20%E4%B8%8E%20namespace/README.md) | [agent_learning · 长期条目与命名空间](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md) |
| [05.2 召回、快照与注入](./02-%E5%8F%AC%E5%9B%9E%E3%80%81%E5%BF%AB%E7%85%A7%E4%B8%8E%E6%B3%A8%E5%85%A5/README.md) | [agent_learning · 召回快照与注入](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/05_practice_memory_agent.md) |
| [05.3 巩固、冲突与治理](./03-%E5%B7%A9%E5%9B%BA%E3%80%81%E5%86%B2%E7%AA%81%E4%B8%8E%E6%B2%BB%E7%90%86/README.md) | [agent_learning · 巩固和事实冲突](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_memory/03_long_term_memory.md) |
| [05.4 异步抽取与更新队列](./04-%E5%BC%82%E6%AD%A5%E6%8A%BD%E5%8F%96%E4%B8%8E%E6%9B%B4%E6%96%B0%E9%98%9F%E5%88%97/README.md) | [agent_learning · 异步队列和重试](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/08_task_queue_cost.md) |
| [05.5 产物、事项与反思](./05-%E4%BA%A7%E7%89%A9%E3%80%81%E4%BA%8B%E9%A1%B9%E4%B8%8E%E5%8F%8D%E6%80%9D/README.md) | [agent_learning · 产物、待办和反思记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_planning/04_reflection.md) |

## v1 参考

- [04-记忆与长期资产](../../my-agent-flow/04-记忆与长期资产/README.md)
- 用法：v1 第 04 部分：短期/长期记忆、巩固、资产/事项。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
