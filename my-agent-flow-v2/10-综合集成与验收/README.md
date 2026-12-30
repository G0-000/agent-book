# 第 10 篇　综合集成与验收

[上一篇](../09-%E4%BA%A7%E5%93%81%E5%8C%96%E4%B8%8E%E6%B2%BB%E7%90%86/README.md) · [学习路线](../README.md#学习路线)

## 本篇对应的代码

[分支 篇10-综合集成与验收](https://github.com/G0-000/AgentFlowBot/tree/%E7%AF%8710-%E7%BB%BC%E5%90%88%E9%9B%86%E6%88%90%E4%B8%8E%E9%AA%8C%E6%94%B6) 保存 10.1–10.14 全部 14 章完成后的累计代码。[固定正文](https://github.com/G0-000/agent-book/tree/b288eb2c05de61b8f05e8b69d647acf33194da90/my-agent-flow-v2/10-%E7%BB%BC%E5%90%88%E9%9B%86%E6%88%90%E4%B8%8E%E9%AA%8C%E6%94%B6) · [固定代码 18f09262](https://github.com/G0-000/AgentFlowBot/tree/18f0926206bd68cfdd0a18a5291540b8f14bf8c8) · [各篇版本总表](../按篇检出代码.md)。

1. 在 AgentFlowBot 仓库切到本篇。

```sh
git switch 篇10-综合集成与验收
```

2. 进入该分支的 `backend` 目录，运行全部离线回归。本次 816 项通过。

```sh
uv run --locked pytest -q
```

正文从空目录手写时沿用 `my-agent-flow/backend` 作为目录名。使用篇分支时，后文所有该目录下的命令都在 `AgentFlowBot/backend` 执行。两个包在同一 Python 环境中，累计数包含前六篇及跨篇检索工作流。

**当前正文与固定版**　上面的 816 项对应固定篇分支。当前 [10.4](./04-SQLite备份与恢复/README.md#message-cut) 在固定版 18 项之外增加了同标题备份的末条回复测试。当前 [10.6](./06-持久向量与失败写入/README.md#first-batch) 在固定版 16 项之外增加了首次取数前的维度登记测试。当前 [10.10](./10-每个用户请求的工具批次/04-验证写入与恢复.md#legacy-budget) 在固定版 49 项之外增加了 24 项旧检查点对照。使用固定分支时请配套阅读固定正文。

学习阶段为「接成产品」。先从本地图、HTTP 和渠道恢复入口查实际交付，再按同一份会话或业务登记验证备份、事务、批次额度及崩溃重放。

**本篇从哪里开始：** 打开 [10.1 用户任务全链路](01-%E7%94%A8%E6%88%B7%E4%BB%BB%E5%8A%A1%E5%85%A8%E9%93%BE%E8%B7%AF/README.md)，先读知识和源码，再按章内顺序完成实现步骤并运行对应测试。

## 先学原理，再写代码

先读[《从教学闭环走向可维护系统》](../知识进阶/10-从教学闭环走向可维护系统.md)，建立本篇输入输出、调用链、设计取舍与故障定位方法；再按下方章节累积实现。专题中的进阶方案会明确标出，不能将其当作已实现能力。

## 运行与验收

以下为篇末分组练习。逐章累建时，请查[本篇各章的定向全集、卡片选例与累计回归](../00-总览/过程记录/逐章验证入口.md#stage-10-1)。

1. 工作目录：现有仿写项目 `my-agent-flow/backend`。运行本篇后端测试（使用替身与测试数据）：

执行目录：`my-agent-flow/backend`

```bash
uv run pytest tests/chapters/test_ch01_02_r0_e2e.py tests/chapters/test_ch13_01_e2e.py tests/chapters/test_demos.py tests/chapters/test_release_artifact.py tests/chapters/test_run_cohort.py tests/chapters/test_summary_fact_delivery.py -q
```

这组用例核对 HTTP 聊天、图的本地集成、六个离线演示、三种摘要出口下主模型实收的旧事实与本地候选制品的摘要，以及从受理清单到真实本地归档的完成率。后续章节另验事务回滚、进程中断和本地补发；真实渠道、桌面安装与线上发布仍需联调。

2. 在同一个 `my-agent-flow/backend` 目录验收临时 WAL 会话库的快照与新路径恢复。按当前正文预期 19 项通过，固定版为 18 项。

```bash
uv run pytest tests/chapters/test_session_wal_copy.py tests/chapters/test_session_snapshot.py -q
```

3. 在同一目录运行固定预约任务与片段契约的定向测试。

```bash
uv run pytest tests/chapters/test_ch11_05_eval.py tests/chapters/test_reservation_eval.py -q
```

4. 在第二工程的 backend 核对首次登记、float32 BLOB、失败批次、重开和坏行。当前正文预计 17 项，固定版为 16 项。

```bash
uv run pytest tests/chapters/test_persistent_vector_contract.py -q
```

5. 在第二工程验证独立数据集的全部读写和旧库切换，共 19 项。

```bash
uv run pytest tests/chapters/test_vector_dataset_identity.py -q
```

6. 在第二工程核对保存点与独立连接可见性。

```bash
uv run pytest tests/chapters/test_owned_transactions.py -q
```

7. 验证同 ID 重建、旧写者与迁移归档。

```bash
uv run pytest tests/chapters/test_knowledge_lifecycle.py -q
```

8. 在第二工程 backend 验证同线程新问题、同批多项、审批恢复和旧检查点估算。按当前正文预期 73 项通过。

```bash
uv run pytest tests/chapters/test_tool_turn_budget.py tests/chapters/test_tool_turn_continuation.py -q
```

9. 在第二工程 backend 逐项核对本地登记与跨进程重放。

```bash
uv run pytest tests/chapters/test_business_registration.py -q -s
```

10. 在 backend 从受保护入口验证模拟登记与跨进程恢复，预期 19 项。

```bash
uv run pytest tests/chapters/test_registration_entry.py -q
```

11. 在 backend 验证两个独立服务间的回执查询与封存代号。

```bash
uv run pytest tests/chapters/test_receiver_reconciliation.py -q
```

12. 在 backend 验证显式封存、证据丢失和两种提交次序。

```bash
uv run pytest tests/chapters/test_intent_sealing.py -q
```

## 章节

| 章节 | 对应知识 |
|---|---|
| [10.1 用户任务全链路](./01-%E7%94%A8%E6%88%B7%E4%BB%BB%E5%8A%A1%E5%85%A8%E9%93%BE%E8%B7%AF/README.md) | [agent_learning · 端到端任务的观测点](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/05_practice_production_agent.md) |
| [10.2 复刻对照与差异台账](./02-%E5%A4%8D%E5%88%BB%E5%AF%B9%E7%85%A7%E4%B8%8E%E5%B7%AE%E5%BC%82%E5%8F%B0%E8%B4%A6/README.md) | [agent_learning · 轨迹验收与差异记录](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/06_agent_evaluation.md) |
| [10.3 发布、回归与运维](./03-%E5%8F%91%E5%B8%83%E3%80%81%E5%9B%9E%E5%BD%92%E4%B8%8E%E8%BF%90%E7%BB%B4/README.md) | [agent_learning · 版本、产物与回归](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/03_containerization.md) |
| [10.4 SQLite 备份与恢复](./04-SQLite备份与恢复/README.md) | 活动 WAL、快照切点、失败中止、同标题两份包的新进程末条消息核对 |
| [10.5 离线逐题回归](./05-离线逐题回归/README.md) | 固定题集、逐题对照和进程门槛 |
| [10.6 持久向量与失败写入](./06-持久向量与失败写入/README.md) | 浮点舍入、首批取数前的维度登记、行事务回滚与遗留数据诊断 |
| [10.7 数据集身份与旧库迁移](./07-数据集身份与旧库迁移/README.md) | 可逆的逻辑身份、目录归属、原子归档、失败恢复 |
| [10.8 共享连接与嵌套事务](08-共享连接与嵌套事务/README.md#implementation) | 根提交、内层保存点、取消、实例复用与进程中断 |
| [10.9 知识库删除与活动索引](09-知识库删除与活动索引/README.md#implementation) | 目录所有权、活动向量、归档及迟到写入 |
| [10.10 每个用户请求的工具批次](10-每个用户请求的工具批次/README.md#implementation) | 单次请求额度、批内恢复、旧批数估算与回执配对 |
| [10.11 业务幂等与崩溃重放](11-业务幂等与崩溃重放/README.md#implementation) | 同库登记、恢复时回放原回执 |
| [10.12 受信请求与持久恢复](12-受信请求与持久恢复/README.md#implementation) | 请求归属、稳定身份、进程互斥和回执交接 |
| [10.13 接收方查询与未知结果对账](13-接收方查询与未知结果对账/README.md#implementation) | 两库边界、封存尝试、查询与补记 |
| [10.14 未发出意图的受控封存](14-未发出意图的受控封存/README.md#implementation) | 所属请求、显式封存、迟到旧代与两端重启 |

## v1 参考

- [13-全量集成与复刻验收](../../my-agent-flow/13-全量集成与复刻验收/README.md)
- 用法：v1 第 13 部分：全量集成与复刻验收。
- 注意：v1 是实现手册，v2 只借它的源码核对与文件地图；不要把 v1 的章节编号当成 v2 的学习顺序。

## 逐章学习卡

- [10.1　用户任务全链路](01-%E7%94%A8%E6%88%B7%E4%BB%BB%E5%8A%A1%E5%85%A8%E9%93%BE%E8%B7%AF/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.1.md)
- [10.2　复刻对照与差异台账](02-%E5%A4%8D%E5%88%BB%E5%AF%B9%E7%85%A7%E4%B8%8E%E5%B7%AE%E5%BC%82%E5%8F%B0%E8%B4%A6/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.2.md)
- [10.3　发布、回归与运维](03-%E5%8F%91%E5%B8%83%E3%80%81%E5%9B%9E%E5%BD%92%E4%B8%8E%E8%BF%90%E7%BB%B4/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.3.md)
- [10.4　SQLite备份与恢复](04-SQLite%E5%A4%87%E4%BB%BD%E4%B8%8E%E6%81%A2%E5%A4%8D/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.4.md)
- [10.5　离线逐题回归](05-%E7%A6%BB%E7%BA%BF%E9%80%90%E9%A2%98%E5%9B%9E%E5%BD%92/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.5.md)
- [10.6　持久向量与失败写入](06-%E6%8C%81%E4%B9%85%E5%90%91%E9%87%8F%E4%B8%8E%E5%A4%B1%E8%B4%A5%E5%86%99%E5%85%A5/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.6.md)
- [10.7　数据集身份与旧库迁移](07-%E6%95%B0%E6%8D%AE%E9%9B%86%E8%BA%AB%E4%BB%BD%E4%B8%8E%E6%97%A7%E5%BA%93%E8%BF%81%E7%A7%BB/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.7.md)
- [10.8　共享连接与嵌套事务](08-%E5%85%B1%E4%BA%AB%E8%BF%9E%E6%8E%A5%E4%B8%8E%E5%B5%8C%E5%A5%97%E4%BA%8B%E5%8A%A1/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.8.md)
- [10.9　知识库删除与活动索引](09-%E7%9F%A5%E8%AF%86%E5%BA%93%E5%88%A0%E9%99%A4%E4%B8%8E%E6%B4%BB%E5%8A%A8%E7%B4%A2%E5%BC%95/%E5%AD%A6%E4%B9%A0%E5%8D%A1-10.9.md)
- [10.10　每个用户请求的工具批次](10-每个用户请求的工具批次/学习卡-10.10.md)
- [10.11　业务幂等与崩溃重放](11-业务幂等与崩溃重放/学习卡-10.11.md)
- [10.12　受信请求与持久恢复](12-受信请求与持久恢复/学习卡-10.12.md)
- [10.13　接收方查询与未知结果对账](13-接收方查询与未知结果对账/学习卡-10.13.md)
- [10.14　未发出意图的受控封存](14-未发出意图的受控封存/学习卡-10.14.md)
