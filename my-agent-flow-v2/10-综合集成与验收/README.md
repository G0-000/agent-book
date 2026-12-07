# 第 10 篇　综合集成与验收

[上一篇](../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md) · [学习路线](../README.md#学习路线) · [源码索引](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)

学习阶段为「接成产品」。以固定的发布时间运行同一个助手，用用户偏好生成带出处的摘要，保存结果并从断点回读。

**本篇从哪里开始：** 打开 [10.1 用户任务全链路](01-%E7%94%A8%E6%88%B7%E4%BB%BB%E5%8A%A1%E5%85%A8%E9%93%BE%E8%B7%AF/README.md)，先读知识和源码，再进入「动手复刻」。按各章知识顺序完成正文中的实作步骤，并运行对应测试。

## 读 EvoFlow 源码

- **用户任务全链路**。[`g:routers/langgraph_proxy.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/app/gateway/routers/langgraph_proxy.py) → [`make_lead_agent`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/agents/lead_agent/agent.py#L1021) → [`h:eval/scenarios/cross_module_saga.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/scenarios/cross_module_saga.py)
- **复刻对照与差异台账**。[`docs/contribute/repo-map.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/contribute/repo-map.md) → [`docs/user/getting-started/product-overview.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/docs/user/getting-started/product-overview.md) → [`h:eval/case_spec.py`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packages/harness/evoflow/eval/case_spec.py)
- **发布、回归与运维**。[`RELEASE.md`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/RELEASE.md) → [`.github/workflows`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/.github/workflows) → [EvoFlow 实现说明](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/backend/packaging)

按入口、数据结构、执行和回执的顺序记录关键符号。逐章的仿写文件和测试可以从[对照表](../EvoFlow-源码与功能索引.md#按章对照源码与仿写证据)打开。

## 运行与验收

1. 工作目录：现有仿写项目 `my-agent-flow/backend`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`my-agent-flow/backend`

```bash
uv --directory "my-agent-flow/backend" run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py tests/chapters/test_demos.py -q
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
