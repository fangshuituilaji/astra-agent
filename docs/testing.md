# MyAgent 测试文档

> 目标：指导日常修 Bug、局部优化与版本发布时的**按功能聚焦测试**，避免每次小改都做无针对性的全海量测试，同时明确每个功能域必须达成的验收目标与通过标准。

## 1. 测试分层与执行策略

| 级别 | 触发时机 | 执行内容 |
|---|---|---|
| L1 聚焦单元测试 | 每次修 Bug 或单模块优化 | 只运行改动涉及的功能域对应测试模块（见下表，通常 1–5 秒完成） |
| L2 聚焦浏览器/真机验证 | 涉及前端界面、交互、SSE、会话、桌面启动或安装包改动 | 仅针对本次改动所属功能域，通过内置浏览器 + 假模型或实测安装包跑对应场景 |
| L3 全量回归 + 打包实测 | 合并新功能、版本发布前、跨多模块底层改动（如 `app/main.py`、`app/config.py`、`app/tasks.py`） | 运行全量 `unittest`、核心端到端浏览器闭环、重新构建 `MyAgent.exe` 与 `MyAgent-Setup.exe` 并实测安装/启动 |

统一命令：
- 聚焦单测：`.venv\Scripts\python.exe -m unittest <测试模块名> -v`
- 全量单测：`.venv\Scripts\python.exe -m unittest discover -s tests -q`
- 假模型端到端服务：终端 1 运行 `.venv\Scripts\python.exe tests\support\fake_openai_server.py 8765`，终端 2 设置 `MYAGENT_HOME`（隔离临时目录）及 `DEEPSEEK_BASE_URL=http://127.0.0.1:8765/v1` 启动 `.venv\Scripts\python.exe -m app.main`。

## 2. 按功能划分的测试域、范围与验收标准

### 2.1 文件与命令工具（安全边界、读图与后台任务）

- 对应代码：`app/tools/files.py`、`app/tools/commands.py`、`app/tools/registry.py`、`app/tools/base.py`、`app/attachments.py`、`app/background_jobs.py`
- 聚焦测试：`tests.test_tools`、`tests.test_multimodal_jobs`
- 浏览器验证：涉及工具输出、图片上传/预览或后台命令面板改动时，使用假模型验证“上传图片预览与发送 + 灯箱放大 + 刷新恢复”、“`read_file` 读图与卡片缩略图预览”、“后台训练命令启动 → 右侧面板运行态 → 实时日志弹窗 → 一键停止”闭环
- 达成目标与通过标准：
  - `read_file`、`write_file`、`list_files` 对 `..`、绝对路径、目录联接与符号链接逃逸 100% 拒绝并返回 `path_outside_workspace`；`read_file` 正确识别 PNG/JPEG/WEBP/GIF/BMP 图片（解析宽高、落盘附件并按多模态 `image_url` 回传模型），伪造图片扩展名或超 10 MB 返回结构化错误。
  - `POST /api/attachments` 校验魔数与 10 MB 上限，会话 JSON 不存膨胀的原始 Base64；支持纯图片或图文混发。
  - 参数非法、文件不存在、目录当文件读、超长写入均返回结构化错误，不抛出未捕获异常。
  - `run_command` 固定在工作目录非交互运行，Windows 下启动命令与 `taskkill` 均携带 `CREATE_NO_WINDOW` 后台静默不弹控制台窗口，前台超时必终止子进程树；`background=true` 后台命令在对话结束后持续存活、日志落盘可经 `command_status` / `/api/jobs/{id}/log` 追踪并可经 `stop_command` / `/api/jobs/{id}/stop` 终止进程树。

### 2.2 Agent 主循环与思考分段摘要（含 Magpie 多模型、子 Agent 协作与流式输出）

- 对应代码：`app/agent.py`、`app/subagents.py`、`app/tools/subagents.py`、`app/model.py`、`app/magpie.py`、`app/model_manager.py`、`app/context_usage.py`、`app/thinking.py`、`app/events.py`
- 聚焦测试：`tests.test_agent`、`tests.test_subagents`、`tests.test_steer`、`tests.test_thinking`、`tests.test_models`、`tests.test_context_usage`
- 浏览器验证：涉及思考展示、模型切换、正文流式输出、子 Agent 派发、运行中插话或停止中断时，用假 Magpie 网关验证模型列表拉取、主模型/思考摘要模型独立切换、刷新持久化、“流式”场景、“短思考”、“停止”场景、“子Agent”场景、“后台子Agent完成后主Agent自动续跑”场景以及“插话”场景（确认运行中输入框保持可用，直接发新消息立即中断运行中工具/请求、展示新消息气泡并保留此前上下文继续完成、刷新可恢复）
- 达成目标与通过标准：
  - **（`v0.7.0`）任务在工具执行阶段触发手动停止（`TaskStopped`）、任务取消（`CancelledError`）或异常（`ModelError`/未知异常）时，`session.messages` 中全部未闭合的 `tool_call_id` 必须按原序自动补齐结构化 `role="tool"` 错误消息，确保停止后下一轮续聊请求不被模型接口拒绝。**
  - 运行中通过 `POST /api/tasks/{task_id}/steer` 发送新消息时，立即取消在途流式请求或终止运行中的工具/子 Agent，此前全部 `messages` 前缀、`system` 提示词、`tools` 定义与 `prompt_cache_key`/粘性请求头 100% 字节一致，且流式中断满足严格角色交替（保留 `reasoning_content`）、多工具中断闭合全部 `tool_call_id`；任务已结束时返回 `409`（`code="task_finished"`）供前端自动回退。
  - 主模型可通过 `run_subagent` / `subagent_status` 自主派发并定义子 Agent 模型与思考强度（支持同步、同轮并行与后台模式）；子 Agent 复用 6 个基础工具（不含子 Agent 工具防递归），全程零思考摘要模型调用（长思考保留原文），所有子 Agent 接口严格只读（写方法返回 `405`），进展持久化于会话并在主任务停止时联动终止；已结束且闲置超 5 分钟的子 Agent 自动从 `list_for_session` / `/api/subagents` 与「任务」列表/角标剔除，同时保留 `/api/subagents/{id}` 只读详情回看。
  - 子 Agent 最终输出完整回传主 Agent：同步调用 `run_subagent` 时，最终输出作为工具返回值返回并写入主 Agent 对话上下文，下一轮模型请求可读到 `result` 全文；后台 `background=true` 子 Agent 完成后自动唤醒同一会话主 Agent 继续回复（父任务运行中并入当前上下文继续执行；父任务已结束则在同会话创建不产生用户气泡的内部续跑任务，会话忙时排队不并发；失败回传明确错误，停止不唤醒），前端自动续播续跑任务，`subagent_status` 返回完整结果；原有并行子 Agent、只读接口、持久化、停止联动与 5 分钟清理行为不回归。
  - 自动发现 `~/.config/magpie/gateway.json`（或 `MAGPIE_BASE_URL`）拉取 `/v1/models`，过滤非对话模型；Magpie 离线时平滑回退 `.env` 直连配置。
  - 主模型、按模型思考强度（`reasoning_effort` / `model_efforts`）与思考摘要模型可独立选择（含“跟随主模型”与指定具体模型）并持久化至 `config.json`（与桌面工作目录互不覆盖），实际请求准确路由至对应模型并透传所选 `reasoning_effort`（选 `none` 时关闭思考）；任务运行中切换返回 `409`，非法模型或模型不支持的 effort 返回 `422`。
  - 同一会话多轮对话与连续工具调用的主对话请求稳定携带一致的 `prompt_cache_key`、标准 `user` 字段、粘性会话请求头（`session_id` / `x-session-id` / `x-session-affinity` / `x-conversation-id` / `x-prompt-cache-key`）以及字节级一致的前缀消息、会话冻结 `system_prompt`（跨重启与模型目录变动不变）、有序模型列表与工具 Schema，新建/切换会话自动更新缓存键，摘要/标题辅助请求不污染主会话缓存键与 `user`，兼容提取顶层 `usage.cached_tokens`，`ModelManager.build_client()` 复用同配置客户端连接池，且上游拒收 `prompt_cache_key` / `stream_options` / `user` 时自动回退重试成功。
  - AI 正文通过 `model.message.started` / `model.message.delta` / `model.message` 流式推送并实时 Markdown 渲染，中途停止保留已输出文本。
  - 单轮回复、多工具调用、工具失败回传与模型异常降级均正常进入对应终态，应用不崩溃。
  - 带工具的多轮请求每轮 `assistant` 消息均回传 `reasoning_content`（空思考传 `""`），摘要绝不写入 `session.messages`。
  - 思考分段严格遵守配置阈值（默认 100 字内直显、600 字上限回看标点分段、并发与超时受控），单段或全部摘要失败不影响主任务完成与原文查看，手动停止立即取消未完成摘要与子进程。

### 2.3 HTTP API、SSE 与防缓存

- 对应代码：`app/main.py`、`app/schemas.py`、`app/config.py`
- 聚焦测试：`tests.test_api`、`tests.test_config`
- 浏览器验证：涉及路由、SSE 或静态资源加载策略时，检查页面 Network 请求均带 `?v=<12位哈希>` 与 `Cache-Control: no-store`，且无控制台报错
- 达成目标与通过标准：
  - 任务冲突（`409`）、不存在任务/会话（`404`）、参数校验失败（`422`）、超限请求体（`413`）、配置缺失（`503`）均返回可读中文提示，API 密钥不出现在 HTML、响应体或日志中；`GET /api/workspace/file` 严格拦截目录穿越（`403`）与非位图/`.svg`/`.env` 文件（`415`），仅返回合法图片并附 `nosniff`，**（`v0.7.0`）且返回 `Cache-Control: no-store` 与无 `ETag`/`Last-Modified`，原地覆盖工作区图片后立即可读取到最新字节**。
  - `Last-Event-ID` SSE 断点续传与心跳正常，终态后连接正常关闭。
  - 配置加载严格遵循 `真实环境变量 > ~/.myagent/.env > 程序目录 .env` 优先级，支持 `MYAGENT_HOME` 隔离；`/` 与 `/static/*` 全部返回 `Cache-Control: no-store` 且资源带内容哈希。

### 2.4 模型输出 Markdown 渲染与前端交互

- 对应代码：`static/markdown.js`、`static/vendor/katex/`、`static/app.js`、`static/styles.css`、`static/index.html`
- 聚焦测试：`tests.test_markdown`（经 Node.js 真实执行 `static/markdown.js` 与离线 KaTeX）、`tests.test_context_window_demos`
- 浏览器验证：涉及前端任意改动必测；用假模型触发“Markdown”/“排版”、“公式”与“高上下文”场景，核对实时渲染、刷新恢复、离线 KaTeX 字体加载、会话栏上下文环形微表（草稿实时预估、流式更新、切换模型重算、临界预警与一键新开会话）与视觉无溢出；**（`v0.7.0`）核对原地覆盖工作区同名图片后新回复无需改名即可显示最新图片、旧轮次回复及刷新后仍各自保留当轮图片不被覆盖，以及当前/后台会话任务完成或失败时页内 Toast、后台跳转与页签标题提醒闭环（手动停止不触发打扰提示）**
- 达成目标与通过标准：
  - **（`v0.7.0`）`static/markdown.js` 的 `sanitizeImageUrl` 在传入 `options.cacheBust` 时为 `/api/workspace/file` 自动附加 `v=` 防缓存参数，未传时保持原格式；`static/app.js` 在流式渲染期保持单消息图片令牌稳定，后端通过 `image_snapshots`（`AttachmentStore`）按助手消息落盘不可变图片快照且不改写 `session.messages`，前端定稿与刷新恢复优先解析该消息专属快照，确保历史轮次图文与灯箱互不覆盖。**
  - **（`v0.7.0`）会话任务完成或失败时按 `task_id` 去重触发页内 Toast（后台并发会话支持点击切回）与柔和提示音，失焦时触发桌面通知/任务栏闪烁或浏览器系统通知与标题提示，手动停止不触发打扰提醒。**
  - 标题、段落换行、加粗/斜体/删除线、行内与围栏代码（含反斜杠路径与多反引号）、引用块、多级嵌套列表、GFM 表格（含对齐、代码与公式内 `|`/`\|`、转义 `\|`、横向滚动）、工作目录/附件图片 `![alt](src)`（含折行写法与灯箱放大）与安全外链均正确排版，标识符内下划线与单 `~` 不被误解析。
  - 行内数学公式（`\(...\)`、`$...$`）、块级数学公式（`\[...\]`、`$$...$$`、常见数学环境）及希腊字母/上下标/运算符在正文、表格、列表与引用块中均离线正常渲染，超宽块级公式支持横向滚动；代码块、货币文本（`$100`、`$5-$10`）与流式未闭合公式不被误伤，非法公式安全降级。
  - 原始 HTML（`<script>`、`<img>`、`<a>` 等）全部转义，KaTeX 强制 `trust: false` 拦截公式内危险指令，非白名单协议（`javascript:`、`data:`）与 `.svg` 不生成链接或图片，页面对话区零可执行恶意节点、零弹窗、零控制台报错。
  - 无框工具/思考行取消步骤间竖线与耗时文本：工具行前置运行态旋转弧线或绿/红/灰闭合纯色净环（`.step-ring`）及 `15px` 大写轻徽章工具名（`.tool-badge`），`THINKING` 行无状态点并以带 `#brain` 大脑图标的柔紫轻徽章（`.thinking-badge`）对齐呈现，AI 回复、用户气泡与输入框字号为 `16px`，全站采用 SVG 折叠箭头；顶栏右上角为空，左下角仅保留「内置工具与环境」弹窗；输入区集中显示末级目录名与主模型/强度/摘要模型/刷新配置；用户消息气泡、思考区与工具输出保持 `textContent` 纯文本；AI 输出、工具结果与思考原文均支持自由划词选中与复制；点击输入区周边空白焦点正常回到输入框，无不可输入长光标。

### 2.5 持久化会话、工作目录分类与标题管理（含多会话并发）

- 对应代码：`app/sessions.py`、`app/tasks.py`、`app/main.py`、`app/schemas.py`、`app/model.py`（`generate_title`）、`app/agent.py`、`static/app.js`
- 聚焦测试：`tests.test_sessions`、`tests.test_concurrent_sessions`
- 浏览器验证：涉及会话存储、标题、侧栏或多会话并发改动必测；准备两个临时工作目录（配合隔离 `MYAGENT_HOME`），完成“双目录建会话 → 不停止会话 A 直接新建并并发启动会话 B（切换模型不冲突）→ 侧栏双运行指示与「任务」视图运行中会话总览 → 切回续看/独立停止 A 且不影响 B 完成 → 自动/手动改标题 → 重启后端进程 → 刷新恢复双目录与标题 → 切换会话追问暗号验证上下文记忆”闭环
- 达成目标与通过标准：
  - 会话以独立 JSON 原子写入 `%USERPROFILE%\.myagent\sessions\`，非法会话 ID 拒绝、损坏文件自动跳过、异常中断残留的 `running`/`streaming` 状态加载时自动修正为 `stopped`，**（`v0.7.0`）且同步自动修复 `messages` 中未闭合的 `tool_call_id` 补齐结构化 `role="tool"` 错误消息**；点“新建任务”不产生空文件。
  - 支持最多 `MAX_CONCURRENT_SESSIONS`（16）个会话同时并发执行，同会话运行中重复 `POST /api/tasks` 返回 `409`（支持 `/steer` 插话），跨会话自由新建、切换、独立停止与独立删除（后台运行中会话禁止删除返回 `409`，空闲会话可正常删除）；每个会话独立保存 `model_selection`（主模型、思考强度、摘要模型），按 `session_id` 隔离切换、并发请求路由与上下文窗口重算，切回历史会话或重启后各自恢复，且不影响其他并发会话与子 Agent 默认继承；支持 `POST /api/tasks` 显式 `session_id`/`new_session` 与 `GET /api/state?session_id=` 多标签页隔离；应用关闭时自动停止全部并发任务。
  - 首条用户输入触发 `generate_title` 必须显式携带 `thinking: {"type": "disabled"}`，异步完成后通过 SSE 更新界面；失败静默降级不阻塞主任务；用户手动修改标题后锁定 `title_source="user"`（含后台运行中改名），异步自动标题绝不覆盖；侧栏收起时通过顶栏原地修改标题可实时保存并同步至侧栏列表。
  - 不同工作目录会话按归一化目录准确归类（同名末级目录附父目录区分），重启服务后切回会话自动同步工作目录并完整恢复多轮对话上下文。

### 2.6 桌面启动器与 Windows 安装包

- 对应代码：`app/desktop.py`、`MyAgent.spec`、`MyAgent-Setup.spec`、`tools/build_desktop.py`、`tools/build_installer.py`、`tools/installer_app.py`
- 聚焦测试：`tests.test_desktop`、`tests.test_installer`
- 真机验证（改动桌面壳、打包配置或发版时必跑）：
  - 构建 `dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe`，校验载荷不含 `.env` 且 `_internal/static/*` 与源码 SHA256 一致。
  - 非静默直接启动 `MyAgent-Setup.exe` 与 `Uninstall.exe` 确认图形窗口正常渲染、按钮完整且无 `Unhandled exception` 弹窗。
  - 使用隔离目录与独立测试注册表键实测“静默安装 → 启动安装版 `MyAgent.exe` 核对原生窗口与持久化会话加载 → 覆盖更新确认 `.myagent` 数据 100% 保留 → 静默卸载清理程序目录与注册表且默认保留 `.myagent` 数据”。
- 达成目标与通过标准：
  - 双击 `MyAgent.exe` 弹出无浏览器外壳、无控制台的原生窗口，启用 `text_select=True` 支持选中复制，尺寸自适应且 ≥ 1024×640，端口冲突自动切空闲端口，关窗进程退出码为 `0` 且端口释放；**（`v0.7.0`）`DesktopBridge.notify_task_finished` 可在后台安全调度 Win32 通知与任务栏闪烁并在异常环境静默降级**。
  - 安装包载荷 0 密钥泄露；**（`v0.7.0`）`tools/build_desktop.py` 仅复制 `.env.example` 并清理残留 `.env`，绿色版目录 `dist/MyAgent/` 与安装包载荷均经自动化测试校验不存在真实 `.env`**；覆盖更新不破坏 `.myagent/.env`、`config.json` 与 `sessions/`；安装与卸载图形界面零 `TclError` 或控件裁切。

### 2.7 文档一致性

- 对应代码：`docs/*.md`、`README.md`、`AGENTS.md`、`.env.example`
- 聚焦测试：`tests.test_docs`、`tests.test_technical_design`
- 达成目标与通过标准：
  - 四份核心文档（产品设计、技术、版本控制、测试）齐全，版本号与 `app/__init__.py` 一致，环境变量、模型名、接口路由、模块结构与当前实现一致，无过期的 MVP 矛盾表述。

## 3. 通用交付红线

无论运行 L1、L2 还是 L3，交付前均须满足：
1. 改动涉及的功能域对应测试 100% 通过，无新增控制台报错或未处理异常。
2. 所有自动化测试与端到端浏览器/安装包测试必须使用临时目录、独立 `MYAGENT_HOME` 与独立测试注册表键，不得污染用户真实的 `%USERPROFILE%\.myagent\` 或系统安装状态。
3. 本次改动对应创建清晰的中文 Git commit；若改动涉及运行代码、静态资源或打包脚本，同步重新构建并实测验证 `dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe`。
