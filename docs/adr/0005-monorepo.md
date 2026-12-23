# 使用 Monorepo

状态：已接受

前端、后端、Agent IR Schema、插件 SDK、官方插件和课程放在同一个仓库。MVP 阶段 IR Schema、规范类型和插件契约变化频繁，一个 PR 就能同时修改 Schema、三个官方插件和受影响的课程，并在同一次 CI 中跑通契约测试。社区第三方插件不受此约束，可以放在独立仓库，通过 Git 或 pip 安装。
