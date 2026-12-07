# 第 00.3 章　学习契约与验收方法



[00 篇入口](../README.md#篇级最小闭环) · [覆盖矩阵](../../重编排框架与覆盖矩阵.md) · [agent_learning：评估方法](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_20_evaluation/01_evaluation_methods.md)

**知识点**　一个可复查的验收由前置状态、稳定输入、预期行为、实际命令与真实输出组成。只看最后一句回答会漏掉角色、工具次数、错误出口、事件顺序和持久化。组件测试验证局部规则，入口测试验证装配与协议；一个测试只证明它断言的范围。

## 本节目标与前置

- 目标：给整个小脚本加 `__main__` 入口，用正例与反例验证调用顺序、返回和失败分支。
- 前置：00.1 的 `Message` 与 00.2 的 `reply` 已写好。
- 工作目录：`/tmp/evo-study-00/`。
- 变更方式：在 `public/my-agent-flow-v2/labs/lab00.py` **文件末尾追加**入口；不替换 `reply`。

## 源码依据与范围

当前源码的 `backend/tests/test_skills_injection_placement.py::test_latest_human_skips_injection_rows` 用 HumanMessage、注入消息等对象证明“列表末项不一定是触发请求的用户输入”。测试断言的是注入行要排在真实用户消息后，不是 Agent 的最终回复。

这里用三类输入做可重复检查：最近一条 user 后面跟旧 assistant 回复；消息列表为空；列表只有 system。前者检查最近用户优先和完整返回值，后两者检查明确错误。它是单文件单函数的组件验收，不是 Gateway、模型服务、工具循环或生产部署的端到端测试。

## 动手复刻

本节的实作步骤已独立成文：[打开独立实作文章](./动手实现.md)。旧的 `#动手复刻` 锚点保留，旧链接仍可到达本入口。
## 本篇整体前后目录

本篇开始前练习根为空；结束后只有：

```text
/tmp/evo-study-00/
└── public/my-agent-flow-v2/labs/lab00.py
    ├── Message
    ├── reply
    └── __main__ 验收入口
```

没有项目依赖、配置文件、数据库、模型密钥或用户数据。下一步 01.1 才进入 `/Users/main/my-agent-flow/` 的仿写代码路径和配置/模型模块。相关 HTTP 用例不能替代本节的本地脚本验收。

[00 篇入口](../README.md#篇级最小闭环) · [下一篇：01 最小可运行 Agent](../../01-%E6%9C%80%E5%B0%8F%E5%8F%AF%E8%BF%90%E8%A1%8C%20Agent/README.md)

## 本轮重放与文档核查记录（2026-12-07）

- **00 首篇代码复现**：新建隔离根 `/tmp/evo-study-00-rework-20261207/`，从三篇 `动手实现.md` 依次提取首个 Python 代码块，分别新建/追加到 `public/my-agent-flow-v2/labs/lab00.py`；未复制对照答案或既有实验文件。提取阶段三步均报告 `exit=0`，追加行数为 12、8、21。
- **执行命令**（工作目录 `/tmp/evo-study-00-rework-20261207/`）：`python3.12 -B public/my-agent-flow-v2/labs/lab00.py`。真实输出：`OK 00: user -> deterministic reply -> assistant`；退出码 `0`。这只验证确定性教学脚本。
- **相对链接与锚点**：对 v2 内 122 篇 Markdown 的 986 个相对链接进行路径和片段检查，未解析项 `0`。53/53 章有独立实作页、README 旧 `## 动手复刻` 锚点、README→实作链接和实作→README 回链，导航问题 `0`。检查入口是站点已配置的 VitePress 自动章节目录；本轮未修改站点配置，也未执行会写出目录的站点构建。
- **格式检查**：`git -C /Users/main/agent-book diff --check -- my-agent-flow-v2` 退出码 `0`。
- **源码与仿写仓边界**：`/Users/main/EvoFlow` 与 `/Users/main/my-agent-flow` 的 `git status --short` 均为空；未提交、未推送。
- **本轮没有复跑**：my-agent-flow 的 6 个 pytest 和 HTTP 探针属于源码审计报告记录的旧证据，不计入本轮通过；所有后续 50 章测试、七项新增分支行为均未执行。
