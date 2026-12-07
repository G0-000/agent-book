# 第 10 篇　综合集成与验收

[上一篇](../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)

学习阶段为「接成产品」。以固定的发布时间运行同一个助手，用用户偏好生成带出处的摘要，保存结果并从断点回读。

**本篇从哪里开始：** 打开 [10.1 用户任务全链路](01-%E7%94%A8%E6%88%B7%E4%BB%BB%E5%8A%A1%E5%85%A8%E9%93%BE%E8%B7%AF/README.md)，先读知识和源码，再进入「动手复刻」。按章写完后，用下面的完整实验作对照。

## 篇级最小闭环

### 交付可追溯的定时知识助手

入口先核对权限，然后认领时段，再读文件、检索和撰写。结果与终止事件一起入库。每条用例都要能追到一个具体阶段。

**可选对照，不代替本篇验收。** 写完本篇后，把下面的代码保存到自己的 `/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab10.py`（也可从课程包同名路径复制）。保留同目录的手写 `lab00.py` 和之前各篇脚本，不覆盖它们。工作目录是 01.1 准备好的 `/Users/main/my-agent-flow/backend/`；命令按绝对路径运行你的实验文件，不需要模型密钥。

执行目录：`/tmp/evo-study-00`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run --no-project --python 3.12 python -B "/tmp/evo-study-00/public/my-agent-flow-v2/labs/lab10.py"
```

<<< ../../public/my-agent-flow-v2/labs/lab10.py

看到 `OK 10:` 即通过文件中的断言。依次观察带引用摘要、重复时段、游标回读、无资料和无权限五个场景。

| 用例 | 可以观察的结果 |
|---|---|
| 正常生成 | 第一帧有简洁偏好、文档名和段落引用，第二帧是 `done`。 |
| 同时段重试 | 再调用一次返回空列表，已有结果仍可回读。 |
| 断线回读 | 游标为 1 时只读到第 2 帧。 |
| 资料缺失 | 下一时段收到明确的无证据回执。 |
| 权限不足 | 进入调度之前抛出 `PermissionError`。 |

时段认领与事件写入使用两次独立事务。若在两处之间崩溃，这个小项目会留下已认领、无结果的时段。阅读原仓补偿路径时，从这个失败点出发，查它需要保存哪些状态才能安全地恢复。

## 读 EvoFlow 源码

- **用户任务全链路**。[`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py) → [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:eval/scenarios/cross_module_saga.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/scenarios/cross_module_saga.py)
- **复刻对照与差异台账**。[`docs/contribute/repo-map.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/contribute/repo-map.md) → [`docs/user/getting-started/product-overview.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/user/getting-started/product-overview.md) → [`h:eval/case_spec.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/case_spec.py)
- **发布、回归与运维**。[`RELEASE.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/RELEASE.md) → [`.github/workflows`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/.github/workflows) → [`backend/packaging`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packaging)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `/Users/main/my-agent-flow/backend/`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`/Users/main/my-agent-flow/backend`

```bash
uv --directory "/Users/main/my-agent-flow/backend" run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py tests/chapters/test_demos.py -q
```

这个实验验证教学闭环的五种路径。完整 EvoFlow 产品的真实服务、故障补偿、桌面构建与渠道投递留给原仓实践。

## 章节

| 章节 | 对应知识 |
|---|---|
| [10.1 用户任务全链路](./01-%E7%94%A8%E6%88%B7%E4%BB%BB%E5%8A%A1%E5%85%A8%E9%93%BE%E8%B7%AF/README.md) | [agent_learning · 端到端任务的观测点](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/05_practice_production_agent.md) |
| [10.2 复刻对照与差异台账](./02-%E5%A4%8D%E5%88%BB%E5%AF%B9%E7%85%A7%E4%B8%8E%E5%B7%AE%E5%BC%82%E5%8F%B0%E8%B4%A6/README.md) | [agent_learning · 轨迹验收与差异记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/06_agent_evaluation.md) |
| [10.3 发布、回归与运维](./03-%E5%8F%91%E5%B8%83%E3%80%81%E5%9B%9E%E5%BD%92%E4%B8%8E%E8%BF%90%E7%BB%B4/README.md) | [agent_learning · 版本、产物与回归](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/03_containerization.md) |

## v1 参考

- [13-全量集成与复刻验收](../../my-agent-flow/13-全量集成与复刻验收/README.md)
- 用法：v1 第 13 部分：全量集成与复刻验收。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。
