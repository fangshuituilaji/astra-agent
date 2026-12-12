## 注意事项
- 每次改动完成后，都必须创建一个对应的 Git commit，内容是中文，以便后续追踪和回滚。
- 每次改动后，都必须编写或更新相关测试，并在交付给用户前，确保所有测试和验证全部通过。测试范围与验收标准遵循 `docs/testing.md`（按改动所属功能域开展聚焦测试，前端与端到端交互需通过内置浏览器+浏览器操作skill验证，发版或跨模块大改执行全量回归）。
- 每次涉及运行代码、静态资源或打包配置的改动完成并通过验证后，都必须同步重新打包更新桌面版软件与 Windows 安装包（执行 `.venv\Scripts\python.exe tools\build_installer.py` 更新 `dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe`），校验产物资源一致并实测安装/启动验证（纯文档改动可不重打）。
- 维护 `docs/` 下的四份核心文档：`product-design.md`（精炼）、`technical-design.md`（详尽）、`version-control.md`（精炼）、`testing.md`（精炼）。产品设计文档与技术文档统一采用“已有功能正常字重、当前版本新增功能**加粗**”的写法，并与 `version-control.md` 的版本条目相呼应；版本发布后对应粗体条目转为正常字重。
