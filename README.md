# MyAgent

本地运行的个人 Agent Harness。用自然语言提交任务，MyAgent 通过 DeepSeek 决策，在当前工作目录内读取/写入文件、执行命令，并实时展示每一步工具调用与结果。

## 功能

- DeepSeek 官方 API（OpenAI 兼容接口）接入。
- Agent 主循环：模型回复 → 工具调用 → 本地执行 → 结果回传模型 → 最终回复。
- 四个内置工具：`read_file`、`write_file`、`list_files`、`run_command`。
- 本地 Web 工作台：工作目录、对话记录、工具卡片、状态、耗时、停止与新建任务。
- SSE 实时推送任务状态、模型消息和工具执行事件。
- 执行控制：命令超时、输出截断、工作目录边界、手动停止。
- 页面刷新后恢复当前会话与正在运行的任务状态。

## 环境要求

- Python 3.11+
- 可用的 DeepSeek API Key

## 安装

```bash
python -m venv .venv
# Windows
.venv/Scripts/pip install -r requirements.txt
# macOS / Linux
# source .venv/bin/activate && pip install -r requirements.txt
```

## 配置

密钥通过环境变量或项目根目录的 `.env` 读取，优先使用真实环境变量。`.env` 已被 `.gitignore` 忽略，不会提交到仓库，也不会进入前端。

| 配置项 | 说明 | 必需 |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥 | 是 |
| `DEEPSEEK_BASE_URL` | OpenAI 兼容接口地址，例如 `https://api.deepseek.com/v1` | 是 |
| `DEEPSEEK_MODEL` | 模型名称，例如 `deepseek-chat` | 是 |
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
DEEPSEEK_MODEL=deepseek-chat
```

也可以直接使用系统环境变量（优先级更高）。PowerShell 示例：

```powershell
$env:DEEPSEEK_API_KEY="sk-..."
$env:DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"
$env:DEEPSEEK_MODEL="deepseek-chat"
.venv\Scripts\python.exe -m app.main
```

Git Bash / macOS / Linux：

```bash
export DEEPSEEK_API_KEY="sk-..."
export DEEPSEEK_BASE_URL="https://api.deepseek.com/v1"
export DEEPSEEK_MODEL="deepseek-chat"
.venv/Scripts/python.exe -m app.main
```

打开 <http://127.0.0.1:8000/>，在顶部填写一个已存在的工作目录绝对路径，然后提交任务。

`.env` 加载逻辑是项目内置的，不需要额外安装 `python-dotenv`。未配置模型时服务仍可启动，但任务提交会返回可读的配置缺失提示。

## 使用说明

- **工作目录**：文件读写、目录枚举和命令执行都限制在该目录内；相对路径基于工作目录解析。
- **任务执行**：同一时间只运行一个任务；运行期间会禁用发送并显示停止按钮。
- **工具卡片**：展示工具名、关键参数、运行状态、耗时和输出；命令输出与文件内容有长度上限，超出会标记截断。
- **停止**：停止会终止当前子进程并中断模型等待，任务进入“已停止”状态。
- **新建任务**：清空当前会话（进程内存）并回到欢迎页；任务运行中不能新建。
- **刷新恢复**：页面重新加载后会从 `/api/state` 恢复会话，并重新订阅正在运行任务的 SSE 事件。

## 测试

```bash
.venv/Scripts/python -m unittest discover -s tests -v
```

测试覆盖：

- 工具路径穿越（`..`、绝对路径、Windows 目录联接/符号链接）、文件不存在、参数错误、读写与列表、命令超时/非零退出/输出截断。
- Agent 单轮回复、工具结果回传、多工具调用、工具失败、参数非法、模型异常、停止模型等待、停止运行中命令。
- API 校验、任务冲突、停止幂等、SSE 事件与断点续传、请求体上限、密钥不出现在响应中。
- 技术文档关键约束。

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

- 普通任务：`list_files` → `read_file AGENTS.md` → 最终总结。
- 包含“停止”：执行长命令，用于验证运行状态与停止按钮。
- 包含“错误”：读取不存在的文件，用于验证失败工具卡片和错误回传。
- 包含“写入”：写入 `generated/hello.txt`，用于验证写文件与结果展示。

## 项目结构

```text
app/
  main.py            FastAPI 入口、HTTP API、SSE、静态页面
  config.py          环境变量与运行配置
  schemas.py         API 与工具数据结构
  agent.py           Agent 主循环
  model.py           DeepSeek 调用与响应解析
  events.py          SSE 事件定义与序列化
  tasks.py           当前任务、停止状态和会话记录
  tools/
    registry.py      工具注册、参数校验与调用分发
    files.py         文件读取、写入和目录列表
    commands.py      命令执行、超时与进程终止
static/
  index.html         工作台页面
  styles.css         页面样式
  app.js             API/SSE 交互与界面渲染
tests/               自动化测试与假模型服务
docs/                产品设计文档与技术文档
```

## 安全边界

- 服务默认只监听 `127.0.0.1`，不要直接暴露到局域网或公网。
- 所有文件操作在解析真实路径后校验是否仍位于工作目录内，阻止 `..`、绝对路径和符号链接逃逸。
- 命令工作目录固定为所选工作目录，stdin 置空以避免交互式命令挂起。
- 请求体、文件读写内容、命令输出、目录条目数和命令超时均有上限。
- 日志不记录 API 密钥、完整文件内容或无边界命令输出。
- 这些限制用于降低误操作风险，不等同于完整沙箱。

## MVP 范围

当前不包含多 Agent 协作、其他模型提供商、插件机制、命令审批 UI、Token 预算、长期记忆、上下文压缩、会话持久化与历史恢复。会话和任务状态只保存在当前服务进程内存中，服务重启后清空。
