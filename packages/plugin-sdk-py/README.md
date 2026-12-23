# packages/plugin-sdk-py：Python 插件 SDK

**职责**
- `@clearbox.node` 装饰器：根据类型注解自动生成端口与配置 Schema
- 插件清单（`plugin.yaml`）的加载与校验
- Worker 端 JSON-RPC 运行时
- 插件契约测试套件（`clearbox plugin test`）与脚手架（`clearbox plugin new`）

**插件契约**：每个插件必须提供节点定义、执行器、转换器、追踪映射、代码生成模板五项（ARCH-2）。清单格式示例见 [vision.md 第 4.2 节](../../docs/product/vision.md#42-插件清单manifest)。

**里程碑**：M1 原生五项契约与测试 · M5 三插件全量契约、安装与脚手架
