"""本地 OpenAI 兼容假模型服务，仅用于端到端验证。

用法：python tests/support/fake_openai_server.py 8765

- stream=true 时按 OpenAI SSE 格式返回 reasoning_content、content 和 tool_calls 增量。
- 摘要请求（system prompt 含“思考摘要器”）返回普通 JSON 短摘要。
"""

from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


MODEL_NAME = "fake-deepseek"
SUMMARY_MARKER = "思考摘要器"
TITLE_MARKER = "会话标题生成器"
COMPACTION_MARKER = "上下文全量交接器"
SUBAGENT_MARKER = "你是 MyAgent 派发的子 Agent"

FAKE_MAGPIE_MODELS = [
    {
        "id": "deepseek/deepseek-flash",
        "object": "model",
        "type": "model",
        "owned_by": "deepseek",
        "display_name": "DeepSeek-V4.1-Flash",
        "magpie_label": "DeepSeek-V4.1-Flash · DeepSeek",
        "context_window": 128000,
        "reasoning": True,
        "reasoning_levels": ["none", "low", "high", "max"],
        "tool_call": True,
    },
    {
        "id": "kimi/k3.1-pro",
        "object": "model",
        "type": "model",
        "owned_by": "kimi",
        "display_name": "Kimi K3.1 Pro",
        "magpie_label": "Kimi K3.1 Pro · Kimi Code",
        "context_window": 256000,
        "reasoning": True,
        "reasoning_levels": ["low", "high", "max"],
        "tool_call": True,
    },
    {
        "id": "auto/step-5",
        "object": "model",
        "type": "model",
        "owned_by": "science",
        "display_name": "Step 5",
        "magpie_label": "Step 5 · routing group",
        "context_window": 200000,
        "reasoning": True,
        "reasoning_levels": ["low", "medium", "high", "xhigh", "max"],
        "tool_call": True,
    },
]

LONG_REASONING_SENTENCE = (
    "我先检查当前工作目录的结构，确认有哪些文件和目录可以读取。"
    "然后我会查看项目说明文件，了解项目的运行方式和约束。"
    "如果目录中存在配置文件，我会读取它并核对关键参数。"
)
SHORT_REASONING = "目录结构已经确认，接下来读取项目说明文件。"
MEDIUM_REASONING = (
    "我已经读完项目说明，确认了提交和测试的约定。"
    "现在需要把关键结论整理成简洁的回复告诉用户。"
)
MARKDOWN_DEMO_REPLY = """### 目录巡检结果

工作目录 `C:\\Users\\21526\\Desktop\\本地任务` 下的内容如下（共 3 项）：

**根目录文件**

| 文件 | 大小 | 说明 |
|:---|---:|:---:|
| `科研Agent全景清单.md` | 37 KB | Markdown 文档 |
| `~$五-绩效自评价报告-v2.docx` | 162 B | Word 临时锁文件 |
| `draw_framework.py` | 4 KB | 支持 `a | b` 与转义 \\| 测试 |

> 注意：两个 `~$` 开头的是 Office 残留锁文件，如果 Word 打不开，可以先删掉锁文件。

**目录**

- `.agents/skills/`: 包含 `design-system`、`ui-ux-pro-max`
- `_ppt_work/`: PPT 生成工作区，包含：
  - 脚本：`deck.py`、`draw_framework.py`、`__pycache__`
  - 产物：`proto.pptx`、*预览图* 与 ~~旧草稿~~

1. 查看 [项目说明](https://example.com/myagent) 了解更多。
2. 执行下列检查命令：

```python
def check(path: str) -> bool:
    return path.endswith(".md") and "<script>" not in path
```

---

安全转义检查：<script>window.__xss=1</script> <img src=x onerror="window.__xss=2"> [危险链接](javascript:alert(1))"""

MATH_DEMO_REPLY = r"""### 1. 时间线应当这样定义

设数据对应的时刻为 \(t=0\)：

| 阶段 | 时间消耗 | 说明 |
|---|---:|---|
| 数据获取、传输、处理并转成标准格式 | \(\tau_1\) | 从检测器原始数据到可用的 NG-SIM 格式数据 |
| 轨迹修复计算 | \(\tau_2\) | 修复 \(t=0\) 时刻及之前的车辆轨迹 |
| 总延迟 | \(\Delta=\tau_1+\tau_2=5s\) | 修复结果输出时，物理世界已经到 \(t=5s\) |

然后预测模块以修复结果对应的 \(t=0\) 为起点，输出未来 10 秒的轨迹：

\[
\hat{T}(t_0+h),\quad 0<h\le 10s
\]

但当这条预测轨迹在物理时间 \(t=5s\) 被输出时，也可等价写为美元语法 $t_{\text{out}} = \tau_1 + \tau_2 = 5\text{s}$ 与矩阵范数 $\|x\|_2$：

$$
\mathcal{L}(\theta) = \frac{1}{N}\sum_{i=1}^{N} \left\| \hat{T}_i(t_0+h) - T_i(t_0+h) \right\|_2^2
$$

非公式保护验证：单价 $100、区间 $5-$10、代码 `\(\tau_1\)` 与 `$E=mc^2$` 保持原样。"""


def summary_response(text: str, model: str = MODEL_NAME) -> dict:
    del text
    return {
        "id": "chatcmpl-fake-summary",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": f"[{model}] 模型确认了目录和说明文件，准备整理结论。",
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
    }


def title_response(prompt: str) -> dict:
    if "项目A" in prompt or "暗号" in prompt:
        title = "项目A暗号记忆测试"
    elif "项目B" in prompt:
        title = "项目B目录排版检查"
    elif "markdown" in prompt.lower() or "排版" in prompt:
        title = "Markdown 排版巡检"
    elif "短思考" in prompt:
        title = "短思考展示验证"
    elif "停止" in prompt:
        title = "长命令停止验证"
    else:
        title = "本地工作目录任务"
    return {
        "id": "chatcmpl-fake-title",
        "object": "chat.completion",
        "created": 0,
        "model": MODEL_NAME,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": title,
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16},
    }


def tool_response(name: str, arguments: dict, call_id: str = "call_fake_1") -> dict:
    return {
        "id": "chatcmpl-fake-tool",
        "object": "chat.completion",
        "created": 0,
        "model": MODEL_NAME,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments, ensure_ascii=False),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def text_response(content: str, usage: dict | None = None) -> dict:
    return {
        "id": "chatcmpl-fake-text",
        "object": "chat.completion",
        "created": 0,
        "model": MODEL_NAME,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": usage
        or {
            "prompt_tokens": 12400,
            "completion_tokens": 800,
            "total_tokens": 13200,
            "prompt_tokens_details": {"cached_tokens": 9600},
        },
    }


def stream_chunk(delta: dict, finish_reason: str | None = None) -> dict:
    return {
        "id": "chatcmpl-fake-stream",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": MODEL_NAME,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        if self.path.rstrip("/").endswith("/models"):
            self.write_json({"object": "list", "data": FAKE_MAGPIE_MODELS})
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        if not self.path.rstrip("/").endswith("/chat/completions"):
            self.send_error(404)
            return
        length = int(self.headers.get("content-length", "0"))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self.send_error(400)
            return

        req_model = str(body.get("model") or MODEL_NAME)
        messages = body.get("messages") or []
        system_text = "\n".join(
            str(message.get("content") or "")
            for message in messages
            if message.get("role") == "system"
        )
        if SUMMARY_MARKER in system_text:
            self.write_json(summary_response(self.last_user_text(messages), model=req_model))
            return
        if TITLE_MARKER in system_text:
            if "deepseek" in req_model.lower() and body.get("thinking") != {"type": "disabled"}:
                self.send_error(400, "title generation must disable thinking")
                return
            self.write_json(title_response(self.last_user_text(messages)))
            return
        if COMPACTION_MARKER in system_text:
            user_input = self.last_user_text(messages)
            has_sys_leak = "工作目录安全边界" in user_input
            summary_reply = (
                "## 一、用户想要什么（核心目标与历次原话诉求）\n"
                "- 延续并落实用户在上一阶段提出的全部目标与约束。\n"
                "## 二、已完成动作与确定性结论\n"
                f"- 已整理前序历史与工具结果（输入约 {len(user_input)} 字，含系统提示词泄露={has_sys_leak}）。\n"
                "## 三、接手后下一步\n"
                "- 按新起点直接响应后续任务。"
            )
            self.write_json(text_response(summary_reply))
            return

        prompts = []
        image_count = 0
        for message in messages:
            if message.get("role") != "user":
                continue
            raw_content = message.get("content")
            if isinstance(raw_content, list):
                text_parts = []
                for part in raw_content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        text_parts.append(str(part.get("text") or ""))
                    elif isinstance(part, dict) and part.get("type") == "image_url":
                        image_count += 1
                prompts.append("\n".join(text_parts))
            else:
                prompts.append(str(raw_content or ""))
        prompt = prompts[-1] if prompts else ""
        last_user_index = max(
            (
                index
                for index, message in enumerate(messages)
                if message.get("role") == "user"
            ),
            default=-1,
        )
        tool_count = sum(
            1
            for message in messages[last_user_index + 1:]
            if message.get("role") == "tool"
        )
        total_tools = sum(1 for message in messages if message.get("role") == "tool")

        is_subagent = SUBAGENT_MARKER in system_text
        reasoning, payload = self.pick_response(
            prompt,
            tool_count,
            prompts,
            req_model,
            image_count,
            total_tools,
            is_subagent=is_subagent,
        )
        if body.get("stream"):
            slow_stream = "流式" in prompt
            self.write_stream(reasoning, payload, slow_stream=slow_stream)
        else:
            message = payload["choices"][0]["message"]
            message["reasoning_content"] = reasoning
            self.write_json(payload)

    def pick_response(
        self,
        prompt: str,
        tool_count: int,
        all_prompts: list[str] | None = None,
        req_model: str = MODEL_NAME,
        image_count: int = 0,
        total_tools: int = 0,
        is_subagent: bool = False,
    ) -> tuple[str, dict]:
        history_text = "\n".join(all_prompts or [prompt])
        if is_subagent:
            if tool_count == 0:
                return (
                    f"[子Agent长思考原文 · 模型 {req_model}] " + LONG_REASONING_SENTENCE * 10,
                    tool_response("list_files", {"path": "."}, call_id="call_sub_1"),
                )
            if tool_count == 1:
                return (
                    f"[子Agent二轮思考 · 模型 {req_model}] 已列出目录，继续读取 AGENTS.md。",
                    tool_response("read_file", {"path": "AGENTS.md"}, call_id="call_sub_2"),
                )
            return (
                f"[子Agent收尾思考 · 模型 {req_model}] 所有巡检已完成。",
                text_response(
                    f"子 Agent（模型 `{req_model}`）已完成目录巡检并读取 `AGENTS.md`："
                    "确认每次改动需编写测试、提交中文 Git commit 并通过内置浏览器验证。"
                ),
            )
        compact_prompt = prompt.lower().replace(" ", "")
        if "后台子agent" in compact_prompt or "后台子代理" in compact_prompt:
            if "完成通知" in prompt or "失败通知" in prompt:
                return MEDIUM_REASONING, text_response(
                    "主 Agent 已收到后台子 Agent 回传的最终结果，并继续完成汇总回复。"
                )
            if tool_count == 0:
                return SHORT_REASONING, tool_response(
                    "run_subagent",
                    {
                        "name": "后台巡检子Agent",
                        "model": "deepseek-flash",
                        "reasoning_effort": "high",
                        "task": "后台巡检当前目录并读取 AGENTS.md。",
                        "background": True,
                    },
                    call_id="call_main_bg_sub_1",
                )
            return SHORT_REASONING, text_response(
                "已派发后台子 Agent，等待其完成后自动继续回复。"
            )
        if "子agent" in prompt.lower() or "子代理" in prompt:
            if tool_count == 0:
                return SHORT_REASONING, tool_response(
                    "run_subagent",
                    {
                        "name": "目录巡检子Agent",
                        "model": "kimi/k3.1-pro",
                        "reasoning_effort": "high",
                        "task": "列出当前工作目录并读取 AGENTS.md，总结核心开发约束。",
                    },
                    call_id="call_main_sub_1",
                )
            return MEDIUM_REASONING, text_response(
                "主 Agent 已派发由 `kimi/k3.1-pro` 驱动的 **目录巡检子Agent** 完成本地巡检。"
                "你可以在「任务」视图中只读查看该子 Agent 的模型、思考原文与工具调用进展。"
            )
        if "后台" in prompt:
            if tool_count == 0:
                py = sys.executable
                cmd = (
                    f'"{py}" -u -c "import time; '
                    "[print(f'Epoch {i}/20 loss={1.0/(i+1):.4f}', flush=True) "
                    'or time.sleep(1.5) for i in range(1, 21)]"'
                )
                return SHORT_REASONING, tool_response(
                    "run_command",
                    {"command": cmd, "background": True, "initial_wait_seconds": 1.0},
                )
            return SHORT_REASONING, text_response(
                "已在后台启动训练脚本，你可以在右侧「后台任务」面板实时查看日志或随时停止。"
            )
        if "读图" in prompt or "读取图片" in prompt:
            if total_tools == 0:
                return SHORT_REASONING, tool_response(
                    "read_file", {"path": "sample.png"}
                )
            return SHORT_REASONING, text_response(
                f"已通过 `read_file` 读取工作目录图片，并成功收到 {image_count} 张多模态图片输入。"
            )
        if "刚通过 read_file 读取的图片" in prompt:
            return SHORT_REASONING, text_response(
                f"已通过 `read_file` 读取工作目录图片，并成功收到 {image_count} 张多模态图片输入。"
            )
        if image_count > 0 and ("图片" in prompt or "这张图" in prompt or "附带的图片" in prompt):
            return SHORT_REASONING, text_response(
                f"已收到你发送的 {image_count} 张图片，可以正常预览与多模态解析。"
            )
        if "高上下文" in prompt:
            return SHORT_REASONING, text_response(
                "已模拟高上下文占用场景（112K / 128K ≈ 87.5%），请观察会话栏环形微表临界预警状态。",
                usage={
                    "prompt_tokens": 108000,
                    "completion_tokens": 4000,
                    "total_tokens": 112000,
                    "prompt_tokens_details": {"cached_tokens": 84000},
                },
            )
        if "流式" in prompt:
            return (
                LONG_REASONING_SENTENCE * 10,
                text_response(
                    f"当前由 **{req_model}** 流式输出：\n\n"
                    "- 第一段内容正在逐步呈现。\n"
                    "- 第二段包含 `inline_code` 与实时 Markdown 渲染。\n"
                    "- 第三段确认整句完整结束。"
                ),
            )
        if "并发" in prompt:
            if tool_count == 0:
                cmd = "ping -n 4 127.0.0.1" if os.name == "nt" else "sleep 3"
                return SHORT_REASONING, tool_response(
                    "run_command", {"command": cmd, "timeout_seconds": 30}
                )
            return SHORT_REASONING, text_response(
                f"并发任务已完成（收到指令：`{prompt}`，模型：`{req_model}`）。"
            )
        if "模型回显" in prompt:
            return (
                LONG_REASONING_SENTENCE * 10,
                text_response(f"本次任务由主模型 `{req_model}` 完成。"),
            )
        if "暗号是什么" in prompt:
            import re

            match = re.search(r"暗号\s*[:：]?\s*([A-Za-z0-9_-]+)", history_text)
            if match:
                return SHORT_REASONING, text_response(
                    f"我记得，你上一轮让我记住的暗号是 `{match.group(1)}`。"
                )
            return SHORT_REASONING, text_response("当前会话上下文中没有记录过暗号。")
        if "记住暗号" in prompt:
            return SHORT_REASONING, text_response("好的，我已经在当前会话中记住这个暗号。")
        if "方案B" in prompt or "方案 B" in prompt:
            has_original = any("插话" in p or "停止" in p for p in (all_prompts or []))
            return SHORT_REASONING, text_response(
                f"已收到中途追加的新消息（保留此前上下文：{'是' if has_original else '否'}），"
                "已中断旧请求并按 **方案 B** 完成处理！"
            )
        if "插话" in prompt:
            if tool_count == 0:
                command = (
                    "ping -n 30 127.0.0.1"
                    if os.name == "nt"
                    else "sleep 30"
                )
                return SHORT_REASONING, tool_response(
                    "run_command", {"command": command, "timeout_seconds": 60}
                )
            return SHORT_REASONING, text_response("插话测试命令已完成。")
        if "停止" in prompt:
            if tool_count == 0:
                command = (
                    "ping -n 30 127.0.0.1"
                    if os.name == "nt"
                    else "sleep 30"
                )
                return SHORT_REASONING, tool_response(
                    "run_command", {"command": command, "timeout_seconds": 60}
                )
            return SHORT_REASONING, text_response("命令已结束。")
        if "错误" in prompt:
            if tool_count == 0:
                return SHORT_REASONING, tool_response(
                    "read_file", {"path": "not-exist.txt"}
                )
            return MEDIUM_REASONING, text_response("目标文件不存在，错误已按预期返回。")
        if "写入" in prompt:
            if tool_count == 0:
                return MEDIUM_REASONING, tool_response(
                    "write_file",
                    {
                        "path": "generated/hello.txt",
                        "content": "hello from fake model\n",
                    },
                )
            return SHORT_REASONING, text_response("文件已创建。")
        if "出图" in prompt or "轨迹图" in prompt:
            if tool_count == 0:
                return SHORT_REASONING, tool_response("list_files", {"path": "."})
            return SHORT_REASONING, text_response(
                "已生成结果图：\n\n![测试轨迹图](demo_plot.png)"
            )
        if "公式" in prompt or "math" in prompt.lower():
            return SHORT_REASONING, text_response(MATH_DEMO_REPLY)
        if "markdown" in prompt.lower() or "排版" in prompt:
            if tool_count == 0:
                return SHORT_REASONING, tool_response("list_files", {"path": "."})
            return SHORT_REASONING, text_response(MARKDOWN_DEMO_REPLY)
        if "短思考" in prompt:
            return SHORT_REASONING, text_response("短思考场景完成。")
        if tool_count == 0:
            return LONG_REASONING_SENTENCE * 14, tool_response(
                "list_files", {"path": "."}
            )
        if tool_count == 1:
            return SHORT_REASONING, tool_response(
                "read_file", {"path": "AGENTS.md"}, call_id="call_fake_2"
            )
        return MEDIUM_REASONING, text_response(
            "我已经查看了当前目录并读取了 AGENTS.md。"
            "项目要求每次改动创建中文 Git commit，并通过内置浏览器完成验证。"
        )

    def last_user_text(self, messages: list[dict]) -> str:
        for message in reversed(messages):
            if message.get("role") == "user":
                return str(message.get("content") or "")
        return ""

    def write_json(self, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def write_stream(
        self,
        reasoning: str,
        payload: dict,
        slow_stream: bool = False,
    ) -> None:
        message = payload["choices"][0]["message"]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        def send(chunk: dict) -> None:
            data = json.dumps(chunk, ensure_ascii=False)
            self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
            self.wfile.flush()

        for index in range(0, len(reasoning), 40):
            send(stream_chunk({"reasoning_content": reasoning[index:index + 40]}))

        tool_calls = message.get("tool_calls") or []
        if tool_calls:
            deltas = []
            for index, call in enumerate(tool_calls):
                deltas.append(
                    {
                        "index": index,
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["function"]["name"],
                            "arguments": call["function"]["arguments"],
                        },
                    }
                )
            send(stream_chunk({"tool_calls": deltas}, finish_reason="tool_calls"))
        else:
            content = message.get("content") or ""
            step = 8 if slow_stream else 24
            for index in range(0, len(content), step):
                send(stream_chunk({"content": content[index:index + step]}))
                if slow_stream:
                    time.sleep(0.06)
            send(stream_chunk({}, finish_reason="stop"))

        usage = payload.get("usage")
        if isinstance(usage, dict):
            send(
                {
                    "id": "chatcmpl-fake-stream",
                    "object": "chat.completion.chunk",
                    "created": 0,
                    "model": MODEL_NAME,
                    "choices": [],
                    "usage": usage,
                }
            )

        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"fake openai server listening on http://127.0.0.1:{port}/v1", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
