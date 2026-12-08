# 第 09.7 章　Web／桌面与产品体验



[章节目录](../README.md#章节) · [agent_learning · 客户端壳、路由和后端](https://github.com/Haozhe-Xing/agent_learning/blob/97fdec8cdfea84cdb5e57406e5f0dbffbeb9a82b/src/zh/chapter_22_deployment/01_deployment_architecture.md)

**知识点**　桌面壳、Web 路由和 Gateway 入口分工不同。追展示和执行时，要把客户端动作对应到后端请求和事件更新。

**动手观察**　找正文中 EvoPanel 聊天页入口，追到一次启动或恢复请求，并标出界面是从哪个运行状态或事件更新。

[本篇导航](../README.md) · [EvoFlow 功能索引](../../EvoFlow-%E6%BA%90%E7%A0%81%E4%B8%8E%E5%8A%9F%E8%83%BD%E7%B4%A2%E5%BC%95.md)

## 1. 功能与知识点

从 Web 界面追到后端接口，再解释桌面端多出的能力边界。

- 界面状态由前端维护，RPC 约束调用参数和返回。
- Tauri capability 限制窗口可调用的宿主能力，平台打包和语音 sidecar 属于发行边界。

## 2. 最小调用链

从 EvoPanel main.js 和 router.js 定位页面入口，经 zcode-rpc 看调用，再从 Tauri lib.rs 和 capabilities/default.json 找宿主命令与权限声明。

**EvoFlow 阅读顺序**

1. [`evopanel/src/main.js`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src/main.js)
2. [`evopanel/src/router.js`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src/router.js)
3. [`evopanel/src/zcode-rpc`](https://github.com/EvovexAI/EvoFlow/tree/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src/zcode-rpc)
4. [`evopanel/src-tauri/src/lib.rs`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src-tauri/src/lib.rs)
5. [`evopanel/src-tauri/capabilities/default.json`](https://github.com/EvovexAI/EvoFlow/blob/ad05f276b3f6682366c944776e609924ff4ac47c/evopanel/src-tauri/capabilities/default.json)

### 本章实现：07-Web／桌面与产品体验 {#implementation}

在 `my-agent-flow/backend/packages/harness/myagentflow/webui/rpc.py` 创建或修改 `call`，按紧接着的代码块完成实现；运行本章“4. 测试”中的离线断言，确认注册的方法能按请求 id 返回结果，未知方法返回错误码而不是成功。


my-agent-flow/backend/packages/harness/myagentflow/webui/rpc.py

```python
    def call(self, req: dict[str, Any]) -> dict[str, Any]:
        rid = req.get("id")
        name = req.get("method", "")
        fn = self._methods.get(name)
        if fn is None:
            return {"id": rid, "error": {"code": -32601, "message": f"方法不存在：{name}"}}
        try:
            return {"id": rid, "result": fn(**(req.get("params") or {}))}
        except TypeError as exc:
            return {"id": rid, "error": {"code": -32602, "message": str(exc)}}
        except Exception as exc:
            return {"id": rid, "error": {"code": -32603, "message": str(exc)}}
```

## 3. 仿写与练习

读仿写的静态页面、settings 路由和 Rpc，取一项设置跟踪保存在何处。沿原仓看聊天、设置、任务、知识、资源管理和桌面权限入口。

仿写代码对照见 [`g:main.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/main.py)、[`my-agent-flow/backend/app/webui/static/index.html`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/webui/static/index.html)、[`h:webui/rpc.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/packages/harness/myagentflow/webui/rpc.py)、[`g:routers/settings.py`](https://github.com/G0-000/my-agent-flow/blob/ed842e6692b63266cee435da6fb16dc6ff1b2119/backend/app/gateway/routers/settings.py)。

## 4. 测试

执行目录：`my-agent-flow/backend`（以下命令均从此目录运行）

```bash
uv run python - <<'PYTHON'
from myagentflow.webui.rpc import Rpc

rpc = Rpc()

@rpc.method("read_setting")
def read_setting(key):
    return {"key": key}

assert rpc.call({"id": 1, "method": "read_setting", "params": {"key": "theme"}}) == {
    "id": 1, "result": {"key": "theme"},
}
assert rpc.call({"id": 2, "method": "unknown"})["error"]["code"] == -32601
assert rpc.call({"id": 3, "method": "read_setting"})["error"]["code"] == -32602
PYTHON
```

这里验证 RPC 结果、未知方法和缺参数。Web 与桌面的入口验收另检查设置刷新、权限拒绝、语音和打包启动。

## 5. 完整化

仿写仓有静态页面、设置路由与 Rpc 组件，主 Gateway create_app 尚未挂载静态页和设置路由。这里没有桌面集成用例，Tauri、语音 sidecar 与桌面发行需按原仓验证。

## 6. 验收记录

记录输入、运行入口、预期输出、实测结果和失败位置。涉及真实服务时另记版本、身份和依赖。
