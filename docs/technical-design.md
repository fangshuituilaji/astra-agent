# MyAgent 技术文档

> 当前基线版本：`v0.6.2` | **当前开发中版本：`v0.7.0`（对应 [产品设计文档](./product-design.md)、[版本控制文档](./version-control.md)、[测试文档](./testing.md)）**
>
> 写作约定：本文件是 MyAgent 的唯一详尽技术参考，完整记录系统架构、数据格式、协议约定、安全边界与构建机制。已落地实现的内容使用正常字重；后续版本新增或计划变更的技术设计使用**粗体**标注，并与版本控制文档中的对应版本条目相呼应；版本发布后转为正常字重。

## 1. 文档目标与核心闭环

本文档基于《MyAgent 产品设计文档》，详尽说明系统技术栈、模块划分、运行流程、持久化格式、安全渲染、防缓存策略、桌面启动器与 Windows 安装包实现，作为开发、排障与持续迭代的技术依据。

端到端运行闭环如下：

```text
用户选择主模型、思考摘要模型与工作目录并提交任务
  ├─ 新会话首条输入 → 并行调用所选摘要模型生成简短标题 → 落盘并推送 session.title_updated
  └─ 持久化用户消息至 ~/.myagent/sessions/<id>.json
        ↓
  流式调用 DeepSeek / 本地 Magpie 所选主模型（携带系统提示词 + 当前会话完整上下文 + 工具定义）
        ├─ 内部累积 reasoning_content，按 600 字结合标点分段并行调用摘要模型生成摘要并流式推送
        ├─ 模型请求工具 → 校验参数与工作目录边界 → 本地执行工具 → 落盘并回传结构化结果继续循环
        └─ 模型流式输出正文增量（model.message.started / model.message.delta）→ 前端逐帧离线安全 Markdown 渲染 → 落盘并推送终态 model.message
```

## 2. 技术栈

| 层次 | 选型 | 用途 |
|---|---|---|
| 后端语言 | Python 3.11+ | 实现 Agent 主循环、思考摘要、会话持久化、工具安全边界与桌面启动 |
| Web 框架 | FastAPI | 提供 HTTP REST API、静态页面、内容哈希注入与 SSE 推送 |
| ASGI 服务 | Uvicorn | 本地运行 FastAPI 服务（桌面模式下运行于后台线程） |
| 数据校验 | Pydantic v2 | 校验 API 请求体、会话重命名参数与工具参数/结果结构 |
| 模型 SDK | OpenAI Python SDK（`AsyncOpenAI`）+ `httpx` | 通过 OpenAI 兼容接口对接本地 Magpie 网关与 DeepSeek 直连配置，支持主对话流式输出与独立摘要/标题模型路由 |
| 前端 | 原生 HTML + CSS + JavaScript | 零框架单页工作台，Web 模式与桌面模式共用一套前后端代码 |
| Markdown 与公式渲染 | 原生离线模块 `static/markdown.js` + 内置 KaTeX（`static/vendor/katex/`） | 离线防 XSS 的递归下降 Markdown 解析与 LaTeX 数学公式排版渲染器 |
| 实时通信 | Server-Sent Events（SSE） | 实时推送任务状态、思考增量/摘要、会话标题更新、工具进度与模型回复 |
| 状态与会话存储 | 本地 JSON 文件（`%USERPROFILE%\.myagent\sessions\`）+ 进程内存 | 每个会话独立原子落盘，支持重启恢复记忆、按工作目录分类与随时切换 |
| 桌面窗口 | pywebview（Windows 固定 `edgechromium` / WebView2） | 原生窗口承载工作台，提供应用图标、原生标题栏与系统文件夹选择框 |
| 桌面与安装包打包 | PyInstaller + 标准库 `tkinter` | 构建绿色目录版 `dist/MyAgent/MyAgent.exe`（onedir）及单文件图形安装包 `dist/MyAgent-Setup.exe`（onefile） |
| 文件与进程控制 | Python 标准库（`pathlib`、`asyncio.subprocess`、`winreg` 等） | 文件读写、目录遍历、非交互子进程管理与 Windows 注册表/快捷方式写入 |

系统坚持零数据库服务、零前端构建链、零外网 CDN 依赖。模型密钥仅从环境变量或 `%USERPROFILE%\.myagent\.env` 读取，绝不进入前端、日志、仓库或安装包载荷。

## 3. 总体架构

```text
pywebview 原生窗口（WebView2） / 本地浏览器
  │  本地 HTTP（防缓存 + ?v=<hash>） / SSE
  ▼
FastAPI（app/main.py）
  ├─ NoCacheStaticFiles + 首页内容哈希注入（/static/*）
  ├─ REST 路由（/api/state、/api/models、/api/models/selection、/api/attachments/*、/api/jobs/*、/api/subagents/*（只读）、/api/tasks、/api/sessions/*）
  ├─ ModelManager（app/model_manager.py + app/magpie.py → ~/.config/magpie/gateway.json & ~/.myagent/config.json，支持主模型与子 Agent 动态模型解析）
  ├─ AttachmentStore（app/attachments.py → ~/.myagent/attachments/，魔数校验、宽高解析与按需 Data URI 展开）
  ├─ BackgroundJobManager（app/background_jobs.py → ~/.myagent/jobs/，跨轮次长耗时进程与落盘日志管理）
  ├─ SubAgentManager（app/subagents.py → 子 Agent 多轮工具执行循环、零摘要模型调用、主任务停止联动与会话持久化只读观测）
  ├─ TaskManager（app/tasks.py）
  │    ├─ SessionStore（app/sessions.py → ~/.myagent/sessions/*.json）
  │    └─ TaskRecord（事件队列、停止信号、子进程句柄、图片附件元数据）
  └─ AgentRunner（app/agent.py）
       ├─ OpenAICompatClient / DeepSeekClient（app/model.py：主模型流式正文与思考 / 独立摘要与标题模型）
       ├─ ThinkingTracker（app/thinking.py：累积、标点分段、并发摘要与降级）
       └─ ToolRegistry（app/tools/registry.py）
            ├─ 文件工具（app/tools/files.py：read_file（文本+图片）/ write_file / list_files）
            ├─ 命令工具（app/tools/commands.py：run_command 前台+后台 / command_status / stop_command）
            └─ 子 Agent 工具（app/tools/subagents.py：仅暴露给主模型的 run_subagent / subagent_status）
```

各层职责边界：
- 桌面启动器（`app/desktop.py`）：迁移旧配置、配置落盘日志、探测端口、后台线程启动 Uvicorn、轮询就绪后打开原生窗口，通过 `js_api` 暴露目录选择桥接，关窗时优雅停止服务。
- 前端工作台（`static/`）：只通过 HTTP/SSE 与后端通信，负责按目录渲染历史会话列表、内联修改标题、渲染 Markdown 回复、折叠展示思考与工具记录、处理停止/新建/切换与页面刷新恢复。
- API 层（`app/main.py`）：负责请求限流（2 MB 上限）、参数验证、静态资源防缓存与路由分发，不承载 Agent 决策逻辑。
- 会话与任务管理层（`app/tasks.py`、`app/sessions.py`）：按 `session_id` 独立调度与隔离多会话并发任务（同会话内保持互斥与中途插话，跨会话支持最多 `MAX_CONCURRENT_SESSIONS = 16` 个并发执行，服务关闭时通过 `stop_all_tasks()` 统一优雅终止），负责实时内存会话缓存（`_live_sessions`）、多会话持久化、崩溃残留态清理、目录分组、自由切换与并发改名保护。
- Agent Runner（`app/agent.py`）：编排模型调用、并发标题生成、思考追踪与工具执行循环。
- 思考摘要器（`app/thinking.py`）：管理流式 `reasoning_content` 缓冲、回看标点分段、并发信号量、超时与降级收尾。
- 工具注册与执行层（`app/tools/`）：提供 JSON Schema 定义、参数校验、真实路径越界检查与非交互子进程控制。
- 安装包引擎（`tools/installer_app.py`、`tools/build_installer.py`）：提供无密钥载荷打包、图形与静默安装/覆盖升级/卸载能力。

## 4. 项目结构

```text
myagent/
├─ app/
│  ├─ __init__.py             # 版本号 __version__（当前 0.6.2）
│  ├─ main.py                 # FastAPI 入口、防缓存静态服务、HTTP API（含附件、后台任务与只读子 Agent 观测）与 SSE
│  ├─ config.py               # 环境变量、~/.myagent 路径分层、原子 config.json 读写与旧配置迁移
│  ├─ context_usage.py        # 模型上下文窗口上限解析、本地轻量 Token 估算、usage 校准与分段快照构造
│  ├─ attachments.py          # 图片魔数校验、宽高解析、~/.myagent/attachments 持久化与 Data URI 展开
│  ├─ background_jobs.py      # 后台长耗时命令进程管理、~/.myagent/jobs 落盘日志与进程树终止
│  ├─ subagents.py            # 子 Agent 执行引擎、实时进展追踪、零摘要模型思考原文记录与持久化清理
│  ├─ magpie.py               # 本地 Magpie 网关自动发现（gateway.json）与 /v1/models 目录拉取
│  ├─ model_manager.py        # 多模型目录统一管理、主/摘要模型选择持久化与子 Agent 动态模型构建
│  ├─ desktop.py              # 桌面启动器、后台 Uvicorn 服务与 pywebview 原生窗口
│  ├─ schemas.py              # Pydantic 请求体（任务、重命名、模型选择）与工具数据结构
│  ├─ sessions.py             # ~/.myagent/sessions 独立 JSON 原子读写与目录分组
│  ├─ tasks.py                # Session / TaskRecord / TaskManager 状态管理
│  ├─ agent.py                # Agent 主循环、正文流式推送、同轮子 Agent 并行执行与并发标题任务编排
│  ├─ thinking.py             # 思考累积、标点分段、正文提前结算尾巴、并发摘要与降级
│  ├─ model.py                # OpenAICompatClient / DeepSeekClient 流式调用与多厂商推理参数适配
│  ├─ events.py               # SSE 事件模型与序列化
│  └─ tools/
│     ├─ base.py              # ToolContext、ToolError 与基础定义
│     ├─ registry.py          # 工具注册、参数校验与分发（区分主 Agent 注册表与子 Agent 基础注册表）
│     ├─ files.py             # read_file / write_file / list_files 与路径沙界校验
│     ├─ commands.py          # run_command 非交互执行、超时与进程树终止
│     └─ subagents.py         # run_subagent / subagent_status（仅暴露给主模型）
├─ static/
│  ├─ index.html              # 单页工作台模板（含 SVG 图标雪碧图）
│  ├─ styles.css              # 工作台、目录侧栏、思考/工具行与 Markdown 排版样式
│  ├─ markdown.js             # 离线安全 Markdown 与 LaTeX 数学公式渲染器（支持浏览器与 Node 双导出）
│  ├─ vendor/katex/           # 离线 KaTeX 0.19.1 静态资源（katex.min.js / katex.min.css / fonts）
│  └─ app.js                  # API/SSE 通信、会话分组交互与 DOM 渲染
├─ assets/
│  └─ icon.ico                # 应用与安装包窗口图标
├─ tools/
│  ├─ make_icon.py            # 生成多尺寸 Windows icon.ico
│  ├─ build_desktop.py        # 构建绿色版 dist/MyAgent/MyAgent.exe
│  ├─ installer_app.py        # 图形与静默安装 / 覆盖更新 / 卸载向导（tkinter）
│  └─ build_installer.py      # 一键构建绿色版 + 无密钥单文件 dist/MyAgent-Setup.exe
├─ MyAgent.spec               # 桌面绿色版 PyInstaller 配置（onedir）
├─ MyAgent-Setup.spec         # 单文件图形安装包 PyInstaller 配置（onefile）
├─ docs/
│  ├─ product-design.md       # 产品设计文档（精炼）
│  ├─ technical-design.md     # 技术文档（本文件，详尽）
│  ├─ version-control.md      # 版本控制文档（精炼）
│  └─ testing.md              # 测试文档（按功能域划分范围与验收标准）
├─ tests/
│  ├─ test_config.py
│  ├─ test_tools.py
│  ├─ test_agent.py
│  ├─ test_thinking.py
│  ├─ test_api.py
│  ├─ test_markdown.py
│  ├─ test_models.py
│  ├─ test_multimodal_jobs.py
│  ├─ test_subagents.py
│  ├─ test_steer.py
│  ├─ test_sessions.py
│  ├─ test_desktop.py
│  ├─ test_installer.py
│  ├─ test_docs.py
│  ├─ test_technical_design.py
│  ├─ test_context_usage.py
│  ├─ test_context_window_demos.py
│  ├─ test_concurrent_sessions.py
│  └─ support/fake_openai_server.py   # 支持流式思考、摘要、无思考标题与记忆回显的本地假模型
├─ requirements.txt
├─ requirements-build.txt
├─ .env.example
├─ AGENTS.md
└─ README.md
```

## 5. Agent 主循环

### 5.1 输入准备

每次任务启动时构造请求上下文：
- 动态生成的系统提示词（声明当前工作目录、工具使用规范、非交互命令约束与简洁中文总结要求）。
- 当前持久化会话中的完整 `session.messages` 历史消息（切回历史会话后可延续之前的对话上下文）。
- 工具注册表导出的 OpenAI Function Calling `definitions()`。
- 用户本次提交的任务文本 `prompt`。

### 5.2 执行步骤

1. `TaskManager.create_task` 解析目标会话（支持显式 `session_id`、新建草稿 `create_new_session` 或默认当前视图会话），校验目标会话未在运行中且总并发会话数未达 `MAX_CONCURRENT_SESSIONS`（16），设置会话工作目录并将其登记入 `_live_sessions` 与 `_session_tasks` / `_tasks_by_id`；若为新会话首条输入，则用首句截断设置临时标题并标记 `title_source = "pending"`，随后记录 `user` 展示项并立即落盘。`POST /api/tasks` 同时在任务启动瞬间快照主模型与思考强度传入闭包版 `subagent_model_factory`，避免并发期间切换其他会话模型污染运行中会话的子 Agent 默认继承。
2. `AgentRunner.run` 将任务切入 `running`，把 `{"role": "user", "content": prompt}` 追加到 `session.messages` 并落盘。
3. 若本轮是会话首条输入且 `title_source == "pending"`，异步派发并发标题任务（详见第 7 节），不阻塞主模型调用。
4. 进入主循环：流式调用 `DeepSeekClient.stream`，逐块接收 `reasoning_content`（交给 `ThinkingTracker`）、`content` 和 `tool_calls` 增量。
5. 本轮流结束后收尾 `ThinkingTracker.finish()`，检查停止信号。
6. 若模型返回 `tool_calls`：若有中间文本则先展示；将含 `content`、`tool_calls`、`reasoning_content` 的 `assistant` 消息写入 `session.messages` 并落盘；逐个校验路径/参数并执行工具，推送 `tool.started` 与 `tool.finished`，把结构化 JSON 结果以 `role="tool"` 追加到 `session.messages` 并落盘，回到第 4 步继续循环。
7. 若模型返回最终文本：将含 `content` 与 `reasoning_content` 的 `assistant` 消息写入 `session.messages`、记录展示项并落盘，推送 `model.message`；若异步标题任务仍在运行，最多优雅等待 2.5 秒使其落定并推送 `session.title_updated`（超时不阻塞，后台继续落盘）；最后发布 `task.completed` 结束任务。
8. 任意阶段捕获到 `TaskStopped` / `CancelledError` / `ModelError` / 兜底异常时，安全取消未完成的思考摘要与标题任务、关闭残余运行中工具卡片、落盘提示信息并发布对应终态事件，确保服务进程永不崩溃。**（`v0.7.0`）同时在 `Session.close_running_tools`（覆盖 `TaskStopped` / `CancelledError` / `ModelError` / 兜底异常分支）中联动调用未闭合工具上下文修复逻辑，自动为 `session.messages` 中尚未产生对应 `role="tool"` 回应的 `assistant.tool_calls` 补齐结构化 JSON 错误消息并落盘，确保停止或异常后下一轮对话请求满足模型接口协议。**

系统不设强制最大工具调用轮数，但用户在流式等待、摘要生成或子进程执行期间随时可通过停止按钮立即中断，也可直接发送新消息触发中途插话（`POST /api/tasks/{task_id}/steer`）。

### 5.3 运行中插话与 Prompt 缓存无损续接（Steer）

当任务处于 `pending` / `running` 状态时，用户无需点击「停止」，可直接通过输入区发送新消息（文本或图片）调用 `POST /api/tasks/{task_id}/steer`：
- 任务队列唤醒：`TaskRecord` 维护 `pending_steers` 队列与 `steer_event`，`TaskManager.steer_task` 入队新消息并立即终止当前阻塞的前台子进程，唤醒 `AgentRunner._await_or_stop` 抛出 `TaskSteered`（区别于 `TaskStopped`）。若任务在请求到达瞬间已进入终态，接口返回 HTTP `409`（`code="task_finished"`），前端自动回退为普通 `POST /api/tasks` 新一轮提交。
- 严格只增不改（Append-Only）保缓存：绝不改写、合并或删除此前 `session.messages` 中的任何历史消息，保持同会话 `cache_key=f"myagent-{session.id}"`、粘性会话请求头、系统提示词与冻结工具定义字节级不变，确保上游 Prompt 前缀缓存持续命中：
  - 若打断发生在模型流式生成阶段：立即关闭上游 HTTP 流、收尾已流式输出的文本并取消未完成摘要；若已有部分输出则追加对应 `assistant` 消息（携带已接收的 `reasoning_content`），若尚无输出且末尾为 `user` 消息则追加中断占位 `assistant` 消息（保证 DeepSeek 等严格交替厂商不报 HTTP 400），随后追加新的 `role="user"` 消息并立即进入下一轮请求。
  - 若打断发生在工具或子 Agent 执行阶段：立即终止前台子进程或关联子 Agent，将中断工具卡片标记为 `stopped`，为当前中断及本轮所有尚未执行的 `tool_call_id` 依次补齐 `interrupted_by_user` 的 `role="tool"` 回应（避免缺失 `tool_call_id` 导致 HTTP 400），若同批已完成 `read_file` 图片读取则一并附入新消息，随后追加新 `role="user"` 消息、广播 `task.steered` SSE 事件并立即发起下一轮流式请求。

## 6. 多模型网关对接（Magpie）、正文流式输出与思考分段摘要

### 6.1 本地 Magpie 网关发现与多模型路由（`app/magpie.py`、`app/model_manager.py`）

- 启动或刷新时（`MAGPIE_ENABLED=true`，运行时默认开启），`discover_magpie_gateway` 按优先级定位本地 Magpie 网关：`MAGPIE_BASE_URL` 环境变量覆盖 → 读取 `%USERPROFILE%\.config\magpie\gateway.json`（支持 `MAGPIE_GATEWAY_FILE` 测试隔离），规范化为 `http://<addr>/v1`。
- `fetch_magpie_catalog` 通过 `GET /v1/models`（可选携带 `MAGPIE_API_KEY`）拉取已暴露的对话模型列表（自动过滤 `embedding` / `image` / `video` / `audio` / `rerank` 等非文本对话模型），解析 `display_name`、`magpie_label`、`owned_by`、`reasoning`、`reasoning_levels`、`tool_call` 以及上下文窗口上限 `context_window`（通过 `extract_context_window` 与 `resolve_context_window` 优先读取元数据，缺失时按模型族回退推断并在 `models_payload()` 顶层输出）。
- 若 `.env` 中同时配置了 `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL`，该直连模型同步进入可选目录并在 Magpie 离线时作为自动回退源。
- 用户在工作台切换主对话模型、思考强度（`reasoning_effort`）与思考摘要模型时，`ModelManager.update_selection` 校验模型可用性及所选 effort 是否位于目标模型的 `reasoning_levels` 中（越界返回 HTTP `422`），经 `update_user_config` 原子合并写入 `%USERPROFILE%\.myagent\config.json` 的 `model_selection` 字段（含按模型维度记录的 `model_efforts` 映射，切回历史模型自动恢复该模型上次 effort，且与桌面 `workspace` 记忆互不覆盖），重启后自动恢复。

### 6.2 数据来源、多厂商参数适配与正文流式推送

- 主模型默认优先选择 Magpie 中的 `deepseek/deepseek-flash`（或首个可用 Magpie 模型；未连接 Magpie 时回退 `.env` 配置的 `deepseek-flash`）。
- `OpenAICompatClient.stream` 按模型来源、用户所选 `reasoning_effort` 与模型元数据适配参数：选中 `none`（如 `deepseek/deepseek-flash`）时发送 `reasoning_effort="none"` 且对 DeepSeek 模型附带 `extra_body={"thinking": {"type": "disabled"}}` 关闭思考；选中其他档位（`low` / `medium` / `high` / `xhigh` / `max`）时透传对应 `reasoning_effort`（DeepSeek 模型附带 `extra_body={"thinking": {"type": "enabled"}}`），并兼容读取 `delta.reasoning_content` 与 `delta.reasoning`。
- 正文流式输出：`stream` 通过 `on_content_delta` 回调逐块吐出 `delta.content`；`AgentRunner` 在收到首个正文增量时提前调用 `ThinkingTracker.flush_tail()` 提交剩余思考尾巴摘要（不阻塞正文流），同时推送 `model.message.started` 与逐块 `model.message.delta`（携带 `message_id`），流结束后推送终态 `model.message` 落盘；若运行中途停止，`_finalize_partial_stream` 将已流式输出的文本落盘保留。
- Prompt 缓存粘性与前缀稳定：`AgentRunner` 向 `OpenAICompatClient.stream()` 透传稳定的会话缓存键 `cache_key=f"myagent-{session.id}"`；客户端为主对话请求同时附加 `prompt_cache_key`、标准 `user` 字段、Magpie/网关粘性请求头（`session_id`、`x-session-id`、`x-session-affinity`、`x-conversation-id`、`x-prompt-cache-key`）以及 `stream_options={"include_usage": True}`（兼容采集 OpenAI `prompt_tokens_details.cached_tokens`、StepFun 顶层 `usage.cached_tokens` 与 DeepSeek `prompt_cache_hit_tokens` 并连同 `cache_key` 记入日志），若上游对 `prompt_cache_key`、`stream_options` 或 `user` 返回 `BadRequestError` 则按兼容顺序自动剥离重试（记录告警日志）同时保留粘性头；摘要与标题等辅助请求不携带主会话缓存键与 `user`；`ToolRegistry.definitions()` 缓存并按规范键序冻结工具 Schema，`ModelManager.describe_available_models()` 固定按 `(source, id)` 排序，且 `Session` 持久化首轮生成的 `system_prompt` 与 `system_prompt_workspace`（同工作目录跨重启/模型刷新严格复用），确保同会话前缀字节级稳定；`ModelManager.build_client()` 按 `(main_endpoint, summary_endpoint, reasoning_effort, loop_id)` 复用 HTTP Keep-Alive 客户端连接池并在服务退出时经 `aclose()` 统一关闭。
- 思考模式下不依赖 `temperature`、`presence_penalty`、`frequency_penalty`。

### 6.3 分段与触发规则

- 维护累积缓冲 `reasoning` 与指针 `summarized_upto`。
- 当未分段长度达到 `THINKING_SUMMARY_CHUNK_CHARS`（默认 600，按 Python 字符计数）时，在 `[summarized_upto + CHUNK_CHARS - 100, summarized_upto + CHUNK_CHARS]` 窗口内向前寻找最近分界符：中文句号 `。`、后接空白的英文句号、换行 `\n`。找到则切在其后，找不到则在 `CHUNK_CHARS` 处硬切。
- 切出片段长度大于 `THINKING_SUMMARY_THRESHOLD`（默认 100）时提交摘要任务；正文开始输出或流结束时结算剩余尾巴 `reasoning[summarized_upto:]`，同样仅大于阈值时摘要。
- 摘要并发由 `asyncio.Semaphore(THINKING_SUMMARY_CONCURRENCY)` 控制（默认 3）。

### 6.4 展示与独立摘要/标题请求

- 首次收到思考增量推送 `model.thinking.started`；累计长度未超阈值时推送 `model.thinking.delta`（支持短思考流式直显），超过阈值后切换为摘要模式不再推送原文增量。
- 摘要与标题请求由用户选定的「思考摘要模型」承担（`summary_mode="follow"` 时跟随主模型，`summary_mode="custom"` 时路由至指定 Magpie 或直连模型，亦支持 `THINKING_SUMMARY_MODEL` 环境变量默认指定）：
  - 直连模式与支持 `none` 思考档位的 Magpie 模型显式关闭思考（`reasoning_effort="none"` / `extra_body={"thinking": {"type": "disabled"}}`）；
  - 始终开启思考的模型自动选用最低档位（如 `low`）并放宽 `max_tokens`（≥ 1024）防止思考消耗完额度导致正文为空，若上游拒绝推理参数（HTTP 400）自动降级为标准请求重试一次。
- 每段完成后推送 `model.thinking.summary`（带 `chunk_index`），前端按序拼接；流结束与摘要收尾后推送 `model.thinking.finished`（携带完整原文与最终 `summary_status`：`streaming` / `completed` / `partial` / `failed` / `skipped` / `stopped`）。
- 终态前等待未完成摘要总超时 10 秒，超时片段标记 `failed`；单段或全部摘要失败均不影响主任务状态与原文展开。

### 6.5 上下文回传规则

- DeepSeek 思考模式要求：携带 `tools` 时，历史 `assistant` 消息必须包含 `reasoning_content` 字段，否则返回 HTTP 400。
- 因此 `DeepSeekClient.stream` 在本轮无思考时也返回空字符串 `""`，确保写入 `session.messages` 的每条 `assistant` 消息都携带 `reasoning_content`。
- 思考摘要仅写入界面展示记录 `transcript` 与 SSE，绝不写入 `session.messages`。

## 7. 会话持久化、工作目录分类与标题管理

### 7.1 独立 JSON 持久化存储（`app/sessions.py`）

每个非空会话独立保存为 `%USERPROFILE%\.myagent\sessions\<session_id>.json`（`session_id` 经正则 `^[A-Za-z0-9_-]{8,64}$` 校验防路径穿越）：

```json
{
  "version": 1,
  "id": "1f98dbe5d831463e8c0d2e09945db73d",
  "title": "读取本地目录并检查锁文件",
  "title_source": "auto",
  "workspace": "C:\\Users\\21526\\Desktop\\本地任务",
  "created_at": "2026-12-12T05:30:00.000Z",
  "updated_at": "2026-12-12T05:31:12.000Z",
  "tool_count": 2,
  "system_prompt": "...",
  "system_prompt_workspace": "C:\\Users\\21526\\Desktop\\本地任务",
  "model_selection": { "main_source": "magpie", "main_model": "deepseek/deepseek-flash", "reasoning_effort": "high", "summary_mode": "follow", "summary_source": null, "summary_model": null },
  "last_usage": { "prompt_tokens": 12400, "completion_tokens": 800, "total_tokens": 13200, "cached_tokens": 9600, "cache_hit_rate": 0.7742, "message_count": 4 },
  "messages": [ ... ],
  "transcript": [ ... ]
}
```

可靠性机制：
- 原子写入：先写入同目录临时文件 `.<id>.<pid>.<uuid>.tmp`，再通过 `os.replace` 原子覆盖目标文件，防止进程异常终止产生半写入坏文件。
- 坏文件容错：遍历加载时跳过无法解析或字段非法的 JSON 文件并记录告警日志，不影响其他会话加载。
- 崩溃残留清理：`sanitize_loaded_transcript` 在加载历史会话时将残留的 `tool.status == "running"` 和 `thinking.summary_status == "streaming"` 修正为 `stopped`，避免界面出现永久转圈卡片。**（`v0.7.0`）新增 `repair_unclosed_tool_calls` 与 `sanitize_loaded_messages`（`app/sessions.py`），在 `SessionStore._read_file` 与 `Session.from_dict` 加载历史会话时同步扫描全部携带 `tool_calls` 的 `assistant` 消息，在其紧邻的 `role="tool"` 连续响应块末尾为所有缺失 `tool_call_id` 按原调用顺序补齐结构化 JSON 错误消息（`{"ok": false, "data": {}, "error": {"code": "interrupted" / "stopped", "message": ...}, "duration_ms": 0}`），严格不修改已闭合的历史消息前缀。**
- 草稿态不落盘：启动默认或点击“新建任务”均进入草稿会话（`has_content = False`），直到用户提交首条消息才首次落盘，避免产生大量空会话文件。

### 7.2 工作目录分组规则

- 分组键由 `normalize_workspace_key` 计算（Windows 归一化斜杠与大小写，POSIX 归一化路径）。
- 展示名称优先取目录末级名称（`Path(workspace).name`）；若多个不同路径拥有相同的末级目录名（例如 `teamA/app` 与 `teamB/app`），自动附带父目录名消歧。
- 组内会话按 `updated_at` 倒序排列，分组间按组内最新 `updated_at` 倒序排列。

### 7.3 无思考自动生成标题与手动修改

- 自动标题调用 `DeepSeekClient.generate_title(first_prompt)`：
  - 复用 `DEEPSEEK_MODEL`（默认 `deepseek-flash`），显式携带 `extra_body={"thinking": {"type": "disabled"}}` 关闭思考，不带 `tools`，`temperature=0.2`、`max_tokens=48`、超时 15 秒。
  - 仅截取用户首条输入前 1000 字符，提示词要求输出 4–16 字中文标题（上限 20 字），不含引号、前缀与解释。
  - 返回文本经 `clean_session_title` 清洗：取首个非空行、去除 `标题：` / `会话标题：` 等前缀、剥离中英文引号/书名号及末尾句号感叹号、超长截断。
- 并发竞态与降级保护：
  - `title_source` 状态机：`draft` → `pending`（首条输入截断兜底）→ `auto`（模型生成成功）或 `fallback`（失败/超时/停止降级）；任意时刻用户手动改名即锁定为 `user`。
  - `TaskManager.apply_auto_title` 在写入前检查目标会话的 `title_source`，若已是 `user` 则直接放弃覆盖，确保用户修改绝对优先。
  - 手动改名通过 `PATCH /api/sessions/{session_id}`（支持空闲或运行中修改，长度 1–60 字符），立即持久化并同步更新侧栏与顶栏。

## 8. 工具协议与执行控制

### 8.1 内置工具定义

每个工具包含 `name`、`description`、`parameters`（JSON Schema）与异步 `handler`，统一返回结构：

```json
{
  "ok": true,
  "data": {},
  "error": null,
  "duration_ms": 12
}
```

| 工具 | 参数 | 返回核心数据 | 安全与上限约束 |
|---|---|---|---|
| `read_file` | `path` | 文本返回内容/编码/截断标志；图片返回 `kind="image"`、宽高、`mime_type`、`attachment_id` 与预览 `url` | 真实路径校验位于工作目录内；禁止读目录；文本 256 KB 截断；图片魔数校验（PNG/JPEG/WEBP/GIF/BMP）且上限 10 MB |
| `write_file` | `path`、`content` | 写入路径、字节数 | 真实路径及父目录创建不得越出工作目录；单次写入长度上限 |
| `list_files` | `path` | 条目列表（区分文件/目录/符号链接）、总数、截断标志 | 真实路径校验位于工作目录内；返回条目数上限 |
| `run_command` | `command`、`timeout_seconds`、`background`、`initial_wait_seconds` | 前台返回退出码/stdout/stderr；`background=true` 立即返回 `job_id`、PID、状态、初始日志与落盘日志路径 | 工作目录固定为当前工作区；`stdin=DEVNULL` 禁交互；Windows 统一 `CREATE_NO_WINDOW`；后台模式不受单轮超时限制（并发上限 16） |
| `command_status` | `job_id`（可选）、`tail_lines`、`offset`、`wait_seconds` | 单个后台任务状态、耗时、退出码、尾部或按字节偏移增量日志；不传 `job_id` 时返回全部后台任务列表 | 日志落盘于 `~/.myagent/jobs/<job_id>.log`，单次读取上限 64 KB；等待时间上限 30 秒 |
| `stop_command` | `job_id` | 终止后的任务状态与末尾日志 | Windows 调用 `taskkill /F /T /PID`（带 `CREATE_NO_WINDOW`）终止完整进程树；服务关闭时自动清理所有运行中后台进程 |
| `run_subagent` | `task`、`name`、`model`、`reasoning_effort`、`system_prompt`、`background` | 同步模式返回子 Agent 最终输出、所用模型、轮次、工具次数与耗时；`background=true` 立即返回 `subagent_id` 与初始状态，子 Agent 完成后自动回传最终输出并唤醒主 Agent 继续回复 | 仅暴露给主模型（子 Agent 仅使用 `build_subagent_registry()` 6 个基础工具防止递归）；并发上限 8；动态按 `ModelManager.build_subagent_client` 路由至主模型指定的任意已注册模型；跳过 `ThinkingTracker` 不调用摘要模型；对用户严格只读不可修改 |
| `subagent_status` | `subagent_id`（可选）、`wait_seconds` | 单个子 Agent 状态、当前步骤、最近工具与最终结果；不传 `subagent_id` 时返回当前会话全部子 Agent 列表 | 仅暴露给主模型；等待时间上限 60 秒 |

### 8.4 自主子 Agent 编排与只读约束（`app/subagents.py`、`app/tools/subagents.py`）

- 模型定义与隔离：主 Agent 系统提示词动态注入当前可用模型清单（ID、展示名、支持的 `reasoning_levels`），主模型在调用 `run_subagent` 时可指定 `model` 与 `reasoning_effort`（支持精确 ID、`source::id`、展示名与唯一后缀解析，留空则沿用当前主模型），通过 `ModelManager.build_subagent_client` 构造独立客户端与独立 `cache_key=f"myagent-sub-{subagent_id}"`。
- 工具能力对等与防递归：子 Agent 内部运行独立的多轮 OpenAI Function Calling 循环，复用与主 Agent 完全一致的 6 个基础工具（`read_file` 含图片多模态展开、`write_file`、`list_files`、`run_command` 含前台/后台、`command_status`、`stop_command`）、工作目录沙界校验、工具失败回传与 `reasoning_content` 上下文保留；子 Agent 工具集不含 `run_subagent` / `subagent_status` 防止嵌套递归。主模型在同一轮中发起多个 `run_subagent` 调用时，由 `AgentRunner._execute_parallel_subagent_tools` 并行执行并按原序回填结果。
- 零思考摘要模型调用：子 Agent 运行时不创建 `ThinkingTracker` 也不调用 `summarize()` / `generate_title()`，直接将流式 `reasoning_content` 原文记录在 `SubAgentRecord.transcript` 中供上下文回传与「任务」视图只读展示。
- 对用户只读与停止联动：后端仅暴露 `GET /api/subagents` 与 `GET /api/subagents/{subagent_id}` 只读查询接口（不提供任何用户修改模型、提示词、配置或发送消息的写接口），快照显式携带 `user_modifiable: false` 与 `uses_summary_model: false`；前端「任务」视图与详情弹窗不渲染任何可编辑控件。子 Agent 进展随会话原子持久化于 `session.subagents`（重启加载时经 `sanitize_loaded_subagents` 清理残留运行态并补齐 `finished_at`），并在用户停止主任务或应用关闭时联动终止子 Agent 及其前台子进程树。
- 超 5 分钟闲置自动清理：`SubAgentManager.list_for_session` 默认启用 `SUBAGENT_FINISHED_TTL_SECONDS = 300.0`，自动过滤已结束（`completed` / `failed` / `stopped`）且距 `finished_at` 超过 5 分钟的子 Agent（正在 `pending`/`running` 的任务永不剔除）；前端卡片同步展示环形倒计时并在超时后平滑折叠移出列表与角标；`SubAgentManager.get_detail`（`/api/subagents/{subagent_id}`）与主模型工具 `subagent_status`（传 `max_finished_age_seconds=None`）仍保留完整记录以供历史工具卡片回看。
- 后台子 Agent 完成回传与主 Agent 自动续跑：`SubAgentManager` 在后台子 Agent 进入终态时触发完成回调：`completed` 将完整 `result`、`failed` 将明确错误信息回传父任务/会话（`stopped` 不触发唤醒）。父任务仍在运行时，在工具/模型轮次安全边界把通知注入主 Agent 上下文并继续循环；父任务已结束且会话空闲时，在同一会话创建内部续跑任务（不产生用户消息气泡，沿用该会话 `model_selection` 与工作目录快照）；会话正忙时将通知排队，避免并发启动同会话任务。前端 `static/app.js` 自动检测续跑任务并重连 SSE 续播主 Agent 回复；只读接口、会话持久化、5 分钟清理与停止联动约束不变。

### 8.2 多模态图片上下文协议（`app/attachments.py`、`app/agent.py`）

- 图片上传（`POST /api/attachments`）与 `read_file` 读取到的图片均以原始文件落盘至 `%USERPROFILE%\.myagent\attachments\<id>.<ext>`（附 `<id>.meta.json`），会话 JSON 仅记录轻量附件元数据（`id`、`filename`、`mime_type`、`size_bytes`、`width`、`height`、`url`），避免原始 Base64 撑大历史会话文件。
- `AgentRunner._chat_messages()` 在发往模型前按需将携带 `attachments` 的消息动态展开为标准 OpenAI 多模态 `content: [{"type": "text", ...}, {"type": "image_url", "image_url": {"url": "data:<mime>;base64,..."}}]`。
- 当 `read_file` 读取到图片时，`role="tool"` 保持纯文本 JSON 结构（兼容所有 OpenAI 兼容厂商），紧随其后由 `AgentRunner` 追加一条轻量多模态 `role="user"` 消息向模型递交图片视觉内容。

### 8.3 任务状态机与停止控制

```text
pending → running → completed
                 ├→ failed
                 └→ stopped
```

- 停止操作幂等；终态不可逆。
- 命令在 Windows 通过 `cmd.exe /d /s /c`、POSIX 通过 `/bin/sh -c` 启动异步子进程；Windows 平台在启动命令及调用 `taskkill /F /T /PID` 终止进程树时统一传递 `creationflags=subprocess.CREATE_NO_WINDOW`，确保无控制台桌面版后台静默执行不弹出黑框窗口。

## 9. HTTP API 与 SSE 约定

### 9.1 HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/` | 返回注入内容哈希 `?v=<hash>` 的工作台 HTML（`Cache-Control: no-store`） |
| `GET` | `/static/{path}` | 返回静态资源（`NoCacheStaticFiles`，统一带 `Cache-Control: no-store`） |
| `GET` | `/api/state` | 获取指定（可选 `?session_id=`）或当前激活会话、任务快照、并发 `running_sessions`/`running_count`/`any_running`、版本、当前主/摘要模型与 Magpie 状态、`context_usage` 上下文窗口快照、工具列表、所有会话摘要与工作目录分组；指定 `session_id` 不存在返回 `404` |
| `GET` | `/api/models` | 获取可用模型目录（Magpie + 直连回退）、Magpie 连接状态与目标会话模型选择（支持可选 `?session_id=`，不存在返回 `404`）；传 `?refresh=1` 强制重新探测 Magpie `/v1/models` |
| `PATCH` | `/api/models/selection` | 按目标会话（支持 `session_id`，缺省作用于当前视图会话）热切换主对话模型、思考强度（`reasoning_effort`）与思考摘要模型（支持 `follow` / `custom`），写入目标会话 `model_selection` 并同步更新 `config.json`（含 `model_efforts`）作为新会话默认偏好；目标会话运行中返回 `409`，模型或 effort 不支持返回 `422` |
| `POST` | `/api/attachments` | 上传图片（支持原始二进制 `image/*` 或 JSON Base64，上限 10 MB，魔数校验），返回附件元数据与预览 `url` |
| `GET` | `/api/attachments/{attachment_id}` | 返回已持久化图片文件（带 `Cache-Control: private, max-age=3600`），供输入区/消息气泡/工具卡片预览与灯箱展示 |
| `GET` | `/api/workspace/file` | 受工作目录沙界约束的只读图片预览接口：经 `resolve_path` 防越界（`403`）、检查 10 MB 上限（`413`）及 `detect_image_info` 位图魔数校验（仅允许 PNG/JPEG/WEBP/GIF/BMP，拒绝 `.env`/`.svg` 等返回 `415`），**（`v0.7.0`）改为直读校验后最新字节通过 `Response` 返回（不附带 `ETag`/`Last-Modified`，杜绝 304 复用与 Windows 文件句柄占用），响应头固定为 `Cache-Control: no-store, no-cache, must-revalidate`、`Pragma: no-cache`、`Expires: 0`、`X-Content-Type-Options: nosniff`，并兼容可选防缓存查询参数 `v`** |
| `GET` | `/api/jobs` | 列出所有后台长时间命令状态、耗时、PID 与退出码 |
| `GET` | `/api/jobs/{job_id}/log` | 获取指定后台任务的最新日志尾部或按 `offset` 增量读取 |
| `POST` | `/api/jobs/{job_id}/stop` | 从工作台一键终止指定后台任务及其子进程树 |
| `GET` | `/api/subagents` | 只读列出指定（可选 `?session_id=`）或当前会话全部子 Agent 的摘要状态、主模型定义的模型、当前步骤与工具统计 |
| `GET` | `/api/subagents/{subagent_id}` | 只读获取指定子 Agent（支持可选 `?session_id=`）的完整配置、思考原文、工具调用时间线与最终输出（无任何用户写接口） |
| `POST` | `/api/tasks` | 提交任务（支持 `prompt`、`attachments`、显式 `session_id` 与 `new_session` 标志，允许纯图或图文混发）并启动执行（`202`）；目标会话运行中或总并发达 `MAX_CONCURRENT_SESSIONS`（16）返回 `409`，目标 `session_id` 不存在返回 `404`，配置缺失返回 `503` |
| `GET` | `/api/tasks/{task_id}/events` | 订阅任务 SSE 事件流，支持 `Last-Event-ID` 断点续传与 15 秒心跳 |
| `POST` | `/api/tasks/{task_id}/steer` | 任务运行中用户直接发送新消息（支持文本与图片附件），立即中断当前请求/工具并在保留前缀缓存的前提下追加上下文继续执行（`202`）；任务恰已结束返回 `409`（`code="task_finished"`）供前端自动回退 `/api/tasks` |
| `POST` | `/api/tasks/{task_id}/stop` | 幂等请求停止当前任务并终止子进程 |
| `POST` | `/api/session/new` | 进入新的空白草稿会话（已有运行中会话继续在后台执行并保留在 `_live_sessions`，历史保留在磁盘） |
| `GET` | `/api/sessions` | 获取所有持久化会话摘要（含实时 `running`/`task_id`/`status`）、`running_sessions` 并发摘要列表及按工作目录分组的 `workspace_groups` |
| `POST` | `/api/sessions/{session_id}/select` | 切换并加载指定历史或后台运行中会话（优先返回 `_live_sessions` 实时内存对象，不影响其他并发会话）；不存在返回 `404` |
| `PATCH` | `/api/sessions/{session_id}` | 手动修改会话标题（`{"title": "..."}`），优先同步更新实时内存会话并锁定 `title_source="user"` |
| `DELETE` | `/api/sessions/{session_id}` | 删除指定历史会话文件；若删除当前会话则切回草稿态；目标会话运行中（含后台运行）返回 `409` |

### 9.2 SSE 事件

事件统一包含 `type`、`task_id`、`timestamp`、`data` 四个字段及递增 `id`：

| 事件类型 | 触发时机 |
|---|---|
| `task.state` | 任务状态变更 |
| `task.steered` | 运行中收到用户中途新消息，已完成旧请求中断与上下文追加并准备继续执行 |
| `session.title_updated` | 首条用户输入触发的无思考模型标题生成完成 |
| `context.usage` | 会话启动、运行中插话、工具调用前后、回复定稿或异常/停止收尾时的实时上下文窗口占用与缓存命中快照 |
| `model.thinking.started` | 本轮首次收到思考增量 |
| `model.thinking.delta` | 短思考或未超阈值前的思考增量 |
| `model.thinking.summary` | 单段思考摘要完成或失败 |
| `model.thinking.finished` | 本轮思考结束，携带完整原文与摘要汇总状态 |
| `model.message.started` | 模型开始流式输出正文文本（携带 `message_id`） |
| `model.message.delta` | 模型正文文本流式增量（携带 `message_id` 与 `delta`），前端通过 `requestAnimationFrame` 逐帧渲染安全 Markdown |
| `model.message` | 模型中间文本或最终回复完成（含 `message_id` 时对流式消息定稿收尾） |
| `tool.started` | 工具开始执行 |
| `tool.finished` | 工具执行完成（成功或失败） |
| `subagent.started` | 主模型派发的子 Agent 开始运行（携带名称、定义模型、思考强度与初始状态） |
| `subagent.updated` | 子 Agent 执行进展更新（思考流、工具开始/完成、当前步骤或输出增量） |
| `subagent.finished` | 子 Agent 进入终态（完成、失败或随主任务停止），后台完成时触发主 Agent 自动续跑 |
| `task.completed` | 任务正常完成 |
| `task.failed` | 模型或运行异常导致任务失败 |
| `task.stopped` | 用户手动停止任务 |

## 10. 前端架构、Markdown 安全渲染与防缓存

### 10.1 界面布局与交互

- 纯白可折叠左侧栏：顶部四芒星渐变图标与收起按钮（`#collapseSidebar`），收起后顶栏自动显示展开按钮（`#expandSidebar`）；上方提供“发起新对话”胶囊按钮（运行期间随时可用，配合 `viewSwitchSeq` 防乱序响应与按会话草稿缓存 `sessionDrafts` 支持多会话无阻断自由切换）；中部为独立滚动的按工作目录分组历史会话区（使用圆润 SVG 折叠箭头 `#chevronDown`，分组头支持展开/收起、当前工作目录高亮、组内含运行中会话时展示呼吸圆点，每条会话支持运行中旋转弧线指示 `.session-running-spin` 并锁定运行项删除、点击切换恢复并重连 SSE 续播、悬停编辑图标或双击内联改名、删除）；左下角仅保留「内置工具与环境」入口（`#openToolsBtn`），点击弹出居中毛玻璃弹窗（`#toolsModal`）展示工具清单与本地安全边界。
- 极简顶栏与原地实时重命名：右上角完全留空；左上角仅展示当前会话标题（`#crumbTitle`）与编辑按钮（`#editCrumbTitle`），无论侧栏展开或收起，点击编辑按钮或双击标题均可直接在顶栏原地展开下划线生长输入框（`#crumbTitleInput`），提交后通过 `PATCH /api/sessions/{session_id}` 持久化并双向实时同步至侧栏。
- 对话区、无框流程行与悬浮胶囊输入：空状态（`.hero-mode`）采用柔和浅天蓝径向弥散光晕并居中展示欢迎语、快捷提示词与无硬边框悬浮胶囊输入区；进入对话后平滑切换为宽屏纯净阅读流，工具调用与 `THINKING` 思考行去除外框、耗时文本与步骤间竖向连线，以 `26px` 左侧轨道（中心 `13px`）与 `40px` 内容左边缘建立双基准像素对齐。工具行在 `.step-dot` 中以琥珀旋转开环弧线（`.step-spin`）表现运行态、以闭合纯色净环（`.step-ring`，绿=成功、红=失败、灰=已停止）表现终态，右侧承载 `15px` 大写轻徽章（`.tool-badge`）、参数摘要与 SVG 展开箭头；`THINKING` 行不渲染状态点，由星标直落左侧轨道，右侧以包含 `#brain` 大脑图标的 `15px` 柔紫轻徽章（`.thinking-badge`）与摘要文本承接，展开态支持自由划词复制；AI 回复、用户消息气泡与输入框统一采用 `16px` 排版字号。输入胶囊集中承载图片上传/粘贴/拖拽、工作目录胶囊（`#workspaceChip` 仅显示末级文件夹名，支持最近目录与桌面原生选择框）、统一模型弹层（`#modelPicker`，集中切换主对话模型、分段式思考强度、思考摘要模型与刷新列表）以及发送按钮左侧的极简上下文环形微表（`#ctxRingTrigger` 展示 `20×20` 进度圈、流式波纹与安全/琥珀/红色状态阶，实时累加草稿与待发图片预估 Token，点击弹出 `#ctxRingPopover` 四分段明细与缓存命中面板并在 `>=85%` 提供「新开会话」快捷按钮）。
- 「对话 / 任务」分段切换：输入区下方居中提供带平滑指示滑块的 `[ 对话 | 任务 ]` 分段切换胶囊，切换至 `#tasksView` 展示当前任务运行状态、工具调用计数、实时耗时、**运行中会话**总览卡片（`#runningSessionsList`，集中列出所有并发运行会话并提供「切回查看」与「停止」操作，存在后台运行会话时每 1.8s 自动轮询 `/api/sessions` 同步）、近 5 分钟内活跃/结束的子 Agent 任务卡片（带环形闲置倒计时与超时折叠清理）及后台长耗时任务列表（支持实时日志弹窗与一键停止）。
- **（`v0.7.0`）会话任务结束多通道提醒：覆盖当前激活会话（通过 SSE `task.completed` / `task.failed` 即时触发）与后台并发会话（通过 `/api/sessions` 轮询比对上一轮运行中会话的任务状态变化检测终态），并以 `notifiedTaskIds` 按 `task_id` 严格去重；用户手动停止（`stopped`）默认不弹窗不响铃打扰。完成或失败时：① 弹出页内 Toast 提示（展示会话标题与结果摘要，后台会话 Toast 支持一键点击切回对应会话）；② 通过 Web Audio API 合成轻柔双音提示（完成/失败区分音色，零外部音频依赖并静默容错）；③ 当窗口失焦、最小化或处于后台标签页时，桌面端调用 `window.pywebview.api.notify_task_finished(title, body, status)` 触发 Windows 系统通知与任务栏闪烁，浏览器端在用户交互后按需申请 `Notification` 权限弹出系统通知（点击聚焦窗口并跳转目标会话）并闪烁更新 `document.title`（窗口重新聚焦时自动恢复为 `MyAgent`）。**

### 10.2 离线安全 Markdown 与数学公式渲染器（`static/markdown.js`）

采用无占位符注入风险的逐行块级解析器 + 递归下降行内扫描器，并结合本地内置的 KaTeX 0.19.1（`static/vendor/katex/`）实现离线 LaTeX 数学公式渲染（同时支持浏览器 `window.MyAgentMarkdown` 与 Node.js `module.exports` 导出以便单元测试直接执行）：
- 块级语法：ATX 标题（`h1`–`h6`）、段落（段内换行保留 `<br>`，并自动合并折行图片语法 `![alt]\n(path)`）、围栏代码块（```` ``` ```` / `~~~`，含语言标识白名单校验）、块级数学公式（单行/多行 `\[...\]`、`$$...$$` 及常见 `\begin{env}...\end{env}` 数学环境，支持嵌套在引用块与列表项中，以 `.md-math-block` 容器提供超宽横向滚动）、水平分割线、递归引用块（`>` 内支持列表/代码/公式/嵌套引用）、多级嵌套有序与无序列表（支持空格与 Tab 缩进及 `<ol start>`）、GFM 表格（支持对齐列、跳过行内代码与数学公式内 `|`/`\|`、转义 `\|`、列数补齐截断与 `.md-table-wrap` 横向滚动）。
- 行内语法：多反引号行内代码（保留字面反斜杠如 Windows 路径且不触发公式渲染）、行内数学公式（`\(...\)`、`$...$` 以及嵌入行内的 `\[...\]`/`$$...$$`，在反斜杠转义与强调解析前优先识别，`$...$` 遵循非空白边界与后置非数字规则，避免误伤 `$100`、`$5-$10` 等货币文本）、反斜杠标点转义（含 `\$`）、图片 `![alt](src)`（经 `sanitizeImageUrl(raw, options)` 放行 `/api/attachments/...`、`/api/workspace/file?...`、`https://`/`http://` 及工作目录 PNG/JPEG/WEBP/GIF/BMP 路径并映射为 `/api/workspace/file`，**（`v0.7.0`）支持可选 `options.cacheBust` 为 `/api/workspace/file` 自动附加 `v=<token>` 防缓存参数（未传时保持原 URL 不变）；前端 `static/app.js` 在流式渲染期间为每条助手消息分配稳定的 `data-img-bust` 令牌以避免流式闪烁并绕过 Blink `MemoryCache`，后端通过 `snapshot_markdown_workspace_images`（`app/attachments.py`）在每条助手消息落盘与推送 `model.message` 时将引用的工作区图片保存为不可变 `AttachmentStore` 附件快照（持久化在 `transcript` 的 `image_snapshots` 中，绝不修改 `session.messages` 前缀缓存），前端定稿及历史恢复时按 `resolveImageUrl` 优先渲染该消息专属不可变快照，确保旧轮次图文与灯箱不被后续同名覆盖改写、新轮次立即呈现最新磁盘图片**，前端按原图比例内嵌渲染并支持灯箱放大）、粗斜体/粗体/斜体/删除线（`_` 与 `__` 严格词边界保护，避免误伤 `draw_framework.py` 等标识符；单 `~` 不误伤 `~$` 文件名；强调与链接扫描自动跳过公式区间）、安全外链 `[label](url)` 与自动链接 `<https://...>`。
- XSS 安全防御与容错：所有原始 HTML 标签在 `<` 处全部转义为实体；KaTeX 强制配置 `trust: false`、`strict: false`、`maxSize: 100`、`maxExpand: 1000`、`throwOnError: true`，禁止公式内 `\href{javascript:...}` 等不安全指令，流式未闭合公式不吞噬后续块级结构，非法公式语法安全降级为 `.md-math-fallback` 转义文本；URL 与图片地址经控制字符/引号剥离与白名单校验，拦截 `javascript:`、`vbscript:`、`data:`、`blob:` 与 `.svg` 等高危路径并降级为转义纯文本，不生成 `<a>` 或 `<img>` 标签；安全链接强制附加 `target="_blank" rel="noopener noreferrer"`；块级与行内解析均设最大递归深度 16 防止恶意嵌套栈溢出。
- 仅 `addAssistantMessage` 与流式渲染共用入口 `renderAssistantMarkdown` 调用 Markdown 渲染，渲染器缺失时自动回退 `textContent`；用户消息、思考行与工具输出全部使用 `textContent` 纯文本展示。

### 10.3 静态资源防缓存（穿透 WebView2 磁盘缓存）

桌面版 WebView2 启用了持久化存储目录，若静态资源无缓存头，Chromium 会基于 `Last-Modified` 触发启发式磁盘缓存，导致升级安装包后继续执行旧版 `app.js` / `styles.css`。系统采用双保险机制根治：
1. `NoCacheStaticFiles` 子类挂载 `/static`，为所有静态响应统一附加 `Cache-Control: no-store`。
2. `GET /` 动态计算 `vendor/katex/katex.min.css`、`vendor/katex/katex.min.js`、`styles.css`、`markdown.js`、`app.js` 内容的 SHA256 前 12 位并注入为 `?v=<hash>` 查询参数（如 `/static/app.js?v=fd09b411d017`），保证每次前端改动打包后自动穿透任意已存在的浏览器或 WebView2 历史缓存。

## 11. 配置项与路径分层

### 11.1 环境变量与 `.env` 加载优先级

`load_settings` 按以下优先级加载配置（高优先级非空值不被覆盖）：
1. 进程真实环境变量
2. `%USERPROFILE%\.myagent\.env`（若设置了 `MYAGENT_HOME` 则取 `%MYAGENT_HOME%\.env`）
3. `data_root() / ".env"`（兼容源码项目根目录或旧版 exe 同目录 `.env`）

| 配置项 | 说明 | 默认值 / 必需 |
|---|---|---|
| `MAGPIE_ENABLED` | 是否启用本地 Magpie 网关自动对接 | 运行时默认 `true` |
| `MAGPIE_BASE_URL` | 手动指定 Magpie OpenAI 兼容网关地址（覆盖 `gateway.json`） | 可选 |
| `MAGPIE_API_KEY` | Magpie 网关鉴权密钥（仅在网关启用 Gateway Key 时需要） | 可选 |
| `MAGPIE_GATEWAY_FILE` | 覆盖 Magpie `gateway.json` 路径（主要用于测试隔离） | `~/.config/magpie/gateway.json` |
| `DEEPSEEK_API_KEY` | DeepSeek 直连 API 密钥（无 Magpie 时必需） | 可选（回退直连必需） |
| `DEEPSEEK_BASE_URL` | DeepSeek 直连 OpenAI 兼容接口地址 | 可选（回退直连必需） |
| `DEEPSEEK_MODEL` | 直连主模型名（推荐 `deepseek-flash`） | 可选（回退直连必需） |
| `DEEPSEEK_REASONING_EFFORT` | 思考强度（`low` / `high` / `max`） | `high` |
| `THINKING_SUMMARY_MODEL` | 默认思考摘要模型 ID（工作台切换后以 `config.json` 为准） | 空（默认跟随主模型） |
| `THINKING_SUMMARY_ENABLED` | 是否启用思考摘要 | `true` |
| `THINKING_SUMMARY_THRESHOLD` | 触发摘要的单段最小字符数 | `100` |
| `THINKING_SUMMARY_CHUNK_CHARS` | 思考分段上限（需 > 100） | `600` |
| `THINKING_SUMMARY_MAX_CHARS` | 单段摘要目标字数 | `40` |
| `THINKING_SUMMARY_TIMEOUT_SECONDS` | 单段摘要超时秒数 | `30` |
| `THINKING_SUMMARY_CONCURRENCY` | 摘要最大并发数 | `3` |
| `MYAGENT_HOST` | 服务监听地址 | `127.0.0.1` |
| `MYAGENT_PORT` | 首选监听端口（1–65535） | `8000` |
| `MYAGENT_HOME` | 覆盖用户数据根目录（主要用于测试隔离） | `%USERPROFILE%\.myagent` |

### 11.2 三层路径模型与旧配置迁移

- `resource_root()`：打包后取 `sys._MEIPASS`，源码运行取项目根；仅用于读取只读静态资源 `static/`。
- `data_root()`：打包后取 `sys.executable` 所在目录，源码运行取项目根；用于默认初始目录定位与兼容回退读取 `.env`。
- `user_home_dir()`：优先取 `MYAGENT_HOME`，否则取 `Path.home() / ".myagent"`，集中存放全部用户级持久化数据：

| 路径 | 用途 |
|---|---|
| `%USERPROFILE%\.myagent\.env` | 模型与运行配置 |
| `%USERPROFILE%\.myagent\config.json` | 桌面端记住的工作目录 |
| `%USERPROFILE%\.myagent\sessions\<id>.json` | 持久化会话文件 |
| `%USERPROFILE%\.myagent\attachments\` | 上传与 `read_file` 读取的图片附件及元数据 |
| `%USERPROFILE%\.myagent\jobs\` | 后台长时间命令落盘日志文件（`<job_id>.log`） |
| `%USERPROFILE%\.myagent\logs\myagent.log` | 桌面模式运行日志 |
| `%USERPROFILE%\.myagent\webview\` | WebView2 持久化会话存储 |

桌面端首次启动（及安装包首次安装）时调用 `migrate_legacy_user_files`，若 `%USERPROFILE%\.myagent\config.json` 尚不存在，自动从旧版 `%LOCALAPPDATA%\MyAgent\config.json` 复制迁移，不删除旧目录。

## 12. 安全边界、错误处理与可观测性

- 网络监听：默认绑定 `127.0.0.1`，不直接暴露到局域网或公网。
- 文件边界：所有文件操作解析真实路径后强校验位于工作目录内，阻止 `..`、绝对路径、目录联接与符号链接逃逸。
- 命令边界：固定在工作目录非交互执行，强制超时与输出截断。
- 密钥安全：API Key 不进入前端、HTTP 响应、日志或安装包载荷；**（`v0.7.0`）绿色版构建目录（`dist/MyAgent/`）同样只包含 `.env.example` 模板并自动清除任何残留 `.env`，杜绝直接分享绿色版时泄露构建机密钥；**日志仅记录任务 ID、工具名、耗时、思考长度与摘要状态，不输出密钥、完整文件内容或思考原文。
- 异常降级：模型错误、流中断、摘要超时、标题生成失败与工具错误均有可读中文提示且隔离在单次任务内，不导致服务或窗口崩溃退出。

## 13. 桌面启动器与 Windows 单文件安装包

### 13.1 桌面窗口与服务生命周期（`app/desktop.py`）

- 窗口后端固定为 `pywebview` 的 `edgechromium`（WebView2），无浏览器地址栏、标签页或控制台；创建窗口时显式传入 `text_select=True`（覆盖 pywebview 默认禁用选择的策略），配合前端 `.text` / `.tool-body` / `.thinking-body` 的 `user-select: text`，确保 AI 输出与执行内容均可自由选中复制。
- 窗口标题 `MyAgent`，默认尺寸取主屏可用区域约 80%（最小 1024×640），背景色 `#f5f6f8`，带 `assets/icon.ico` 图标。
- 在导入 `app.main` 前先配置落盘日志写入 `%USERPROFILE%\.myagent\logs\myagent.log`，Uvicorn 传 `log_config=None` 复用根日志器，避免 `console=False` 下 `stderr` 报错。
- `pick_port` 优先尝试 `MYAGENT_PORT`，占用时自动分配空闲端口；后台线程运行 `uvicorn.Server` 并轮询 `GET /api/state` 返回 200 后才打开窗口；关闭窗口后 `Server.should_exit = True` 并等待后台线程退出。
- 通过 `DesktopBridge`（`js_api`）向前端暴露 `get_workspace_state()` 与 `choose_workspace()`，后者调用 `window.create_file_dialog(webview.FOLDER_DIALOG, ...)` 弹出原生文件夹选择框；首次启动（无已保存 `config.json`）自动弹出一次，选择结果持久化至 `%USERPROFILE%\.myagent\config.json`。**（`v0.7.0`）同时新增 `notify_task_finished(title, body, status)` 方法：当桌面窗口处于非激活或最小化状态时，在后台线程通过零依赖 Windows `ctypes` 调用 `Shell_NotifyIconW`（`NIF_INFO` 气球/系统通知）与 `FlashWindowEx`（任务栏闪烁提醒，窗口激活自动停止），全程静默容错不阻塞主线程与窗口关闭。**

### 13.2 绿色版与单文件图形安装包构建

- 绿色目录版（`MyAgent.spec` + `tools/build_desktop.py`）：PyInstaller `onedir`、`console=False`，显式收集 `webview`、`pythonnet`、`clr_loader` 资源并排除未使用的 Qt/GTK/tkinter，产出 `dist/MyAgent/MyAgent.exe`。**（`v0.7.0`）`tools/build_desktop.py` 将 `ENV_FILES` 收敛为仅 `(".env.example",)` 并通过 `sync_dist_env_files` 清理任何已存在的 `dist/MyAgent/.env`，保证绿色版目录零真实密钥。**
- 单文件图形安装包（`MyAgent-Setup.spec` + `tools/build_installer.py` + `tools/installer_app.py`）：
  1. 先构建绿色版 `dist/MyAgent/MyAgent.exe`，再由 `create_payload_zip` 压缩为 `build/installer_payload/MyAgent-payload.zip`，压缩时显式排除根目录 `.env`（仅保留 `.env.example`），彻底杜绝密钥泄露。
  2. PyInstaller `onefile`、`console=False` 打包 `tools/installer_app.py` 并内嵌 `MyAgent-payload.zip` 与 `icon.ico`，产出单文件 `dist/MyAgent-Setup.exe`。
  3. 图形向导基于标准库 `tkinter`，自动读取 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MyAgent` 识别新装或覆盖更新模式（默认目录 `%LOCALAPPDATA%\Programs\MyAgent`，免管理员权限）；全部字号采用整数，按 `winfo_reqheight()` 自适应高 DPI 窗口高度防止按钮裁切。
  4. 安装/更新流程：关闭运行中 `MyAgent.exe` → 清理旧 `_internal` 并安全防穿越解压载荷 → 复制自身为 `Uninstall.exe` → 初始化 `%USERPROFILE%\.myagent\`（绝不覆盖已有 `.env`、`config.json` 或 `sessions\`）→ 通过 `WScript.Shell` 创建桌面与开始菜单快捷方式 → 写入 HKCU 卸载注册表项与 `install_meta.json`。
  5. 卸载模式（由 `Uninstall.exe` 或 `--uninstall` 触发）：清理快捷方式、注册表与安装目录（自身目录通过隐藏延迟命令自删），默认保留 `%USERPROFILE%\.myagent\` 用户数据，仅在用户勾选时删除。
  6. 命令行静默参数：`--silent --dir <目录> [--no-shortcuts] [--no-launch] [--user-home <目录>] [--reg-key <测试键>]` 与 `--uninstall --silent ...`，用于全自动安装/升级/卸载实测。

## 14. 开发、测试与构建命令速查

```bash
# 安装运行与构建依赖
.venv/Scripts/pip install -r requirements.txt
.venv/Scripts/pip install -r requirements-build.txt

# 源码 Web 模式运行
.venv/Scripts/python -m app.main

# 源码桌面窗口模式运行
.venv/Scripts/python -m app.desktop

# 运行测试（聚焦测试域划分与验收标准详见 docs/testing.md）
.venv/Scripts/python -m unittest discover -s tests -q

# 一键构建绿色版 dist/MyAgent/MyAgent.exe 与单文件安装包 dist/MyAgent-Setup.exe
.venv/Scripts/python tools/build_installer.py
```

详细测试分层、按功能模块划分的聚焦测试范围与验收标准见 [测试文档](./testing.md)；历史版本演进与字重联动规则见 [版本控制文档](./version-control.md)。
