# Astra 测试文档

> 核心原则：**自动化测试只用来“守红线、防以后改坏”，绝不替代你按需求卡片在真实环境里的最终验收。**
> 单个功能的具体验收标准以 [需求卡片/已实现需求/_索引.md](./需求卡片/已实现需求/_索引.md) 与 [需求卡片/待实现需求/](./需求卡片/待实现需求/) 为准。

## 1. 三类测试边界

| 类别 | 包含内容 | 验证方式 |
|---|---|---|
| **不写自动化单测** | 文档措辞/结构修改、废弃 `prototypes/` 原型、纯 CSS 字号/配色/DOM 片段字符串正则匹配 | 人工扫一眼即可，改文案或调样式不该触发假红灯 |
| **自动化聚焦防退化** | 安全红线（路径越界/零密钥/XSS）、数据不丢（原子写入/升级保数据/未闭合工具修复/插话保缓存/后台子 Agent 回传）、纯函数边界与阈值 | 改动哪域跑哪域（见下表）；发版或跨核心模块大改跑全量 `unittest` |
| **真实环境黑盒验收** | 前端真实交互与视觉布局、输入区焦点/拖拽/灯箱、提示音/桌面通知，**Windows `Astra.exe` / 安装升级与 macOS `Astra.app` / DMG 启动** | 内置浏览器 + 假模型验证关键场景；打包后由你亲手实测确认 |

统一命令（Windows 使用 `.venv\Scripts\python.exe`，macOS 使用 `.venv/bin/python`）：
- 聚焦单测：`<平台 Python> -m unittest <测试模块名> -v`
- 全量单测：`<平台 Python> -m unittest discover -s tests -q`
- 假模型端到端服务：终端 1 运行 `<平台 Python> tests/support/fake_openai_server.py 8765`，终端 2 设置隔离 `ASTRA_HOME` 及 `DEEPSEEK_BASE_URL=http://127.0.0.1:8765/v1` 启动 `<平台 Python> -m app.main`。

## 2. 聚焦测试域映射（共 32 个模块）

| 功能域 | 对应代码 | 聚焦测试模块 | 守住的核心底线 |
|---|---|---|---|
| 文件、命令、读图与后台任务 | `app/tools/`、`app/attachments.py`、`app/background_jobs.py` | `tests.test_tools`、`tests.test_multimodal_jobs` | 越界/软链拦截、按行流式读取（大文件靠后定位、UTF-8 边界截断、`cat -n` 视图、图片拒绝行号、`asyncio.to_thread`）与按行修改（禁 `mode="read"`、同步写、保留编码/CRLF/BOM/POSIX 权限位、拒改二进制/有损解码、`replace_with_retry` 原子替换）、**Windows 无黑框与 POSIX 独立进程组完整终止**、Windows 前后台 PowerShell 语法/编码/退出码/进程树与 `pwsh` 优先回退、魔数校验、10 MB 上限、后台任务生命周期 |
| PDF 文献读取（`read_file`） | `app/tools/files.py`、`app/tools/pdf.py` | `tests.test_pdf_read` | `kind="pdf"` 概览/`toc`/`sections`、真双栏不串栏、`[p.N]` 页码与不含 `total_lines`、加密/无文字层/损坏/100 MB/引擎缺失错误码、Auto/Bypass 边界、`write_file` 拒写 PDF、依赖不含 onnxruntime（`v0.15.0`）；**`v0.15.1` 新增：精读无 `pages_content` 单份正文与序列化不翻倍、单栏公式视觉行聚合顺序、细 `'re'` 横线三线表管道输出与跨行单元格合并、`query` 片段不重复、`render=true` 同返正文、表格/公式看图 `note`（`v0.15.1` 开发中）** |
| PDF 预览与引用跳转 | `app/main.py`、`static/markdown.js`、`static/app.js`、`static/vendor/pdfjs/` | `tests.test_pdf_preview` | `/api/workspace/pdf` 200/206/416/403/404/413/415、强 `no-store` 与句柄释放、PDF.js 静态资源 JS MIME、`pdf:` 链接白名单与 XSS 拦截；浏览器/桌面实测正文引用与工具卡片「预览」跳页（`v0.15.0`） |
| DeepSeek 联网工具与密钥配置 | `app/tools/web.py`、`app/config.py`、`app/main.py`、`app/tools/registry.py`、`static/` | `tests.test_web_tools`、`tests.test_api`、`tests.test_config` | `web_search`/`fetch_url` 请求格式与白名单字段、64 KB UTF-8 截断、30s 超时与 408/429/5xx 有界重试、401/402/429/404/5xx 错误码映射、未配置 Key 拒绝发请求、`DEEPSEEK_API_KEY` 复用与 `~/.astra/.env` 单键原子写入/清除、接口/日志/前端零明文 Key、主/子 Agent 注册 |
| 代码检索与精确编辑 | `app/tools/search.py`、`app/tools/files.py`、`app/tools/registry.py`、`static/app.js` | `tests.test_code_tools` | `grep` 正则/include/上下文/排序/上限、`glob` 递归与上限、`patch_file` 唯一匹配/0 处/多处行号/`replace_all`、编码与 CRLF/BOM/GBK 保真、权限位与原子替换、忽略目录/二进制/超 2 MB/越界软链跳过、Auto 越界拒绝与 Bypass 放行、主/子 Agent 注册 |
| Skills 渐进式披露与触发 | `app/skills.py`、`app/tools/skills.py`、`app/agent.py`、`app/main.py`、`static/` | `tests.test_skills` | 仅扫全局 `~/.agents/skills` 与 `<workspace>/skills`（禁扫 `.agents`）、首轮仅摘要进上下文、跨目录安全只读、技能根目录边界拦截、子 Agent 隔离与 `/` 向上菜单、超大技能目录资源清单上限 200 且不逐文件 `realpath`（`v0.13.6`） |
| 全局 MCP 客户端与保活 | `app/mcp.py`、`app/tools/mcp.py`、`app/subagents.py`、`app/agent.py`、`app/main.py`、`static/` | `tests.test_mcp` | 仅全局 `mcp.json`、密钥脱敏、`stdio` 无黑框/`Streamable HTTP`/`Legacy SSE`、三大原语与图片多模态、健康探查自动重启、主/子 Agent 调用与停止/插话/退服清理 |
| **上下文自动压缩与接力** | **`app/compaction.py`、`app/context_usage.py`、`app/agent.py`、`app/model.py`、`app/tasks.py`、`app/main.py`、`static/`** | **`tests.test_compaction`** | **阈值弹窗配置与基础占用下限校验、低占用保缓存、去系统提示词/tools 突出用户原话、工具结束/发新消息前触发、同会话重置、超限报错即停与 `/compact`** |
| Agent 主循环、插话、子 Agent 与模型 | `app/agent.py`、`app/subagents.py`、`app/tools/subagents.py`、`app/model.py`、`app/magpie.py`、`app/model_manager.py`、`app/context_usage.py`、`app/thinking.py`、`app/events.py` | `tests.test_agent`、`tests.test_subagents`、`tests.test_steer`、`tests.test_thinking`、`tests.test_models`、`tests.test_context_usage` | 未闭合 `tool_call_id` 修复、插话保前缀与角色交替、子 Agent 405 只读/防递归/回传唤醒、**Thinking 零摘要与原文折叠、独立压缩/标题模型路由**、上下文校准 |
| HTTP API、SSE 与配置 | `app/main.py`、`app/schemas.py`、`app/config.py` | `tests.test_api`、`tests.test_config` | 密钥零泄露、工作区图片强防缓存与按消息快照、SSE 续传、环境变量优先级与 `ASTRA_HOME` 隔离（兼容 `MYAGENT_HOME`） |
| 离线 Markdown 与 KaTeX | `static/markdown.js`、`static/vendor/katex/` | `tests.test_markdown` | Node 实跑安全渲染、防 XSS、`trust: false`、货币/代码/未闭合公式防误伤 |
| 对话界面与滚底交互 | `static/index.html`、`static/styles.css`、`static/app.js` | `tests.test_scroll_bottom` | 悬浮「一键回到底部」挂载与层级、`180px` 阈值、瞬间置底恢复跟底、多源同步与空态/切视图隐藏 |
| **长会话渐进渲染** | **`static/app.js`、`static/styles.css`** | **`tests.test_history_windowing`** | **首屏最近 30 条真实布局置底、恢复屏外渲染优化不漂移、上翻 `120px` 阈值与每批 20 条、锚点视口保持、全部历史终态、短会话、自动跟底、运行中实时追加、完整工具计数与快速切换隔离** |
| **设置、图标与任务返回交互** | **`static/index.html`、`static/styles.css`、`static/app.js`** | **`tests.test_ui_polish`** | **设置命名一致、精细 SVG 与点击区域、品牌中心线及字号层级、任务返回按钮显隐与状态保留** |
| Claude 风格设置页 | `static/index.html`、`static/styles.css`、`static/app.js` | `tests.test_settings_ui`、`tests.test_ui_polish` | 两栏布局、左导航三组条目与数量徽章、搜索过滤/无匹配/清空恢复、全部既有 `id`/ARIA 钩子保留、六个面板切换与刷新、未保存表单保留、默认权限二次确认、窄窗口媒体查询、离线无外链资源 |
| 界面字体对齐 Claude | `static/styles.css`、`static/vendor/fonts/README.md`、`tools/extract_claude_fonts.py`、`.gitignore` | `tests.test_typography` | 本地 `@font-face` 与 `swap`、Anthropic Sans/Mono 字体栈与中文回退、KaTeX 不受影响、无外链字体、字体文件被 `.gitignore` 排除不入库、提取脚本 asar 解析与文件匹配、字体缺失回退 |
| 会话持久化、标题与并发 | `app/sessions.py`、`app/tasks.py` | `tests.test_sessions`、`tests.test_concurrent_sessions` | 原子写入、坏文件跳过、**Windows/POSIX 路径语义分组**、手动标题锁、16 并发上限与模型/草稿/停止/删除隔离、新建草稿绑定当前项目且空会话不落盘 |
| 项目一级实体与侧栏交互 | `app/projects.py`、`app/main.py`、`app/tasks.py`、`app/sessions.py`、`static/` | `tests.test_projects`、`tests.test_sessions`、`tests.test_api`、`tests.test_ui_polish`、`tests.test_reliability_regressions` | 空项目原子持久化与跨重启保留、路径归一化去重、持久化项目与历史分组合并、项目选择/折叠/项目内新建会话交互、长路径省略与异步防重复点击 |
| 核心可靠性与前端流畅度 | `app/agent.py`、`app/tasks.py`、`app/sessions.py`、`app/background_jobs.py`、`app/mcp.py`、`app/subagents.py`、`static/app.js`、`static/markdown.js` | `tests.test_reliability_regressions` | Agent 停止/失败后的协议交替与部分回复保留、手动压缩占用互斥、后台监控异常清理进程树、MCP 写入总超时/单行上限/资源分页、子 Agent 初始化失败释放槽位、前端思考增量 rAF 合批、会话与日志竞态隔离及未闭合 Markdown 线性处理 |
| **桌面壳与双平台安装包** | **`app/desktop.py`、`tools/build_desktop.py`、`tools/build_installer.py`、`tools/installer_app.py`、`Astra*.spec`** | **`tests.test_desktop`、`tests.test_installer`、`tests.test_macos_packaging`** | **Windows/macOS 后端与通知、静态 SHA256、零敏感内容、MyAgent→Astra 数据/安装迁移、最小所有权卸载与危险路径拒绝、Windows WebView2 运行时完整收集与载荷校验、macOS DMG Applications 拖拽入口** |
| 两档权限模式（Auto / Bypass Permission） | `app/schemas.py`、`app/config.py`、`app/tasks.py`、`app/tools/`、`app/skills.py`、`app/attachments.py`、`app/agent.py`、`app/subagents.py`、`app/main.py`、`static/` | `tests.test_permissions`、`tests.test_ui_polish` | `Auto`/`Bypass` 两档常量、默认偏好验证、会话独立持久化、跨目录/软链/外部 `cwd`/Skill `.env` 放行与技术护栏保留、二次确认 `422`/运行锁 `409`、提示词缓存切换刷新、主/子 Agent 继承、前端胶囊/弹窗/状态机、**权限标签 `y` 下伸完整显示** |
| 桌面在线更新 | `app/updates.py`、`app/desktop.py`、`app/main.py`、`static/`、`tools/build_desktop.py`、`tools/build_installer.py`、`tools/installer_app.py` | `tests.test_updates`、`tests.test_update_ui`、`tests.test_installer` | 官方稳定 Release 与构建一致性四重核验（同版本新构建/`master_ahead`/`ETag` 降级）、首次提醒持久化、实时进度、活动任务阻断、独立 worker 退出后安装、Mac/Windows 失败回退、worker 失效恢复、双平台校验清单合并、**下载/安装/失败期间不重复弹出提醒** |

## 3. 通用交付红线

1. 所有自动化测试与实测均须使用临时目录、独立 `ASTRA_HOME` 与独立测试注册表键，不得污染用户真实 `~/.astra` 或系统安装状态。
2. `test_models.py` 与 `test_subagents.py` 当前体量偏大（各约千行），后续改动到对应模块时优先按需求卡片拆分瘦身，不继续堆砌重复 mock。
3. 改动涉及运行代码、静态资源或打包配置时，**在 Windows 重新构建并验证 `dist/Astra/Astra.exe` 与 `dist/Astra-Setup.exe`，在 Mac 原生构建并验证 `dist/Astra.app` 与 `dist/Astra-macOS-arm64.dmg`**，由用户实测通过后才收口。
