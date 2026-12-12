# MyAgent 版本控制文档

> 当前最新发布版本：`v0.4.2`（与 `app/__init__.py` 中的 `__version__` 保持一致）

## 1. 版本号与文档联动规则

采用语义化版本 `v主版本.次版本.修订号`（`vMAJOR.MINOR.PATCH`）：
- `MAJOR`：架构或产品形态重大升级。
- `MINOR`：新增面向用户的功能能力。
- `PATCH`：问题修复、交互优化或安全/稳定性加固。

与产品设计文档、技术文档的呼应规则：
1. 开启新版本迭代前，先在本文件登记目标版本（状态标为“规划中”或“开发中”）并列出该版本计划新增的能力清单。
2. 在 [产品设计文档](./product-design.md) 与 [技术文档](./technical-design.md) 中，本版本新增或调整的功能与技术方案使用**粗体**标注，与本文件对应版本的能力清单一一呼应。
3. 版本测试通过、完成安装包实测并正式发布后，将本文件该版本状态更新为“已发布”，同时将产品设计文档与技术文档中该版本的粗体条目转为正常字重，为下一版本留出干净基线。

## 2. 版本历史

| 版本 | 日期 | 状态 | 核心主题 |
|---|---|---|---|
| `v0.4.2` | 2026-12-12 | 已发布 | 修复多轮对话与连续工具调用的 Prompt 缓存命中率波动（粘性会话与 `prompt_cache_key`） |
| `v0.4.1` | 2026-12-12 | 已发布 | 支持离线 KaTeX 数学公式与 LaTeX 数学符号渲染 |
| `v0.4.0` | 2026-12-12 | 已发布 | 支持后台长时间指令（模型训练等）、`read_file` 读取图片与会话框发送/预览图片 |
| `v0.3.1` | 2026-12-12 | 已发布 | 新增按模型思考强度（Thinking effort）级联弹出菜单与按模型持久化记忆 |
| `v0.3.0` | 2026-12-12 | 已发布 | 对接本地 Magpie 多模型网关、独立选择思考摘要模型与 AI 回复流式实时渲染 |
| `v0.2.1` | 2026-12-12 | 已发布 | 修复桌面端命令工具弹出黑框窗口与 AI 输出文本无法选择复制的问题 |
| `v0.2.0` | 2026-12-12 | 已发布 | Markdown 安全渲染、静态资源防缓存、多目录持久化会话、自动/手动标题、`.myagent` 统一与 Windows 安装包 |
| `v0.1.0` | 2026-12-10 | 已发布 | 本地工作台闭环、思考流式分段摘要与原生桌面启动器 |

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
