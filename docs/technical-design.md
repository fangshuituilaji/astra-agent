# MyAgent MVP 技术文档

## 1. 文档目标

本文档基于《MyAgent 产品设计文档（MVP）》和现有 GUI Demo，明确 MVP 阶段的技术栈、核心模块、接口约定与安全边界，作为后续实现依据。

目标是跑通以下最小闭环：

```text
用户提交任务
  → 流式调用 DeepSeek
  → 内部累积思考，并按 600 字分段流式生成摘要
  → 模型请求工具
  → 本地执行工具
  → 将结果回传模型
  → 展示最终回复或可读错误
```

## 2. 技术栈

| 层次 | 选型 | 用途 |
|---|---|---|
| 后端语言 | Python 3.11+ | 实现 Agent 主循环、工具和本地执行控制 |
| Web 框架 | FastAPI | 提供 HTTP API、静态页面和 SSE 接口 |
| ASGI 服务 | Uvicorn | 本地运行 FastAPI 服务 |
| 数据校验 | Pydantic | 校验工具参数、API 请求和事件结构 |
| 模型 SDK | OpenAI Python SDK | 通过兼容接口流式调用 DeepSeek，读取思考与回复增量 |
| 前端 | 原生 HTML + CSS + JavaScript | 复用现有 GUI Demo，构建本地单页工作台 |
| 实时通信 | Server-Sent Events（SSE） | 推送思考、模型输出、工具状态和任务状态 |
| 桌面窗口 | pywebview（Windows 使用 WebView2 / EdgeChromium） | 在原生窗口中承载工作台，提供应用图标、原生标题栏与目录选择对话框 |
| 桌面打包 | PyInstaller | 打包绿色版 `dist/MyAgent/MyAgent.exe`（onedir）及单文件图形安装包 `dist/MyAgent-Setup.exe`（onefile + tkinter 向导），无需用户安装 Python |
| 文件与进程 | Python 标准库 | 文件读写、目录枚举和子进程管理 |
| 状态存储 | 本地 JSON 文件（`%USERPROFILE%\.myagent\sessions\`）+ 进程内存 | 持久化多会话上下文、展示记录与标题元数据，支持重启恢复与按工作目录分组 |

MVP 不引入数据库、前端框架、消息队列、向量数据库或容器编排。模型密钥仅从环境变量读取，不进入前端、日志或代码仓库。桌面版不改变本地 HTTP/SSE 架构：窗口加载的仍是本机 FastAPI 服务，Web 模式与桌面模式共用同一套前后端代码。

## 3. 总体架构

```text
pywebview 原生窗口 / 浏览器
  │  本地 HTTP / SSE
  ▼
FastAPI
  ├─ 静态页面与 API 路由
  ├─ 当前会话与任务状态
  └─ Agent Runner
       ├─ DeepSeek 流式模型调用
       ├─ 思考分块与摘要器
       ├─ 工具注册与参数校验
       ├─ 文件工具
       └─ 命令执行与停止控制
```

职责划分：

- **桌面启动器**：选择可用端口、在后台线程启动 Uvicorn、创建原生窗口；窗口关闭时停止服务，首次启动通过原生目录对话框选择工作目录并记忆。
- **前端**：采集任务和工作目录，展示思考、回复、工具事件，提供发送与停止操作。
- **API 层**：启动任务、订阅事件、停止任务，不实现 Agent 决策逻辑。
- **Agent Runner**：维护当前会话上下文，执行模型与工具之间的循环。
- **思考摘要器**：累积流式思考内容，按配置的分段上限分块触发摘要，管理并发、超时与降级。
- **Tool Registry**：保存工具定义，负责参数校验、路径检查和调用分发。
- **模型适配层**：封装 DeepSeek 流式请求，统一流式思考、回复、工具调用和异常格式。

## 4. 项目结构

```text
myagent/
├─ app/
│  ├─ main.py               # FastAPI 入口、路由和静态页面
│  ├─ config.py             # 环境变量与运行配置
│  ├─ desktop.py            # 桌面启动器、后台服务与原生窗口
│  ├─ schemas.py            # API 与工具数据结构
│  ├─ agent.py              # Agent 主循环
│  ├─ thinking.py           # 思考累积、分块、摘要任务与降级
│  ├─ model.py              # DeepSeek 流式调用与响应解析
│  ├─ events.py             # SSE 事件定义与推送
│  ├─ sessions.py           # ~/.myagent/sessions 持久化存储与工作目录分组
│  ├─ tasks.py              # 当前任务、停止状态与多会话管理
│  └─ tools/
│     ├─ registry.py        # 工具注册与分发
│     ├─ files.py           # 文件读取、写入和目录列表
│     └─ commands.py        # 命令执行、超时和终止
├─ static/
│  ├─ index.html
│  ├─ styles.css
│  ├─ markdown.js           # 离线安全 Markdown 渲染器
│  └─ app.js
├─ tests/
│  ├─ test_technical_design.py
│  ├─ test_config.py
│  ├─ test_tools.py
│  ├─ test_agent.py
│  ├─ test_thinking.py      # 分块、阈值、摘要降级与停止
│  ├─ test_api.py
│  ├─ test_desktop.py       # 端口选择、窗口装配与工作目录记忆
│  └─ support/fake_openai_server.py   # 本地端到端验证用的假模型服务
├─ assets/icon.ico          # 应用图标
├─ tools/
│  ├─ build_desktop.py      # 桌面版构建脚本
│  ├─ build_installer.py    # 单文件安装包构建脚本
│  └─ installer_app.py      # 图形化安装 / 更新 / 卸载向导
├─ MyAgent.spec             # 桌面版 PyInstaller 打包配置
├─ MyAgent-Setup.spec       # 单文件安装包 PyInstaller 配置
├─ requirements.txt
└─ README.md
```

上述结构已按本文件实现。测试覆盖工具安全边界、Agent 循环、HTTP API/SSE，以及通过内置浏览器完成的端到端验证。

## 5. Agent 主循环

### 5.1 输入

每次任务启动时准备：

- 系统提示词。
- 当前会话消息记录。
- 当前工作目录。
- 可用工具定义。
- 用户本次任务文本。

MVP 仅保留当前进程内的当前会话。新建任务时清空消息区和工具计数，不实现历史会话持久化。

### 5.2 执行步骤

1. 将系统提示词、会话记录和用户任务以流式方式发送给 DeepSeek。
2. 流式读取 `reasoning_content` 增量，在服务端累积并按配置的分段上限触发摘要；思考原文不推送增量，摘要完成后按段推送。
3. 流式读取 `content` 与 `tool_calls` 增量，在本地聚合为完整回复。
4. 如果模型返回最终文本，推送消息并将任务标记为已完成。
5. 如果模型返回工具调用，逐个解析并校验参数。
6. 检查目标路径是否位于当前工作目录内。
7. 推送工具开始事件，执行工具并记录耗时。
8. 推送工具完成事件，将结构化结果追加到会话上下文。
9. 将工具结果回传模型，继续循环。
10. 工具失败时返回结构化错误，让模型决定重试、调整方案或说明失败。

MVP 不设置自动最大调用轮数，但用户始终可以手动停止任务。流式读取、执行工具和等待子进程时，都需要检查当前任务是否已请求停止；停止时关闭流式连接并取消未完成的摘要任务。

### 5.3 思考过程与分段摘要

#### 数据来源

- 主模型使用官方当前模型名 `deepseek-flash`（DeepSeek-V4.1-Flash-1017）；旧模型名 `deepseek-v4-flash` 仍可调用，但已由新模型提供服务。
- 请求显式携带 `thinking: {"type": "enabled"}`（OpenAI SDK 通过 `extra_body` 传入）和 `reasoning_effort`。官方默认开启思考，effort 默认 `high`，可选 `low` / `high` / `max`。
- 思考内容来自流式响应的 `delta.reasoning_content` 增量，与 `delta.content`、`delta.tool_calls` 同级。
- OpenAI Python SDK 的类型定义可能不包含该字段，统一使用 `getattr(delta, "reasoning_content", None)` 读取。
- 模型未返回该字段时视为无思考内容，不展示思考卡片，也不产生错误。
- 思考模式下 `temperature`、`presence_penalty`、`frequency_penalty` 不生效；主回复请求不依赖这些参数。

#### 分段与触发

- 维护 `reasoning` 累积缓冲和 `summarized_upto` 指针。
- 当 `len(reasoning) - summarized_upto >= CHUNK_CHARS`（`THINKING_SUMMARY_CHUNK_CHARS`，默认 600）时，在 `[summarized_upto + CHUNK_CHARS - 100, summarized_upto + CHUNK_CHARS]` 范围内向前搜索最近的分界符：中文句号 `。`、后接空白的英文句号、换行 `\n`。
- 找到分界符时切在其后，避免截断句子；窗口内找不到时在 `CHUNK_CHARS` 处硬切，保证摘要及时触发。
- 切出的段长度大于 `THRESHOLD`（`THINKING_SUMMARY_THRESHOLD`，默认 100）时启动摘要任务；不足时只移动指针，不生成摘要。
- 流结束后处理剩余尾巴 `reasoning[summarized_upto:]`，长度大于 `THRESHOLD` 才生成摘要。
- 分段互不重叠；中文按 Python 字符计数，不按字节。
- 由于分界符位置不固定，实际段长在 `CHUNK_CHARS - 100` 到 `CHUNK_CHARS` 之间浮动，2000 字思考（默认配置）通常产生 3–4 段；总段数在流结束前无法精确预知，由 transcript 和 `model.thinking.finished` 在收尾时给出最终值。

#### 展示策略

- 模型请求保持流式接收。短思考需要流式展示原文，因此在累计长度不超过 `THRESHOLD` 时推送 `model.thinking.delta`；累计达到阈值后停止推送原文，切换为摘要模式。
- 首次收到思考增量时推送 `model.thinking.started`，前端创建“思考中”占位行。
- 每段摘要完成时推送 `model.thinking.summary`；前端按 `chunk_index` 追加到思考行内，形成流式摘要。
- 本轮思考结束时推送 `model.thinking.finished`，携带完整思考原文：短思考直接保留原文展示（`summary_status=skipped`），长思考把完整原文放入可展开区域。
- 正式回复仍聚合完成后一次性推送 `model.message`，不逐字展示。

#### 摘要请求

- 摘要模型与主模型相同，均为 `deepseek-flash`，复用 `DEEPSEEK_MODEL`，不单独配置。
- 摘要请求显式携带 `thinking: {"type": "disabled"}`：关闭思考可避免额外的思考 token，并显著加快短摘要输出。
- 每个摘要请求独立发起，不携带 `tools`，避免与思考内容回传协议耦合。
- system prompt 要求把思考片段压缩为不超过 `THINKING_SUMMARY_MAX_CHARS`（默认 40）个汉字的一句中文，保留关键判断和下一步动作，不添加原文没有的信息，不带前缀或引号。
- 请求参数：`temperature=0.2`、`max_tokens=120`、独立超时 `THINKING_SUMMARY_TIMEOUT_SECONDS`。
- 摘要并发受 `THINKING_SUMMARY_CONCURRENCY` 限制，默认 3，避免瞬时打满模型限流。
- 摘要完成后按段索引更新 transcript，并推送 `model.thinking.summary`；前端按索引排序拼接成一段话。
- 摘要结果只写入 transcript 和 SSE，不写入 `session.messages`。

#### 失败与停止

- 单段摘要异常记为 `failed`，跳过该段并继续其他段，不影响任务状态。
- 全部摘要失败时思考卡片展示“摘要生成失败”，完整原文仍可展开。
- 用户停止任务时取消所有未完成的摘要任务和流式连接；已生成的摘要保留。
- 任务进入终态前等待未完成摘要，总超时 10 秒；超时未完成的部分标记为 `failed`，保证 SSE 关闭前状态已落定。

#### 上下文回传规则

- DeepSeek 思考模式规定：请求携带 `tools` 参数时，历史 assistant 消息必须回传完整的 `reasoning_content`，否则接口返回 400。
- 因此每轮 assistant 消息在写入 `session.messages` 时，需同时保留 `content`、`reasoning_content` 和 `tool_calls`；最终回复轮同样保留 `reasoning_content`。
- 思考模式下每轮 assistant 消息都回传 `reasoning_content`，即使本轮为空字符串；模型完全没有返回该字段时按空字符串处理，避免后续携带 tools 的请求返回 400。
- 摘要只用于展示，不得写入 `session.messages`，避免重复占用上下文。

#### 会话记录结构

```json
{
  "kind": "thinking",
  "task_id": "task-id",
  "thinking_id": "thinking-id",
  "content": "完整思考内容",
  "length": 2000,
  "summaries": [
    {"index": 0, "summary": "第一段摘要", "status": "ready"},
    {"index": 1, "summary": "第二段摘要", "status": "ready"},
    {"index": 2, "summary": "", "status": "failed"}
  ],
  "summary_status": "partial",
  "timestamp": "2026-12-09T12:00:00.000Z"
}
```

`summary_status` 取值：`streaming`、`completed`、`partial`、`failed`、`skipped`、`stopped`。`summaries` 按 `index` 排序，缺失或失败的段在渲染时跳过。

## 6. 工具协议

### 6.1 工具定义

每个工具包含以下元数据：

| 字段 | 说明 |
|---|---|
| `name` | 工具名称 |
| `description` | 向模型说明工具用途 |
| `parameters` | JSON Schema 格式的参数定义 |
| `handler` | 本地执行入口 |

MVP 提供四个工具：

| 工具 | 参数 | 返回结果 |
|---|---|---|
| `read_file` | `path` | 文件文本、编码和截断信息 |
| `write_file` | `path`、`content` | 写入路径和写入字节数 |
| `list_files` | `path` | 目录项列表，区分文件与目录 |
| `run_command` | `command`、`timeout_seconds` | 退出码、标准输出、标准错误和截断信息 |

### 6.2 统一返回结构

```json
{
  "ok": true,
  "data": {},
  "error": null,
  "duration_ms": 12
}
```

失败时使用可读的错误码和说明，不将异常堆栈直接暴露给模型或界面。路径不存在、参数错误、权限不足、命令失败和超时需要能够区分。

## 7. API 与 SSE 约定

### 7.1 HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/` | 返回工作台页面 |
| `GET` | `/api/state` | 获取当前任务与会话状态 |
| `POST` | `/api/tasks` | 提交任务并启动执行，返回 `task_id` |
| `GET` | `/api/tasks/{task_id}/events` | 订阅该任务的 SSE 事件 |
| `POST` | `/api/tasks/{task_id}/stop` | 请求停止当前任务 |
| `POST` | `/api/session/new` | 开启新的空白草稿会话（历史会话保留在磁盘）；任务运行中返回冲突 |
| `GET` | `/api/sessions` | 获取所有持久化会话摘要及按工作目录分组的列表 |
| `POST` | `/api/sessions/{session_id}/select` | 切换到指定历史会话并恢复其完整上下文、展示记录与工作目录；任务运行中返回冲突 |
| `PATCH` | `/api/sessions/{session_id}` | 手动修改指定会话标题并锁定（不再被自动标题覆盖） |
| `DELETE` | `/api/sessions/{session_id}` | 删除指定历史会话；运行中会话返回冲突 |

提交任务请求：

```json
{
  "prompt": "检查项目测试状态",
  "workspace": "C:/Users/21526/Desktop/myagent"
}
```

MVP 同一时间只运行一个任务。已有任务运行时，新的提交请求返回冲突状态。

### 7.2 SSE 事件

事件类型统一使用 `type`、`task_id`、`timestamp` 和 `data` 字段。

| 事件类型 | 触发时机 |
|---|---|
| `task.state` | 任务状态变化 |
| `model.thinking.started` | 本轮首次收到思考增量，创建占位卡片 |
| `model.thinking.delta` | 短思考或长思考开头预览的增量，累计不超过阈值 |
| `model.thinking.summary` | 某一段思考摘要完成或失败 |
| `model.thinking.finished` | 本轮思考结束，携带完整原文 |
| `model.message` | 模型产生可展示的正式文本 |
| `session.title_updated` | 首条用户输入触发的无思考模型标题生成完成 |
| `tool.started` | 工具开始执行 |
| `tool.finished` | 工具执行结束 |
| `task.completed` | 模型给出最终回复 |
| `task.failed` | 发生无法继续的任务错误 |
| `task.stopped` | 用户停止任务 |

思考相关事件的主要字段：

```json
{"thinking_id": "t-1", "length": 0}
{"thinking_id": "t-1", "delta": "增量思考文本", "length": 120}
{"thinking_id": "t-1", "chunk_index": 0, "summary": "第一段摘要", "status": "ready"}
{"thinking_id": "t-1", "content": "完整思考内容", "length": 2000, "total_chunks": 4, "summary_status": "completed"}
```

前端按事件类型更新思考卡片、摘要段落、工具卡片、运行状态和耗时。思考增量只用于短思考或开头预览，摘要按 `chunk_index` 流式追加；长输出由后端截断或限流后再发送，避免阻塞界面。

## 8. 执行控制

### 8.1 任务状态

```text
pending → running → completed
                 ├→ failed
                 └→ stopped
```

停止操作是幂等的。任务已经完成、失败或停止后，不再改变最终状态。

### 8.2 命令执行

- 使用 `asyncio.create_subprocess_exec` 启动非交互式子进程。
- Windows 通过 `cmd.exe /c` 执行命令字符串，POSIX 通过 `/bin/sh -c` 执行。
- 子进程工作目录固定为用户选定的工作目录。
- 每条命令使用独立超时，超时后终止进程并在必要时清理子进程。
- 标准输出和标准错误设置字节上限，超出部分标记为已截断。
- 停止任务时终止当前子进程，并阻止后续工具调用和模型请求。

### 8.3 文件执行

- 所有相对路径都基于当前工作目录解析。
- 将路径转换为绝对路径后，检查其是否仍位于工作目录内。
- 写入前创建必要的父目录，但不得越出工作目录。
- 文件内容限制最大读取和写入长度。
- 对符号链接进行真实路径检查，避免通过链接绕过目录边界。

## 9. 前端实现

沿用现有 GUI Demo 的视觉和交互结构：

- 顶部展示当前工作目录。
- 中间展示对话：用户消息使用右对齐气泡（纯文本），思考卡片、工具记录和 Agent 回复在左侧。
- Agent 回复经由零依赖离线模块 `static/markdown.js` 渲染为 Markdown（支持标题、段落、行内/围栏代码、加粗/斜体/删除线、引用块、多级嵌套有序/无序列表、GFM 表格横向滚动与安全链接）；所有原始 HTML 标签均转义处理，链接仅放行 `http:`、`https:`、`mailto:` 协议，防止 XSS；实时推送与刷新恢复共用同一渲染入口，用户消息、工具输出与思考区仍使用 `textContent` 纯文本展示。
- 静态资源防缓存：`/static/*` 统一返回 `Cache-Control: no-store`，同时 `/` 在返回页面时为 `styles.css`、`markdown.js`、`app.js` 注入基于文件内容哈希的 `?v=<hash>` 参数，避免桌面版 WebView2 升级后命中磁盘旧缓存。
- 思考行与工具行样式一致：行内显示“思考”与按段拼接的摘要，点击行展开或收起完整原文；短思考直接行内展示原文。
- 工具调用使用紧凑行展示，结果默认折叠；点击工具行展开或收起，失败状态在行内标识。
- 底部提供任务输入、发送和停止按钮。
- 右侧展示任务状态、工具调用次数、耗时和工具列表。

前端只通过 API 与后端通信，不直接调用模型或执行本地命令。提交任务后使用 `EventSource` 订阅事件，任务结束后关闭连接。停止按钮调用停止接口，不直接修改前端状态作为最终依据。

思考卡片按 `thinking_id` 建立映射，收到 `model.thinking.started` 时创建占位卡片，收到 `model.thinking.delta` 时追加短思考或开头预览原文，收到 `model.thinking.summary` 时按 `chunk_index` 追加摘要段落，收到 `model.thinking.finished` 时根据 `summary_status` 决定直接保留原文还是填入折叠区并收尾。思考原文默认折叠（短思考除外），摘要区保持可见；滚动遵循现有“接近底部才自动跟随”的策略，避免打断用户阅读。

## 10. 安全边界

MVP 不实现命令审批 UI 和完整权限系统，但必须保留以下基础限制：

- 默认绑定 `127.0.0.1`，不直接暴露到局域网或公网。
- 文件读写与目录枚举限制在当前工作目录内。
- 命令默认在当前工作目录执行，禁止交互式命令。
- 模型密钥通过环境变量或本地 `.env` 配置；`.env` 加入 `.gitignore`，不提交到仓库。
- 日志不记录密钥、完整敏感文件内容或无边界命令输出。
- 对请求体、工具参数、输出长度和命令超时设置明确上限。

这些限制用于减少误操作，不等同于完整沙箱。后续需要执行不可信任务时，应引入独立的权限和隔离方案。

## 11. 配置项

配置优先从真实环境变量读取，缺失时回退到项目根目录的 `.env`；密钥不提供默认值。

| 环境变量 | 说明 | 是否必需 |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥 | 是 |
| `DEEPSEEK_BASE_URL` | DeepSeek 兼容接口地址 | 是 |
| `DEEPSEEK_MODEL` | 默认模型名称，使用支持思考模式的 `deepseek-flash` | 是 |
| `DEEPSEEK_REASONING_EFFORT` | 思考强度，取值 `low` / `high` / `max`，默认 `high` | 否 |
| `THINKING_SUMMARY_ENABLED` | 是否启用思考摘要，默认 `true` | 否 |
| `THINKING_SUMMARY_THRESHOLD` | 单段触发摘要的最小字符数，默认 `100` | 否 |
| `THINKING_SUMMARY_CHUNK_CHARS` | 思考分段上限，默认 `600`；向前回看 100 字寻找标点分界，需大于 `100` | 否 |
| `THINKING_SUMMARY_MAX_CHARS` | 每段摘要目标长度，默认 `40` | 否 |
| `THINKING_SUMMARY_TIMEOUT_SECONDS` | 单段摘要超时秒数，默认 `30` | 否 |
| `THINKING_SUMMARY_CONCURRENCY` | 摘要并发上限，默认 `3` | 否 |
| `MYAGENT_HOST` | 服务监听地址，默认 `127.0.0.1` | 否 |
| `MYAGENT_PORT` | 服务端口，默认 `8000` | 否 |

密钥不提供默认值。配置缺失时服务给出可读错误，不向前端返回密钥内容。数值型配置需在加载时校验为正整数，非法值给出可读配置错误。思考分段、触发阈值和摘要长度均从配置读取，实现中不得硬编码。

配置按优先级读取：真实环境变量 > `%USERPROFILE%\.myagent\.env`（支持 `MYAGENT_HOME` 覆盖）> 程序/项目目录 `.env`；密钥不提供默认值。所有用户配置与会话数据统一集中存放在 `%USERPROFILE%\.myagent\`：

| 路径 | 用途 |
|---|---|
| `%USERPROFILE%\.myagent\.env` | 模型与运行配置（API Key、接口地址、模型名等） |
| `%USERPROFILE%\.myagent\config.json` | 保存用户选择的工作目录（首次升级自动从旧 `%LOCALAPPDATA%\MyAgent\config.json` 迁移） |
| `%USERPROFILE%\.myagent\sessions\<id>.json` | 持久化会话文件（原子写入，包含 `messages`、`transcript`、`workspace` 与标题元数据） |
| `%USERPROFILE%\.myagent\logs\myagent.log` | 桌面模式运行日志 |
| `%USERPROFILE%\.myagent\webview\` | WebView2 会话数据（localStorage 等） |

### 11.1 路径分层

为避免 PyInstaller 冻结后资源路径错位，配置模块提供两个根目录：

- `resource_root()`：打包后取 `sys._MEIPASS`，源码运行取项目根，用于 `static/` 等只读资源。
- `data_root()`：打包后取 `sys.executable` 所在目录，源码运行取项目根，用于 `.env` 与桌面模式默认工作目录。

两者分离后，静态页面从打包目录读取，用户配置从 exe 同目录读取，互不影响。

## 12. 错误处理与可观测性

- 模型请求失败：展示可读错误，保留当前会话，不使服务退出。
- 流式中断：保留已接收的思考与文本，按模型错误结束当前任务。
- 思考摘要失败：单段标记失败并跳过，其他段和主任务不受影响。
- 工具参数错误：作为工具结果回传模型，并展示失败卡片。
- 文件或命令执行失败：记录结构化错误和耗时，不显示误导性的成功状态。
- SSE 连接断开：前端展示连接状态，并允许重新获取当前任务状态。
- 服务端记录任务 ID、工具名称、状态、耗时和错误类型，便于本地调试；日志不记录完整思考内容，只记录长度、分块数和摘要状态。

MVP 不实现 Token/费用统计、跨会话长期记忆、上下文压缩和中断任务恢复。单会话上下文与历史记录已持久化保存至 `%USERPROFILE%\.myagent\sessions\`。

## 13. 验收标准

技术实现完成后，至少满足：

1. 用户选定工作目录并提交任务后，界面实时展示执行过程。
2. DeepSeek 能依次调用四个内置工具，并将结果用于最终回复。
3. 文件操作无法越过当前工作目录。
4. 命令在指定目录执行，超时和手动停止能够终止当前任务。
5. 工具失败以结构化结果回传模型，服务不崩溃。
6. 长输出被截断，界面保持可操作。
7. 当前会话和任务状态在页面刷新前持续可见。
8. API 密钥不出现在前端、响应或日志中。
9. 模型返回思考内容时，思考行内按段流式展示摘要，2000 字思考通常生成 3–4 段摘要并拼接成一段话；点击思考行可展开完整原文。
10. 思考不足 100 字时直接流式展示原文，不触发摘要；最后一段不足 100 字时忽略该段。
11. 思考原文可展开查看，摘要失败不影响任务完成和原文展示。
12. 带工具的多轮请求正确回传 `reasoning_content`，切换模型后不出现 400 错误。
13. 思考累积与摘要生成过程中，用户停止任务能够立即中断并取消未完成摘要。
14. 双击 `MyAgent.exe` 直接出现原生桌面窗口，无浏览器地址栏、标签页和控制台窗口。
15. 窗口默认尺寸随屏幕可用区域自适应（约为 80%），不小于 1024×640，居中显示。
16. 首次启动自动弹出原生文件夹选择框，选择结果写入 `config.json` 并在下次启动沿用；界面中可随时重新选择。
17. 关闭窗口后进程退出、后台服务停止；端口被占用时自动改用空闲端口。

## 14. 本地运行与验证

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # Windows
# source .venv/bin/activate && pip install -r requirements.txt  # macOS / Linux

# 方式一：复制 .env.example 为 .env 并填写 DEEPSEEK_API_KEY
# 方式二：直接设置环境变量（优先级更高）
export DEEPSEEK_API_KEY="..."
export DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"
export DEEPSEEK_MODEL="deepseek-flash"

.venv/Scripts/python -m app.main
```

打开 `http://127.0.0.1:8000/`，填写工作目录后提交任务。自动化测试使用 `python -m unittest discover -s tests -v` 运行；浏览器端到端验证可使用 `tests/support/fake_openai_server.py` 启动本地假模型，避免消耗真实 API 配额，具体步骤见 README。

桌面版开发调试与打包：

```bash
# 开发调试：直接以桌面窗口启动（使用项目根目录 .env）
.venv/Scripts/python -m app.desktop

# 构建 exe：先安装构建依赖，再运行构建脚本
.venv/Scripts/pip install -r requirements-build.txt
.venv/Scripts/python tools/build_desktop.py

# 产物
dist/MyAgent/MyAgent.exe
```

桌面模式默认加载打包/源码目录作为工作目录；若 `%LOCALAPPDATA%\MyAgent\config.json` 中没有已保存目录，窗口加载完成后会自动弹出原生文件夹选择框。构建脚本会把 `.env`（存在时）和 `.env.example` 复制到 `dist/MyAgent/`，因此构建机上的密钥会随产物目录一起存在，分发前需要移除。

假模型服务需同时支持两类请求：`stream=true` 时按 OpenAI SSE 格式返回 `reasoning_content`、`content` 和 `tool_calls` 增量；摘要请求（system prompt 含“思考摘要器”）返回普通 JSON 短摘要。浏览器验证至少覆盖：长思考摘要逐段出现、短思考直接展示原文、点击思考行展开原文、刷新后思考与摘要恢复、思考过程中停止任务。

## 15. 桌面启动器与打包

### 15.1 窗口与服务生命周期

- 使用 pywebview 创建带原生标题栏的窗口，Windows 渲染后端固定为 `edgechromium`（WebView2），不出现浏览器地址栏或标签页。
- 窗口标题为 `MyAgent`，默认尺寸取主屏可用区域约 80%，最小 1024×640，居中显示，背景色与工作台一致（`#f5f6f8`）。
- Uvicorn 以 `uvicorn.Server(Config(app=..., ...))` 形式运行在后台线程，不使用字符串导入，避免打包后二次创建应用。
- 端口优先使用 `MYAGENT_PORT`；绑定失败时由启动器探测空闲端口，并通过窗口加载对应 URL。
- 服务就绪判定：启动器轮询 `GET /api/state`，返回 200 后才创建窗口，避免窗口先于服务加载出现错误页。
- 窗口关闭后 `webview.start()` 返回，启动器设置 `Server.should_exit` 并 join 后台线程，进程退出。

### 15.2 工作目录选择

- 桌面启动器通过 pywebview 的 `js_api` 向前端暴露 `get_workspace_state()` 与 `choose_workspace()`。
- `choose_workspace()` 调用 `window.create_file_dialog(webview.FOLDER_DIALOG, ...)` 打开系统原生文件夹选择框，默认定位到当前工作目录。
- 选择结果写入 `%LOCALAPPDATA%\MyAgent\config.json`，同时更新当前服务实例的默认工作目录；下次启动直接沿用。
- 前端在 `pywebviewready` 事件后启用“选择”按钮；首次启动（配置文件不存在）时自动调用一次选择框，用户取消则继续使用程序所在目录。
- 浏览器模式下不存在 `window.pywebview`，选择按钮保持隐藏，工作目录仍可手动输入；浏览器与桌面共用 `/api/state` 的 `default_workspace`。

### 15.3 日志

- 桌面模式在导入 `app.main` 之前配置根日志器，写入 `%LOCALAPPDATA%\MyAgent\logs\myagent.log`。
- Uvicorn 使用 `log_config=None`，复用根日志器，避免无控制台时向 `stderr` 写日志出错。
- 日志内容仍遵守安全边界：不记录密钥、完整文件内容或思考原文。

### 15.4 打包与 Windows 安装包

- PyInstaller 绿色版采用 onedir 模式，`console=False`，产物为 `dist/MyAgent/MyAgent.exe`。
- `MyAgent.spec` 显式收集 `webview`、`pythonnet`、`clr_loader` 的数据文件、二进制和隐藏导入，包含 `webview.platforms.edgechromium`、`webview.platforms.winforms`、`clr`；排除未使用的 Qt/GTK 后端。
- `static/` 通过 datas 打包到 `_MEIPASS/static`，由 `resource_root()` 定位。
- 单文件安装包由 `tools/build_installer.py` + `MyAgent-Setup.spec` 构建，产物为 `dist/MyAgent-Setup.exe`：内置不含真实 `.env` 密钥的 `MyAgent-payload.zip` 与基于 `tkinter` 的原生图形安装/更新/卸载向导（`tools/installer_app.py`）。
- 安装包默认安装至 `%LOCALAPPDATA%\Programs\MyAgent`（免管理员权限），写入 `HKCU\...\Uninstall\MyAgent` 注册表项与 `Uninstall.exe`，创建桌面/开始菜单快捷方式；再次运行新版本安装包自动识别旧安装目录覆盖升级，并完整保留 `%USERPROFILE%\.myagent\` 中的 `.env`、`config.json` 与 `sessions\` 历史会话。
- 打包环境依赖见 `requirements-build.txt`（PyInstaller、Pillow）；运行环境新增 `pywebview`。

### 15.5 桌面版验证

- 自动化测试覆盖：端口选择、服务就绪与关闭、窗口参数装配、工作目录配置读写、目录选择桥接、路径分层。
- 桌面窗口本身通过计算机操作（截图）验证：原生窗口出现、页面加载、无控制台、关闭后进程退出。
- 打包产物需实际启动一次，确认 WebView2 可用且未回退到旧渲染后端。
