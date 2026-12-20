# MyAgent

本地运行的个人 Agent Harness。用自然语言提交任务，MyAgent 通过 DeepSeek 决策，在当前工作目录内读取/写入文件、执行命令，并实时展示每一步思考、工具调用与结果。

## 功能

- 本地 Magpie 多模型网关自动对接（读取 `~/.config/magpie/gateway.json` 拉取已注册模型，同时兼容 DeepSeek 官方 `.env` 直连配置如 `deepseek-flash` 作为回退）。
- 独立主对话模型、按模型思考强度（Thinking effort）与思考摘要模型切换：输入区提供级联 Model / Thinking effort 弹出菜单，右侧面板同步提供思考强度与摘要模型设置（支持 `none` / `low` / `medium` / `high` / `xhigh` / `max` 按模型动态展示），选择与按模型 effort 偏好持久化至 `%USERPROFILE%\.myagent\config.json` 重启自动恢复。
- AI 正文流式实时输出与离线安全 Markdown 渲染：逐块推送正文增量并按帧渲染排版，中途停止自动保留已输出内容。
- Agent 主循环：模型回复 → 工具调用 → 本地执行 → 结果回传模型 → 流式最终回复。
- 六个内置工具：`read_file`（支持文本与图片）、`write_file`、`list_files`、`run_command`（支持前台执行与 `background=true` 后台长时间命令）、`command_status`、`stop_command`。
- 会话框发图与多模态预览：支持上传、粘贴截图（`Ctrl+V`）与拖拽图片，待发队列、用户气泡与 `read_file` 图片卡片均支持缩略图及全屏灯箱预览。
- 后台长时间任务管理：模型训练等长命令可跨对话后台运行，日志落盘至 `%USERPROFILE%\.myagent\jobs\`，右侧面板支持实时查日志与一键停止。
- 思考过程展示：流式接收 `reasoning_content`，按 600 字分段调用所选摘要模型生成 40 字内摘要并逐段拼接展示；不足 100 字的短思考直接展示原文，长思考点开可查看完整原文。
- 本地 Web 工作台：工作目录、按工作目录分类的持久化历史会话、自动/手动会话标题、模型配置与刷新、流式 Markdown 渲染、思考行、工具卡片、状态、耗时、停止与新建任务。
- 会话持久化与自动标题：所有会话独立保存至 `%USERPROFILE%\.myagent\sessions\`，重启后完整恢复记忆；新会话首条输入并行调用所选摘要模型自动生成简短标题，用户可随时修改标题。
- SSE 实时推送任务状态、思考摘要、正文流式增量、会话标题更新、模型消息和工具执行事件。
- 执行控制：命令超时、输出截断、工作目录边界、手动停止。
- 页面刷新后恢复当前会话与正在运行的任务状态。
- 跨平台桌面启动器与安装包：Windows 提供 `MyAgent.exe` 与单文件安装包 `MyAgent-Setup.exe`；macOS arm64 提供 `MyAgent.app` 与 `MyAgent-macOS-arm64.dmg`。配置文件与会话统一存放在 `~/.myagent`，关闭窗口即退出。

## 环境要求

- Python 3.11+
- 可用的 DeepSeek API Key
- Windows 桌面版需要 Windows 10/11 与 WebView2 运行时（Windows 11 和已安装 Edge 的系统通常已自带）。
- macOS 桌面版当前交付 Apple Silicon `arm64` 版本，使用系统 WKWebView，无需额外安装浏览器运行时。

## 安装

```bash
python -m venv .venv
# Windows
.venv/Scripts/pip install -r requirements.txt
# macOS（从 Windows 迁移过来的 .venv 不可复用，请先删除后重新创建）
.venv/bin/pip install -r requirements.txt
```

在 macOS 上首次创建环境使用 `python3 -m venv .venv`；如果目录中已有 Windows 的 `.venv/Scripts/python.exe`，先移除该虚拟环境，再用上述命令重新创建。源码目录仍可继续在 Windows 上使用各自重新创建的 `.venv`。

## 配置

密钥通过环境变量或用户目录的 `~/.myagent/.env` 读取（Windows 为 `%USERPROFILE%\.myagent\.env`，macOS 为 `$HOME/.myagent/.env`；优先使用真实环境变量，缺失时再回退读取项目或程序目录 `.env`）。`.env` 已被 `.gitignore` 忽略，不会提交到仓库，也不会进入前端或安装包。

| 配置项 | 说明 | 必需 |
|---|---|---|
| `MAGPIE_ENABLED` | 是否自动对接本地 Magpie 网关，默认 `true` | 否 |
| `MAGPIE_BASE_URL` | 手动指定 Magpie 网关地址（不填则自动读取 `~/.config/magpie/gateway.json`） | 否 |
| `MAGPIE_API_KEY` | Magpie 网关鉴权密钥（仅在 Magpie 启用 Gateway Key 时填写） | 否 |
| `DEEPSEEK_API_KEY` | DeepSeek 直连 API 密钥（未运行 Magpie 时必需） | 否 |
| `DEEPSEEK_BASE_URL` | OpenAI 兼容直连接口地址，例如 `https://api.deepseek.com/v1` | 否 |
| `DEEPSEEK_MODEL` | 直连主模型名称，默认推荐 `deepseek-flash` | 否 |
| `DEEPSEEK_REASONING_EFFORT` | 思考强度，可选 `low` / `high` / `max`，默认 `high` | 否 |
| `THINKING_SUMMARY_MODEL` | 默认思考摘要模型 ID（留空则跟随主模型，工作台切换优先） | 否 |
| `THINKING_SUMMARY_ENABLED` | 是否启用思考摘要，默认 `true` | 否 |
| `THINKING_SUMMARY_THRESHOLD` | 触发摘要的单段最小字符数，默认 `100` | 否 |
| `THINKING_SUMMARY_CHUNK_CHARS` | 思考分段上限，默认 `600`；向前回看 100 字寻找句号或换行分界 | 否 |
| `THINKING_SUMMARY_MAX_CHARS` | 每段摘要目标长度，默认 `40` | 否 |
| `THINKING_SUMMARY_TIMEOUT_SECONDS` | 单段摘要超时秒数，默认 `30` | 否 |
| `THINKING_SUMMARY_CONCURRENCY` | 摘要并发上限，默认 `3` | 否 |
| `MYAGENT_HOST` | 监听地址，默认 `127.0.0.1` | 否 |
| `MYAGENT_PORT` | 监听端口，默认 `8000` | 否 |

推荐使用 `.env`：

```bash
cp .env.example .env          # Windows: Copy-Item .env.example .env
```

然后编辑 `.env`，把第一行的 Key 替换成真实值：

```dotenv
DEEPSEEK_API_KEY=sk-你的密钥
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_MODEL=deepseek-flash
```

也可以直接使用系统环境变量（优先级更高）。PowerShell 示例：

```powershell
$env:DEEPSEEK_API_KEY="sk-..."
$env:DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"
$env:DEEPSEEK_MODEL="deepseek-flash"
.venv\Scripts\python.exe -m app.main
```

macOS / Linux：

```bash
export DEEPSEEK_API_KEY="sk-..."
export DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"
export DEEPSEEK_MODEL="deepseek-flash"
.venv/bin/python -m app.main
```

打开 <http://127.0.0.1:8000/>，在顶部填写一个已存在的工作目录绝对路径，然后提交任务。

`.env` 加载逻辑是项目内置的，不需要额外安装 `python-dotenv`。未配置模型时服务仍可启动，但任务提交会返回可读的配置缺失提示。思考相关配置都有默认值，不写也能正常使用。

## 桌面版与安装包

Windows 提供单文件图形化安装包 `dist/MyAgent-Setup.exe`：双击即可安装（默认安装到 `%LOCALAPPDATA%\Programs\MyAgent`，无需管理员权限），再次运行新版本安装包会自动识别原安装目录一键覆盖更新，并完整保留 `~/.myagent` 下的配置文件与历史会话；同时创建桌面/开始菜单快捷方式并注册 Windows 应用卸载入口（`Uninstall.exe`）。卸载只清理 MyAgent 拥有的程序文件，保留安装目录中的无关文件；默认完整保留用户数据。

macOS 提供 `dist/MyAgent.app` 与 `dist/MyAgent-macOS-arm64.dmg`。当前未签名版本首次打开时，在 Finder 中右键 `MyAgent.app` 选择“打开”即可；Windows 与 Mac 安装包必须分别在对应操作系统原生构建，不能使用 PyInstaller 跨系统交叉生成。

首次启动桌面版会弹出系统文件夹选择框，选择的工作目录保存在 `~/.myagent/config.json`（Windows 若存在旧版 `%LOCALAPPDATA%\MyAgent\config.json` 会自动迁移），下次启动自动沿用；界面顶部的“选择”按钮可随时重新选择。

开发调试（源码运行）：

```bash
# Windows
.venv/Scripts/python -m app.desktop
# macOS
.venv/bin/python -m app.desktop
```

构建桌面版与安装包：

```bash
# Windows
.venv/Scripts/pip install -r requirements-build.txt
# 仅构建绿色目录版：dist/MyAgent/MyAgent.exe
.venv/Scripts/python tools/build_desktop.py
# 一键构建绿色版 + 单文件安装包：dist/MyAgent-Setup.exe（不含真实 .env 密钥）
.venv/Scripts/python tools/build_installer.py

# macOS arm64
.venv/bin/pip install -r requirements-build.txt
# 仅构建 APP：dist/MyAgent.app
.venv/bin/python tools/build_desktop.py
# 一键构建 APP + DMG：dist/MyAgent-macOS-arm64.dmg
.venv/bin/python tools/build_installer.py
```

安装版与桌面版统一从 **`~/.myagent/.env`** 读取配置（缺失时回退程序同目录 `.env`），历史会话保存在 `~/.myagent/sessions/`，日志写入 `~/.myagent/logs/myagent.log`，WebView 数据位于 `~/.myagent/webview/`。安装包内只含 `.env.example` 模板，绝不内嵌构建机的真实密钥、配置、会话、附件、日志或 WebView 数据。

桌面窗口默认尺寸取屏幕可用区域约 80%，最小 1024×640；`MYAGENT_PORT` 被占用时自动改用空闲端口，关闭窗口即退出并停止后台服务。

## 使用说明

- **工作目录**：文件读写、目录枚举和命令执行都限制在该目录内；相对路径基于工作目录解析。
- **任务执行**：同一时间只运行一个任务；运行期间会禁用发送并显示停止按钮。
- **模型输出渲染**：Agent 回复自动以离线安全 Markdown 渲染（支持标题、加粗/斜体/删除线、行内代码、代码块、引用、嵌套列表、表格与安全链接，转义原始 HTML 防 XSS）；用户消息、思考区与工具输出保持纯文本。
- **思考行**：与工具行样式一致，行内显示“思考”和按段拼接的摘要；不足 100 字的短思考直接显示原文，长思考点击行可展开完整原文。
- **工具卡片**：展示工具名、关键参数、运行状态、耗时和输出；命令输出与文件内容有长度上限，超出会标记截断。
- **停止**：停止会终止当前子进程、中断模型等待并取消未完成的摘要请求，任务进入“已停止”状态。
- **会话持久化与目录分类**：每次对话自动落盘到 `%USERPROFILE%\.myagent\sessions\`；左侧栏按工作目录自动归类展示历史会话，点击可切换并恢复完整对话记忆与工作目录，悬停或双击标题可手动修改名称（也可删除会话）。
- **自动生成标题**：每个新会话收到首条用户输入时，并行调用关闭思考模式的 `deepseek-flash` 生成简短标题；用户手动改名后会被锁定，不再被自动覆盖。
- **新建任务**：开启新的空白草稿会话并回到欢迎页（历史会话保留在左侧列表中）；任务运行中不能新建或切换会话。
- **刷新恢复**：页面重新加载后会从 `/api/state` 恢复会话（含思考原文与摘要），并重新订阅正在运行任务的 SSE 事件。

## 测试

```bash
# Windows
.venv/Scripts/python -m unittest discover -s tests -v
# macOS
.venv/bin/python -m unittest discover -s tests -v
```

测试覆盖：

- 工具路径穿越（`..`、绝对路径、Windows 目录联接/符号链接）、文件不存在、参数错误、读写与列表、命令超时/非零退出/输出截断。
- Agent 单轮回复、工具结果回传、多工具调用、工具失败、参数非法、模型异常、停止模型等待、停止运行中命令。
- 思考分段（600 字上限、标点回看、硬切兜底）、100 字阈值、摘要并发与超时、单段摘要失败降级、停止时取消未完成摘要、`reasoning_content` 回传。
- API 校验、任务冲突、停止幂等、SSE 事件与断点续传、请求体上限、密钥不出现在响应中。
- Markdown 渲染：标题、表格、引用、多级嵌套列表、行内/块级代码、安全链接及 XSS 转义拦截。
- 会话持久化与标题：多工作目录分组、独立 JSON 原子落盘、重启恢复记忆、无思考自动标题生成、手动改名锁保护与删除。
- 桌面启动器与安装包：端口选择、服务就绪与关闭、窗口参数装配、工作目录记忆、路径分层、静默安装/覆盖升级数据保留与卸载。
- 自动化测试定位与不测范围（文档/原型/纯 CSS 片段）详见 [测试文档](docs/testing.md)。

### 浏览器端到端验证（不消耗真实 API）

终端 1：启动本地假模型服务。

```bash
.venv/Scripts/python.exe tests/support/fake_openai_server.py 8765
```

终端 2：让 MyAgent 指向假模型启动。

```bash
DEEPSEEK_API_KEY=fake \
DEEPSEEK_BASE_URL=http://127.0.0.1:8765/v1 \
DEEPSEEK_MODEL=fake-deepseek \
MYAGENT_PORT=8123 \
.venv/Scripts/python.exe -m app.main
```

打开 <http://127.0.0.1:8123/>。假模型会按任务关键词返回不同脚本：

- 普通任务：长思考分段摘要 → `list_files` → `read_file AGENTS.md` → 最终总结。
- 包含“短思考”：思考不足阈值，直接行内展示原文，不触发摘要。
- 包含“停止”：执行长命令，用于验证运行状态与停止按钮。
- 包含“错误”：读取不存在的文件，用于验证失败工具卡片和错误回传。
- 包含“写入”：写入 `generated/hello.txt`，用于验证写文件与结果展示。
- 包含“Markdown”或“排版”：返回包含标题、加粗、表格、引用、嵌套列表、代码块、安全链接与 XSS 探针文本的回复，用于验证 Markdown 渲染与安全转义。

假模型同时响应摘要请求（system prompt 含“思考摘要器”），因此可以完整验证摘要逐段出现、点击思考行展开原文、刷新后思考与摘要恢复。

## 项目结构

```text
app/
  main.py            FastAPI 入口、HTTP API、SSE、静态页面
  config.py          环境变量、路径分层、config.json 原子读写与运行配置
  context_usage.py   模型上下文窗口解析、Token 估算与占用校准
  attachments.py     图片附件魔数校验、持久化与多模态 Data URI 展开
  background_jobs.py 后台长时间命令进程与日志管理
  magpie.py          本地 Magpie 网关自动发现与 /v1/models 目录拉取
  model_manager.py   多模型目录管理、主/摘要模型选择与持久化
  desktop.py         桌面启动器、后台服务与原生窗口
  schemas.py         API 与工具数据结构
  agent.py           Agent 主循环与正文流式推送
  thinking.py        思考累积、分段、摘要任务与降级
  model.py           OpenAI 兼容流式调用、多模型路由与响应解析
  events.py          SSE 事件定义与序列化
  sessions.py        ~/.myagent/sessions 持久化存储与工作目录分组
  tasks.py           当前任务、停止状态与多会话管理
  tools/
    registry.py      工具注册、参数校验与调用分发
    files.py         文件读取、写入和目录列表
    commands.py      命令执行、超时与进程终止
static/
  index.html         工作台页面
  styles.css         页面样式
  markdown.js        离线安全 Markdown 渲染器
  app.js             API/SSE 交互与界面渲染
assets/
  icon.ico / icon.icns  Windows / macOS 应用图标
tools/
  build_desktop.py   PyInstaller 桌面版构建脚本
  build_installer.py 单文件 Windows 安装包构建脚本
  installer_app.py   图形化安装 / 更新 / 卸载向导
MyAgent.spec         Windows 桌面版 PyInstaller 打包配置
MyAgent-Setup.spec   单文件安装包 PyInstaller 配置
MyAgent-macOS.spec   macOS 桌面版 PyInstaller 打包配置
tests/               自动化测试与假模型服务
docs/
  product-overview.md  产品总览（定位、主流程、安全红线与需求卡片入口）
  technical-design.md  技术文档（全局架构、API/SSE 契约、配置与安全边界）
  version-control.md   版本控制文档（版本标识与发布记录）
  testing.md           测试文档（三类测试边界与聚焦模块映射）
  需求卡片/             _模板.md / 已实现需求/（6 个分类与 _索引.md） / 待实现需求/
```

## 安全边界

- 服务默认只监听 `127.0.0.1`，不要直接暴露到局域网或公网。
- 所有文件操作在解析真实路径后校验是否仍位于工作目录内，阻止 `..`、绝对路径和符号链接逃逸。
- 命令工作目录固定为所选工作目录，stdin 置空以避免交互式命令挂起。
- 请求体、文件读写内容、命令输出、目录条目数和命令超时均有上限。
- 日志不记录 API 密钥、完整文件内容或思考原文，只记录长度、分块数和摘要状态。
- 这些限制用于降低误操作风险，不等同于完整沙箱。

## 开发与协作流程

1. **批量生成待实现卡片 → 审阅循环（主目录）**：新需求先按 [`docs/需求卡片/_模板.md`](docs/需求卡片/_模板.md) 批量写入 `docs/需求卡片/待实现需求/`，核对已实现卡片与各新卡片间代码冲突，各自反复审阅直到确认通过。
2. **独立 Worktree 并行开发**：每张审核通过的卡片分配独立分支与 `git worktree`，由独立 Agent 先派测试子 Agent 写聚焦测试，再实现代码并通过聚焦测试后提交（并行期间禁改公共文档、版本号与执行打包）。
3. **主目录按序合并**：本批并行分支全部完成后，在主目录按顺序逐个 `git merge` 回主分支。
4. **合并后统一验证与打包**：在主目录统一跑全量回归、电脑与浏览器操作测试，按需更新版本号并重新打包，全部完成后交由用户一次性实测。
5. **验收通过 → 归档并清理 Worktree**：用户实测通过后，将已完成卡片移入 `已实现需求/` 对应分类子文件夹并更新 `_索引.md`，更新版本状态为“已发布”，清理已合并的临时 Worktree 与分支并提交 Git。

完整执行规则见 [AGENTS.md](AGENTS.md)。

## 项目文档

- [产品总览](docs/product-overview.md)：产品定位、主流程、全局红线与需求卡片入口。
- [需求卡片索引](docs/需求卡片/已实现需求/_索引.md)：38 张最小功能卡片（含决策表、验收清单、代码锚点、流程图与论文式伪代码）。
- [技术文档](docs/technical-design.md)：全局技术栈、架构图、HTTP/SSE 契约、配置项与安全边界。
- [版本控制文档](docs/version-control.md)：版本号、发布记录与文档字重联动规范。
- [测试文档](docs/testing.md)：三类测试边界、聚焦测试映射与交付红线。
