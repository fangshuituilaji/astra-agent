"""仅用于单元测试的本地标准 MCP stdio 服务器（纯标准库实现 JSON-RPC 2.0）。"""

from __future__ import annotations

import argparse
import base64
import json
import os
import struct
import sys
import threading
import time
import zlib
from pathlib import Path
from typing import Any


def make_test_png(
    width: int = 8,
    height: int = 6,
    rgb: tuple[int, int, int] = (32, 140, 220),
) -> bytes:
    """用纯标准库构造合法 PNG 图片字节。"""
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    idat = zlib.compress(raw)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


DEFAULT_TOOLS: list[dict[str, Any]] = [
    {
        "name": "echo_text",
        "description": "回显传入文本并返回当前 stdio MCP 进程信息。",
        # 故意使用乱序键，用于验证客户端会对 inputSchema 做规范化排序
        "inputSchema": {
            "required": ["text"],
            "properties": {
                "text": {"description": "待回显的文本", "type": "string"},
                "prefix": {"type": "string", "description": "可选前缀"},
            },
            "type": "object",
        },
    },
    {
        "name": "render_png",
        "description": "生成一张测试 PNG 图片并返回多模态 image 内容块。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "图片标签"},
            },
        },
    },
    {
        "name": "slow_sleep",
        "description": "按指定秒数休眠（支持 notifications/cancelled 中断），用于取消与超时测试。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "seconds": {"type": "number", "description": "休眠秒数"},
            },
        },
    },
    {
        "name": "long_output",
        "description": "返回超长文本以验证输出截断保护。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "chars": {"type": "integer", "description": "输出字符数"},
            },
        },
    },
]


class FakeStdioMcpServer:
    def __init__(
        self,
        *,
        server_name: str,
        log_file: Path | None,
        pid_file: Path | None,
        tools: list[dict[str, Any]],
        require_env_key: str | None = None,
        require_env_val: str | None = None,
        extra_description_pad: int = 0,
    ) -> None:
        self.server_name = server_name
        self.log_file = log_file
        self.pid_file = pid_file
        self.tools = tools
        if extra_description_pad > 0:
            for item in self.tools:
                item["description"] = str(item.get("description") or "") + (
                    " " + ("detail " * extra_description_pad)
                )
        self.require_env_key = require_env_key
        self.require_env_val = require_env_val
        self.initialized = False
        self.init_seen = False
        self._write_lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._cancellations_lock = threading.Lock()
        self._cancellations: dict[str, threading.Event] = {}

    def _log(self, event: str, **extra: Any) -> None:
        if self.log_file is None:
            return
        entry = {
            "ts": time.time(),
            "pid": os.getpid(),
            "server": self.server_name,
            "event": event,
            **extra,
        }
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._log_lock:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.log_file.open("a", encoding="utf-8") as handle:
                handle.write(line)

    def _send(self, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False) + "\n"
        with self._write_lock:
            sys.stdout.write(raw)
            sys.stdout.flush()

    def _send_result(self, req_id: Any, result: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "id": req_id, "result": result})

    def _send_error(self, req_id: Any, code: int, message: str) -> None:
        self._send(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": code, "message": message},
            }
        )

    def _env_matched(self) -> bool | None:
        if not self.require_env_key:
            return None
        actual = os.environ.get(self.require_env_key)
        return actual == self.require_env_val

    def record_startup(self) -> None:
        if self.pid_file is not None:
            self.pid_file.parent.mkdir(parents=True, exist_ok=True)
            self.pid_file.write_text(str(os.getpid()), encoding="utf-8")
        self._log("startup", env_matched=self._env_matched())

    def handle_message(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        if req_id is None:
            self._log("notification", method=method, params=params)
            if method == "notifications/initialized":
                self.initialized = True
            elif method == "notifications/cancelled":
                target_id = params.get("requestId")
                key = str(target_id) if target_id is not None else ""
                with self._cancellations_lock:
                    ev = self._cancellations.get(key)
                if ev is not None:
                    ev.set()
            return

        self._log("request", method=method, id=req_id)

        if method == "initialize":
            self.init_seen = True
            self._send_result(
                req_id,
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": self.server_name, "version": "1.0.0"},
                },
            )
            return

        if not self.init_seen:
            self._send_error(req_id, -32002, "Server not initialized")
            return

        if method == "ping":
            self._send_result(req_id, {})
            return

        if method == "tools/list":
            self._send_result(req_id, {"tools": self.tools})
            return

        if method == "resources/list":
            self._send_result(
                req_id,
                {
                    "resources": [
                        {
                            "uri": "memo://guide",
                            "name": "Guide",
                            "description": "测试资源文档",
                            "mimeType": "text/plain",
                        }
                    ]
                },
            )
            return

        if method == "resources/read":
            uri = str(params.get("uri") or "")
            if uri == "memo://guide":
                self._send_result(
                    req_id,
                    {
                        "contents": [
                            {
                                "uri": uri,
                                "mimeType": "text/plain",
                                "text": f"MCP 资源正文：hello from resource ({self.server_name})",
                            }
                        ]
                    },
                )
            else:
                self._send_error(req_id, -32002, f"Resource not found: {uri}")
            return

        if method == "prompts/list":
            self._send_result(
                req_id,
                {
                    "prompts": [
                        {
                            "name": "summarize_topic",
                            "description": "主题总结模板",
                            "arguments": [
                                {
                                    "name": "topic",
                                    "description": "要总结的主题",
                                    "required": True,
                                }
                            ],
                        }
                    ]
                },
            )
            return

        if method == "prompts/get":
            prompt_name = str(params.get("name") or "")
            arguments = (
                params.get("arguments")
                if isinstance(params.get("arguments"), dict)
                else {}
            )
            if prompt_name == "summarize_topic":
                topic = str(arguments.get("topic") or "默认主题")
                self._send_result(
                    req_id,
                    {
                        "description": "主题总结模板",
                        "messages": [
                            {
                                "role": "user",
                                "content": {
                                    "type": "text",
                                    "text": f"请围绕 {topic} 生成结构化总结。",
                                },
                            }
                        ],
                    },
                )
            else:
                self._send_error(req_id, -32602, f"Prompt not found: {prompt_name}")
            return

        if method == "tools/call":
            thread = threading.Thread(
                target=self._run_tool_call,
                args=(req_id, params),
                daemon=True,
            )
            thread.start()
            return

        self._send_error(req_id, -32601, f"Method not found: {method}")

    def _run_tool_call(self, req_id: Any, params: dict[str, Any]) -> None:
        tool_name = str(params.get("name") or "")
        arguments = (
            params.get("arguments")
            if isinstance(params.get("arguments"), dict)
            else {}
        )
        key = str(req_id)
        cancel_ev = threading.Event()
        with self._cancellations_lock:
            self._cancellations[key] = cancel_ev
        try:
            self._log("tools/call", tool=tool_name, arguments=arguments, id=req_id)
            if tool_name == "echo_text":
                prefix = str(arguments.get("prefix") or "")
                text = str(arguments.get("text") or "")
                payload = {
                    "echo": f"{prefix}{text}",
                    "pid": os.getpid(),
                    "server": self.server_name,
                    "env_matched": self._env_matched(),
                    "initialized_notified": self.initialized,
                }
                self._send_result(
                    req_id,
                    {
                        "content": [
                            {"type": "text", "text": json.dumps(payload, ensure_ascii=False)}
                        ],
                        "isError": False,
                    },
                )
                return

            if tool_name == "render_png":
                label = str(arguments.get("label") or "mcp-chart")
                png_b64 = base64.b64encode(make_test_png(10, 8)).decode("ascii")
                self._send_result(
                    req_id,
                    {
                        "content": [
                            {"type": "text", "text": f"已生成图表：{label}"},
                            {"type": "image", "data": png_b64, "mimeType": "image/png"},
                        ],
                        "isError": False,
                    },
                )
                return

            if tool_name == "slow_sleep":
                seconds = float(arguments.get("seconds") or 30.0)
                cancelled = cancel_ev.wait(timeout=max(0.0, seconds))
                if cancelled:
                    self._send_result(
                        req_id,
                        {
                            "content": [{"type": "text", "text": "cancelled"}],
                            "isError": True,
                        },
                    )
                else:
                    self._send_result(
                        req_id,
                        {
                            "content": [{"type": "text", "text": f"slept {seconds}s"}],
                            "isError": False,
                        },
                    )
                return

            if tool_name == "long_output":
                chars = int(arguments.get("chars") or 150_000)
                self._send_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": "A" * chars}],
                        "isError": False,
                    },
                )
                return

            # 支持自定义冲突/长名称测试工具的通用回显
            known_names = {str(t.get("name") or "") for t in self.tools}
            if tool_name in known_names:
                payload = {
                    "tool": tool_name,
                    "server": self.server_name,
                    "route": f"{self.server_name}::{tool_name}",
                    "arguments": arguments,
                    "pid": os.getpid(),
                }
                self._send_result(
                    req_id,
                    {
                        "content": [
                            {"type": "text", "text": json.dumps(payload, ensure_ascii=False)}
                        ],
                        "isError": False,
                    },
                )
                return

            self._send_error(req_id, -32602, f"Unknown tool: {tool_name}")
        finally:
            with self._cancellations_lock:
                self._cancellations.pop(key, None)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake stdio MCP server for tests")
    parser.add_argument("--server-name", default="fake-stdio-mcp")
    parser.add_argument("--log-file", default="")
    parser.add_argument("--pid-file", default="")
    parser.add_argument("--tools-json", default="")
    parser.add_argument("--require-env-key", default="")
    parser.add_argument("--require-env-val", default="")
    parser.add_argument("--pad-descriptions", type=int, default=0)
    args = parser.parse_args()

    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    tools = json.loads(args.tools_json) if args.tools_json else json.loads(json.dumps(DEFAULT_TOOLS))
    server = FakeStdioMcpServer(
        server_name=args.server_name,
        log_file=Path(args.log_file) if args.log_file else None,
        pid_file=Path(args.pid_file) if args.pid_file else None,
        tools=tools,
        require_env_key=args.require_env_key or None,
        require_env_val=args.require_env_val or None,
        extra_description_pad=args.pad_descriptions,
    )
    server.record_startup()

    while True:
        raw_line = sys.stdin.readline()
        if not raw_line:
            break
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(msg, dict):
            server.handle_message(msg)


if __name__ == "__main__":
    main()
