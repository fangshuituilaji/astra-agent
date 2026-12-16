## 工作流程

本流程默认在一次任务中连续执行：第 2 步对齐确认是唯一确认停顿点；用户确认后自动连续完成第 3 至第 6 步，不逐步等待用户指令。打包完成后将安装包交由用户实测；用户确认实测通过后，自动完成需求文档回写、发布状态收口与最终交付。只有遇到无法自行决策的阻塞才暂停询问。

1. **读取需求**：收到用户的指令“根据文档优化、开发、修复 bug”后，使用 `myagent-workflow` 技能的 `requirements_docx.py list --doc <路径>` 读取用户指定的需求文档；未指定路径时自动读取 `docs/` 下唯一的 `.docx` 需求文档，提取全部 bug、功能与优化条目。
2. **对齐清单**：动手前使用 `intent-first` 技能的四要素卡片格式（背景、目的、行为、验证）向用户列出需求清单、涉及模块与验收标准；需要用户决策的事项全部在卡片中一次性给出并附推荐方案。输出卡片后停止等待用户确认；用户确认后再实现，不再逐步询问，不实现清单外内容。
3. **版本与文档联动**：开启新版本迭代前，在 `docs/version-control.md` 登记目标版本（状态标为“开发中”）与能力清单。维护 `docs/` 下四份核心文档：`docs/product-design.md`（精炼）、`docs/technical-design.md`（详尽）、`docs/version-control.md`（精炼）、`docs/testing.md`（精炼）。产品设计文档与技术文档统一采用“已有功能正常字重、当前版本新增功能**加粗**”的写法，并与 `version-control.md` 的版本条目一一呼应；版本发布后将对应粗体条目转为正常字重。文档改动完成后，使用 `myagent-workflow` 技能的 `workflow_check.py check-docs` 运行文档一致性测试。
4. **实现与测试**：按功能域做最小改动，并编写或更新对应测试。使用 `myagent-workflow` 技能的 `workflow_check.py status` 判定是否需要重新打包、是否执行全量回归及建议聚焦测试。测试范围与验收标准遵循 `docs/testing.md`：每次改动运行所属功能域的聚焦测试；涉及前端与端到端交互时，使用内置浏览器与浏览器操作 skill 验证对应场景（Orca 内置浏览器不可用时使用其自带的 `agent-browser` 与系统 Edge 无头模式）；发版或跨模块大改执行全量回归。全部测试与验证在第 4 步完成并通过，完成后自动创建中文 Git commit。
5. **打包与产物校验**：打包前将 `app/__init__.py` 的 `__version__` 更新为目标版本，使安装包携带目标版本号。改动涉及运行代码、静态资源或打包配置时，执行 `.venv\Scripts\python.exe tools\build_installer.py`，更新 `dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe`，再使用 `myagent-workflow` 技能的 `workflow_check.py check-artifacts` 校验产物资源与源码一致。打包阶段不重复运行测试（包括全量回归）；纯文档改动不重新打包。完成后将安装包交由用户实测，等待用户确认结果。
6. **发布收口与交付**：用户确认实测通过后，依次执行：
   1. 使用 `myagent-workflow` 技能的 `requirements_docx.py remove --doc <路径> --ids ...` 从本次需求文档（未指定路径时自动读取 `docs/` 下唯一的 `.docx` 需求文档）中删除本次已修复、已开发或已优化的对应条目，未完成条目保持原样；删除后使用 `requirements_docx.py list --doc <路径>` 核对剩余条目。
   2. 将 `docs/version-control.md` 中目标版本状态改为“已发布”，并将产品设计文档与技术文档中本版本新增内容的粗体转为正常字重。
   3. 自动创建中文 Git commit（若需求文档已被 Git 跟踪则一并提交），统一汇报改动内容、测试结果、产物状态、需求文档回写结果与发现的问题；发现与本次需求无关的问题只告知用户，不修改。
   若用户实测失败，回到第 4 步修复并重新执行第 4–5 步。
