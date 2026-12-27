# Astra 技术文档

> 当前基线版本：`v0.15.0`（已发布），对应 [产品总览](./product-overview.md)、[版本控制文档](./version-control.md)、[测试文档](./testing.md)
>
> 写作约定：本文件仅保留全局架构与跨模块契约（技术栈、目录树、API/SSE 总表、数据格式、环境变量、安全边界与构建命令）；各单功能的实现逻辑（对应代码锚点、自然语言流程图与论文式伪代码）统一维护在 [需求卡片/已实现需求/_索引.md](./需求卡片/已实现需求/_索引.md)，不再在此处重复展开。已有内容使用正常字重；当前版本新增的全局架构/契约使用粗体标注，发布后转为正常字重。

## 1. 技术栈

| 层次 | 选型 | 用途 |
|---|---|---|
| 后端语言 | Python 3.11+ | Agent 主循环、原始 Thinking、会话持久化、工具边界与桌面启动 |
| Web / ASGI | FastAPI + Uvicorn | 本地 REST API、静态页面、内容哈希注入与 SSE 推送 |
| 数据校验 | Pydantic v2 | API 请求体与工具参数校验 |
| 模型 SDK | OpenAI Python SDK（`AsyncOpenAI`）+ `httpx` | 对接本地 Magpie 网关与 DeepSeek 直连配置 |
| 联网工具接口 | DeepSeek Search / Fetch REST API（`httpx`） | `web_search` 与 `fetch_url` 内置工具，Bearer `DEEPSEEK_API_KEY` 鉴权 |
| 前端 | 原生 HTML + CSS + JavaScript | 零构建链单页工作台，Web 与桌面端共用 |
| 排版与公式 | `static/markdown.js` + 内置 KaTeX 0.19.1 | 离线防 XSS Markdown 与 LaTeX 数学公式渲染 |
| PDF 解析与查看 | `pymupdf>=1.26,<2`（后端，懒加载）+ PDF.js 4.10.38 legacy ESM（前端 `static/vendor/pdfjs/`，改 `.js` 后缀） | `read_file` PDF 文本/检索/渲染与内置查看器页码预览 |
| 界面字体 | Anthropic Sans / Anthropic Mono（本地 `woff2`） | Claude 同款界面/代码字体，由 `tools/extract_claude_fonts.py` 从本机 Claude 安装包提取到 `static/vendor/fonts/`（不入库，缺失回退系统字体） |
| 实时通信 | Server-Sent Events（SSE） | 推送任务状态、原始 Thinking、流式正文、工具与子 Agent 进展 |
| 存储 | 本地 JSON（`~/.astra/`，兼容旧 `~/.myagent/` 迁移）+ 进程内存 | 原子持久化会话、配置、附件元数据与后台任务日志 |
| 桌面壳与打包 | `pywebview`（Windows WebView2 / macOS WKWebView）+ PyInstaller + `tkinter` + `hdiutil` | Windows `Astra.exe` / `Astra-Setup.exe`（显式收集并校验 WebView2 运行时）；macOS arm64 `Astra.app` / DMG（临时 staging 内复制 `Astra.app` 并创建指向 `/Applications` 的符号链接，支持 Finder 拖拽安装） |
| 协议扩展 | 原生 JSON-RPC 2.0（`asyncio` + `httpx`）+ `PyYAML` | 标准 MCP 客户端（`stdio` / `Streamable HTTP` / `Legacy SSE`）与 `SKILL.md` Frontmatter 解析 |

零数据库服务、零前端构建链、零外网 CDN 依赖。

## 2. 总体架构

```text
pywebview 原生窗口（Windows WebView2 / macOS WKWebView） / 本地浏览器
  │  本地 HTTP（no-store + ?v=<hash>） / SSE
  ▼
FastAPI（app/main.py）
  ├─ NoCacheStaticFiles + 首页内容哈希注入（/static/*）
  ├─ ModelManager（app/model_manager.py + app/magpie.py）
  ├─ AttachmentStore（app/attachments.py → ~/.astra/attachments/）
  ├─ BackgroundJobManager（app/background_jobs.py → ~/.astra/jobs/）
  ├─ SkillManager（app/skills.py → ~/.agents/skills/ + <workspace>/skills/）
  ├─ McpManager（app/mcp.py → ~/.astra/mcp.json，健康探查与自动重启保活）
  ├─ SubAgentManager（app/subagents.py，可继承有效 MCP 工具快照）
  ├─ TaskManager（app/tasks.py）── SessionStore（app/sessions.py → ~/.astra/sessions/）
  └─ AgentRunner（app/agent.py）
       ├─ OpenAICompatClient（app/model.py）
       ├─ ThinkingTracker（app/thinking.py）
       └─ ToolRegistry（app/tools/registry.py：files / commands / subagents / skills / mcp / web / search）
```

模块级细节逻辑请直接查阅 [需求卡片/已实现需求/_索引.md](./需求卡片/已实现需求/_索引.md) 对应卡片的第 5 节。

## 3. 项目结构

```text
astra/
├─ app/
│  ├─ __init__.py             # 版本号 __version__（当前 0.14.0）
│  ├─ main.py                 # FastAPI 入口、防缓存静态服务、REST API 与 SSE
│  ├─ config.py               # 环境变量、~/.astra 路径分层（含全局 Skills 与 mcp.json 路径）、config.json（含上下文压缩设置）、~/.astra/.env 中 DEEPSEEK_API_KEY 原子写入/清除与旧配置迁移
│  ├─ context_usage.py        # 上下文窗口解析、Token 估算与校准快照（含系统基础占用估算）
│  ├─ compaction.py       # 半窗/固定阈值上下文全量压缩、去系统提示词序列化与接力构造
│  ├─ attachments.py          # 图片魔数校验、宽高解析与不可变附件存储
│  ├─ background_jobs.py      # 后台长耗时命令与落盘日志管理
│  ├─ skills.py           # Skills 发现、frontmatter 解析、启停持久化与根目录边界校验
│  ├─ mcp.py              # 全局 MCP 多传输客户端、健康探查自愈与密钥脱敏
│  ├─ subagents.py            # 子 Agent 执行引擎、只读观测与 TTL 清理
│  ├─ magpie.py               # 本地 Magpie 网关发现与 /v1/models 解析
│  ├─ model_manager.py        # 模型目录管理、会话模型解析与连接池复用
│  ├─ desktop.py              # 跨平台桌面启动器、WebView2/WKWebView 与 Win32/macOS 提醒桥接
│  ├─ schemas.py              # Pydantic 请求体与数据结构
│  ├─ sessions.py             # 会话原子 JSON 持久化、目录分组与未闭合工具修复
│  ├─ tasks.py                # Session / TaskRecord / TaskManager 并发调度
│  ├─ agent.py                # Agent 主循环、插话续跑、子 Agent 并行与标题编排
│  ├─ thinking.py             # 思考标点分段、并发摘要与降级
│  ├─ model.py                # OpenAI 兼容流式客户端、缓存粘性与标题生成
│  ├─ events.py               # SSE 事件模型与序列化
│  └─ tools/                  # base / registry / files / commands / subagents / skills / mcp / web（web_search、fetch_url）/ search（grep、glob、patch_file）
├─ static/                    # index.html / styles.css / markdown.js / app.js / vendor/katex/ / vendor/fonts/（README 入库，woff2 本机提取不入库）
├─ assets/                    # icon.ico / icon.icns
├─ tools/                     # make_icon / build_desktop / installer_app / build_installer / extract_claude_fonts
├─ Astra.spec / Astra-Setup.spec / Astra-macOS.spec
├─ docs/
│  ├─ product-overview.md     # 产品总览（精炼）
│  ├─ technical-design.md     # 技术文档（本文件：全局架构与契约）
│  ├─ version-control.md      # 版本控制文档
│  ├─ testing.md              # 测试规范与聚焦模块映射
│  └─ 需求卡片/                # _模板.md / 已实现需求/（含 _索引.md 与 6 分类） / 待实现需求/
├─ tests/                     # 32 个聚焦测试模块 + support/fake_openai_server.py + support/fake_mcp_server.py
└─ requirements.txt / requirements-build.txt / .env.example / AGENTS.md / README.md
```

## 4. 全局接口与事件契约

### 4.1 HTTP API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/`、`/static/{path}` | 注入 12 位 SHA256 `?v=<hash>` 的首页与 `no-store` 静态资源 |
| `GET` | `/api/state` | 指定（可选 `?session_id=`）或当前会话、并发摘要、模型与 `context_usage`/`compaction_config` 快照 |
| `GET` / `PUT` | `/api/compaction/config` | 读取与持久化上下文自动压缩开关及阈值（按比例或固定 Token，校验基础占用下限） |
| `GET` / `PUT` / `DELETE` | `/api/web-tools/config` | 读取联网工具配置状态（`configured` / 掩码 `key_preview` / `effective`）、写入或清除 `~/.astra/.env` 的 `DEEPSEEK_API_KEY`（即时生效，不回显完整 Key） |
| `POST` | `/api/sessions/{session_id}/compact` | 同会话手动执行 `/compact` 全量上下文压缩（运行中 `409`，空/失败 `422`） |
| `GET` | `/api/models` | 可用模型目录（`?refresh=1` 强刷）与目标会话模型选择 |
| `PATCH` | `/api/models/selection` | 按 `session_id` 切换主模型、effort、独立压缩模型与标题模型（运行中 `409`，非法 `422`） |
| `POST` / `GET` | `/api/attachments`、`/api/attachments/{attachment_id}` | 上传（魔数校验、10 MB）与读取持久化图片附件 |
| `GET` | `/api/workspace/file` | 工作目录沙界内位图直读（`no-store`、无 `ETag`、`nosniff`，拒 `.env`/`.svg`；支持可选 `?session_id=` 按会话判定是否允许读工作区外真实位图） |
| `GET` | `/api/workspace/pdf` | 工作目录内 PDF 流式直读：按 `session_id` 与 `permission_mode` 校验边界（403/404/413/415），校验 `%PDF-` 头，支持单段 `Range`（206/416）与 `Accept-Ranges`，强 `no-store` + `nosniff`、无 `ETag`/`Last-Modified`，256 KB 分块并在 `finally` 关闭文件句柄 |
| `PATCH` | `/api/sessions/{session_id}/permission` | 切换指定会话权限模式（`auto` / `bypass`，`bypass` 须 `confirmed=true`、运行中/压缩中 `409`） |
| `GET` / `PUT` | `/api/permissions/default` | 读取与持久化新会话默认权限模式到 `~/.astra/config.json`（设 `bypass` 须 `confirmed=true`） |
| `GET` / `POST` | `/api/jobs`、`/api/jobs/{job_id}/log`、`/api/jobs/{job_id}/stop` | 后台长耗时命令列表、日志读取与终止进程树 |
| `GET` / `POST` / `PATCH` | `/api/skills`、`/api/skills/refresh`、`/api/skills/{name}` | 扫描全局与项目 Skills、强制刷新与启停持久化 |
| `GET` / `POST` / `PUT` / `PATCH` / `DELETE` | `/api/mcp`、`/api/mcp/servers`、`/api/mcp/servers/{id}`、`.../toggle`、`.../reconnect`、`/api/mcp/import`、`.../prompts/{prompt}` | 全局 MCP 管理、状态/工具/Prompts 查询、启停保活、重连测试与 JSON 导入（密钥脱敏） |
| `GET` | `/api/subagents`、`/api/subagents/{subagent_id}` | 纯只读子 Agent 列表（含 5 分钟 TTL 过滤）与完整详情 |
| `POST` | `/api/tasks` | 提交任务（支持 `session_id` / `new_session` / 纯图），返回 `202` |
| `GET` | `/api/tasks/{task_id}/events` | SSE 事件流（支持 `Last-Event-ID` 与 15s 心跳） |
| `POST` | `/api/tasks/{task_id}/steer` | 运行中插话（`202`；恰已结束返 `409 task_finished`） |
| `POST` | `/api/tasks/{task_id}/stop` | 幂等停止当前任务 |
| `POST` / `GET` / `PATCH` / `DELETE` | `/api/session/new`、`/api/sessions`、`/api/sessions/{id}/select`、`/api/sessions/{id}` | 新建草稿、列会话/分组、切换、手动改名锁 `user`、删除空闲会话（运行中 `409`） |

### 4.2 SSE 事件

统一包含 `type`、`task_id`、`timestamp`、`data` 与递增 `id`：
- 任务生命周期：`task.state`、`task.steered`、`task.completed`、`task.failed`、`task.stopped`
- 会话与上下文：`session.title_updated`、`context.usage`、`context.compacted`
- 思考流：`model.thinking.started`、`model.thinking.delta`、`model.thinking.finished`（仅原文，无摘要事件）
- 正文流：`model.message.started`、`model.message.delta`、`model.message`
- 工具与子 Agent：`tool.started`、`tool.finished`、`subagent.started`、`subagent.updated`、`subagent.finished`

## 5. 核心数据格式与状态机

- 会话 JSON（`~/.astra/sessions/<session_id>.json`）：含 `version`、`id`（正则 `^[A-Za-z0-9_-]{8,64}$`）、`title`、`title_source`（`draft`/`pending`/`auto`/`fallback`/`user`）、`workspace`、`permission_mode`（`auto`/`bypass`）、`created_at`/`updated_at`、`tool_count`、`system_prompt`/`system_prompt_workspace`/`system_prompt_permission_mode`、`model_selection`、`last_usage`、`compaction_epoch`、`messages`、`transcript`、`subagents`（快照含继承的 `permission_mode`）。
- 内置工具统一返回：`{"ok": true|false, "data": {}, "error": null|{"code": ..., "message": ...}, "duration_ms": 12}`（主工具含 `read_file`（支持 1 起始 `offset`/`limit` 流式按行读取、行元数据与可选 `numbered_content`，保持 `asyncio.to_thread`；`v0.15.0` 起支持 PDF：新增 `pages`/`query`/`render` 忽略行参数，内部 `app/tools/pdf.py` 懒加载 PyMuPDF `<2`，`[p.N]` 页码分段、`toc`/`sections` 章节定位、关键词片段检索与 150 DPI 渲染 PNG 进 `images` 附件多模态通道，返回 `kind="pdf"` 与 `citation_hint` 而不含行号字段，`write_file` 拒写 PDF；**`v0.15.1` 起统一 `_extract_page_layout` 版面重组（`get_drawings()` 细水平 `'re'`/`'l'` 横线带识别输出 Markdown 管道表、表外 ≥3 行窄行对判真双栏、单栏 span 视觉行聚合上下标），精读不再返回 `pages_content` 仅保留 `content`（≤64 KB 按 `content` 字节核算），`query` 的 `matches` 仅 `{page, match_count}` 片段仅在 `content` 一份，`render=true` 的 `content` 同时附所渲染页文本**）、`write_file`（仅写入且保持同步：支持 `write` 整写及 `replace`/`insert`/`delete` 按行修改，保留原编码/换行风格/POSIX 权限位并复用 `replace_with_retry` 原子替换）、`list_files`、`run_command`（支持可选 `cwd` 覆盖；Windows 前台与后台统一在 PowerShell 中执行，优先 `pwsh` 回退 `powershell.exe`，POSIX 保持 `/bin/sh -c`）、`command_status`、`stop_command`、`run_subagent`、`subagent_status`、`load_skill`、`read_skill_resource`、`web_search`、`fetch_url`（DeepSeek Search/Fetch，64 KB 截断与错误映射）、`grep`、`glob`、`patch_file`（工作区检索与精确片段替换），及按任务快照挂载的 `mcp__*` / `mcp_list_resources` / `mcp_read_resource`；子 Agent 挂载基础 11 工具与有效 MCP 工具/资源快照，不含递归与 Skills 工具；`ToolContext` 携 `permission_mode` 全链路透传）。
- 任务状态机（终态不可逆，停止操作幂等）：`pending → running → completed | failed | stopped`。

## 6. 配置项、路径分层与安全边界

加载优先级：真实环境变量 > `~/.astra/.env` > `data_root() / ".env"`。

| 配置项 | 说明 | 默认值 |
|---|---|---|
| `MAGPIE_ENABLED` / `MAGPIE_BASE_URL` / `MAGPIE_API_KEY` / `MAGPIE_GATEWAY_FILE` | 本地 Magpie 网关发现与覆盖 | `true` / 可选 / 可选 / `~/.config/magpie/gateway.json` |
| `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL` / `DEEPSEEK_REASONING_EFFORT` | 直连回退配置（如 `deepseek-flash`）；`DEEPSEEK_API_KEY` 同时供 `web_search` / `fetch_url` 使用，可在设置「联网工具」面板写入 `~/.astra/.env`（仅改该键并即时生效） | 可选 / 可选 / 可选 / `high` |
| `COMPACTION_MODEL` / `TITLE_MODEL` | 独立压缩与标题默认模型；旧 `THINKING_SUMMARY_MODEL` 仅兼容回退到压缩模型 | 空（均跟随主模型） |
| `ASTRA_HOST` / `ASTRA_PORT` / `ASTRA_HOME` / `ASTRA_SKILLS_DIR` | 监听地址、首选端口、用户目录隔离、全局 Skills 覆盖目录；旧 `MYAGENT_*` 兼容，新变量优先 | `127.0.0.1` / `8000` / `~/.astra` / `~/.agents/skills` |

三层路径模型：`resource_root()`（只读静态资源）、`data_root()`（程序目录与兼容回退 `.env`）、`user_home_dir()`（`~/.astra/` 存放 `.env`、`config.json`、`mcp.json`、`sessions/`、`attachments/`、`jobs/`、`logs/`、`webview/`），全局 Skills 目录位于 `~/.agents/skills/`。旧 `~/.myagent/` 在首次启动时非破坏性复制迁移。

全局安全红线：
- 默认绑定 `127.0.0.1`，不对外暴露；`Auto` 模式下文件与工作区接口解析真实路径后强校验位于工作目录内，阻止 `..`、绝对路径与符号链接逃逸，命令固定工作目录非交互执行；仅当用户在当前会话（或全局默认设置）通过二次风险确认显式开启 `Bypass Permission` 后，才对对应会话及其派发子 Agent 放开跨目录/`cwd`/Skill `.env` 限制（同时持续保留防内存溢出/二进制文件/非图片 415 技术护栏）。
- POSIX 前台命令、后台 job 与 MCP stdio 均创建独立进程组，统一执行整组 SIGTERM → 有界等待 → SIGKILL；Windows 继续 `CREATE_NO_WINDOW` 与 `taskkill /F /T /PID`，并追加 Toolhelp 快照补杀漏网后代进程。Windows 前台与后台命令统一通过 PowerShell 执行（`-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command`，注入 UTF-8 输出引导与退出码守卫），不再使用 `cmd.exe`。
- 联网工具仅访问 DeepSeek 官方 Search/Fetch 接口（固定 `https://api.deepseek.com`），`GET /api/web-tools/config` 仅返回掩码预览；`grep`/`glob`/`patch_file` 全部复用真实路径边界校验与写入保真/原子替换原语。
- 界面字体 `static/vendor/fonts/*.woff2` 被 `.gitignore` 排除、不入库不推送，仅由本机提取脚本生成，缺失时回退系统字体。
- 路径分组按 Windows/POSIX 语义分别归一化；安装与卸载仅处理 Astra 所有权文件（兼容旧 MyAgent），危险路径在任何删除前拒绝。
- `DEEPSEEK_API_KEY` 等密钥不进入前端、HTTP 响应、日志或安装包载荷（绿色版目录与安装包仅含 `.env.example`）；原始 HTML 全转义防 XSS，KaTeX 强制 `trust: false`。两平台构建还拦截 `config.json`、`mcp.json`、会话、附件、日志与 WebView 用户数据。
- 本限制用于降低本地误操作风险，不等同于操作系统级强隔离沙箱。

## 7. 开发、测试与构建命令

v0.11.0 / v0.13.0 桌面在线更新与两档权限模式：
- `app/updates.py` 仅访问官方 GitHub Releases（稳定正式版及对应平台资产，带 `ETag` 缓存），并结合打包内置 `build_info.json`、安装元数据 `install_meta.json`（`build_commit`/`build_asset_sha256`）、`Astra-update.json`（顶层与分平台 `commit`/`built_at`/`sha256`）、Release tag 提交及 `master` HEAD 进行四重构建一致性核验（支持同版本新构建重装与 `master_ahead` / `unverified` 状态分级）；下载使用临时文件与流式进度，独立 worker 在旧进程退出后备份并安装（失败回退）。
- `app/config.py` / `app/tasks.py` / `app/agent.py` / `app/subagents.py` / `app/tools/` / `static/` 实现两档权限模式（`Auto` / `Bypass Permission`）：设置默认权限存 `~/.astra/config.json`（`default_permission_mode`），会话各自独立持久化 `permission_mode`，切入 `bypass` 前端弹窗确认且后端强制 `confirmed=true`，`AgentRunner` 按模式隔离提示词缓存在同模式下保持前缀稳定、切换模式即时刷新。
- `v0.13.5` 更新提醒在 `install_update()` 的下载、安装、等待重启与失败路径统一清除 `reminder_visible`；前端在 `checking` / `downloading` / `installing` 期间隐藏提醒弹窗，防止轮询旧状态时重现。权限触发器文字行高调整为 `1.25` 并取消标签溢出裁切，保证 `Bypass Permission` 的 `y` 下伸完整显示。
- `v0.13.6` 新增 `app/projects.py` 与 `~/.astra/projects.json`，项目以归一化工作目录为键原子去重持久化；`/api/projects` 与 `/api/projects/select` 负责添加、合并和打开项目，项目列表与历史会话分组取并集。`POST /api/session/new {workspace}` 创建绑定项目的内存草稿，空草稿不落盘；侧栏项目名称、折叠箭头和项目内新建会话为三个独立控件。
- `v0.13.6` `app/skills.py` 资源枚举改为 `os.scandir` 逐层遍历，仅对符号链接/NTFS 联接点调用 `realpath` 校验越界与环，普通目录项直接继承父目录边界拼接真实路径；单个技能资源清单上限 `MAX_SKILL_RESOURCES = 200`，避免 `/api/state` 同步扫描超大技能目录（如上万图标）阻塞事件循环导致桌面端启动超时；`app/desktop.py` 就绪超时日志记录耗时与最后探测错误。
- `v0.13.6` 同版本完成全仓去注释与精简：移除全部源码注释和 docstring、清理未引用死代码并合并重复实现；`/api/state` 单次 Skills 扫描、工具 JSON Schema 共享缓存、会话加载写时复制与 `openai` 延迟导入，使状态接口与启动导入耗时显著下降。
- `v0.14.0` 新增 `app/tools/web.py`（DeepSeek Search/Fetch：白名单字段、64 KB 截断、30s 超时、408/429/5xx 最多重试 2 次、错误码映射与脱敏）与 `app/config.py` 的 `~/.astra/.env` 单键原子读写，`app/main.py` 新增 `/api/web-tools/config`；新增 `app/tools/search.py`（`grep`/`glob`/`patch_file`，固定忽略目录与 2 MB 文件上限，`patch_file` 唯一片段替换 + 原子写）并通过精简 JSON Schema 控制上下文基线；`app/tools/commands.py` 与 `app/background_jobs.py` 切换 Windows PowerShell 执行并补强进程树终止；`static/` 重构设置弹窗为 Claude 风格两栏布局并切换 Anthropic Sans / Anthropic Mono 字体（`tools/extract_claude_fonts.py` 本机提取，woff2 不入库）。
- `v0.14.1` 全仓代码精简与去冗余：删除未引用死代码与冗余导入，合并重复实现（附件水合、UTF-8 截断、写入编码校验、MCP 传输层消息处理与 Supervisor 管理、任务停止清理、子 Agent 工具进程终止、附件解析、更新后重启、安装器窗口与注册表查找），清理无引用前端函数/状态/CSS/SVG 图标；新增 `is_valid_image_data` 图片完整性校验（入库与 `to_data_uri` 拒绝损坏附件）与 `app/model.py` 上游 400 拒收图片时的去图重试；`read_file`/`write_file`/`command_status` 可选数值参数容忍 `None` 占位，图片读取忽略行号参数，`insert` 忽略 `end_line`；子 Agent 结束收尾及 `stop_subagent`/批量停止时清理其名下未完成的后台任务；前端折叠工具卡片 `.tool-body` 首次展开时才填充文本（WeakMap 缓存），降低切换含大工具输出会话的布局开销。
- **`v0.15.1` PDF 版面重组与去重**：`app/tools/pdf.py` 从 `get_drawings()` 提取细水平 `'re'` 填充矩形与 `'l'` 线合并横线规则识别表格带并输出 Markdown 管道表（替代对 Word 三线表返回 0 的默认 `find_tables()`），表外按原生行横向分布判真双栏（≥3 组并排窄行对）或按 span 视觉行聚合单栏文本；返回契约去掉 `pages_content` 与 `matches[*].snippet` 重复载荷，`render=true` 附带页文本。
- `v0.14.2` 内置工具列表分类展示：纯前端展示层改动，后端 `/api/state` 返回的 `tools` 契约不变；`static/app.js` 在工具列表渲染处通过 `TOOL_GROUPS`（5 个固定分类名及工具名映射 `TOOL_GROUP_INDEX`）分桶聚合，按固定分类顺序渲染非空 `.tool-group` 容器（含 `.tool-group-title`「分类名 · 数量」与原有 `.tool-row` 子行，组内保持输入数组相对顺序），未命中已知分类的工具统一追加到末尾「MCP / 其他工具」兜底分组，空列表不渲染任何分组；`static/styles.css` 新增 `.tool-group` / `.tool-group-title` 样式。
- `v0.15.0` PDF 文献读取与预览：后端 `app/tools/pdf.py` 函数级懒加载 `pymupdf`（锁定 `<2` 避免引入 onnxruntime 布局模型依赖；`Astra.spec`/`Astra-macOS.spec` 的 `collect_all` 加入 `pymupdf`），按页/检索/渲染结果经既有 `extract_tool_images` `images` 列表通道递交多模态图像，不新增工具名、不改系统提示词。前端 `static/markdown.js` 新增 `sanitizePdfLink` 严格放行 `pdf:<路径>.pdf#page=N` 生成带 `data-pdf-path`/`data-pdf-page` 的 `<a class="pdf-citation" href="#">`；`static/app.js` 提供统一 `openPdfPreview`，通过动态 `import("/static/vendor/pdfjs/pdf.min.js")`（`workerSrc` 指向本地 `pdf.worker.min.js`，配置本地 `cMapUrl`/`standardFontDataUrl`）渲染 canvas，宽屏并排（默认 46%，拖拽 30%–65%）与 `<960px` 覆盖抽屉自适应，`renderToken` 防竞态与离屏 canvas 绘制保证快速翻页不串帧；点击正文引用与 `kind="pdf"` 工具卡片「预览」按钮均拦截默认行为，切换会话或关闭时 `PDFDocument.destroy()` 释放。`static/vendor/pdfjs/**` 与 `*.bcmap` 通过 `.gitattributes` 禁止换行转换以保证字节与跨端哈希一致。PyMuPDF 许可证为 AGPL-3.0/商业双许可，闭源商业分发前需另行处理授权。

v0.10.2 长会话首屏置底：`static/app.js` 在初始最近 30 条窗口插入后添加 `history-initializing`，由 `static/styles.css` 临时将窗口内条目设为 `content-visibility: visible`；同步读取真实 `scrollHeight` 后置底并同步滚动基线，下一帧恢复 `content-visibility: auto` 后立即重新置底并同步基线，避免屏外条目按 `96px` 估值及恢复优化时高度缩回造成滚动漂移。布局令牌在会话重置与窗口重建时递增，旧窗口的恢复回调不会作用于新会话；用户主动上翻与渐进补渲染规则不变。

```bash
# Windows：安装运行与构建依赖
.venv/Scripts/pip install -r requirements.txt
.venv/Scripts/pip install -r requirements-build.txt

# macOS：安装运行与构建依赖（迁移自 Windows 的 .venv 必须重新创建）
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -r requirements-build.txt

# Windows：源码运行与测试
.venv/Scripts/python -m app.main
.venv/Scripts/python -m app.desktop
.venv/Scripts/python -m unittest discover -s tests -q

# macOS：源码运行与测试
.venv/bin/python -m app.main
.venv/bin/python -m app.desktop
.venv/bin/python -m unittest discover -s tests -q

# 各平台分别原生构建；不可用 Mac 交叉生成 Windows EXE
# Windows：dist/Astra/Astra.exe 与 dist/Astra-Setup.exe
.venv/Scripts/python tools/build_installer.py
# macOS arm64：dist/Astra.app 与 dist/Astra-macOS-arm64.dmg
.venv/bin/python tools/build_installer.py
```

详细版本历史见 [版本控制文档](./version-control.md)；桌面安装静默参数见 `tools/installer_app.py` 与卡片 [v0.7.0-Windows安装包.md](./需求卡片/已实现需求/界面、桌面端与打包/v0.7.0-Windows安装包.md)。
