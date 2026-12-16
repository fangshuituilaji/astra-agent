## 工作流程

1. **读取需求**：收到用户的指令“根据文档优化、开发、修复 bug”后，使用 `myagent-workflow` 技能的 `requirements_docx.py list --doc <路径>` 读取用户指定的需求文档；未指定路径时自动读取 `docs/` 下唯一的 `.docx` 需求文档，提取全部 bug、功能与优化条目。
2. **对齐清单**：动手前使用 `intent-first` 技能的四要素卡片格式（背景、目的、行为、验证）向用户列出需求清单、涉及模块与验收标准，输出卡片后停止等待用户确认；用户确认后再实现，不实现清单外内容。
3. **版本与文档联动**：开启新版本迭代前，在 `docs/version-control.md` 登记目标版本与能力清单。维护 `docs/` 下四份核心文档：`docs/product-design.md`（精炼）、`docs/technical-design.md`（详尽）、`docs/version-control.md`（精炼）、`docs/testing.md`（精炼）。产品设计文档与技术文档统一采用“已有功能正常字重、当前版本新增功能**加粗**”的写法，并与 `version-control.md` 的版本条目一一呼应；版本发布后将对应粗体条目转为正常字重。文档改动完成后，使用 `myagent-workflow` 技能的 `workflow_check.py check-docs` 运行文档一致性测试。
4. **实现与测试**：按功能域做最小改动，并编写或更新对应测试。使用 `myagent-workflow` 技能的 `workflow_check.py status` 判定是否需要重新打包、是否执行全量回归及建议聚焦测试。测试范围与验收标准遵循 `docs/testing.md`：每次改动运行所属功能域的聚焦测试；涉及前端与端到端交互时，使用内置浏览器与浏览器操作 skill 验证对应场景；发版或跨模块大改执行全量回归。交付前所有测试和验证必须全部通过。
5. **打包与安装验证**：改动涉及运行代码、静态资源或打包配置时，测试通过后执行 `.venv\Scripts\python.exe tools\build_installer.py`，更新 `dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe`；使用 `myagent-workflow` 技能的 `workflow_check.py check-artifacts` 校验产物资源与源码一致，并实测安装、启动。纯文档改动不重新打包。
6. **提交与交付**：每次改动完成后创建中文 Git commit；交付时汇报改动内容、测试结果与产物状态。发现与本次需求无关的问题只告知用户，不修改。
7. **更新需求文档**：提交与交付后，使用 `myagent-workflow` 技能的 `requirements_docx.py remove --doc <路径> --ids ...` 从本次需求文档（未指定路径时自动读取 `docs/` 下唯一的 `.docx` 需求文档）中删除本次已修复、已开发或已优化的对应条目，未完成条目保持原样；删除后使用 `requirements_docx.py list --doc <路径>` 核对剩余条目。
