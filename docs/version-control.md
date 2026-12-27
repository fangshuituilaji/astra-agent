# Astra 版本控制文档

> 当前最新发布版本：`v0.15.0`（`read_file` 原生支持 PDF 文献读取、检索与页面渲染，内置离线 PDF 查看器与页码引用跳转，正式发布）。
> 当前目标版本：`v0.15.1`（状态：开发中）——PDF 公式/三线表版面重组与正文载荷去重加固。

## 1. 版本号与文档联动规则

采用语义化版本 `v主版本.次版本.修订号`（`vMAJOR.MINOR.PATCH`）：
- `MAJOR`：架构或产品形态重大升级。
- `MINOR`：新增面向用户的功能能力。
- `PATCH`：问题修复、交互优化或安全/稳定性加固。

与产品总览、技术文档的呼应规则：
1. 开启新版本迭代前，先在本文件登记目标版本（状态标为“规划中”或“开发中”）并列出该版本计划新增的能力清单。
2. 在 [产品总览](./product-overview.md) 与 [技术文档](./technical-design.md) 中，本版本新增或调整的功能与技术方案使用**粗体**标注，与本文件对应版本的能力清单一一呼应。
3. 版本测试通过、完成安装包实测并正式发布后，将本文件该版本状态更新为“已发布”，同时将产品总览与技术文档中该版本的粗体条目转为正常字重，为下一版本留出干净基线。

## 2. 版本历史

| 版本 | 日期 | 状态 | 核心主题 |
|---|---|---|---|
| `v0.15.1` | 2026-12-27 | 开发中 | 修复单栏论文公式/表格碎片被窄块左右栏启发式打乱的问题（改为横线表格 Markdown 管道输出 + 表外区域级单双栏判定与 span 视觉行重组）；精读去掉重复的 `pages_content`、检索片段去重、`render=true` 同时附带正文文本，64 KB 上限按最终 `content` 字节核算 |
| `v0.15.0` | 2026-12-27 | 已发布 | PDF 文献阅读能力：`read_file` 集成 PDF 概览/物理页精读/关键词检索/页面多模态渲染（PyMuPDF `<2` 懒加载、分栏感知块排序与字号 `sections` 大纲、强制 `[p.N]` 页码锚点）；新增应用内 PDF.js 离线查看器（宽屏并排可拖拽调宽、窄屏覆盖抽屉）与受控 `pdf:` 引用链接点击跳页，工具卡片支持一键「预览」 |
| `v0.14.2` | 2026-12-27 | 已发布 | 设置「内置工具」工具列表按功能分类分组展示（文件与检索 / 命令执行 / 子 Agent / 技能与 MCP 资源 / 联网工具 + 末尾兜底分组），仅显示非空分组、保持组内返回顺序，附防退化测试 |
| `v0.14.1` | 2026-12-26 | 已发布 | 全仓代码精简与实测加固：清理死代码与冗余导入、合并重复实现；损坏图片多层校验与拒收降级重试；文件工具容忍 `None` 占位参数、读图忽略行号参数、`insert` 忽略 `end_line`；子 Agent 结束自动收口其后台任务；折叠工具卡片按需渲染消除大会话切换卡顿 |
| `v0.14.0` | 2026-12-26 | 已发布 | 科研 Agent 工具与界面升级：DeepSeek 联网搜索/网页抓取工具与设置密钥面板（复用 `DEEPSEEK_API_KEY`）、`grep`/`glob`/`patch_file` 代码检索与精确编辑工具、Windows 前后台命令切换 PowerShell 语义、设置弹窗 1:1 对齐 Claude 两栏风格、界面字体替换为 Claude 同款 Anthropic Sans / Anthropic Mono（字体仅本机提取、不入库） |
| `v0.13.6` | 2026-12-25 | 已发布 | 项目一级实体与项目内新建会话：空项目持久化、项目列表与历史分组合并、项目名称点击打开、独立折叠箭头、项目内新建会话、新建草稿绑定当前项目；修复超大 Skills 目录资源枚举阻塞事件循环导致的桌面端「后台服务启动超时」；全局代码精简、删除全部代码注释并优化状态接口与启动性能 |
| `v0.13.5` | 2026-12-25 | 已发布 | 更新提醒重复弹出与权限文字下伸遮挡修复：下载/安装/失败期间清除并隐藏更新提醒，恢复 `Bypass Permission` 中 `y` 下伸笔画的完整显示 |
| `v0.13.4` | 2026-12-24 | 已发布 | 侧栏项目（工作目录）分组固定按建立时间排序：最新建立的项目在最上面、最早建立的在最下面（组建立时间取组内最早会话 `created_at` 倒序，同值按 `workspace_key` 确定性排序），不再因会话实时活动、任务结束或新增会话而在组间换位；组内会话仍按最近更新时间倒序 |
| `v0.13.3` | 2026-12-24 | 已发布 | 流式输出自动跟底稳定性修复：修复 WKWebView 原生滚动锚定/合成器回拉 `scrollTop` 被 `scroll` 监听误判为用户上翻而关闭 `autoFollowBottom`（画面停在旧回复但工具/思考/正文继续生成）；区分真实滚动输入与浏览器偏移、末子元素底边距改为容器 padding 保证可滚到底、增加 rAF 二次贴底与流式期轻量贴底保障 |
| `v0.13.2` | 2026-12-24 | 已发布 | 侧栏与输入栏晨雾极简审美升级：侧栏冷雾灰蓝底与清晰 `1px` 分界线、无气泡图标会话行与右侧时间/转环元信息、目录选择迁入顶栏面包屑 `目录 / 会话标题`、模型弹层连续文字触发（品牌蓝 Effort 无白底胶囊）、权限选择器左置扁平图标+文字（Auto 蓝灰 / Bypass 赭红）、840×128 柔光白胶囊输入框与统一 Lucide 精细线性图标 |
| `v0.13.1` | 2026-12-24 | 已发布 | 空态模型与工作目录弹层顶部越界遮挡修复：按触发按钮上方至顶栏底部的真实可用空间动态计算弹层 `max-height`（打开时与窗口 `resize` 同步收缩），保证「模型与思考」标题栏与目录弹层完整落在顶栏下方、内容内部滚动 |
| `v0.13.0` | 2026-12-23 | 已发布 | 两档权限模式（`Auto` / `Bypass Permission`）与在线更新构建一致性核验：输入区新增会话级权限切换胶囊与风险二次确认弹窗、设置「新开会话默认权限」持久化、系统提示词按模式隔离缓存、主/子 Agent 全链路透传与工作区外读写/图片预览/`run_command(cwd=...)`/Skills `.env` 放行；升级 `v0.11.0` 更新检测同时核对 `build_info.json` 与远端 `Astra-update.json` `commit`/`sha256`、`Release tag commit` 及 `master HEAD`，支持同版本新构建重装与 `master_ahead` 提示 |
| `v0.12.0` | 2026-12-22 | 已发布 | 内置文件工具按行读写升级：`read_file` 支持 1 起始 `offset`/`limit` 流式按行读取（含大文件靠后定位、行元数据、可选 `cat -n` 视图 `numbered_content` 与 `asyncio.to_thread` 异步执行）；`write_file`（仅写入，不含读取，保持同步防停止后写入）支持 `mode="replace"/"insert"/"delete"` 按行修改，保留原编码与 LF/CRLF 换行风格、拒改二进制/图片/有损解码、复用 `replace_with_retry` 同目录原子替换并保留 POSIX 权限位；前端同步展示行区间与修改行数（已合并 `origin/master` 的 `v0.11.1` 极简界面改动） |
| `v0.11.1` | 2026-12-22 | 已发布 | 极简界面与纯圆环微表收口：移除侧栏「按工作目录分类 · 历史会话」说明文字及「设置」入口右侧 `>` 箭头（保留 `18px` 品牌与更新徽章）；首页空态精简为仅居中展示 `Hi,今天想完成什么？`（移除 eyebrow、副标题与建议快捷胶囊）；输入栏上下文微表放大至 `23×23` 并全程仅展示纯圆环占比（移除旁边百分比文字与滑出动画，悬停/点击明细卡保留完整数值） |
| `v0.11.0` | 2026-12-21 | 已发布 | 双端桌面在线更新：启动检查官方 GitHub 稳定 Release，每个新版本首次打开仅提醒一次，侧栏设置与「关于与更新」持续显示可更新状态；结合本地 `build_info.json`/`install_meta.json` 构建指纹与远端 `Astra-update.json`（含 `commit` 与 `sha256`）、Release tag 指向提交及 `master` 最新提交进行一致性核验（识别同版本新构建重装、`master_ahead` 源码领先与缺失本地构建元数据场景，带 `ETag` 降级保护）；用户确认后流式下载并校验大小/SHA256，Mac 与 Windows 由独立更新器在旧应用退出后备份、安装、失败回退并重启，全程保留用户数据且不打断运行中任务 |
| `v0.10.2` | 2026-12-21 | 已发布 | 侧栏交互修复：工作目录分组标题增加浅蓝紫彩色底衬以强化目录层级；长会话首屏在真实布局后直接定位最新消息，避免屏外消息高度估算导致切换时从顶部自动下滑；运行中与空闲长会话行为一致 |
| `v0.10.1` | 2026-12-20 | 已发布 | **可靠性与交互流畅度专项**：修复手动压缩并发占用、停止/失败后上下文协议交替、后台任务异常进程清理、MCP stdio 写入超时与输出上限、资源分页循环、子 Agent 初始化失败/取消槽位泄漏；前端新增会话切换串行化与 SSE 断线状态对账、长历史批量渲染免强制布局、Thinking 增量 rAF 合批、正文长内容自适应刷新、未闭合 Markdown 线性化、后台日志阅读保护；文件工具异步线程化只保留只读操作；**界面统一更名为设置、精细图标与品牌排版、任务视图返回会话按钮、macOS DMG Applications 拖拽入口、长会话首屏最近 30 条与上翻每批 20 条渐进渲染、Windows 安装后 WebView2 运行时缺失** |
| `v0.10.0` | 2026-12-20 | 已发布 | 新增 **macOS 与 Windows 双平台桌面交付**（Windows WebView2、macOS WKWebView、arm64 `.app` 与 `.dmg`、macOS 系统通知与标准 Dock 图标）及 **独立压缩模型/标题模型**，删除思考摘要并将 Thinking 改为工具式原文折叠；修复 **POSIX 前台/后台命令与 MCP stdio 进程树残留**、**跨平台工作目录路径归一化**，并加固 **安装/升级/卸载最小所有权清理、危险目录拒绝、快捷方式与用户数据边界及全平台产物敏感内容防护** |
| `v0.9.0` | 2026-12-19 | 已发布 | 新增 **上下文自动压缩与同会话无缝接力**（默认窗口半窗 `50%` 如 `1M` 对 `512K`、弹窗第 4 标签页「上下文压缩」调节开关/比例/固定 Token 阈值与基础占用下限护栏、去系统提示词/tools 并突出用户原话交由思考摘要模型总结、工具执行闭合后与提交新消息前双安全边界自动触发、同会话重置上下文与可展开接力折叠卡片、摘要超限或失败严格停止保原上下文、输入框 `/` 菜单 `/compact` 手动触发） |
| `v0.8.0` | 2026-12-19 | 已发布 | 新增标准 Skills 技能加载（全局 `~/.agents/skills/` + 项目 `<workspace>/skills/`、三层渐进式披露与跨工作区只读边界、输入框 `/` 向上弹出触发与开关面板）与全局 MCP 客户端集成（`~/.myagent/mcp.json`、`stdio` 无黑框 / `Streamable HTTP` / `Legacy SSE`、`Tools`/`Resources`/`Prompts` 与多模态图像返回、主/子 Agent 共用、开启态定期探查与指数退避自动重启保活、Server 级 `/` 触发、密钥脱敏、Windows 路径引号剥离与导入引导） |
| `v0.7.1` | 2026-12-19 | 已发布 | 新增对话视图悬浮居中「一键回到底部」按钮（`180px` 显示、瞬间置底），并修复旧版「流式正文输出」因 `< 180px` 强拽与 `showTyping()` 硬编码跟底导致输出期间无法上翻回看的缺陷（改为意图驱动跟底，手动滚回最底 `<= 24px` 或点按钮即续上展示） |
| `v0.7.0` | 2026-12-16 | 已发布 | 新增会话任务结束提醒（页内 Toast 与后台会话一键跳转、柔和提示音、桌面原生通知/任务栏闪烁与浏览器系统通知），并修复任务停止/崩溃后未闭合 `tool_call_id` 上下文损坏、绿色版打包携带真实 `.env` 泄露风险及工作区同名图片覆盖更新缓存问题 |
| `v0.6.2` | 2026-12-16 | 已发布 | 修复子 Agent 输出未回传主 Agent 的缺陷（同步调用时最终输出作为 `run_subagent` 工具返回值返回并写入主 Agent 对话上下文；后台调用完成后自动回传并唤醒主 Agent 继续回复并注入完整结果，失败回传明确错误、停止不唤醒，前端自动续播续跑任务） |
| `v0.6.1` | 2026-12-15 | 已发布 | 修复不同会话共用同一模型的缺陷，实现会话级独立模型配置（`Session.model_selection` 独立持久化主模型/思考强度/摘要模型，按 `session_id` 隔离切换、并发路由与上下文窗口重算，切回历史会话或重启自动恢复各自模型配置） |
| `v0.6.0` | 2026-12-15 | 已发布 | 多会话并发运行与独立状态管理（后端按会话隔离运行任务与启动期模型快照、支持运行中自由新建/切换会话与 SSE 续播、侧栏实时运行旋转指示及「任务」视图运行中会话总览、兼容多标签 `session_id` 隔离） |
| `v0.5.4` | 2026-12-14 | 已发布 | 会话栏实时上下文窗口环形微表与构成明细面板（按 Magpie 元数据与模型族推断窗口上限、真实 `usage` 校准与流式/输入草稿实时估算、`last_usage` 会话持久化、`context.usage` SSE 推送及临界「新开会话」快捷重置） |
| `v0.5.3` | 2026-12-13 | 已发布 | 加固 Prompt 缓存亲和与前缀稳定性（请求体透传标准 `user` 与 `x-prompt-cache-key`、会话级冻结 `system_prompt` 与有序模型目录防前缀漂移、兼容顶层 `usage.cached_tokens`、`ModelManager` Keep-Alive 客户端连接池复用与优雅关闭） |
| `v0.5.2` | 2026-12-13 | 已发布 | 晨雾时间线界面与体验优化（无框时间线工具/思考行与 SVG 折叠箭头、AI 回复本地图片安全渲染与灯箱、极简顶栏与底栏收口、输入区统一配置目录/模型/摘要、侧栏收起时顶栏原地重命名修复、已结束子 Agent 超 5 分钟自动清理） |
| `v0.5.1` | 2026-12-13 | 已发布 | 支持 Agent 运行过程中直接中途发消息（立即中断当前请求/工具/子 Agent，只增不改保 Prompt 缓存并继续执行） |
| `v0.5.0` | 2026-12-13 | 已发布 | 主模型自主调用子 Agent（可由主模型自由定义模型与思考强度、复用全套工具、跳过思考摘要模型、在「任务」视图实时只读追踪进展且不可被用户修改） |
| `v0.4.3` | 2026-12-12 | 已发布 | 重塑为 Gemini 风格极简双栏工作台（可折叠纯白侧栏、柔和浅天蓝空态居中画布、悬浮胶囊输入、「对话 / 任务」分段切换与设置浮层） |
| `v0.4.2` | 2026-12-12 | 已发布 | 修复多轮对话与连续工具调用的 Prompt 缓存命中率波动（粘性会话与 `prompt_cache_key`） |
| `v0.4.1` | 2026-12-12 | 已发布 | 支持离线 KaTeX 数学公式与 LaTeX 数学符号渲染 |
| `v0.4.0` | 2026-12-12 | 已发布 | 支持后台长时间指令（模型训练等）、`read_file` 读取图片与会话框发送/预览图片 |
| `v0.3.1` | 2026-12-12 | 已发布 | 新增按模型思考强度（Thinking effort）级联弹出菜单与按模型持久化记忆 |
| `v0.3.0` | 2026-12-12 | 已发布 | 对接本地 Magpie 多模型网关、独立选择思考摘要模型与 AI 回复流式实时渲染 |
| `v0.2.1` | 2026-12-12 | 已发布 | 修复桌面端命令工具弹出黑框窗口与 AI 输出文本无法选择复制的问题 |
| `v0.2.0` | 2026-12-12 | 已发布 | Markdown 安全渲染、静态资源防缓存、多目录持久化会话、自动/手动标题、`.myagent` 统一与 Windows 安装包 |
| `v0.1.0` | 2026-12-10 | 已发布 | 本地工作台闭环、思考流式分段摘要与原生桌面启动器 |

---

### v0.15.1（2026-12-27 · 开发中）

- **PDF 读取版面与载荷加固**（修改 `app/tools/pdf.py`、`app/tools/files.py` 工具描述与 `tests/test_pdf_read.py`；原地修订卡片 `v0.7.0-文件读写工具`）：
  - **修复单栏公式/表格乱序**：旧窄块按页面中线猜左右栏导致公式右半与 `where` 段甩尾错位；现改为先识别横线表格带（含 Word 0.6pt 细 `'re'` 填充矩形边框，解决默认 `find_tables()` 对三线表返回 0 的问题）输出 Markdown 管道表并合并跨行单元格/表头，表外区域做 ≥3 行稳定并排窄行对的双栏判定，单栏按 span 纵向重叠聚合视觉行使上下标并回主行。
  - **正文去重与渲染同返文本**：精读删除冗余 `pages_content` 只保留 `content`（实测 `manuscript.pdf` 第 5 页返回 JSON 缩小约 45.9%），`query` 片段只在 `content` 出现一次（`matches` 仅 `{page, match_count}`），`render=true` 在 `images` 之外于 `content` 同时返回所渲染页正文；64 KB 上限按最终 `content` UTF-8 字节核算；表格/复杂公式页附 `note` 引导按需 `render=true` 看图。
  - **验证说明**：测试子 Agent 先写测试（commit `cef1cd1`），实现（commit `760ae6d`）未改动任何测试断言；合并后聚焦 PDF 测试 53/53 通过，全量 711 项测试中 692 通过、8 跳过、11 项为基线完全相同的 Windows 平台既有失败。本批仍由 Windows 临时承担主分支合并；Mac 原生复核待 Mac 恢复后补做。

### v0.15.0（2026-12-27 · 已发布）

- **PDF 文献解析与引用预览闭环**（新增 `app/tools/pdf.py`、`GET /api/workspace/pdf`、`static/vendor/pdfjs/` 与测试 `tests/test_pdf_read.py`（26 项）/`tests/test_pdf_preview.py`（21 项）；原地修订卡片 `v0.7.0-文件读写工具`、`v0.7.0-离线Markdown渲染`，新建卡片 `v0.15.0-PDF文献预览与引用跳转`）：
  - **`read_file` 扩展 PDF 分支（工具名与总数不变）**：新增 `pages`/`query`/`render` 参数，忽略行号参数；默认返回元数据、原生 `toc`（无书签为 `[]`）、字号识别的 `sections` 与第 1 页；按页精读按分栏块排序输出 `[p.N]` 页码正文（20 页 / 64 KB 上限）；`query` 返回页码与上下文片段；`render=true` 渲染 150 DPI PNG 经附件库走多模态 `images` 通道（单次最多 3 页，超出自动截断提示）；`write_file` 四种模式一律拒写 PDF。
  - **引擎与打包**：锁定 `pymupdf>=1.26,<2` 懒加载（避免 2.x 默认引入 onnxruntime 等重依赖；注意其 AGPL-3.0/商业双许可属性），`Astra.spec`/`Astra-macOS.spec` 加入 `pymupdf` 收集。
  - **安全预览与查看器**：`GET /api/workspace/pdf` 复用会话工作目录与 `Auto`/`Bypass` 权限边界，支持单段 Range、强 `no-store`、`%PDF-` 头校验与及时关闭句柄；前端离线 PDF.js（4.10.38 legacy ESM 改 `.js` 后缀，内置 cmaps/standard_fonts）在宽屏并排（46% 默认、30%–65% 拖拽）与窄屏覆盖间自适应；`markdown.js` 受控放行严格 `pdf:` 引用链接，`openPdfPreview` 统一处理正文引用与工具卡片「预览」点击。
  - **合并与验证说明**：本批由 Windows 在 Mac 暂不可用时承担主分支合并与 Windows 原生验证/打包；合并后全量 705 项测试中 686 通过、8 跳过，11 项失败经与合并前基线 `c54e4d4` 逐一比对为完全相同的 Windows 平台既有失败（macOS 路径/符号链接权限/POSIX 测试），零新增失败，且 Windows 安装包内 PDF 工具链与原生窗口交互实测通过；用户已于 2026-12-27 实测验收通过。Mac 原生聚焦/交互复核与 DMG 构建待 Mac 恢复后补做。

### v0.14.2（2026-12-27 · 已发布）

- **内置工具列表分类展示**（修改 `static/app.js`、`static/styles.css`、`tests/test_settings_ui.py`；原地修订卡片 `v0.14.0-设置页对齐Claude`）：
  - **固定 5 类 + 末尾兜底**：文件与检索、命令执行、子 Agent、技能与 MCP 资源、联网工具按固定顺序分组渲染到 `#toolList` 内，未命中已知分类的工具（如动态 MCP 工具）统一归入末尾「MCP / 其他工具」组。
  - **非空与顺序规则**：只渲染非空分组，组内保持后端返回顺序且不重复不遗漏；分组标题为「分类名 · 数量」，不可折叠；保留 `.tool-row`、`<code>` 工具名与中文说明结构、`toolTotal` 总数及默认权限二次确认逻辑，不改后端接口与工具执行逻辑。
  - **测试与合并说明**：`tests/test_settings_ui.py` 新增分组顺序/数量/非空过滤/兜底/空列表防退化测试；本次由 Windows 临时承担主分支合并（Mac 暂不可用），Windows 已完成全量回归、浏览器与桌面交互验证及安装包构建，用户已实测验收通过；Mac 端原生复核与 DMG 构建待 Mac 恢复后补做。

### v0.14.1（2026-12-26 · 已发布）

- **全仓代码精简与去冗余**（`app/`、`tools/`、`static/`、`tests/`，固定维护任务，无新增需求卡片）：
  - **删除死代码**：清理未使用导入（`compaction.py` / `sessions.py` 的 `copy`、`desktop.py` 的 `json`、`mcp.py` 的 `time` / `uuid4` 及测试冗余导入）、无引用方法（`DesktopBridge.restart_application` 及 `app_restarter` 注入、`ModelManager.active_auxiliary_model_id`、`SubAgentManager.get_record`、`TaskManager.is_running`）、无用局部变量与赋值；前端移除未使用的 `renderTranscriptItems`、`bulkTranscriptRenderDepth`、`STREAM_FLUSH_INTERVAL_MS`、`hasModels`、`escapeHtml`，删除无引用 CSS 规则、keyframes、CSS 变量与 SVG 图标。
  - **合并重复实现**：消息附件水合抽到 `app/attachments.py` 的 `hydrate_message_for_api`；UTF-8 截断统一为 `app/tools/base.py` 的 `truncate_utf8_bytes`；写入编码校验合并为 `_encode_text_for_write`；MCP 传输层重复的 RPC 响应处理、失败清理、请求取消与 Supervisor 创建/重载下沉为共享方法；合并任务停止清理、子 Agent 工具进程终止、附件 ID 清洗、任务/steer 附件解析、更新后重启应用、安装器窗口与注册表查找等重复逻辑。
  - **范围与结果**：共 30 个文件，净减约 166 行；功能、接口、文案与磁盘格式不变；聚焦测试通过，全量回归仅剩改动前已存在的平台/环境相关失败。
- **验收实测修复**：
  - **损坏图片防护**：`app/attachments.py` 新增 `is_valid_image_data`（PNG 校验块 CRC、zlib 解压与像素长度，JPEG/GIF/WEBP/BMP 校验结构完整性）；上传、`read_file`、MCP 图片与 Markdown 快照入库时拒绝损坏图片，`to_data_uri` 跳过损坏附件使历史会话自动降级为文字占位；`app/model.py` 在上游 400 拒收图片时自动省略图片内容重试一次，避免单个坏图卡死整个会话。
  - **工具参数容错**：`read_file` / `write_file` / `command_status` 的可选数值参数接受 `None` / `null` / 空串等占位字符串并视为未传；`read_file` 读取图片时忽略行号参数；`write_file` 的 `insert` 模式忽略 `end_line`（原地修订 `v0.7.0-文件读写工具` 卡片）。
  - **子 Agent 后台任务收口**：子 Agent 结束（完成/失败/停止/取消）时在收尾自动停止其 `run_command(background=true)` 仍未完成的后台任务；`stop_subagent`（单个或全部）及 `stop_for_task`/`stop_for_session`/`stop_all` 同时清理已处于终态子 Agent 遗留的运行中后台任务，消除无主进程残留（原地修订 `v0.7.0-子Agent派发` 卡片）。
  - **长工具输出行会话切换卡顿修复**：折叠态工具卡片正文改为首次展开时按需渲染（WeakMap 缓存输出文本，折叠时不写入大段 `textContent`），滚动事件复用同次 `distanceFromBottom` 读取减少强制布局；消除含大段 `read_file` 结果的会话切换时多秒级卡顿。

---

### v0.14.0（2026-12-26 · 已发布）

- **DeepSeek 联网工具与密钥配置**（新增 `app/tools/web.py`、`tests/test_web_tools.py`；修改 `app/config.py`、`app/tools/registry.py`、`app/main.py`、`static/`；卡片 `v0.14.0-DeepSeek联网工具`）：
  - **联网工具**：新增 `web_search`（`POST /v1/tools/search`）与 `fetch_url`（`POST /v1/tools/fetch`）两个内置工具，主 Agent 与子 Agent 均可用；结果字段白名单精简、64 KB UTF-8 边界截断，超时/重试/错误码映射与脱敏按卡片执行。
  - **密钥复用与面板**：复用 `~/.astra/.env` / 环境变量中的 `DEEPSEEK_API_KEY`，设置弹窗新增「联网工具」面板（密码输入、显示/隐藏、保存、清除、掩码预览、即时生效）；新增 `GET/PUT/DELETE /api/web-tools/config`，任何接口、日志与前端均不回显完整 Key。
- **代码检索与精确编辑工具**（新增 `app/tools/search.py`、`tests/test_code_tools.py`；修改 `app/tools/registry.py`、`static/app.js`；卡片 `v0.14.0-代码检索与精确编辑工具`）：
  - **grep / glob / patch_file**：只读正则检索（include/大小写/上下文/结果上限与 64 KB 截断）、glob 递归匹配（`**`、`{a,b}`、排序与上限）、精确字面片段替换（唯一匹配、`replace_all`、多处时附命中行号）；默认跳过忽略目录/二进制/超 2 MB 文件与越界符号链接。
  - **保真与边界**：复用 `resolve_path` 真实路径边界（Auto 越界拒绝、Bypass 放行），`patch_file` 保留原编码/换行风格/POSIX 权限位并同目录原子替换；新增工具采用精简 JSON Schema 控制上下文基线。
- **Windows PowerShell 命令执行语义**（修改 `app/tools/commands.py`、`app/background_jobs.py` 与既有命令测试；原地修订 `v0.7.0-前台命令工具` 卡片第 7 节）：
  - **前台与后台统一**：Windows 优先 `pwsh`、回退 `powershell.exe`，参数 `-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command`，注入 UTF-8 输出引导与退出码守卫；POSIX 保持 `/bin/sh -c` 与独立进程组。
  - **进程树**：保留无黑框与 `taskkill /F /T /PID`，并在其后按 Toolhelp 快照补杀漏网后代进程，修复 PowerShell 启动较慢导致的提前停止竞态。
- **设置页对齐 Claude**（修改 `static/index.html`、`static/styles.css`、`static/app.js`，新增 `tests/test_settings_ui.py`；卡片 `v0.14.0-设置页对齐Claude`）：
  - **两栏布局**：宽幅圆角卡片 + 左导航（搜索框真实过滤 + 通用/扩展/应用三组 + 图标与徽章）+ 右内容区独立滚动；六个既有面板改为分区标题 + 左标签右控件的 Claude 设置行风格，蓝色胶囊开关与浅灰圆角控件，保留全部既有 `id`/`data-*` 钩子与功能。
  - **窄窗口适配**：按 820/620/520px 三档收窄左栏或顶部横向换行，无横向溢出。
- **界面字体对齐 Claude**（修改 `static/styles.css`、`.gitignore`，新增 `tools/extract_claude_fonts.py`、`static/vendor/fonts/README.md`、`tests/test_typography.py`；卡片 `v0.14.0-界面字体对齐Claude`）：
  - **同款离线字体**：全界面改用 Anthropic Sans（界面/正文）与 Anthropic Mono（代码/日志），中文回退 PingFang SC / Microsoft YaHei，KaTeX 字体不变；字体由本机提取脚本从本机 Claude 桌面版安装包提取到 `static/vendor/fonts/`，`.woff2` 被 `.gitignore` 排除、不入库不推送，缺失时自动回退系统字体。
- **合并后修复**：`tests/test_compaction.py` 路由用例的固定阈值从 `10000` 调整为 `12000`，适配新增 5 个内置工具后系统提示词与工具定义基线增长（校验下限 `baseline + 4096` 超出 10000）。
- **验收实测修复**：`web_search` / `fetch_url` 对非 ASCII/含空白的无效 `DEEPSEEK_API_KEY`（如 `.env` 占位文案）不再触发 `UnicodeEncodeError`，改为返回 `web_tools_invalid_api_key` 且不发起请求；`/api/web-tools/config` 对无效 Key 报告未配置，设置面板提示重新填写。设置弹窗配色由 Claude 暖灰/蓝改为复用应用主题变量（`--tonal`/`--tonal-hover`/`--accent`/`--ink`/`--line`/`--green`/`--red`/`--amber`），与晨雾主题一致。**「模型与思考」弹层对齐 Claude：主模型单列（仅名称、选中蓝色勾选，不添加 `1M context window` 等副标题）、`Effort` / `压缩模型` / `标题模型` 三行右侧当前值 + 左侧子菜单（Effort 档位带说明与「推荐」标签）；修复勾选 SVG 未设置尺寸导致勾选不可见。**

---

### v0.13.6（2026-12-25 · 已发布）

- **项目一级实体与项目内新建会话**（新增 `app/projects.py`、`app/main.py`、`app/tasks.py`、`app/sessions.py`、`static/index.html`、`static/styles.css`、`static/app.js`、`tests/test_projects.py`，原地修订 `v0.7.0-工作目录分类` 与 `v0.7.0-会话持久化` 卡片）：
  - **项目持久化**：新增 `~/.astra/projects.json`，项目以归一化工作目录为唯一键原子去重保存；空项目立即显示并跨重启保留，历史会话自动合入对应项目。
  - **项目选择**：侧栏项目名称区域负责打开项目并创建绑定该项目的草稿，独立箭头只控制折叠/展开；当前项目使用轻量高亮。
  - **项目内新建会话**：每个项目提供悬停/聚焦显示的「新建会话」按钮，全局新建会话同样绑定当前项目；空草稿不写 `sessions/*.json`，首条消息再落盘。
  - **UI 细节**：保持晨雾灰蓝侧栏、无气泡会话行与相对时间/运行转环；新增空项目计数与空态提示、长路径省略、异步 loading 与连点去重。
- **会话草稿绑定当前项目**（`app/tasks.py`、`app/main.py`、`static/app.js`、`tests/test_sessions.py`、`tests/test_api.py`、`tests/test_concurrent_sessions.py`）：
  - **问题**：新建会话此前直到首条消息才绑定工作目录，切换项目后可能落到错误目录。
  - **修复**：`POST /api/session/new {workspace}` 创建绑定目录的内存草稿，前端全局与项目内新建会话均显式传当前项目。
- **超大 Skills 资源目录导致桌面端启动超时修复**（`app/skills.py`、`app/desktop.py`、`tests/test_skills.py`、原地修订 `v0.8.0-Skills技能加载` 卡片）：
  - **问题**：技能资源枚举对根目录下每个文件调用 `os.path.realpath`（Windows 单次约数毫秒），`ppt-master` 这类约 1.3 万文件的技能使 `/api/state` 同步扫描阻塞事件循环数十秒，桌面端 20 秒就绪探测超时并弹出「后台服务启动超时」。
  - **修复**：改用 `os.scandir` 逐层遍历，仅对符号链接/NTFS 联接点解析真实路径做越界与环检测，普通目录项直接继承父目录边界；资源清单最多列出 `200` 条（`MAX_SKILL_RESOURCES`），保留 `SKILL.md`、`.env`、忽略目录与去重语义；就绪超时日志补充耗时与最后一次探测错误。
- **全局代码精简与性能优化**（`app/`、`tools/`、`static/`、`tests/`、`*.spec`，固定维护任务，无新增需求卡片）：
  - **去注释与精简**：删除全部 `#`/`//`/`/* */` 注释与 docstring（源码 62,957→61,905 行），清理未引用死代码并合并重复实现。
  - **性能**：`/api/state` 单次 Skills 扫描与 `SKILL.md` 解析缓存、工具 JSON Schema 共享缓存、会话加载写时复制、`openai` 延迟导入；中位耗时 23.9→6.6ms、大历史会话状态 55.5→38.2ms、Skills 扫描 8.3→4.0ms、`app.main` 导入 1.49→0.66s。

---

### v0.13.5（2026-12-25 · 已发布）

- **更新提醒重复弹出修复**（`app/updates.py`、`static/app.js`、`tests/test_updates.py`、`tests/test_update_ui.py`、原地修订 `v0.11.0-桌面应用在线更新` 卡片）：
  - **问题**：开始下载后后端 `reminder_visible` 仍为 `true`，前端每 `700ms` 轮询更新状态时重新显示「有新版可用」弹窗。
  - **修复**：进入 `downloading`、`installing`、`restart_required` 与失败状态时清除提醒可见状态；前端在 `checking` / `downloading` / `installing` 期间强制隐藏提醒弹窗。
- **权限文字下伸遮挡修复**（`static/styles.css`、`tests/test_ui_polish.py`、原地修订 `v0.13.0-无限制权限模式` 卡片）：
  - **问题**：`v0.13.2` 固定权限按钮行高并保留 `.chip-text { overflow: hidden }`，裁切了 `Bypass Permission` 中 `y` 的下伸笔画。
  - **修复**：权限触发器行高调整为 `1.25`，权限标签允许文字自然溢出，保持原有图标、配色与间距。

---

### v0.13.4（2026-12-24 · 已发布）

- **项目分组按建立时间固定排序**（`app/sessions.py`、`tests/test_sessions.py`、原地修订 `v0.7.0-工作目录分类` 卡片）：
  - **问题**：`group_sessions_by_workspace` 原按分组最大 `updated_at` 排组间顺序，导致会话更新、任务结束或同项目新增会话时项目分组上下跳位。
  - **规则**：项目（工作目录分组）的建立时间取组内所有会话最早的非空 `created_at`，组间按 `(created_at, workspace_key)` 倒序（最新建立的项目在最上面，最早建立的在最下面），`updated_at` 变化不再影响组间顺序；组内会话列表仍按 `updated_at` 倒序。

---

### v0.13.3（2026-12-24 · 已发布）

- **流式生成时不自动下滑、停留在旧回复位置修复**（`static/app.js`、`static/styles.css`、`tests/test_scroll_bottom.py`、原地修订 `v0.7.0-流式正文输出` 与 `v0.7.1-一键回到底部` 卡片）：
  - **根因**：WKWebView 不支持 `overflow-anchor: none`，发送或流式渲染后浏览器原生滚动锚定/合成器提交会把 `scrollTop` 拉回旧位置，原 `handleMessagesScroll` 仅凭 `scrollTop` 下降就误判「用户主动上翻」关闭 `autoFollowBottom`。
  - **修复**：`scroll` 事件仅在真实滚动条拖动或超过程序化置底窗口时按上移脱离；滚轮/触控/按键仍直接解除跟底；新增 `rAF` 二次贴底、流式运行期轻量贴底、`MutationObserver` 合帧贴底与 `finishRun` 收尾贴底；末子元素底外边距归零改由容器 `padding-bottom` 承担，确保手动滚回物理底部能落入 `24px` 续接容差。

---

### v0.13.2（2026-12-24 · 已发布）

- **侧栏与输入栏审美对齐极简扁平设计**（`static/index.html`、`static/styles.css`、`static/app.js`、四张原地修订已实现卡片、`tests/test_ui_polish.py`）：
  - **侧栏与分界**：`256px` 宽、`#e8edf4` 冷雾灰蓝底配 `#ced9e8` 实线分界；去会话气泡图标，文字与 `myagent` 同轨对齐，右侧相对时间/运行转环严格右对齐，选中行柔白胶囊；分组行去蓝紫底，顶部加「项目 +」栏；底部设置换精细齿轮图标与白色更新胶囊。
  - **顶栏面包屑**：`44px` 高、中心 `y=22px` 与侧栏头部对齐；迁入工作目录切换器形成 `目录 / 会话标题`，空态标题正常显示，工作目录弹层向下展开并动态限制高度。
  - **输入栏与模型/权限**：`840px` 宽、`128px` 最小高度柔光白胶囊（内边距 `18px 20px 14px`），多行输入自然撑高；左侧 `+` 后紧跟扁平权限选择器（`shieldCheck` + `Auto`/`Bypass Permission` 文字，无底色胶囊）；右侧为上下文纯圆环 + 连续文字模型触发器（`· Effort` 品牌蓝无白底标签）+ 黑色圆形发送键；模型弹层改纯白不透明 + 冰蓝选中态，权限/模型弹层均保持顶栏下方防越界。

---

### v0.13.1（2026-12-24 · 已发布）

- **空态模型/目录弹层顶部越界遮挡修复**（`static/app.js`、`tests/test_ui_polish.py`、`docs/需求卡片/已实现需求/模型与上下文/v0.7.0-模型与摘要切换.md`）：
  - **根因**：hero 空态输入胶囊垂直居中，弹层以 `bottom: calc(100% + 10px)` 向上生长，固定 `max-height` 导致弹层顶部超出视口上沿（实测 `top < 0`），标题栏与顶部模型行被裁切。
  - **修复**：新增 `fitComposerPopoverAboveTrigger` 与 `syncComposerPopoversFit`，打开时与窗口 `resize` 时按「触发按钮顶部 - 10px - 顶栏底部安全边距」限制内联 `max-height`（模型菜单上限 `500px`、目录菜单上限 `440px`），保证弹层完整落在顶栏下方并内部滚动。

---

### v0.13.0（2026-12-23 · 已发布）

- **两档权限模式与 `Bypass Permission` 无限制执行**（`app/schemas.py`、`app/config.py`、`app/tasks.py`、`app/tools/base.py`、`app/tools/files.py`、`app/tools/commands.py`、`app/skills.py`、`app/tools/skills.py`、`app/attachments.py`、`app/agent.py`、`app/subagents.py`、`app/tools/subagents.py`、`app/main.py`、`static/`、`tests/test_permissions.py`）：
  - **两档独立权限与偏好持久化**：提供 `Auto`（默认，保持现有工作目录/Skill 边界）与 `Bypass Permission`（无限制模式）；会话级独立持久化 `Session.permission_mode` 并保持互不干扰；设置「内置工具」新增新开会话默认权限分段按钮（`default_permission_mode` 落盘 `~/.astra/config.json`）。
  - **二次确认与提示词前缀缓存**：切入 `Bypass Permission`（单会话或全局默认）强制弹出二次风险确认弹窗且服务端要求 `confirmed=true`；切回 `Auto` 免确认；运行中任务锁定切换。`AgentRunner` 按 `system_prompt_permission_mode` 与工作目录联合冻结/刷新系统提示词，`Auto` 保持字节级一致。
  - **工具与子 Agent 全链路透传**：`Bypass Permission` 下放开 `read_file`/`write_file`/`list_files`（工作区外路径、`..`、跨盘符与符号链接，保留 256 KB/1 MB/10 MB/二进制拒绝技术防线，外部路径展示为规范绝对路径）、`read_skill_resource`（允许读 `.env` 与技能根目录外文件）、`run_command(cwd=...)`（允许任意已存在目录前台/后台执行）、同步/后台子 Agent 完整继承权限模式与提示词，以及 `/api/workspace/file`（`session_id`）和助手回复外部位图不可变快照（拒绝非图片 415）。

---

### v0.12.0（2026-12-22 · 已发布）

基于远端 `origin/master`（`v0.11.0`，并已合并 `v0.11.1` `5ada262`）原地扩展已有「文件读写工具」能力，兼顾 Windows 与 macOS/POSIX 跨平台语义（不新增独立工具名，主/子 Agent 自动同步生效）：
- `read_file` 流式按行读取（`app/tools/files.py`、`static/app.js`、`tests/test_tools.py`）：保持 `asyncio.to_thread` 异步只读执行；新增 1 起始 `offset`、`limit`（传 `offset` 省略 `limit` 默认 2000 行；两者均省略保持读至 256 KB 兼容旧行为）与 `include_line_numbers`（默认 `false`；为 `true` 时额外返回 `cat -n` 风格 `numbered_content`），`content` 始终保持纯原文并返回 `start_line`/`end_line`/`total_lines`/`truncated`/`has_more`/`line_ending` 元数据；支持超过 256 KB 的大文本文件直接流式定位靠后行段并按行/UTF-8 字符边界截断；对图片传行号与非空起始行越界返回明确错误。
- `write_file` 按行修改（仅写入，不含读取）（`app/tools/files.py`、`static/app.js`、`tests/test_tools.py`）：保持同步执行（避免任务取消后后台线程继续落盘）；新增 `mode`（`write` 默认整写 / `replace` / `insert` / `delete`，拒绝 `mode="read"`）与 1 起始闭区间 `start_line`/`end_line`；保留原编码（`utf-8`/`utf-8-sig`/`gbk`）与主换行风格（LF/CRLF/CR），拒改二进制、图片或有损解码文件，限制单次写入 `<= 1 MB` 与整文件 `<= 10 MB`，同目录临时文件写入后复用 `app.sessions.replace_with_retry` 原子替换并在 POSIX（macOS/Linux）下保留原文件权限位（如 `0o755`）；前端工具卡片同步显示行区间与修改行数。

---

### v0.11.0（2026-12-21 · 已发布）

- **桌面在线更新**（`app/updates.py`、`app/desktop.py`、`app/main.py`、`static/`、`tools/build_desktop.py`、`tools/build_installer.py`、`tools/installer_app.py`）：仅读取官方仓库 `fangshuituilaji/astra-agent` 最新稳定 Release 并核验可用平台资产；同时引入构建指纹（`build_info.json` 打包内置与 `install_meta.json` `build_commit`/`build_asset_sha256`、`Astra-update.json` 顶层及分平台 `commit`/`built_at`）、Release tag 指向提交与 `master` HEAD（带 `ETag` 缓存防限流）四重一致性核验，确保“同版本号重构建”“本地无构建指纹”“分支领先未发版”场景如实提示可更新/未验证状态。每个目标版本/构建首次启动检查仅提醒一次，关闭后侧栏设置入口与设置「关于与更新」持续显示状态；用户确认后流式下载并校验 URL、文件大小与 SHA256。
- **独立更新与回退**：Mac 解析实际 `Astra.app` 并验证 Bundle Identifier；Windows 定位现有安装目录并复用 `Astra-Setup.exe --silent` 覆盖升级（构建与安装期校验不误杀独立更新 worker）。独立 worker 等待旧进程退出后备份和安装，失败恢复旧版，成功启动新版；运行中任务、后台命令、子 Agent、压缩或会话保存均阻止更新。构建生成同版本合并的 `Astra-update.json` 双平台校验清单。

---

### v0.10.2（2026-12-21 · 已发布）

- **工作目录分组彩色层级**（`static/styles.css`、`tests/test_ui_polish.py`）：为侧栏目录组头增加浅蓝紫底衬、当前目录浅色描边与深蓝文字/图标；悬停保持彩色，不影响折叠箭头、数量、运行中圆点及会话行样式。
- **长会话首屏真实布局置底**（`static/app.js`、`static/styles.css`、`tests/test_history_windowing.py`）：首屏最近 30 条窗口插入后临时使用 `content-visibility: visible`，强制读取真实 `scrollHeight` 并同步置底、同步滚动基线，下一帧恢复屏外渲染优化；布局令牌防止快速切换时旧回调影响新会话。修复屏外消息按 `96px` 估算、真实高度随后变化导致从窗口顶部自动下滑的问题，保留用户主动上翻与每批 20 条补渲染。

---

### v0.10.1（2026-12-20 · 已发布）

聚焦“功能正确性优先、交互流畅度第二”的全项目加固，不新增产品入口：
- **Agent 协议与压缩可靠性**：停止/失败保留已流式输出正文到 `session.messages`，新轮次自动补齐 assistant 占位避免连续 user；手动压缩期间占用会话并阻止新任务、切换、改名、删除与模型选择；插话/后台通知并入后重新检查压缩阈值；标题等待可被停止/插话即时打断。
- **后台任务、MCP 与子 Agent 故障收口**：日志监控异常时终止完整进程树；MCP stdio 请求把背压写入纳入总超时、限制 32 MB 单行、资源分页支持 `nextCursor` 且拒绝重复游标空转；子 Agent 初始化保存失败或启动前取消会释放并发槽位。
- **前端流畅度与竞态**：会话切换串行化并支持“当前→其他→当前”回切；提交/插话/压缩响应绑定发起会话，不污染新会话草稿；SSE 断线自动对账并清空后重放；长历史渲染批量抑制强制滚动布局；Thinking 增量按动画帧合批；流式正文按实测帧耗时自适应降频；未闭合 Markdown 行内标记从 O(n²) 降为线性；后台日志弹窗保留上翻位置并防止旧请求覆盖。
- **长会话渐进渲染**：首屏仅创建最近 30 条 transcript 记录的 DOM 与 Markdown 渲染；用户上翻至 `scrollTop <= 120px` 时每批补渲染更早 20 条，以零高度顶部哨兵为锚点校正滚动位置，保持当前阅读内容与自动跟底状态；补到最早记录后停止，实时 SSE 事件仍追加到最新尾部，完整 transcript 与模型上下文不受影响。
- **启动与文件 I/O**：会话启动摘要跳过全量消息修复与重复深拷贝；`read_file` / `list_files` 线程化避免阻塞事件循环；写文件保持同步边界确保取消后不会再改盘。
- **界面细节与 Mac 拖拽安装**：侧栏入口与弹窗统一更名为「设置」，保留内置工具、Skills、MCP、上下文压缩内容；重绘并放大编辑、删除、会话、发起新对话等操作图标，对齐 Agent 品牌符号与文字中心并强化品牌字号；任务视图下方固定圆形「返回会话」按钮，保留原会话与草稿；macOS DMG 同时包含 `Astra.app` 与指向 `/Applications` 的快捷方式，支持拖拽安装。
- **Windows WebView2 运行时收口**：显式收集 WebView2 托管程序集与 x64/x86/ARM64 原生加载器，保留 `_internal/webview` 运行时包；构建绿色版与安装载荷时分别校验必需文件，防止安装后因运行时缺失无法启动。

---

### v0.10.0（2026-12-20 · 已发布）

完成同一套源码的 macOS/Windows 桌面运行与高优先级安全、稳定性修复：
- **双平台桌面与安装产物**：Windows 继续 `edgechromium`/WebView2，macOS 使用 Cocoa/WKWebView；提供 Mac arm64 `dist/Astra.app` 与 `dist/Astra-macOS-arm64.dmg`，以及 Windows `dist/Astra/Astra.exe` 与 `Astra-Setup.exe`；macOS 支持零新增依赖系统通知，静态资源 SHA256 与零敏感内容规则覆盖两平台。
- **进程树完整清理**：前台命令、后台 job 与 MCP stdio 在 POSIX 使用独立进程组，停止、超时、插话、重连和退出时整组终止并有界收口，Windows `CREATE_NO_WINDOW` 与 `taskkill /F /T` 保持不变。
- **跨平台路径分类**：Windows 盘符/UNC 按 Windows 语义统一斜杠与大小写，POSIX 保留大小写，前后端分组、最近目录与高亮规则一致。
- **安装与卸载安全**：卸载前验证 Astra（并兼容旧 MyAgent）安装身份与危险路径，按固定所有权清单清理并保留无关文件，限制快捷方式和 `.astra`/旧 `.myagent` 删除边界，Windows 延迟自卸载只删除自身并仅移除空目录；安装/升级不再覆盖无法识别的旧程序。
- **Thinking 与双辅助模型**：删除思考摘要、分段调度与摘要事件，Thinking 默认折叠且可展开完整原文；压缩模型和标题模型均可独立跟随主模型或自定义，旧 `summary_*` 只迁移为压缩选择，标题选择默认跟随主模型。
- **标准 Mac 图标**：使用系统 `iconutil` 从标准 iconset 生成完整 Retina ICNS，修复 Dock/Finder 空白图标。
- **Astra 品牌迁移**：产品名由 MyAgent 统一改为 Astra，默认用户目录迁移为 `~/.astra` 并兼容旧 `~/.myagent`，环境变量以 `ASTRA_*` 为主并兼容 `MYAGENT_*`；构建产物统一为 `Astra.exe`/`Astra-Setup.exe`、`Astra.app`/`Astra-macOS-arm64.dmg`，安装升级兼容旧 MyAgent 元数据、快捷方式与注册表；GitHub 仓库更名为 `astra-agent`。

---

### v0.9.0（2026-12-19 · 已发布）

补齐长会话与复杂工具链续航能力（半窗自动全量压缩 + `/compact` 同会话无缝接力）：
- **上下文自动压缩、弹窗调节与 `/compact` 手动触发**（`app/compaction.py`、`app/context_usage.py`、`app/model.py`、`app/tasks.py`、`app/agent.py`、`app/main.py`、`app/schemas.py`、`static/`、`tests/test_compaction.py`）：
  - 在「内置工具与环境」弹窗新增第 4 标签页「上下文压缩」（`GET/PUT /api/compaction/config`，持久化至 `~/.myagent/config.json`）：默认开启，支持按窗口比例（默认 `50%`，对应 `1M` 大模型半窗 `512K`/`500K`）或按固定 Token 上限（如 `512000`）调节，自动校验不得低于「系统提示词与工具定义基础占用 + 4K」（且不低于 `8192 tokens`），过低时拦截并返回明确中文提示。
  - 在「提交新用户消息前」及「单任务工具调用完整闭合后、下一轮请求主模型前」两个安全边界自动检测；低于阈值零改动护住前缀缓存；达阈值后仅抽取真实会话历史（严格排除 `system_prompt`、`tools` 定义与旧图 Base64，突出高亮用户原话与工具输入/输出），配合专用交接总结提示词直调当前会话「思考摘要模型」浓缩为接力新起点；严格直调不回退截断，若摘要模型超上限或报错则保持原 `session.messages` 完整不动并停止当前任务。
  - 同一会话内无缝重置 `session.messages`、清空 `last_usage` 并递增 `compaction_epoch` 刷新后续 `cache_key`，完整保留 `session.transcript` 历史气泡并插入可折叠接力提示词卡片，推送 `context.compacted` 与 `context.usage` SSE；输入框 `/` 向上弹出菜单新增 `/compact` 快捷指令调用 `POST /api/sessions/{session_id}/compact` 手动执行。

---

### v0.8.0（2026-12-19 · 已发布）

补齐个人 Agent 标配扩展能力（`Skills` 渐进式披露体系 + `MCP` 标准协议客户端）：
- Skills 技能加载与渐进式披露（`app/skills.py`、`app/tools/skills.py`、`app/agent.py`、`app/main.py`、`static/`、`tests/test_skills.py`）：仅扫描全局 `%USERPROFILE%\.agents\skills\`（支持软链/联接）与项目 `<workspace>/skills/`（不扫描 `<workspace>/.agents/skills/`，同名项目覆盖全局）；严格执行三层渐进式披露——首轮 `system_prompt` 仅按序注入已启用技能的 `name`、`description` 与作用域（绝不预塞正文，已有会话冻结前缀保缓存），模型按需通过 `load_skill` 跨目录只读读取 `SKILL.md` 源文件并通过 `read_skill_resource` 仅在技能根目录内只读查看 `references/`/`scripts/`/`assets/`（守住 `read_file` 工作目录安全边界与子 Agent 不挂载原则）；支持 `/api/skills` 启停持久化、手动刷新与输入框 `/` 向上弹出菜单触发。
- 全局 MCP 客户端集成与健康探查自愈（`app/mcp.py`、`app/tools/mcp.py`、`app/subagents.py`、`app/agent.py`、`app/main.py`、`app/schemas.py`、`static/`、`tests/test_mcp.py`）：基于已有 `asyncio` + `httpx` 实现零新增依赖标准 JSON-RPC 2.0 MCP 客户端，仅读取全局 `~/.myagent/mcp.json`（不读项目 `.mcp.json`），完整支持 `stdio`（Windows `CREATE_NO_WINDOW` 无黑框）、`Streamable HTTP`（含 `Mcp-Session-Id`）与 `Legacy HTTP+SSE`（仅配 `url` 自动探测回退）以及 `Tools`（支持图片返回转存多模态递交）、`Resources`（`mcp_list_resources` / `mcp_read_resource`）与 `Prompts`；主 Agent 与子 Agent 均按任务快照调用 MCP 工具（子 Agent 仍禁递归）且计入上下文估算；开启态运行后台健康探查协程，进程崩溃或服务异常时自动清理并指数退避重启恢复，关闭开关或停服立即终止子进程树；接口与日志全程脱敏 `env`/`headers` 密钥；左下角统一三标签弹窗（`内置工具 / Skills / MCP`）提供启停开关、增删改（自动剥离 Windows 复制路径首尾引号并区分文件/目录错误）与 `mcpServers` JSON 导入（提供清晰中文格式引导），输入框 `/` 菜单按 Server 级展示已启用 MCP 服务。

---

### v0.7.1（2026-12-19 · 已发布）

聚焦长对话阅读回看后的快速归位体验优化：
- 修复旧版「流式正文输出」输出期间无法向上回看历史的缺陷（`static/app.js`、`docs/需求卡片/已实现需求/思考与渲染排版/v0.7.0-流式正文输出.md`）：补齐 `v0.1.0`/`v0.3.0` 遗留的滚底规则缺失，将 `shouldStickToBottom()` 从 `< 180px` 改为独立的意图驱动状态 `autoFollowBottom`；用户通过滚轮/触控/按键/拖动滚动条任意上翻（哪怕不足 `180px`）立即暂停跟底，同步修复 `showTyping()` 中途硬编码 `scrollBottom(true)` 抢滚动的问题，仅在手动向下滑回最底（`AUTO_REATTACH_THRESHOLD = 24px`）或点击「一键回到底部」按钮时恢复自动跟底续播。
- 对话流悬浮居中「一键回到底部」按钮（`static/index.html`、`static/styles.css`、`static/app.js`、`tests/test_scroll_bottom.py`）：在对话输入胶囊 `.composer` 正上方居中挂载圆形向下箭头按钮（`#scrollBottomBtn` + `#arrowDown`，层级 `z-index: 20` 低于工作目录/模型/上下文明细浮层）；按钮显隐沿用 `180px` 阈值（`SCROLL_BOTTOM_THRESHOLD`），空态欢迎页（`hero-mode`）或「任务」视图自动隐藏，点击瞬间直达最底部（`scrollTop = scrollHeight`）并隐藏按钮、恢复自动跟底，不清空草稿、不产生文本选区且不误抢输入框焦点；绑定 `scroll`、图片捕获 `load`/`error`、`transitionend`、`ResizeObserver` 及切换/新建会话同步钩子防止状态残留。

---

### v0.7.0（2026-12-16 · 已发布）

聚焦安全边界加固、会话恢复可靠性、图片刷新体验与任务完成主动提醒：
- 任务停止/崩溃后未闭合工具上下文自动修复（`app/sessions.py`、`app/tasks.py`、`app/agent.py`）：新增 `repair_unclosed_tool_calls` 与 `sanitize_loaded_messages`，在 `SessionStore._read_file`、`Session.from_dict` 加载历史会话及 `Session.close_running_tools`（覆盖 `AgentRunner.run` 的 `TaskStopped` / `CancelledError` / `ModelError` / 兜底异常分支）中，为所有未闭合的 `assistant.tool_calls` 按原序补齐结构化 JSON 错误消息（`role="tool"`），避免停止或异常重启后下一轮请求被模型接口拒绝。
- 绿色版零密钥产物边界（`tools/build_desktop.py`、`tests/test_installer.py`、`tests/test_desktop.py`）：将 `ENV_FILES` 收敛为仅 `(".env.example",)` 并新增 `sync_dist_env_files` 显式清理残留 `dist/MyAgent/.env`，确保绿色版与安装包均不携带构建机真实 `.env`，补充自动化校验测试。
- 工作区同名图片覆盖更新强防缓存与按消息快照保留（`app/main.py`、`app/attachments.py`、`app/tasks.py`、`app/agent.py`、`static/markdown.js`、`static/app.js`）：`GET /api/workspace/file` 改为直读校验后字节返回 `Response`（去除 `ETag`/`Last-Modified`，返回 `Cache-Control: no-store, no-cache, must-revalidate`、`Pragma: no-cache`、`Expires: 0`、`X-Content-Type-Options: nosniff` 并支持可选 `v` 参数）；`sanitizeImageUrl` 支持 `options.cacheBust`；前端流式期间为每条消息绑定独立 `data-img-bust` 令牌实时绕过缓存，并在每条助手消息定稿时由后端经 `snapshot_markdown_workspace_images` 将引用的工作区图片落盘为不可变附件快照（`image_snapshots` → `AttachmentStore`），使历史轮次画面与灯箱永远保留当轮图片不被后续覆盖篡改，新轮次自动展示最新磁盘图片。
- 会话任务结束多通道提醒（`app/desktop.py`、`static/app.js`、`static/styles.css`）：覆盖当前会话 SSE 终态与多会话并发后台轮询终态检测（按 `task_id` 去重，手动停止 `stopped` 不打扰）；任务完成或失败时发送页内 Toast 提示（后台并发会话支持一键点击跳转切回该会话）与 Web Audio 柔和提示音；窗口不在前台时，桌面版经 `DesktopBridge.notify_task_finished` 触发零依赖 Win32 `Shell_NotifyIconW`（`NIF_INFO`）系统通知与 `FlashWindowEx` 任务栏闪烁，Web 版触发浏览器 `Notification` 与页签 `document.title` 提示。

---

### v0.6.2（2026-12-16 · 已发布）

修复子 Agent 运行结束后输出未回传主 Agent 的缺陷，支持后台子 Agent 完成后自动唤醒主 Agent 继续回复：
- 子 Agent 输出回传主 Agent（`app/subagents.py`、`app/tools/subagents.py`、`app/agent.py`）：同步调用 `run_subagent` 时，子 Agent 最终输出作为工具返回值返回，并写入主 Agent 对话上下文供后续轮次读取；后台 `background=true` 子 Agent 进入终态时通过完成回调将名称、ID、状态与最终输出（失败时为明确错误）回传父任务/会话；`subagent_status` 继续返回完整 `result` 与错误信息。
- 自动唤醒与续跑边界（`app/tasks.py`、`app/main.py`、`static/app.js`）：父任务仍在运行时在安全边界将回传结果注入主 Agent 上下文并继续循环；父任务已结束且会话空闲时在同一会话创建内部续跑任务（不伪造用户消息气泡），按会话串行排队避免并发启动多个主任务；前端检测到续跑任务后自动续播 SSE；`stopped` 不触发自动唤醒，主任务停止仍联动终止子 Agent。
- 回归测试（`tests/test_subagents.py`、`tests/test_agent.py`）：覆盖同步结果回传、后台完成后自动唤醒主 Agent、失败/停止边界及现有并行、只读、持久化与清理行为回归。

---

### v0.6.1（2026-12-15 · 已发布）

修复多会话模式下不同会话共用同一全局模型配置的缺陷，实现会话级独立模型记忆与路由：
- 会话独立模型持久化与隔离路由（`app/tasks.py`、`app/model_manager.py`、`app/schemas.py`、`app/main.py`）：`Session` 新增 `model_selection` 字段随会话 JSON 独立落盘；`ModelManager` 新增 `resolve_session_selection`、`compute_updated_selection` 并支持按指定 `ModelSelection` 构造客户端与计算上下文窗口及面板数据；`GET /api/models` 与 `PATCH /api/models/selection` 支持 `session_id` 作用域（仅锁定目标运行中会话，修改时写入目标会话并同步更新新会话默认偏好），`POST /api/tasks`、`GET /api/state`、`POST /api/sessions/{id}/select` 与 `POST /api/session/new` 均按目标会话独立生效并路由模型请求。
- 前端模型选择器按会话实时同步（`static/app.js`）：`selectSession()`、`newSession()` 与 `deleteSession()` 收到服务端状态后自动调用 `applyModelState` 刷新主模型、思考强度、摘要模型与上下文环形微表；`saveModelSelection()` 与 `refreshModels()` 携带 `session_id` 操作当前会话，彻底隔离多会话并发与切换时的模型状态。

---

### v0.6.0（2026-12-15 · 已发布）

解除全局单任务运行限制，全面支持多会话同时并发运行与独立状态管理：
- 多会话并发任务引擎与模型快照隔离（`app/tasks.py`、`app/schemas.py`、`app/main.py`）：`TaskManager` 由单一 `current_task` 升级为按 `session_id` 索引的内存会话表 `_live_sessions` 与任务表 `_tasks_by_id` / `_session_tasks`（同会话保持互斥与运行中插话，跨会话支持最多 16 个会话同时执行，服务退出时通过 `stop_all_tasks()` 统一优雅终止）；`POST /api/tasks` 支持显式 `session_id` 与 `new_session` 参数，并在任务启动瞬间快照主模型与思考强度以保障并发期间子 Agent 默认模型不串扰；`/api/session/new` 与 `/api/sessions/{session_id}/select` 支持在任务运行中自由新建或切换会话，`/api/state` 与 `/api/subagents` 支持按 `?session_id=` 隔离查询以兼容浏览器多标签页。
- 前端多会话并发交互与实时状态同步（`static/index.html`、`static/styles.css`、`static/app.js`）：移除运行中新建与切换会话限制，切回运行中会话自动重连 SSE 续播流式进展并按会话保留未发送草稿与防快速切换乱序响应；左侧栏为全部运行中会话展示旋转弧线指示（工作目录分组折叠时亦显示呼吸圆点），禁止直接删除后台运行中会话；「任务」视图新增「运行中会话」卡片（`#runningSessionsList`）集中展示各并发会话的工作目录、工具计数与「切回查看」「停止」操作；仅在当前视图会话运行中锁定模型切换，切换到其他空闲会话即可独立切模型。

---

### v0.5.4（2026-12-14 · 已发布）

在底部会话输入栏落地「方案 A · 极简环形微表」实时上下文窗口使用程度展示，帮助用户实时掌握上下文余量与 Prompt 缓存命中状态：
- 上下文窗口解析与真值校准（`app/context_usage.py`、`app/magpie.py`、`app/model_manager.py`）：优先解析 Magpie `/v1/models` 中的 `context_window` / `context_length` 等元数据字段，缺失时按模型族（Gemini 1M、Claude/o 系列 200K、Kimi K2/K3 与 Step 256K、DeepSeek/GPT-4o/Qwen 等 128K）推断窗口上限并随主模型切换实时重算；结合模型实际返回的 `usage`（`prompt_tokens` / `completion_tokens` / `total_tokens` / `cached_tokens`）与增量消息轻量估算输出「系统提示与工具 / 对话历史 / 工具输出」三段构成。
- 会话持久化与实时 SSE 推送（`app/tasks.py`、`app/agent.py`、`app/main.py`）：`Session` 持久化最近一次 `last_usage`（含 `message_count` 锚点），`AgentRunner` 在用户提交、运行中插话、工具调用前后及回复定稿/停止时实时发布 `context.usage` SSE 事件，`/api/state` 与 `/api/session/new` 同步下发完整 `context_usage` 快照。
- 会话栏极简环形微表与明细面板（`static/index.html`、`static/styles.css`、`static/app.js`）：发送按钮左侧嵌入 `20×20` SVG 环形进度微表（常态只显净环；悬停、流式写入或水位 `>= 60%` 滑出百分比；流式期间带外缘波纹光环；`< 60%` 蓝色、`60%–84.9%` 琥珀、`>= 85%` 警示红），输入文字或附加截图时前端即时累加草稿预估 Token；点击微表向上弹出明细卡展示四色分段条、各段用量、Prompt 缓存命中率及临界状态「新开会话」快捷按钮。

---

### v0.5.3（2026-12-13 · 已发布）

针对长会话跨任务/跨重启的 Prompt 缓存路由漂移与前缀失效风险，加固客户端缓存亲和性与连接复用：
- 多维度会话粘性与统计兼容：`OpenAICompatClient.stream()` 在主对话请求体同时透传标准 `user=<cache_key>` 与 `prompt_cache_key`，`build_session_cache_headers` 新增代理安全的 `x-prompt-cache-key` 请求头（并对拒收 `user`、`prompt_cache_key` 或 `stream_options` 的严格上游按兼容顺序自动剥离重试并记录告警日志）；`_extract_usage_metrics` 补充兼容 StepFun 等在顶层返回 `usage.cached_tokens` 的响应格式，响应日志同步打印 `cache_key`。
- 会话级 `system_prompt` 冻结与有序模型目录：`ModelManager.describe_available_models()` 固定按 `(source, id)` 排序，防止 Magpie 重启或模型列表顺序波动；`Session` 持久化首轮生成的 `system_prompt` 与 `system_prompt_workspace`，在工作目录不变的情况下后续恢复或续聊严格复用冻结的系统提示词，彻底避免因模型目录增删导致历史会话前缀失效。
- HTTP Keep-Alive 客户端连接池复用：`ModelManager.build_client()` 按 `(main_endpoint, summary_endpoint, reasoning_effort, loop_id)` 缓存并复用 `OpenAICompatClient`（`AsyncOpenAI`）连接池，保持本地 Magpie 网关长连接稳定并在 FastAPI `lifespan` 关闭阶段经 `ModelManager.aclose()` 统一释放。

---

### v0.5.2（2026-12-13 · 已发布）

聚焦极简工作台视觉降噪、核心交互补全与动效体验打磨（采用「方案 A · 晨雾时间线」风格）：
- 晨雾时间线无框工具/THINKING 轻徽章与闭合纯色净环：移除工具调用与思考卡片的外框、右侧耗时文字（如 `✓ 成功 · 38ms`）及步骤间竖向连线；工具行以「运行态琥珀旋转开环弧线 / 终态绿红灰闭合纯色净环 + `15px` 大写轻徽章工具名 + 摘要」呈现，`THINKING` 行去除状态圆点并改用星标与带 `#brain` 大脑图标的 `15px` 柔紫轻徽章，全行与 `MyAgent` 保持 `13px/40px` 双轴对齐，AI 与用户输入输出提升至 `16px`；全站折叠与下拉指示统一替换为圆润 SVG 箭头（`#chevronDown` / `#chevronRight`）替代原生文本三角符。
- AI 回复内安全 Markdown 图片渲染：新增受工作目录安全边界与魔数校验约束的只读接口 `GET /api/workspace/file`（拦截路径逃逸、`.env` 与 `.svg`，附 `Cache-Control: no-cache` 与 `X-Content-Type-Options: nosniff`），并在 `static/markdown.js` 新增 `![alt](src)`（含折行写法 `![alt]\n(path)`）安全解析与渲染，支持工作目录本地图片、附件图片与 `http(s)` 图片直接内嵌模糊渐显预览及灯箱放大。
- 顶栏、侧栏极简收口与输入区集中配置：清空页面右上角（移除状态徽章与重复的「任务」按钮）；将工作目录选择移入对话输入区并仅显示当前末级文件夹名（悬停显示完整路径，桌面端支持原生选目录，网页端支持最近目录与手动输入）；侧栏左下角仅保留「内置工具与环境」一项（点击弹出居中毛玻璃弹窗）；对话区模型菜单整合主对话模型、分段式思考强度（Effort）、思考摘要模型选择与 Magpie 刷新按钮。
- 侧栏收起时顶栏实时重命名修复：点击顶栏标题编辑按钮或双击标题直接在顶栏原地展开生长下划线输入框，提交 `PATCH /api/sessions/{session_id}` 后同步更新顶栏与左侧会话列表。
- 已结束子 Agent 超 5 分钟自动清理：`SubAgentManager.list_for_session`（`SUBAGENT_FINISHED_TTL_SECONDS = 300.0`）与前端「任务」视图自动过滤并动态剔除已结束且闲置超过 5 分钟的子 Agent（卡片显示环形倒计时并在超时后平滑折起，同步更新角标），同时保留 `GET /api/subagents/{subagent_id}` 与 `subagent_status` 以便历史工具卡片回看只读详情。

---

### v0.5.1（2026-12-13 · 已发布）

新增运行中直接插话继续执行能力，同时严格保护既有 Prompt 上下文缓存：
- 运行中即时打断与上下文无损续接：新增 `POST /api/tasks/{task_id}/steer` 接口与 `task.steered` SSE 事件；Agent 运行中收到用户新消息时立即取消在途模型流或终止当前前台命令/子 Agent，保持此前全部 `session.messages` 前缀、`system` 提示词、`tools` Schema 与会话 `prompt_cache_key`/粘性请求头字节级不变，按需只增不改补齐流式片段/`reasoning_content` 或未闭合 `tool_call_id` 的 `interrupted_by_user` 回应后再追加用户新消息并无缝进入下一轮决策。
- 运行中无阻断输入交互：任务运行期间输入区、图片上传/粘贴/拖拽与发送按钮保持可用（模型切换与会话切换仍锁定以保护缓存一致），若提交瞬间任务恰好结束则自动回退至普通 `/api/tasks` 新轮次请求，刷新后完整恢复所有中途追加消息与中断记录。

---

### v0.5.0（2026-12-13 · 已发布）

新增主模型自主子 Agent 协作与「任务」视图只读进展追踪能力：
- 主模型自主派发与动态定义模型：为主模型新增 `run_subagent`（支持同步等待、同轮多子 Agent 并行与 `background=true` 后台模式）与 `subagent_status` 工具，系统提示词自动向主模型提供当前已注册模型列表；主模型可按需为每个子 Agent 指定任意已注册模型（Magpie 或直连配置）与可选思考强度，未指定则默认沿用当前主模型。
- 工具能力对等与零摘要模型调用：子 Agent 复用与主 Agent 完全一致的 6 个工作目录受限工具（`read_file` 含图片多模态展开、`write_file`、`list_files`、`run_command` 含前台/后台、`command_status`、`stop_command`）与多轮工具调用协议（不含子 Agent 工具防止嵌套递归）；子 Agent 全程不调用思考摘要模型与标题模型，仅保留原始 `reasoning_content` 供上下文回传与只读查看。
- 「任务」视图实时只读追踪与不可修改边界：新增 `subagent.started` / `subagent.updated` / `subagent.finished` SSE 事件、会话级持久化（`session.subagents`）与纯只读接口（`GET /api/subagents`、`GET /api/subagents/{subagent_id}`），不提供任何用户修改子 Agent 模型/配置/发消息的入口；「任务」视图新增「子 Agent 任务」区块与只读进展详情弹窗（含对话流快捷跳转与合并任务角标），停止主任务时自动联动终止运行中的子 Agent。

---

### v0.4.3（2026-12-12 · 已发布）

全面优化工作台界面布局与视觉体验，移除冗余的常驻右侧检查栏，重塑为 Gemini 风格极简双栏工作台：
- 纯白可折叠侧栏与底部设置浮层：左侧栏改为纯白极简风格并支持一键收起/展开；原右侧检查栏的主对话模型、思考强度、思考摘要模型、Magpie 网关刷新、内置工具清单与本地安全边界收纳至侧栏底部弹出的 `#settingsPopover` 浮层，消除多处信息重复与空闲长滚动条。
- 柔和浅天蓝空态居中画布与悬浮胶囊输入区：新建任务空状态采用浅天蓝弥散光晕并居中展示欢迎区与悬浮圆角胶囊输入条；进入对话后自动切换为宽屏清爽阅读流并将输入胶囊停靠底部，完整保留级联模型/思考强度弹出菜单、图片上传/粘贴/拖拽与周边点击聚焦体验。
- 「对话 / 任务」分段切换视图：输入胶囊正下方与顶栏提供「对话 / 任务」一键切换，将当前任务运行指标、环境摘要与后台长耗时任务卡片（含实时日志弹窗与一键停止）收纳至独立「任务」视图并显示实时运行角标。

---

### v0.4.2（2026-12-12 · 已发布）

修复多轮会话与连续工具调用场景下的 Prompt 缓存命中率掉零问题：
- 会话级 `prompt_cache_key` 与 Magpie 粘性路由头：`AgentRunner` 将持久化会话标识 `myagent-<session_id>` 透传至 `OpenAICompatClient.stream()`，主对话请求稳定携带 `prompt_cache_key` 以及 Magpie/网关识别的粘性会话请求头（`session_id`、`x-session-id`、`x-session-affinity`、`x-conversation-id`），同时隔离摘要与标题等辅助请求，避免干扰主会话缓存槽位；对拒收 `prompt_cache_key` 或 `stream_options` 的严格上游自动回退重试。
- 前缀字节级确定性与缓存命中观测：`ToolRegistry.definitions()` 缓存并按规范键序输出工具 JSON Schema，保持系统提示词、工具定义与历史消息前缀在同会话内严格只增不改；流式请求附加 `stream_options={"include_usage": True}` 并在后端日志记录 `prompt_tokens`、`cached_tokens` 与实时缓存命中率。

---

### v0.4.1（2026-12-12 · 已发布）

补齐离线数学公式与数学定义字符排版能力：
- 本地离线 KaTeX 数学公式渲染：内置 KaTeX 0.19.1 静态资源（`static/vendor/katex/`，含 JS、CSS 与离线字体并接入内容哈希防缓存），无需联网即可高质量渲染希腊字母、上下标、运算符、分式、矩阵与分段函数等 LaTeX 数学公式。
- 全语法支持与防误伤保护：`static/markdown.js` 在反斜杠转义与强调解析前优先解析行内公式（`\(...\)`、`$...$`）、块级公式（`\[...\]`、`$$...$$`，单行/多行）及常见数学环境（`\begin{aligned}`、`\begin{cases}` 等），支持在段落、标题、加粗、引用块、嵌套列表及表格（含表格内 `|` 与 `\|`）中正确排版与流式实时渲染；严格保护代码块、普通货币文本（如 `$100`、`$5-$10`）与流式未闭合公式，禁用 KaTeX `trust` 防止公式内 XSS，非法语法安全降级为转义文本。

---

### v0.4.0（2026-12-12 · 已发布）

全面增强工具执行与多模态交互能力：
- 后台长时间指令引擎与工具：`run_command` 新增 `background=true` 后台模式，新增 `command_status`（查看后台任务列表、实时日志尾部/字节偏移增量与可选短等待）与 `stop_command`（终止进程树）工具，后台日志持久化落盘至 `%USERPROFILE%\.myagent\jobs\`，Windows 全程静默无黑框且跨对话轮次独立运行；右侧检查器新增「后台任务」面板，支持查看实时日志弹窗与一键停止。
- `read_file` 图片读取与多模态上下文：`read_file` 自动识别工作目录内的 PNG/JPEG/WEBP/GIF/BMP 图片（单图上限 10 MB，严格遵循工作目录安全边界），自动存入 `%USERPROFILE%\.myagent\attachments\` 并经多模态 `image_url` 供模型视觉理解，工具卡片直接内嵌可点击放大的缩略图预览。
- 会话框发送图片与缩略图/大图预览：输入区新增上传图片按钮并支持 `Ctrl+V` 粘贴截图与拖拽图片（单条最多 6 张、支持纯图或图文混发），待发区、用户消息气泡与 `read_file` 卡片均支持缩略图与全屏灯箱大图预览；会话 JSON 仅保存轻量附件元数据不膨胀，刷新与切换历史会话完整恢复。

---

### v0.3.1（2026-12-12 · 已发布）

补齐多模型推理强度（Thinking effort）的可视化按模型配置能力：
- 级联 Model / Thinking effort 弹出选择器：输入区快捷模型切换升级为自定义级联弹出菜单，悬停或聚焦任意模型行时右侧自动展开该模型实际支持的 Thinking effort 子菜单（如 `Step 5` 支持 `Low / Medium / High / XHigh / Max`、`DeepSeek-V4.1-Flash` 支持 `None / Low / High / Max`、`Kimi K3.1 Pro` 支持 `Low / High / Max`），点击即可一步完成模型与 effort 切换；右侧「模型配置」面板同步提供「思考强度（Effort）」下拉框与「任务环境」回显。
- 按模型记忆 effort 与协议适配：`PATCH /api/models/selection` 与 `config.json`（`model_efforts`）按模型维度独立记忆并持久化上次选择的 effort，切回模型自动恢复；主对话请求严格透传所选 `reasoning_effort`，当选择 `none` 时同步发送关闭思考参数。

---

### v0.3.0（2026-12-12 · 已发布）

解除单一模型限制，全面对接本地 Magpie 网关并补齐正文流式实时体验：
- 本地 Magpie 网关自动对接：自动发现 `%USERPROFILE%\.config\magpie\gateway.json`（支持 `MAGPIE_BASE_URL` / `MAGPIE_API_KEY` 覆盖），通过 `/v1/models` 动态拉取已注册模型及 `reasoning_levels` 元数据，未启动 Magpie 时平滑回退原有 `.env` 直连配置。
- 主模型与思考摘要模型独立切换：新增 `GET /api/models` 与 `PATCH /api/models/selection` 接口及工作台模型选择器（右侧「模型配置」面板 + 输入区快捷主模型切换 + 刷新列表按钮），支持自由选择主对话模型与思考摘要模型（可选“跟随主模型”或指定任意已注册模型，标题生成复用摘要模型），选择结果持久化至 `%USERPROFILE%\.myagent\config.json` 且与工作目录记忆互不覆盖；任务运行中阻止中途切换（HTTP `409`）。
- AI 回复流式输出与实时 Markdown 渲染：模型正文增量通过 `model.message.started` / `model.message.delta` SSE 事件实时推送至前端，借助 `requestAnimationFrame` 节流逐帧渲染安全 Markdown 与光标指示；正文开始输出时自动提前提交剩余思考尾巴摘要，中途停止时保留已流式输出的文本。

---

### v0.2.1（2026-12-12 · 已发布）

聚焦桌面版实测体验修复：
- 命令工具后台无感执行：Windows 平台下 `run_command`（`cmd.exe`）与进程终止（`taskkill`）统一启用 `CREATE_NO_WINDOW`，彻底消除执行命令时弹出命令行黑框的问题。
- AI 输出与内容可选中复制：桌面窗口显式启用 `pywebview` 的 `text_select=True`，并在样式中确保对话消息、工具输出与思考原文均支持划词选中与复制。

---

### v0.2.0（2026-12-12 · 已发布）

本版本补齐产品正式迭代前的完整基线，具备离线安全富文本排版、多目录持久化会话记忆及独立 Windows 安装包交付能力：
- 模型输出 Markdown 渲染：新增零依赖离线渲染器 `static/markdown.js`，支持标题、加粗/斜体/删除线、行内与围栏代码、引用、多级嵌套列表、GFM 表格横向滚动与安全外链，原始 HTML 与危险协议全面转义防 XSS。
- 桌面端静态资源防缓存：`/static/*` 统一返回 `Cache-Control: no-store`，首页自动为静态资源注入内容 SHA256 版本号 `?v=<hash>`，彻底解决 WebView2 升级后命中旧磁盘缓存的问题。
- 统一用户数据目录：将 `.env`、`config.json`、`sessions\`、`logs\`、`webview\` 集中迁移至 `%USERPROFILE%\.myagent\`（支持 `MYAGENT_HOME` 测试隔离，自动平滑迁移旧 `%LOCALAPPDATA%\MyAgent\config.json`）。
- 会话持久化与工作目录分类：每个会话以独立 JSON 原子落盘，重启后完整恢复模型上下文与对话记录；侧栏按工作目录分组展示，支持折叠、切换恢复、删除与草稿式新建任务。
- 无思考自动标题与手动修改：新会话首条输入并行调用关闭思考模式的 `deepseek-flash` 自动生成简短标题并经 SSE 推送更新；支持侧栏与顶栏手动修改标题，修改后锁定不被自动标题覆盖。
- Windows 单文件图形安装包：新增零外部依赖安装包 `dist/MyAgent-Setup.exe`（含 `Uninstall.exe` 与 HKCU 注册表卸载项），支持选目录安装、自动识别旧版一键覆盖升级且完整保留 `.myagent` 数据；安装包载荷强制排除 `.env` 防止密钥泄露。

---

### v0.1.0（2026-12-10 · 已发布）

首个端到端本地可用版本，完成核心 Agent 闭环与原生桌面窗口形态：
- 本地工作台与工具闭环：FastAPI + SSE 本地服务、DeepSeek 兼容接口接入、Agent 主循环及四个受工作目录约束的内置工具（`read_file`、`write_file`、`list_files`、`run_command`），支持命令超时、输出截断、手动停止与刷新恢复。
- 思考过程分段摘要：接入 `deepseek-flash` 流式 `reasoning_content` 与多轮上下文回传；短思考（< 100 字）直显原文，长思考按 ~600 字结合标点分段并行生成 40 字内摘要并流式拼接，点击可展开完整原文。
- 对话交互打磨：用户消息右对齐气泡、思考行与工具行统一紧凑折叠样式、修复输入框周边点击产生长光标问题、内置 `.env` 加载。
- 原生桌面启动器：基于 `pywebview`（WebView2）+ PyInstaller 构建绿色版 `dist/MyAgent/MyAgent.exe`，支持屏幕 ~80% 自适应窗口、首次启动原生文件夹选择框、端口占用自动切换空闲端口与关窗退出。
