# scripts：仓库级脚本

存放面向整个仓库的工具脚本，例如：

- ARCH-4 检查：扫描 `apps/` 与 `packages/` 中是否 import 了 Agent 框架
- 全部插件的契约测试批量执行
- 全部课程的 `validate` 批量执行
- 发布与打包

## 验收文档检查

在仓库根目录用 Python 3.9+ 运行，无额外依赖。对应验收标准第 2、10 节。

```bash
python3 scripts/acceptance_checklist.py
python3 scripts/acceptance_checklist.py v0.1.0-m3
```

第一条校对计划区间、标准编号、重复项及相关文档的编号引用，打印各阶段累计数量。第二条把该阶段全部到期用例填入报告模板，输出到标准输出，支持复验后缀如 `-r2`。脚本只检查文档和 Tag 格式，不检查 Git Tag 是否已创建，不会运行产品、改写已有报告或授予通过结论。正式验收时先核对 Tag，再把输出保存到新的报告文件。调整验收表格格式或增加门槛时，同步更新解析规则和编号范围。
