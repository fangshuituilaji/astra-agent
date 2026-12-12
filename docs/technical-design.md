# MyAgent 技术文档

> 当前基线版本：`v0.2.1`（对应 [产品设计文档](./product-design.md)、[版本控制文档](./version-control.md)、[测试文档](./testing.md)）
>
> 写作约定：本文件是 MyAgent 的唯一详尽技术参考，完整记录系统架构、数据格式、协议约定、安全边界与构建机制。已落地实现的内容使用正常字重；后续版本新增或计划变更的技术设计使用**粗体**标注，并与版本控制文档中的对应版本条目相呼应；版本发布后转为正常字重。

## 1. 文档目标与核心闭环

本文档基于《MyAgent 产品设计文档》，详尽说明系统技术栈、模块划分、运行流程、持久化格式、安全渲染、防缓存策略、桌面启动器与 Windows 安装包实现，作为开发、排障与持续迭代的技术依据。

端到端运行闭环如下：

```text
用户选择工作目录并提交任务
  ├─ 新会话首条输入 → 并行触发无思考 DeepSeek 请求生成简短标题 → 落盘并推送 session.title_updated
  └─ 持久化用户消息至 ~/.myagent/sessions/<id>.json
        ↓
  流式调用 DeepSeek（携带系统提示词 + 当前会话完整上下文 + 工具定义）
        ├─ 内部累积 reasoning_content，按 600 字结合标点分段并行生成摘要并流式推送
        ├─ 模型请求工具 → 校验参数与工作目录边界 → 本地执行工具 → 落盘并回传结构化结果继续循环
        └─ 模型给出最终回复 → 落盘并推送 model.message → 前端以离线安全 Markdown 渲染展示
```

## 2. 技术栈

| 层次 | 选型 | 用途 |
|---|---|---|
| 后端语言 | Python 3.11+ | 实现 Agent 主循环、思考摘要、会话持久化、工具安全边界与桌面启动 |
| Web 框架 | FastAPI | 提供 HTTP REST API、静态页面、内容哈希注入与 SSE 推送 |
| ASGI 服务 | Uvicorn | 本地运行 FastAPI 服务（桌面模式下运行于后台线程） |
| 数据校验 | Pydantic v2 | 校验 API 请求体、会话重命名参数与工具参数/结果结构 |
| 模型 SDK | OpenAI Python SDK（`AsyncOpenAI`） | 通过 OpenAI 兼容接口流式调用 DeepSeek 主模型，以及非流式无思考调用摘要与标题生成 |
| 前端 | 原生 HTML + CSS + JavaScript | 零框架单页工作台，Web 模式与桌面模式共用一套前后端代码 |
| Markdown 渲染 | 原生离线模块 `static/markdown.js` | 零外部依赖、防 XSS 的递归下降 Markdown 解析与排版渲染器 |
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
  ├─ REST 路由（/api/state、/api/tasks、/api/sessions/*）
  ├─ TaskManager（app/tasks.py）
  │    ├─ SessionStore（app/sessions.py → ~/.myagent/sessions/*.json）
  │    └─ TaskRecord（事件队列、停止信号、子进程句柄）
  └─ AgentRunner（app/agent.py）
       ├─ DeepSeekClient（app/model.py：流式主回复 / 无思考摘要 / 无思考标题）
       ├─ ThinkingTracker（app/thinking.py：累积、标点分段、并发摘要与降级）
       └─ ToolRegistry（app/tools/registry.py）
            ├─ 文件工具（app/tools/files.py：read_file / write_file / list_files）
            └─ 命令工具（app/tools/commands.py：run_command 超时与进程树终止）
```

各层职责边界：
- 桌面启动器（`app/desktop.py`）：迁移旧配置、配置落盘日志、探测端口、后台线程启动 Uvicorn、轮询就绪后打开原生窗口，通过 `js_api` 暴露目录选择桥接，关窗时优雅停止服务。
- 前端工作台（`static/`）：只通过 HTTP/SSE 与后端通信，负责按目录渲染历史会话列表、内联修改标题、渲染 Markdown 回复、折叠展示思考与工具记录、处理停止/新建/切换与页面刷新恢复。
- API 层（`app/main.py`）：负责请求限流（2 MB 上限）、参数验证、静态资源防缓存与路由分发，不承载 Agent 决策逻辑。
- 会话与任务管理层（`app/tasks.py`、`app/sessions.py`）：保证同一时刻只运行一个任务，负责多会话持久化、崩溃残留态清理、目录分组、切换与并发改名保护。
- Agent Runner（`app/agent.py`）：编排模型调用、并发标题生成、思考追踪与工具执行循环。
- 思考摘要器（`app/thinking.py`）：管理流式 `reasoning_content` 缓冲、回看标点分段、并发信号量、超时与降级收尾。
- 工具注册与执行层（`app/tools/`）：提供 JSON Schema 定义、参数校验、真实路径越界检查与非交互子进程控制。
- 安装包引擎（`tools/installer_app.py`、`tools/build_installer.py`）：提供无密钥载荷打包、图形与静默安装/覆盖升级/卸载能力。

## 4. 项目结构

```text
myagent/
├─ app/
│  ├─ __init__.py             # 版本号 __version__（当前 0.2.1）
│  ├─ main.py                 # FastAPI 入口、防缓存静态服务、HTTP API 与 SSE
│  ├─ config.py               # 环境变量、~/.myagent 路径分层与旧配置迁移
│  ├─ desktop.py              # 桌面启动器、后台 Uvicorn 服务与 pywebview 原生窗口
│  ├─ schemas.py              # Pydantic 请求体与工具数据结构
│  ├─ sessions.py             # ~/.myagent/sessions 独立 JSON 原子读写与目录分组
│  ├─ tasks.py                # Session / TaskRecord / TaskManager 状态管理
│  ├─ agent.py                # Agent 主循环与并发标题任务编排
│  ├─ thinking.py             # 思考累积、标点分段、并发摘要与降级
│  ├─ model.py                # DeepSeek 流式调用、无思考摘要与无思考标题生成
│  ├─ events.py               # SSE 事件模型与序列化
│  └─ tools/
│     ├─ base.py              # ToolContext、ToolError 与基础定义
│     ├─ registry.py          # 工具注册、参数校验与分发
│     ├─ files.py             # read_file / write_file / list_files 与路径沙界校验
│     └─ commands.py          # run_command 非交互执行、超时与进程树终止
├─ static/
│  ├─ index.html              # 单页工作台模板（含 SVG 图标雪碧图）
│  ├─ styles.css              # 工作台、目录侧栏、思考/工具行与 Markdown 排版样式
│  ├─ markdown.js             # 零依赖离线安全 Markdown 渲染器（支持浏览器与 Node 双导出）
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
│  ├─ test_sessions.py
│  ├─ test_desktop.py
│  ├─ test_installer.py
│  ├─ test_docs.py
│  ├─ test_technical_design.py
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

1. `TaskManager.create_task` 校验无并发运行任务、设置会话工作目录；若为新会话首条输入，则用首句截断设置临时标题并标记 `title_source = "pending"`，随后记录 `user` 展示项并立即落盘。
2. `AgentRunner.run` 将任务切入 `running`，把 `{"role": "user", "content": prompt}` 追加到 `session.messages` 并落盘。
3. 若本轮是会话首条输入且 `title_source == "pending"`，异步派发并发标题任务（详见第 7 节），不阻塞主模型调用。
4. 进入主循环：流式调用 `DeepSeekClient.stream`，逐块接收 `reasoning_content`（交给 `ThinkingTracker`）、`content` 和 `tool_calls` 增量。
5. 本轮流结束后收尾 `ThinkingTracker.finish()`，检查停止信号。
6. 若模型返回 `tool_calls`：若有中间文本则先展示；将含 `content`、`tool_calls`、`reasoning_content` 的 `assistant` 消息写入 `session.messages` 并落盘；逐个校验路径/参数并执行工具，推送 `tool.started` 与 `tool.finished`，把结构化 JSON 结果以 `role="tool"` 追加到 `session.messages` 并落盘，回到第 4 步继续循环。
7. 若模型返回最终文本：将含 `content` 与 `reasoning_content` 的 `assistant` 消息写入 `session.messages`、记录展示项并落盘，推送 `model.message`；若异步标题任务仍在运行，最多优雅等待 2.5 秒使其落定并推送 `session.title_updated`（超时不阻塞，后台继续落盘）；最后发布 `task.completed` 结束任务。
8. 任意阶段捕获到 `TaskStopped` / `CancelledError` / `ModelError` / 兜底异常时，安全取消未完成的思考摘要与标题任务、关闭残余运行中工具卡片、落盘提示信息并发布对应终态事件，确保服务进程永不崩溃。

系统不设强制最大工具调用轮数，但用户在流式等待、摘要生成或子进程执行期间随时可通过停止按钮立即中断。

## 6. 思考过程与分段摘要

### 6.1 数据来源与协议

- 主模型默认使用官方思考模式模型 `deepseek-flash`（DeepSeek-V4.1-Flash-1017）。
- 主请求显式携带 `extra_body={"thinking": {"type": "enabled"}}` 与 `reasoning_effort`（默认 `high`，可选 `low` / `high` / `max`）。
- 通过 `getattr(delta, "reasoning_content", None)` 读取增量，未返回该字段时视为无思考，不创建思考行也不报错。
- 思考模式下不依赖 `temperature`、`presence_penalty`、`frequency_penalty`。

### 6.2 分段与触发规则

- 维护累积缓冲 `reasoning` 与指针 `summarized_upto`。
- 当未分段长度达到 `THINKING_SUMMARY_CHUNK_CHARS`（默认 600，按 Python 字符计数）时，在 `[summarized_upto + CHUNK_CHARS - 100, summarized_upto + CHUNK_CHARS]` 窗口内向前寻找最近分界符：中文句号 `。`、后接空白的英文句号、换行 `\n`。找到则切在其后，找不到则在 `CHUNK_CHARS` 处硬切。
- 切出片段长度大于 `THINKING_SUMMARY_THRESHOLD`（默认 100）时提交摘要任务；流结束时结算剩余尾巴 `reasoning[summarized_upto:]`，同样仅大于阈值时摘要。
- 摘要并发由 `asyncio.Semaphore(THINKING_SUMMARY_CONCURRENCY)` 控制（默认 3）。

### 6.3 展示与摘要请求

- 首次收到思考增量推送 `model.thinking.started`；累计长度未超阈值时推送 `model.thinking.delta`（支持短思考流式直显），超过阈值后切换为摘要模式不再推送原文增量。
- 摘要请求复用 `DEEPSEEK_MODEL`，显式传入 `extra_body={"thinking": {"type": "disabled"}}`，不带 `tools`，`temperature=0.2`，独立超时 `THINKING_SUMMARY_TIMEOUT_SECONDS`（默认 30 秒），要求输出不超过 `THINKING_SUMMARY_MAX_CHARS`（默认 40）汉字的单句摘要。
- 每段完成后推送 `model.thinking.summary`（带 `chunk_index`），前端按序拼接；流结束与摘要收尾后推送 `model.thinking.finished`（携带完整原文与最终 `summary_status`：`streaming` / `completed` / `partial` / `failed` / `skipped` / `stopped`）。
- 终态前等待未完成摘要总超时 10 秒，超时片段标记 `failed`；单段或全部摘要失败均不影响主任务状态与原文展开。

### 6.4 上下文回传规则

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
  "messages": [ ... ],
  "transcript": [ ... ]
}
```

可靠性机制：
- 原子写入：先写入同目录临时文件 `.<id>.<pid>.<uuid>.tmp`，再通过 `os.replace` 原子覆盖目标文件，防止进程异常终止产生半写入坏文件。
- 坏文件容错：遍历加载时跳过无法解析或字段非法的 JSON 文件并记录告警日志，不影响其他会话加载。
- 崩溃残留清理：`sanitize_loaded_transcript` 在加载历史会话时将残留的 `tool.status == "running"` 和 `thinking.summary_status == "streaming"` 修正为 `stopped`，避免界面出现永久转圈卡片。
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
| `read_file` | `path` | 文本内容、编码、截断标志 | 真实路径校验位于工作目录内；禁止读目录；读取字节上限截断 |
| `write_file` | `path`、`content` | 写入路径、字节数 | 真实路径及父目录创建不得越出工作目录；单次写入长度上限 |
| `list_files` | `path` | 条目列表（区分文件/目录/符号链接）、总数、截断标志 | 真实路径校验位于工作目录内；返回条目数上限 |
| `run_command` | `command`、`timeout_seconds` | 退出码、stdout、stderr、超时与截断标志 | 工作目录固定为当前工作区；`stdin=DEVNULL` 禁交互；独立超时与进程树终止；输出字节上限 |

### 8.2 任务状态机与停止控制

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
| `GET` | `/api/state` | 获取当前激活会话、任务快照、版本、模型、工具列表、所有会话摘要与工作目录分组 |
| `POST` | `/api/tasks` | 提交任务并启动执行（`202`），返回 `task_id`、`status`、`session`；任务运行中返回 `409`，配置缺失返回 `503` |
| `GET` | `/api/tasks/{task_id}/events` | 订阅任务 SSE 事件流，支持 `Last-Event-ID` 断点续传与 15 秒心跳 |
| `POST` | `/api/tasks/{task_id}/stop` | 幂等请求停止当前任务并终止子进程 |
| `POST` | `/api/session/new` | 进入新的空白草稿会话（已有历史保留在磁盘）；运行中返回 `409` |
| `GET` | `/api/sessions` | 获取所有持久化会话摘要及按工作目录分组的 `workspace_groups` |
| `POST` | `/api/sessions/{session_id}/select` | 切换并加载指定历史会话（含完整上下文与工作目录）；运行中返回 `409`，不存在返回 `404` |
| `PATCH` | `/api/sessions/{session_id}` | 手动修改会话标题（`{"title": "..."}`），锁定 `title_source="user"` |
| `DELETE` | `/api/sessions/{session_id}` | 删除指定历史会话文件；若删除当前会话则切回草稿态；运行中会话返回 `409` |

### 9.2 SSE 事件

事件统一包含 `type`、`task_id`、`timestamp`、`data` 四个字段及递增 `id`：

| 事件类型 | 触发时机 |
|---|---|
| `task.state` | 任务状态变更 |
| `session.title_updated` | 首条用户输入触发的无思考模型标题生成完成 |
| `model.thinking.started` | 本轮首次收到思考增量 |
| `model.thinking.delta` | 短思考或未超阈值前的思考增量 |
| `model.thinking.summary` | 单段思考摘要完成或失败 |
| `model.thinking.finished` | 本轮思考结束，携带完整原文与摘要汇总状态 |
| `model.message` | 模型产生中间文本或最终回复 |
| `tool.started` | 工具开始执行 |
| `tool.finished` | 工具执行完成（成功或失败） |
| `task.completed` | 任务正常完成 |
| `task.failed` | 模型或运行异常导致任务失败 |
| `task.stopped` | 用户手动停止任务 |

## 10. 前端架构、Markdown 安全渲染与防缓存

### 10.1 界面布局与交互

- 左侧栏：顶部新建任务按钮；中部独立滚动的按工作目录分组历史会话区（分组头支持折叠/展开、当前工作目录高亮、每条会话支持点击切换恢复、悬停编辑图标或双击内联改名、删除）；底部本地运行状态与模型显示。
- 顶栏：当前会话标题面包屑（带快捷编辑按钮）、运行状态徽章、工作目录输入框及桌面端原生“选择”按钮。
- 对话区：用户消息右对齐纯文本气泡；左侧依次按时间流渲染紧凑思考行、折叠工具行与 Markdown 渲染的模型回复；底部输入框处理周边空白点击防长光标、`Enter` 发送与 `Shift+Enter` 换行。
- 右侧检查器：展示任务状态、工具调用计数、实时耗时、任务环境与工具清单。

### 10.2 离线安全 Markdown 渲染器（`static/markdown.js`）

采用零外部依赖、无占位符注入风险的逐行块级解析器 + 递归下降行内扫描器（同时支持浏览器 `window.MyAgentMarkdown` 与 Node.js `module.exports` 导出以便单元测试直接执行）：
- 块级语法：ATX 标题（`h1`–`h6`）、段落（段内换行保留 `<br>`）、围栏代码块（```` ``` ```` / `~~~`，含语言标识白名单校验）、水平分割线、递归引用块（`>` 内支持列表/代码/嵌套引用）、多级嵌套有序与无序列表（支持空格与 Tab 缩进及 `<ol start>`）、GFM 表格（支持对齐列、跳过行内代码内 `|`、转义 `\|`、列数补齐截断与 `.md-table-wrap` 横向滚动）。
- 行内语法：多反引号行内代码（保留字面反斜杠如 Windows 路径）、反斜杠标点转义、粗斜体/粗体/斜体/删除线（`_` 与 `__` 严格词边界保护，避免误伤 `draw_framework.py` 等标识符；单 `~` 不误伤 `~$` 文件名）、安全外链 `[label](url)` 与自动链接 `<https://...>`。
- XSS 安全防御：所有原始 HTML 标签在 `<` 处全部转义为实体；URL 经控制字符剥离与白名单正则 `^(https?:\/\/|mailto:)` 校验，非白名单协议（`javascript:`、`data:` 等）降级为转义纯文本，不生成 `<a>` 标签；安全链接强制附加 `target="_blank" rel="noopener noreferrer"`；块级与行内解析均设最大递归深度 16 防止恶意嵌套栈溢出。
- 仅 `addAssistantMessage`（实时 SSE 与刷新恢复共用入口）调用 Markdown 渲染，渲染器缺失时自动回退 `textContent`；用户消息、思考行与工具输出全部使用 `textContent` 纯文本展示。

### 10.3 静态资源防缓存（穿透 WebView2 磁盘缓存）

桌面版 WebView2 启用了持久化存储目录，若静态资源无缓存头，Chromium 会基于 `Last-Modified` 触发启发式磁盘缓存，导致升级安装包后继续执行旧版 `app.js` / `styles.css`。系统采用双保险机制根治：
1. `NoCacheStaticFiles` 子类挂载 `/static`，为所有静态响应统一附加 `Cache-Control: no-store`。
2. `GET /` 动态计算 `styles.css`、`markdown.js`、`app.js` 内容的 SHA256 前 12 位并注入为 `?v=<hash>` 查询参数（如 `/static/app.js?v=fd09b411d017`），保证每次前端改动打包后自动穿透任意已存在的浏览器或 WebView2 历史缓存。

## 11. 配置项与路径分层

### 11.1 环境变量与 `.env` 加载优先级

`load_settings` 按以下优先级加载配置（高优先级非空值不被覆盖）：
1. 进程真实环境变量
2. `%USERPROFILE%\.myagent\.env`（若设置了 `MYAGENT_HOME` 则取 `%MYAGENT_HOME%\.env`）
3. `data_root() / ".env"`（兼容源码项目根目录或旧版 exe 同目录 `.env`）

| 配置项 | 说明 | 默认值 / 必需 |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥 | 必需（无默认值） |
| `DEEPSEEK_BASE_URL` | OpenAI 兼容接口地址 | 必需（无默认值） |
| `DEEPSEEK_MODEL` | 主模型名（同时用于摘要与标题） | 必需（推荐 `deepseek-flash`） |
| `DEEPSEEK_REASONING_EFFORT` | 思考强度（`low` / `high` / `max`） | `high` |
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
| `%USERPROFILE%\.myagent\logs\myagent.log` | 桌面模式运行日志 |
| `%USERPROFILE%\.myagent\webview\` | WebView2 持久化会话存储 |

桌面端首次启动（及安装包首次安装）时调用 `migrate_legacy_user_files`，若 `%USERPROFILE%\.myagent\config.json` 尚不存在，自动从旧版 `%LOCALAPPDATA%\MyAgent\config.json` 复制迁移，不删除旧目录。

## 12. 安全边界、错误处理与可观测性

- 网络监听：默认绑定 `127.0.0.1`，不直接暴露到局域网或公网。
- 文件边界：所有文件操作解析真实路径后强校验位于工作目录内，阻止 `..`、绝对路径、目录联接与符号链接逃逸。
- 命令边界：固定在工作目录非交互执行，强制超时与输出截断。
- 密钥安全：API Key 不进入前端、HTTP 响应、日志或安装包载荷；日志仅记录任务 ID、工具名、耗时、思考长度与摘要状态，不输出密钥、完整文件内容或思考原文。
- 异常降级：模型错误、流中断、摘要超时、标题生成失败与工具错误均有可读中文提示且隔离在单次任务内，不导致服务或窗口崩溃退出。

## 13. 桌面启动器与 Windows 单文件安装包

### 13.1 桌面窗口与服务生命周期（`app/desktop.py`）

- 窗口后端固定为 `pywebview` 的 `edgechromium`（WebView2），无浏览器地址栏、标签页或控制台；创建窗口时显式传入 `text_select=True`（覆盖 pywebview 默认禁用选择的策略），配合前端 `.text` / `.tool-body` / `.thinking-body` 的 `user-select: text`，确保 AI 输出与执行内容均可自由选中复制。
- 窗口标题 `MyAgent`，默认尺寸取主屏可用区域约 80%（最小 1024×640），背景色 `#f5f6f8`，带 `assets/icon.ico` 图标。
- 在导入 `app.main` 前先配置落盘日志写入 `%USERPROFILE%\.myagent\logs\myagent.log`，Uvicorn 传 `log_config=None` 复用根日志器，避免 `console=False` 下 `stderr` 报错。
- `pick_port` 优先尝试 `MYAGENT_PORT`，占用时自动分配空闲端口；后台线程运行 `uvicorn.Server` 并轮询 `GET /api/state` 返回 200 后才打开窗口；关闭窗口后 `Server.should_exit = True` 并等待后台线程退出。
- 通过 `DesktopBridge`（`js_api`）向前端暴露 `get_workspace_state()` 与 `choose_workspace()`，后者调用 `window.create_file_dialog(webview.FOLDER_DIALOG, ...)` 弹出原生文件夹选择框；首次启动（无已保存 `config.json`）自动弹出一次，选择结果持久化至 `%USERPROFILE%\.myagent\config.json`。

### 13.2 绿色版与单文件图形安装包构建

- 绿色目录版（`MyAgent.spec` + `tools/build_desktop.py`）：PyInstaller `onedir`、`console=False`，显式收集 `webview`、`pythonnet`、`clr_loader` 资源并排除未使用的 Qt/GTK/tkinter，产出 `dist/MyAgent/MyAgent.exe`。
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
