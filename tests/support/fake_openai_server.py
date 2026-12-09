"""本地 OpenAI 兼容假模型服务，仅用于端到端验证。

用法：python tests/support/fake_openai_server.py 8765
"""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


MODEL_NAME = "fake-deepseek"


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


def text_response(content: str) -> dict:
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
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


class Handler(BaseHTTPRequestHandler):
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

        messages = body.get("messages") or []
        prompts = [
            str(message.get("content") or "")
            for message in messages
            if message.get("role") == "user"
        ]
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

        if "停止" in prompt:
            if tool_count == 0:
                command = (
                    "ping -n 30 127.0.0.1"
                    if os.name == "nt"
                    else "sleep 30"
                )
                payload = tool_response(
                    "run_command", {"command": command, "timeout_seconds": 60}
                )
            else:
                payload = text_response("命令已结束。")
        elif "错误" in prompt:
            if tool_count == 0:
                payload = tool_response("read_file", {"path": "not-exist.txt"})
            else:
                payload = text_response("目标文件不存在，错误已按预期返回。")
        elif "写入" in prompt:
            if tool_count == 0:
                payload = tool_response(
                    "write_file",
                    {"path": "generated/hello.txt", "content": "hello from fake model\n"},
                )
            else:
                payload = text_response("文件已创建。")
        else:
            if tool_count == 0:
                payload = tool_response("list_files", {"path": "."})
            elif tool_count == 1:
                payload = tool_response(
                    "read_file", {"path": "AGENTS.md"}, call_id="call_fake_2"
                )
            else:
                payload = text_response(
                    "我已经查看了当前目录并读取了 AGENTS.md。"
                    "项目要求每次改动创建中文 Git commit，并通过内置浏览器完成验证。"
                )

        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"fake openai server listening on http://127.0.0.1:{port}/v1", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
