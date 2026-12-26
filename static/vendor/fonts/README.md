# Anthropic 界面字体（仅本机个人使用，不推送）

本目录保存 Astra 界面使用的 Claude 桌面版同款字体文件，均从**本机已安装的 Claude 桌面版安装包**中提取，用于离线加载：

| 输出文件（本机生成，不入库） | 对应 Astra 字体族 | 来源文件（Claude 渲染层） |
|---|---|---|
| `anthropic-sans-roman-var.woff2` | `"Anthropic Sans"`（常规，可变字重 300–800） | `AnthropicInterface-Variable-*.woff2`（不含 `-no-grade`） |
| `anthropic-sans-italic-var.woff2` | `"Anthropic Sans"`（斜体，可变字重 300–800） | `AnthropicInterface-Italic-Variable-*.woff2`（不含 `-no-grade`） |
| `anthropic-mono-roman.woff2` | `"Anthropic Mono"`（等宽） | `AnthropicMono-Roman-Web*.woff2` |

## 个人使用限制

- 这些字体是 Anthropic 的专有字体，仅限**个人使用**。
- **不推送字体**：远端仓库为公开仓库，本目录下所有字体二进制（`*.woff2` / `*.woff` / `*.ttf` / `*.otf` 及临时/备份文件）都由根目录 `.gitignore` 排除，只允许跟踪本 `README.md` 与提取脚本 `tools/extract_claude_fonts.py`。
- 切勿 `git add -f`、提交或推送任何字体文件；也不要将字体放到仓库其他目录或内联进 CSS/JS。
- 换机或重新克隆仓库后，在本机重新运行提取脚本即可恢复字体。

## 提取命令

需要本机已安装 Claude 桌面版，并具备 Python 3.10+（仅使用标准库，无需安装依赖）。在仓库根目录执行：

```bash
# Windows 与 macOS 通用：自动探测本机 Claude 桌面版安装位置
python tools/extract_claude_fonts.py

# 显式指定 app.asar 或其上级 resources 目录
python tools/extract_claude_fonts.py --source "C:\Program Files\WindowsApps\Claude_<版本>_x64__<哈希>\app\resources\app.asar"
python tools/extract_claude_fonts.py --source "/Applications/Claude.app/Contents/Resources/app.asar"

# 指定输出目录（默认 static/vendor/fonts/）
python tools/extract_claude_fonts.py --dest static/vendor/fonts
```

- **Windows 自动探测**：`%ProgramFiles%\WindowsApps\Claude_*\app\resources\app.asar`、`%LOCALAPPDATA%\AnthropicClaude\app-*\resources\app.asar`、`%LOCALAPPDATA%\Programs\Claude\resources\app.asar` 等常见位置（不写死版本号与哈希）。MSIX 安装的 `WindowsApps` 目录通常不允许直接枚举，脚本会通过当前用户的 AppModel 注册表项读取 Claude 包的安装目录再定位 `app\resources\app.asar`。
- **macOS 自动探测**：`/Applications/Claude.app/Contents/Resources/app.asar` 与 `~/Applications/Claude.app/Contents/Resources/app.asar`；若安装布局不同，请用 `--source` 指定。
- `--source` 也可以指向包含这三个 woff2 的资源目录（脚本会递归查找并优先选择 `main_window/assets` 下的版本）。
- 脚本会校验 woff2 文件头，按固定语义化文件名原子覆盖写入（可重复执行），提取失败时不写入任何文件。

## 回退行为

`static/styles.css` 顶部通过本地路径 `/static/vendor/fonts/...` 声明 `@font-face`（`font-display: swap`）。若本机尚未提取字体（文件缺失），浏览器会静默回退到字体栈中的系统字体，中文回退到 `PingFang SC` / `Microsoft YaHei` / `Noto Sans CJK SC`，界面功能不受影响。KaTeX 公式字体不受影响。
