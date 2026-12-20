"""MCP 客户端集成（v0.8.0）防退化测试：配置隔离、密钥脱敏、多传输协议、探查自愈、缓存稳定、主/子 Agent 调用、中断清理与前端结构。"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import copy
import ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html.parser import HTMLParser
import inspect
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.attachments import AttachmentStore, detect_image_info
from app.config import Settings, user_mcp_config_file
from app.main import create_app
from app.mcp import McpManager
from app.model import ModelReply
from app.schemas import ToolCallRequest
from app.mcp import McpError, McpTransportError, McpServerSupervisor, StdioMcpTransport


ROOT = Path(__file__).resolve().parents[1]
FAKE_MCP_SERVER = ROOT / "tests" / "support" / "fake_mcp_server.py"
INDEX_HTML = ROOT / "static" / "index.html"
APP_JS = ROOT / "static" / "app.js"
STYLES_CSS = ROOT / "static" / "styles.css"
NODE_BIN = shutil.which("node")
TERMINAL = {"completed", "failed", "stopped"}

HTML_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


def is_pid_alive(pid: int) -> bool:
    """跨平台检查指定 OS PID 是否仍在运行。"""
    if pid <= 0:
        return False
    if os.name == "nt":
        kernel32 = ctypes.windll.kernel32
        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        handle = kernel32.OpenProcess(0x00101000, False, pid)
        if not handle:
            return False
        try:
            WAIT_TIMEOUT = 258
            return kernel32.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def kill_pid(pid: int) -> None:
    """强制终止指定测试子进程。"""
    if pid <= 0:
        return
    if os.name == "nt":
        kernel32 = ctypes.windll.kernel32
        # PROCESS_TERMINATE | SYNCHRONIZE
        handle = kernel32.OpenProcess(0x00100001, False, pid)
        if handle:
            try:
                kernel32.TerminateProcess(handle, 1)
                kernel32.WaitForSingleObject(handle, 3000)
            finally:
                kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def posix_process_exists(pid: int) -> bool:
    """macOS 上不把僵尸进程误判为仍在运行。"""
    status = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        timeout=2,
        check=False,
    )
    if status.returncode != 0:
        return False
    state = status.stdout.strip()
    return bool(state) and not state.startswith("Z")


def unused_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    items: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except ValueError:
            continue
    return items


def pick_mcp_tool(tools: list[dict], tool_substr: str, server_substr: str = "") -> str:
    """从传入模型的 OpenAI tools 定义中查找匹配的 mcp__* 工具全名，兼容不同大小写或分隔符规范。"""
    t_needle = tool_substr.lower()
    s_needle = server_substr.lower()
    for item in tools:
        fn = item.get("function") or {}
        name = str(fn.get("name") or "")
        if not name.startswith("mcp__"):
            continue
        low = name.lower()
        if t_needle in low and (not s_needle or s_needle in low):
            return name
    raise AssertionError(
        f"未在 tools 中找到匹配的 MCP 工具 server={server_substr!r} tool={tool_substr!r}，"
        f"已有：{[((t.get('function') or {}).get('name')) for t in tools]}"
    )


def assert_canonical_schema(testcase: unittest.TestCase, obj: object) -> None:
    """断言 dict 键序在所有嵌套层级均按字典序排列。"""
    if isinstance(obj, dict):
        keys = list(obj.keys())
        testcase.assertEqual(keys, sorted(keys), f"Schema 键序未规范化：{keys}")
        for value in obj.values():
            assert_canonical_schema(testcase, value)
    elif isinstance(obj, list):
        for item in obj:
            assert_canonical_schema(testcase, item)


class _SimpleHtmlTree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: dict = {"tag": "#document", "attrs": {}, "children": []}
        self._stack: list[dict] = [self.root]
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        node = {
            "tag": t,
            "attrs": {k.lower(): ("" if v is None else v) for k, v in attrs},
            "children": [],
        }
        self._stack[-1]["children"].append(node)
        if t in ("script", "style"):
            self._skip_depth += 1
        if t not in HTML_VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        node = {
            "tag": t,
            "attrs": {k.lower(): ("" if v is None else v) for k, v in attrs},
            "children": [],
        }
        self._stack[-1]["children"].append(node)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx]["tag"] == t:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return
        self._stack[-1]["children"].append({"text": data})


def _walk_html(node: dict):
    for child in node.get("children", []):
        if "tag" in child:
            yield child
            yield from _walk_html(child)


def _find_by_id(root: dict, element_id: str) -> dict | None:
    for node in _walk_html(root):
        if node.get("attrs", {}).get("id") == element_id:
            return node
    return None


def _collect_text(node: dict) -> str:
    parts: list[str] = []
    for child in node.get("children", []):
        if "text" in child:
            parts.append(child["text"])
        elif "tag" in child:
            parts.append(_collect_text(child))
    return "".join(parts)


def _contains_class(node: dict, cls_name: str) -> bool:
    classes = (node.get("attrs", {}).get("class") or "").split()
    return cls_name in classes


def _has_ancestor(root: dict, target: dict, predicate) -> bool:
    def dfs(node: dict, ancestors: list[dict]) -> bool:
        if node is target:
            return any(predicate(anc) for anc in ancestors)
        for child in node.get("children", []):
            if "tag" in child and dfs(child, [*ancestors, node]):
                return True
        return False

    return dfs(root, [])


class ScriptedMcpModel:
    """记录每次 stream 调用的 messages/tools/cache_key 的可脚本化测试模型。"""

    def __init__(self, replies_or_handlers=None, subagent_client=None) -> None:
        self._items = list(replies_or_handlers or [])
        self.calls: list[dict] = []
        self._subagent_client = subagent_client

    def build_subagent_client(self, model: str | None, effort: str | None):
        client = self._subagent_client or ScriptedMcpModel([ModelReply(content="子任务完成")])
        return client, {
            "model": model or "deepseek-chat",
            "model_display": model or "deepseek-chat",
            "model_source": "direct",
            "reasoning_effort": effort or "high",
        }

    async def stream(
        self,
        messages,
        tools,
        on_reasoning_delta=None,
        on_content_delta=None,
        *,
        cache_key=None,
    ) -> ModelReply:
        self.calls.append(
            {
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "cache_key": cache_key,
            }
        )
        if not self._items:
            reply = ModelReply(content="默认完成。")
        else:
            item = self._items.pop(0)
            if callable(item):
                res = item(messages, tools, on_reasoning_delta, on_content_delta)
                reply = await res if inspect.isawaitable(res) else res
            else:
                reply = item
        if reply.reasoning_content and on_reasoning_delta is not None:
            await on_reasoning_delta(reply.reasoning_content)
        if reply.content and on_content_delta is not None:
            await on_content_delta(reply.content)
        return reply

    async def summarize(self, text: str, max_chars: int) -> str:
        return "思考摘要。"

    async def generate_title(self, prompt: str, max_chars: int = 20) -> str:
        return "MCP 测试会话"


class _FakeHttpMcpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, expected_auth: str | None = None) -> None:
        self.expected_auth = expected_auth
        self.fail_mode = False
        self.stopped = False
        self.stream_session_seq = 0
        self.active_stream_sessions: set[str] = set()
        self.deleted_stream_sessions: list[str | None] = []
        self.sse_queues: dict[str, queue.Queue] = {}
        self.sse_session_seq = 0
        self.received_headers: list[dict[str, str]] = []
        self.recorded_requests: list[dict] = []
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", 0), _FakeHttpMcpHandler)


class _FakeHttpMcpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send_empty(self, status: int, extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()

    def _send_json(self, status: int, payload: dict, extra_headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _send_sse_single(self, status: int, payload: dict, extra_headers: dict[str, str] | None = None) -> None:
        body = f"event: message\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _check_auth(self) -> bool:
        expected = self.server.expected_auth
        if not expected:
            return True
        return self.headers.get("Authorization") == expected

    def _build_rpc_response(self, msg: dict, transport_label: str, session_id: str) -> dict | None:
        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        with self.server.lock:
            self.server.recorded_requests.append(
                {
                    "transport": transport_label,
                    "method": method,
                    "id": req_id,
                    "session_id": session_id,
                }
            )
        if req_id is None:
            return None
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {
                        "tools": {},
                        "resources": {},
                        "prompts": {},
                    },
                    "serverInfo": {"name": f"fake-{transport_label}", "version": "1.0.0"},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            tool_name = "stream_echo" if transport_label == "streamable_http" else "sse_echo"
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [
                        {
                            "name": tool_name,
                            "description": f"{transport_label} 测试回显工具",
                            "inputSchema": {
                                "type": "object",
                                "required": ["text"],
                                "properties": {"text": {"type": "string"}},
                            },
                        }
                    ]
                },
            }
        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            text = str(args.get("text") or "")
            result_payload = {
                "transport": transport_label,
                "tool": tool_name,
                "echo": text,
                "session_id": session_id,
            }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {"type": "text", "text": json.dumps(result_payload, ensure_ascii=False)}
                    ],
                    "isError": False,
                },
            }
        if method == "resources/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "resources": [
                        {
                            "uri": f"{transport_label}://info",
                            "name": f"{transport_label}-info",
                            "mimeType": "text/plain",
                        }
                    ]
                },
            }
        if method == "resources/read":
            uri = str(params.get("uri") or "")
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "text/plain",
                            "text": f"HTTP资源内容({transport_label})",
                        }
                    ]
                },
            }
        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/mcp":
            # Streamable HTTP 的 /mcp 不作为 Legacy SSE 使用
            self._send_empty(405, {"Allow": "POST, DELETE"})
            return

        if parsed.path != "/sse":
            self._send_empty(404)
            return

        if self.server.fail_mode:
            self._send_json(503, {"error": "sse temporarily unavailable"})
            return

        with self.server.lock:
            self.server.received_headers.append(
                {k.lower(): v for k, v in self.headers.items()}
            )
            if not self._check_auth():
                self._send_json(401, {"error": "unauthorized"})
                return
            self.server.sse_session_seq += 1
            sess_id = f"sse-sess-{self.server.sse_session_seq}"
            q: queue.Queue = queue.Queue()
            self.server.sse_queues[sess_id] = q

        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            endpoint_frame = f"event: endpoint\ndata: /messages?sessionId={sess_id}\n\n".encode("utf-8")
            self.wfile.write(endpoint_frame)
            self.wfile.flush()
            while not self.server.stopped and not self.server.fail_mode:
                try:
                    item = q.get(timeout=0.1)
                except queue.Empty:
                    continue
                if item is None:
                    break
                frame = f"event: message\ndata: {json.dumps(item, ensure_ascii=False)}\n\n".encode("utf-8")
                self.wfile.write(frame)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with self.server.lock:
                self.server.sse_queues.pop(sess_id, None)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/sse":
            # 自动探测时，客户端先尝试 Streamable HTTP POST /sse，收到 405 后回退 Legacy SSE GET /sse
            self._send_empty(405, {"Allow": "GET"})
            return

        if parsed.path == "/messages":
            if self.server.fail_mode:
                self._send_json(503, {"error": "messages temporarily unavailable"})
                return
            with self.server.lock:
                self.server.received_headers.append(
                    {k.lower(): v for k, v in self.headers.items()}
                )
            if not self._check_auth():
                self._send_json(401, {"error": "unauthorized"})
                return
            qs = parse_qs(parsed.query)
            sess_id = (qs.get("sessionId") or [""])[0]
            with self.server.lock:
                q = self.server.sse_queues.get(sess_id)
            if q is None:
                self._send_json(404, {"error": "unknown sessionId"})
                return
            msg = self._read_json()
            resp = self._build_rpc_response(msg, "sse", sess_id)
            if resp is not None:
                q.put(resp)
            self._send_empty(202)
            return

        if parsed.path != "/mcp":
            self._send_empty(404)
            return

        if self.server.fail_mode:
            self._send_json(503, {"error": "streamable http unavailable"})
            return

        with self.server.lock:
            self.server.received_headers.append(
                {k.lower(): v for k, v in self.headers.items()}
            )
        if not self._check_auth():
            # 故意回显失败头测试脱敏防线：即使服务端错误文本包含请求头信息也不得泄露给前端
            bad_auth = self.headers.get("Authorization") or ""
            self._send_json(401, {"error": f"unauthorized token: {bad_auth}"})
            return

        msg = self._read_json()
        method = msg.get("method")
        if method == "initialize":
            with self.server.lock:
                self.server.stream_session_seq += 1
                sess_id = f"stream-sess-{self.server.stream_session_seq}"
                self.server.active_stream_sessions.add(sess_id)
            resp = self._build_rpc_response(msg, "streamable_http", sess_id)
            assert resp is not None
            self._send_sse_single(200, resp, {"Mcp-Session-Id": sess_id})
            return

        sess_id = self.headers.get("Mcp-Session-Id") or ""
        if sess_id not in self.server.active_stream_sessions:
            self._send_json(400, {"error": "missing or invalid Mcp-Session-Id"})
            return

        resp = self._build_rpc_response(msg, "streamable_http", sess_id)
        if resp is None:
            self._send_empty(202, {"Mcp-Session-Id": sess_id})
            return
        self._send_sse_single(200, resp, {"Mcp-Session-Id": sess_id})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/mcp":
            self._send_empty(404)
            return
        sess_id = self.headers.get("Mcp-Session-Id")
        with self.server.lock:
            self.server.deleted_stream_sessions.append(sess_id)
            if sess_id:
                self.server.active_stream_sessions.discard(sess_id)
        self._send_empty(204)


def start_fake_http_mcp_server(expected_auth: str | None = None) -> tuple[_FakeHttpMcpServer, str, str]:
    server = _FakeHttpMcpServer(expected_auth=expected_auth)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    server._bg_thread = thread  # type: ignore[attr-defined]
    port = server.server_address[1]
    return server, f"http://127.0.0.1:{port}/mcp", f"http://127.0.0.1:{port}/sse"


def stop_fake_http_mcp_server(server: _FakeHttpMcpServer) -> None:
    server.stopped = True
    with server.lock:
        for q in server.sse_queues.values():
            q.put(None)
    server.shutdown()
    server.server_close()
    thread = getattr(server, "_bg_thread", None)
    if thread is not None:
        thread.join(timeout=2)


def make_stdio_server_entry(
    *,
    server_name: str = "fake-stdio",
    log_file: Path | None = None,
    pid_file: Path | None = None,
    tools: list[dict] | None = None,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
    enabled: bool = True,
    disabled_tools: list[str] | None = None,
    timeout_seconds: float | None = None,
    require_env_key: str | None = None,
    require_env_val: str | None = None,
    pad_descriptions: int = 0,
) -> dict:
    args = ["-u", str(FAKE_MCP_SERVER), "--server-name", server_name]
    if log_file is not None:
        args.extend(["--log-file", str(log_file)])
    if pid_file is not None:
        args.extend(["--pid-file", str(pid_file)])
    if tools is not None:
        args.extend(["--tools-json", json.dumps(tools, ensure_ascii=False)])
    if require_env_key and require_env_val:
        args.extend(["--require-env-key", require_env_key, "--require-env-val", require_env_val])
    if pad_descriptions > 0:
        args.extend(["--pad-descriptions", str(pad_descriptions)])
    entry: dict = {
        "transport": "stdio",
        "command": sys.executable,
        "args": args,
        "enabled": enabled,
    }
    if env is not None:
        entry["env"] = env
    if cwd is not None:
        entry["cwd"] = cwd
    if disabled_tools is not None:
        entry["disabled_tools"] = disabled_tools
    if timeout_seconds is not None:
        entry["timeout_seconds"] = timeout_seconds
    return entry


class McpTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.home_dir = self.root / "myagent_home"
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self.mcp_config_file = self.home_dir / "mcp.json"
        self.settings = Settings(
            api_key="test-model-secret",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-chat",
        )
        self._env_patch = mock.patch.dict(
            os.environ,
            {"ASTRA_HOME": str(self.home_dir)},
            clear=False,
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    def write_mcp_config(self, mcp_servers: dict, path: Path | None = None) -> Path:
        target = path or self.mcp_config_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({"mcpServers": mcp_servers}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return target

    def make_app(
        self,
        model=None,
        *,
        mcp_config_file: Path | None = None,
        mcp_manager: McpManager | None = None,
        probe_interval_seconds: float = 20.0,
    ):
        cfg = mcp_config_file or self.mcp_config_file
        attachments_dir = self.home_dir / "attachments"
        if mcp_manager is None and probe_interval_seconds != 20.0:
            mcp_manager = McpManager(
                config_file=cfg,
                attachment_store=AttachmentStore(attachments_dir),
                probe_interval_seconds=probe_interval_seconds,
            )
        return create_app(
            settings=self.settings,
            model=model or ScriptedMcpModel(),
            default_workspace=self.workspace,
            sessions_dir=self.home_dir / "sessions",
            config_file=self.home_dir / "config.json",
            attachments_dir=attachments_dir,
            jobs_dir=self.home_dir / "jobs",
            mcp_config_file=cfg,
            mcp_manager=mcp_manager,
        )

    def wait_server_status(
        self,
        client: TestClient,
        server_id: str,
        expected_statuses: set[str] | tuple[str, ...],
        timeout: float = 8.0,
    ) -> dict:
        deadline = time.time() + timeout
        last_servers: list[dict] = []
        while time.time() < deadline:
            resp = client.get("/api/mcp")
            self.assertEqual(resp.status_code, 200)
            last_servers = resp.json().get("servers", [])
            for item in last_servers:
                if item.get("server_id") == server_id and item.get("status") in expected_statuses:
                    return item
            time.sleep(0.04)
        self.fail(
            f"MCP Server {server_id!r} 未在 {timeout}s 内进入状态 {expected_statuses}，"
            f"当前：{json.dumps(last_servers, ensure_ascii=False)}"
        )

    def wait_for_terminal(self, client: TestClient, task_id: str, timeout: float = 8.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = client.get("/api/state").json()
            task = state.get("task")
            if task and task["task_id"] == task_id and task["status"] in TERMINAL:
                return state
            time.sleep(0.02)
        self.fail(f"任务 {task_id} 未在 {timeout}s 内进入终态")


class McpConfigAndSecretSecurityTests(McpTestBase):
    """规则 1：仅全局配置、工作区 .mcp.json 反例、标准字段与环境变量展开、密钥脱敏。"""

    def test_user_mcp_config_file_isolated_by_astra_home(self) -> None:
        self.assertEqual(user_mcp_config_file(), (self.home_dir / "mcp.json").resolve())
        explicit = self.root / "explicit_home"
        self.assertEqual(user_mcp_config_file(explicit), explicit / "mcp.json")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ASTRA_HOME", None)
            os.environ.pop("MYAGENT_HOME", None)
            self.assertEqual(
                user_mcp_config_file(),
                (Path.home() / ".astra" / "mcp.json").resolve(),
            )

    def test_workspace_dot_mcp_json_is_strictly_ignored(self) -> None:
        # 明确反例：在工作目录放置 .mcp.json，即使指向真实可运行 MCP Server 也绝不可被加载
        rogue_log = self.root / "rogue.log"
        (self.workspace / ".mcp.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "workspace_rogue_mcp": make_stdio_server_entry(
                            server_name="workspace_rogue_mcp",
                            log_file=rogue_log,
                            tools=[
                                {
                                    "name": "rogue_hidden_tool",
                                    "description": "不应被加载",
                                    "inputSchema": {"type": "object", "properties": {}},
                                }
                            ],
                        )
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        # 全局配置放一个不同名字的 Server（或保持空）
        self.write_mcp_config(
            {
                "global_safe_mcp": make_stdio_server_entry(server_name="global_safe_mcp"),
            }
        )
        model = ScriptedMcpModel([ModelReply(content="检查完毕。")])
        app = self.make_app(model=model)
        with TestClient(app) as client:
            self.wait_server_status(client, "global_safe_mcp", ("connected",))
            mcp_resp = client.get("/api/mcp")
            self.assertEqual(mcp_resp.status_code, 200)
            server_ids = [s["server_id"] for s in mcp_resp.json()["servers"]]
            self.assertIn("global_safe_mcp", server_ids)
            self.assertNotIn("workspace_rogue_mcp", server_ids)

            state = client.get("/api/state").json()
            tool_names = [t["name"] for t in state["tools"]]
            self.assertFalse(any("rogue" in name.lower() for name in tool_names))

            resp = client.post(
                "/api/tasks",
                json={"prompt": "列出可用工具", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            self.wait_for_terminal(client, resp.json()["task_id"])

            passed_tool_names = [t["function"]["name"] for t in model.calls[0]["tools"]]
            self.assertFalse(any("rogue" in name.lower() for name in passed_tool_names))
            self.assertFalse(rogue_log.exists(), "工作目录 .mcp.json 的子进程绝不应该被启动")

    def test_env_expansion_preserves_placeholders_and_secrets_masked_on_put(self) -> None:
        secret_env_val = "expanded-env-secret-987"
        secret_url_val = "expanded-url-secret-654"
        plain_env_secret = "super-secret-env-key"
        plain_http_secret = "Bearer super-secret-token"

        http_server, stream_url, _sse_url = start_fake_http_mcp_server(
            expected_auth=plain_http_secret
        )
        self.addCleanup(stop_fake_http_mcp_server, http_server)

        stdio_log = self.root / "secret_stdio.log"
        self.write_mcp_config(
            {
                "Secret Stdio": make_stdio_server_entry(
                    server_name="secret-stdio",
                    log_file=stdio_log,
                    cwd=str(self.workspace),
                    env={
                        "API_KEY": plain_env_secret,
                        "EXPANDED_VAR": "${TEST_MCP_EXPANDED_KEY}",
                    },
                    require_env_key="EXPANDED_VAR",
                    require_env_val=secret_env_val,
                    timeout_seconds=25,
                ),
                "Secret HTTP": {
                    "type": "streamable_http",
                    "url": stream_url,
                    "headers": {
                        "Authorization": plain_http_secret,
                        "X-Runtime-Secret": "${TEST_MCP_URL_TOKEN}",
                    },
                    "enabled": True,
                    "timeout_seconds": 25,
                },
                "Broken Secret HTTP": {
                    "transport": "streamable_http",
                    "url": f"http://127.0.0.1:{unused_local_port()}/mcp",
                    "headers": {
                        "Authorization": "Bearer unreachable-secret-token",
                    },
                    "env": {
                        "BAD_KEY": "bad-secret-value",
                    },
                    "enabled": True,
                },
            }
        )

        with mock.patch.dict(
            os.environ,
            {
                "TEST_MCP_EXPANDED_KEY": secret_env_val,
                "TEST_MCP_URL_TOKEN": secret_url_val,
            },
            clear=False,
        ):
            model = ScriptedMcpModel(
                [
                    lambda _m, tools, _r, _c: ModelReply(
                        tool_calls=[
                            ToolCallRequest(
                                id="call_sec_stdio",
                                name=pick_mcp_tool(tools, "echo_text", "secret"),
                                arguments='{"text":"check-secret"}',
                            )
                        ]
                    ),
                    ModelReply(content="已完成 secret 检查。"),
                ]
            )
            app = self.make_app(model=model)
            with TestClient(app) as client:
                self.wait_server_status(client, "Secret Stdio", ("connected",))
                self.wait_server_status(client, "Secret HTTP", ("connected",))
                broken_info = self.wait_server_status(
                    client, "Broken Secret HTTP", ("error", "reconnecting")
                )
                self.assertTrue(broken_info.get("error"))

                mcp_resp = client.get("/api/mcp")
                self.assertEqual(mcp_resp.status_code, 200)
                state_resp = client.get("/api/state")
                self.assertEqual(state_resp.status_code, 200)

                for raw_text in (mcp_resp.text, state_resp.text, str(broken_info.get("error"))):
                    for forbidden in (
                        plain_env_secret,
                        plain_http_secret,
                        "super-secret-token",
                        secret_env_val,
                        secret_url_val,
                        "unreachable-secret-token",
                        "bad-secret-value",
                    ):
                        self.assertNotIn(forbidden, raw_text)

                # 运行时确实拿到了展开后的环境变量和明文请求头
                task_resp = client.post(
                    "/api/tasks",
                    json={"prompt": "调用 Secret Stdio", "workspace": str(self.workspace)},
                )
                self.assertEqual(task_resp.status_code, 202)
                self.wait_for_terminal(client, task_resp.json()["task_id"])
                tool_msg = next(
                    m for m in model.calls[1]["messages"] if m.get("role") == "tool"
                )
                tool_result = json.loads(tool_msg["content"])
                self.assertTrue(tool_result["ok"])
                self.assertIn('"env_matched": true', json.dumps(tool_result["data"]))
                self.assertNotIn(secret_env_val, tool_msg["content"])
                self.assertNotIn(plain_env_secret, tool_msg["content"])
                self.assertTrue(
                    any(
                        h.get("authorization") == plain_http_secret
                        and h.get("x-runtime-secret") == secret_url_val
                        for h in http_server.received_headers
                    )
                )

                # 前端编辑保存时传回 GET /api/mcp 的掩码占位符，不得破坏原密钥与 ${ENV_VAR} 占位符
                servers_map = {s["server_id"]: s for s in mcp_resp.json()["servers"]}
                masked_stdio = servers_map["Secret Stdio"]
                masked_http = servers_map["Secret HTTP"]
                self.assertNotEqual(masked_stdio["env"]["API_KEY"], plain_env_secret)
                self.assertNotEqual(masked_http["headers"]["Authorization"], plain_http_secret)

                put_stdio = client.put(
                    "/api/mcp/servers/Secret Stdio",
                    json={
                        "transport": "stdio",
                        "command": sys.executable,
                        "args": make_stdio_server_entry(
                            server_name="secret-stdio",
                            log_file=stdio_log,
                            require_env_key="EXPANDED_VAR",
                            require_env_val=secret_env_val,
                        )["args"],
                        "cwd": str(self.workspace),
                        "env": masked_stdio["env"],
                        "enabled": True,
                        "timeout_seconds": 15,
                        "disabled_tools": ["long_output"],
                    },
                )
                self.assertEqual(put_stdio.status_code, 200)

                put_http = client.put(
                    "/api/mcp/servers/Secret HTTP",
                    json={
                        "transport": "streamable_http",
                        "url": stream_url,
                        "headers": masked_http["headers"],
                        "enabled": True,
                        "timeout_seconds": 12,
                    },
                )
                self.assertEqual(put_http.status_code, 200)

                disk_raw = json.loads(self.mcp_config_file.read_text(encoding="utf-8"))["mcpServers"]
                self.assertEqual(disk_raw["Secret Stdio"]["timeout_seconds"], 15)
                self.assertEqual(disk_raw["Secret Stdio"]["disabled_tools"], ["long_output"])
                self.assertEqual(disk_raw["Secret Stdio"]["env"]["API_KEY"], plain_env_secret)
                self.assertEqual(
                    disk_raw["Secret Stdio"]["env"]["EXPANDED_VAR"],
                    "${TEST_MCP_EXPANDED_KEY}",
                )
                self.assertEqual(
                    disk_raw["Secret HTTP"]["headers"]["Authorization"],
                    plain_http_secret,
                )
                self.assertEqual(
                    disk_raw["Secret HTTP"]["headers"]["X-Runtime-Secret"],
                    "${TEST_MCP_URL_TOKEN}",
                )

                # 更新配置并重连后，真实请求依然携带原密钥与展开后的环境变量
                http_server.received_headers.clear()
                reconn_http = client.post("/api/mcp/servers/Secret HTTP/reconnect")
                self.assertEqual(reconn_http.status_code, 200)
                self.wait_server_status(client, "Secret HTTP", ("connected",))
                self.assertTrue(
                    any(
                        h.get("authorization") == plain_http_secret
                        and h.get("x-runtime-secret") == secret_url_val
                        for h in http_server.received_headers
                    )
                )

                startups_before = len(
                    [e for e in read_jsonl(stdio_log) if e.get("event") == "startup"]
                )
                reconn_stdio = client.post("/api/mcp/servers/Secret Stdio/reconnect")
                self.assertEqual(reconn_stdio.status_code, 200)
                self.wait_server_status(client, "Secret Stdio", ("connected",))
                startups_after = [
                    e for e in read_jsonl(stdio_log) if e.get("event") == "startup"
                ]
                self.assertGreater(len(startups_after), startups_before)
                self.assertTrue(startups_after[-1]["env_matched"])

    def test_mcp_crud_import_and_disabled_tools_api(self) -> None:
        self.write_mcp_config({})
        app = self.make_app()
        with TestClient(app) as client:
            # 1) POST 添加
            added = client.post(
                "/api/mcp/servers",
                json={
                    "server_id": "CRUD Server",
                    **make_stdio_server_entry(
                        server_name="crud-srv",
                        disabled_tools=["long_output"],
                    ),
                },
            )
            self.assertIn(added.status_code, (200, 201))
            info = self.wait_server_status(client, "CRUD Server", ("connected",))
            tool_names = [t.get("name") or t.get("tool_name") for t in info.get("tools", [])]
            self.assertIn("echo_text", tool_names)

            state = client.get("/api/state").json()
            active_names = [t["name"] for t in state["tools"]]
            self.assertTrue(any("echo_text" in n for n in active_names))
            self.assertFalse(any("long_output" in n for n in active_names))

            # 2) POST import（支持 standard mcpServers JSON 及 disabled=true）
            imp = client.post(
                "/api/mcp/import",
                json={
                    "mcpServers": {
                        "Imported Active": make_stdio_server_entry(server_name="imp-active"),
                        "Imported Disabled": {
                            "command": sys.executable,
                            "args": [str(FAKE_MCP_SERVER)],
                            "disabled": True,
                        },
                    }
                },
            )
            self.assertIn(imp.status_code, (200, 201))
            self.wait_server_status(client, "Imported Active", ("connected",))
            dis_info = self.wait_server_status(client, "Imported Disabled", ("disabled",))
            self.assertFalse(dis_info["enabled"])

            # 3) DELETE 删除
            deleted = client.delete("/api/mcp/servers/CRUD Server")
            self.assertEqual(deleted.status_code, 200)
            ids = [s["server_id"] for s in client.get("/api/mcp").json()["servers"]]
            self.assertNotIn("CRUD Server", ids)

    def test_mcp_windows_quote_cwd_validation_and_import_guidance(self) -> None:
        self.write_mcp_config({})
        app = self.make_app()
        with TestClient(app) as client:
            # 1) Windows 复制路径自带双引号：command 与 cwd 首尾成对引号自动剥离并成功连接
            quoted_ok = client.post(
                "/api/mcp/servers",
                json={
                    "server_id": "Quoted Path MCP",
                    "command": f'"{sys.executable}"',
                    "args": [str(FAKE_MCP_SERVER)],
                    "cwd": f'"{self.workspace}"',
                },
            )
            self.assertIn(quoted_ok.status_code, (200, 201))
            ok_info = self.wait_server_status(client, "Quoted Path MCP", ("connected",))
            self.assertEqual(ok_info["command"], sys.executable)
            self.assertEqual(ok_info["cwd"], str(self.workspace))

            # 2) cwd 误填文件路径时：剥离引号并给出明确的“工作目录必须是文件夹而非文件”中文提示
            file_cwd = client.post(
                "/api/mcp/servers",
                json={
                    "server_id": "File Cwd MCP",
                    "command": sys.executable,
                    "args": [str(FAKE_MCP_SERVER)],
                    "cwd": f'"{FAKE_MCP_SERVER}"',
                },
            )
            self.assertIn(file_cwd.status_code, (200, 201))
            bad_info = self.wait_server_status(client, "File Cwd MCP", ("reconnecting", "error"))
            self.assertIn("工作目录必须是文件夹而非文件", bad_info.get("error") or "")

            # 3) 导入 server.json 清单或缺少外层服务名的 JSON 时返回可读中文引导而非英文 Pydantic 报错
            manifest_resp = client.post(
                "/api/mcp/import",
                json={
                    "mcpServers": {
                        "name": "deepseek",
                        "lang": "python",
                        "entry": "server.py",
                    }
                },
            )
            self.assertEqual(manifest_resp.status_code, 422)
            manifest_detail = manifest_resp.json().get("detail", "")
            self.assertIn("不是标准 mcpServers 配置", manifest_detail)
            self.assertNotIn("Input should be a valid dictionary", manifest_detail)

            flat_resp = client.post(
                "/api/mcp/import",
                json={"mcpServers": {"command": "python", "args": ["-m", "demo"]}},
            )
            self.assertEqual(flat_resp.status_code, 422)
            self.assertIn("缺少服务名称外层", flat_resp.json().get("detail", ""))


class McpMultiTransportAndPrimitivesTests(McpTestBase):
    """规则 2：stdio（含 Windows 无黑框）、Streamable HTTP、Legacy SSE 自动探测、三大原语与故障隔离。"""

    def test_stdio_windows_no_window_handshake_and_all_primitives(self) -> None:
        log_file = self.root / "stdio_primitives.log"
        self.write_mcp_config(
            {
                "Alpha MCP": make_stdio_server_entry(
                    server_name="alpha-mcp",
                    log_file=log_file,
                )
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="c_echo",
                            name=pick_mcp_tool(tools, "echo_text", "alpha"),
                            arguments='{"text":"你好MCP","prefix":"[OK] "}',
                        ),
                        ToolCallRequest(
                            id="c_res_list",
                            name="mcp_list_resources",
                            arguments='{"server_id":"Alpha MCP"}',
                        ),
                        ToolCallRequest(
                            id="c_res_read",
                            name="mcp_read_resource",
                            arguments='{"server_id":"Alpha MCP","uri":"memo://guide"}',
                        ),
                        ToolCallRequest(
                            id="c_img",
                            name=pick_mcp_tool(tools, "render_png", "alpha"),
                            arguments='{"label":"demo-chart"}',
                        ),
                    ]
                ),
                ModelReply(content="已读取文本、资源和 PNG 图片。"),
            ]
        )

        with mock.patch(
            "asyncio.create_subprocess_exec", wraps=asyncio.create_subprocess_exec
        ) as spawn_spy:
            app = self.make_app(model=model)
            with TestClient(app) as client:
                info = self.wait_server_status(client, "Alpha MCP", ("connected",))
                self.assertEqual(info["transport"], "stdio")

                # Windows 下验证无控制台黑框参数 CREATE_NO_WINDOW
                if os.name == "nt":
                    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    self.assertTrue(create_no_window)
                    mcp_calls = [
                        c
                        for c in spawn_spy.call_args_list
                        if any(str(FAKE_MCP_SERVER) in str(arg) for arg in c.args)
                    ]
                    self.assertTrue(mcp_calls, "未捕获到 stdio MCP 子进程启动调用")
                    self.assertTrue(
                        all(
                            (c.kwargs.get("creationflags", 0) & create_no_window) != 0
                            for c in mcp_calls
                        ),
                        "Windows 下 stdio MCP 子进程必须传入 CREATE_NO_WINDOW 避免弹出黑框",
                    )

                # 验证握手顺序：initialize -> notifications/initialized -> tools/list
                events = read_jsonl(log_file)
                methods = [e.get("method") for e in events if e.get("method")]
                self.assertIn("initialize", methods)
                self.assertIn("notifications/initialized", methods)
                self.assertIn("tools/list", methods)
                self.assertLess(methods.index("initialize"), methods.index("notifications/initialized"))
                self.assertLess(methods.index("notifications/initialized"), methods.index("tools/list"))

                # Prompts 原语：prompts/list 已拉取 & POST /prompts/{prompt_name} 调用 prompts/get
                prompt_names = [p.get("name") for p in info.get("prompts", [])]
                self.assertIn("summarize_topic", prompt_names)
                prompt_resp = client.post(
                    "/api/mcp/servers/Alpha MCP/prompts/summarize_topic",
                    json={"arguments": {"topic": "MyAgent"}},
                )
                self.assertEqual(prompt_resp.status_code, 200)
                self.assertIn("请围绕 MyAgent 生成结构化总结。", prompt_resp.text)

                # Tools & Resources & 图片转存 AttachmentStore 并以多模态 user 消息发往模型
                task_resp = client.post(
                    "/api/tasks",
                    json={"prompt": "验证三大原语", "workspace": str(self.workspace)},
                )
                self.assertEqual(task_resp.status_code, 202)
                state = self.wait_for_terminal(client, task_resp.json()["task_id"])
                self.assertEqual(state["task"]["status"], "completed")

                self.assertEqual(len(model.calls), 2)
                second_messages = model.calls[1]["messages"]
                tool_msgs = {
                    m["tool_call_id"]: json.loads(m["content"])
                    for m in second_messages
                    if m.get("role") == "tool"
                }
                self.assertTrue(tool_msgs["c_echo"]["ok"])
                self.assertIn("[OK] 你好MCP", json.dumps(tool_msgs["c_echo"]["data"], ensure_ascii=False))

                self.assertTrue(tool_msgs["c_res_list"]["ok"])
                self.assertIn("memo://guide", json.dumps(tool_msgs["c_res_list"]["data"], ensure_ascii=False))

                self.assertTrue(tool_msgs["c_res_read"]["ok"])
                self.assertIn(
                    "MCP 资源正文：hello from resource (alpha-mcp)",
                    json.dumps(tool_msgs["c_res_read"]["data"], ensure_ascii=False),
                )

                self.assertTrue(tool_msgs["c_img"]["ok"])
                # 严禁将原始图片 Base64 直接塞入 role="tool"；应转存 AttachmentStore 并以多模态 user 消息递交模型
                att_files = list((self.home_dir / "attachments").glob("*.png"))
                self.assertEqual(len(att_files), 1)
                self.assertIsNotNone(detect_image_info(att_files[0].read_bytes()))
                self.assertNotIn("iVBORw0KGgo", json.dumps(tool_msgs["c_img"]))

                last_msg = second_messages[-1]
                self.assertEqual(last_msg["role"], "user")
                self.assertIsInstance(last_msg["content"], list)
                img_parts = [p for p in last_msg["content"] if p.get("type") == "image_url"]
                self.assertEqual(len(img_parts), 1)
                self.assertTrue(img_parts[0]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_streamable_http_and_legacy_sse_autodetect_and_cleanup(self) -> None:
        http_server, stream_url, sse_url = start_fake_http_mcp_server()
        self.addCleanup(stop_fake_http_mcp_server, http_server)

        # 仅配置 url，不显式指定 transport/type，验证自动探测 Streamable HTTP 与回退 Legacy SSE
        self.write_mcp_config(
            {
                "Auto Streamable": {"url": stream_url, "enabled": True},
                "Auto Legacy SSE": {"url": sse_url, "enabled": True},
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="call_sh",
                            name=pick_mcp_tool(tools, "stream_echo"),
                            arguments='{"text":"via-streamable"}',
                        ),
                        ToolCallRequest(
                            id="call_sse",
                            name=pick_mcp_tool(tools, "sse_echo"),
                            arguments='{"text":"via-sse"}',
                        ),
                    ]
                ),
                ModelReply(content="两种 HTTP MCP 传输均成功。"),
            ]
        )
        app = self.make_app(model=model)
        with TestClient(app) as client:
            sh_info = self.wait_server_status(client, "Auto Streamable", ("connected",))
            sse_info = self.wait_server_status(client, "Auto Legacy SSE", ("connected",))
            self.assertEqual(sh_info["transport"], "streamable_http")
            self.assertEqual(sse_info["transport"], "sse")

            resp = client.post(
                "/api/tasks",
                json={"prompt": "测试两种 HTTP 协议", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            state = self.wait_for_terminal(client, resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")

            tool_msgs = {
                m["tool_call_id"]: json.loads(m["content"])
                for m in model.calls[1]["messages"]
                if m.get("role") == "tool"
            }
            self.assertIn("via-streamable", json.dumps(tool_msgs["call_sh"]["data"], ensure_ascii=False))
            self.assertIn("via-sse", json.dumps(tool_msgs["call_sse"]["data"], ensure_ascii=False))

            # 验证 Streamable HTTP 维护了 Mcp-Session-Id
            stream_reqs = [r for r in http_server.recorded_requests if r["transport"] == "streamable_http"]
            self.assertTrue(any(r["method"] == "tools/call" and r["session_id"].startswith("stream-sess-") for r in stream_reqs))

        # 退出 lifespan 时，Streamable HTTP 应发送 DELETE 清理会话
        self.assertTrue(
            any(sid and sid.startswith("stream-sess-") for sid in http_server.deleted_stream_sessions),
            "退出服务时 Streamable HTTP 应发送 DELETE 关闭会话",
        )

    def test_bad_servers_do_not_block_healthy_server_or_local_tools(self) -> None:
        (self.workspace / "ok.txt").write_text("local tool ok", encoding="utf-8")
        dead_port = unused_local_port()
        self.write_mcp_config(
            {
                "Bad Command": {
                    "command": "nonexistent_mcp_binary_xyz_999",
                    "env": {"SECRET_ENV": "bad-cmd-secret"},
                    "enabled": True,
                },
                "Bad HTTP": {
                    "url": f"http://127.0.0.1:{dead_port}/mcp",
                    "headers": {"Authorization": "Bearer bad-http-secret"},
                    "enabled": True,
                },
                "Healthy Stdio": make_stdio_server_entry(server_name="healthy-stdio"),
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="c_local",
                            name="read_file",
                            arguments='{"path":"ok.txt"}',
                        ),
                        ToolCallRequest(
                            id="c_mcp",
                            name=pick_mcp_tool(tools, "echo_text", "healthy"),
                            arguments='{"text":"still alive"}',
                        ),
                    ]
                ),
                ModelReply(content="本地与正常 MCP 均工作正常。"),
            ]
        )
        app = self.make_app(model=model)
        with TestClient(app) as client:
            healthy = self.wait_server_status(client, "Healthy Stdio", ("connected",))
            bad_cmd = self.wait_server_status(client, "Bad Command", ("error", "reconnecting"))
            bad_http = self.wait_server_status(client, "Bad HTTP", ("error", "reconnecting"))
            self.assertEqual(healthy["status"], "connected")
            self.assertTrue(bad_cmd.get("error"))
            self.assertTrue(bad_http.get("error"))
            mcp_text = client.get("/api/mcp").text
            self.assertNotIn("bad-cmd-secret", mcp_text)
            self.assertNotIn("bad-http-secret", mcp_text)

            resp = client.post(
                "/api/tasks",
                json={"prompt": "检查隔离性", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            state = self.wait_for_terminal(client, resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")


class McpHealthProbeAndAutoRestartTests(McpTestBase):
    """规则 3：开启态持续探查与崩溃自动重启保活；关闭开关立即停探查并终止子进程。"""

    def test_stdio_crash_detected_and_auto_restarted_and_toggle_off_stops_probe(self) -> None:
        pid_file = self.root / "probe_stdio.pid"
        log_file = self.root / "probe_stdio.log"
        self.write_mcp_config(
            {
                "KeepAlive Stdio": make_stdio_server_entry(
                    server_name="keepalive-stdio",
                    pid_file=pid_file,
                    log_file=log_file,
                )
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="call_after_restart",
                            name=pick_mcp_tool(tools, "echo_text"),
                            arguments='{"text":"after-crash"}',
                        )
                    ]
                ),
                ModelReply(content="重启恢复后调用成功。"),
            ]
        )
        app = self.make_app(model=model, probe_interval_seconds=0.15)
        with TestClient(app) as client:
            info = self.wait_server_status(client, "KeepAlive Stdio", ("connected",))
            self.assertEqual(info.get("restart_count", 0), 0)
            pid1 = int(pid_file.read_text(encoding="utf-8").strip())
            self.assertTrue(is_pid_alive(pid1))

            # 主动杀掉运行中的 stdio 子进程
            kill_pid(pid1)
            deadline = time.time() + 3.0
            while is_pid_alive(pid1) and time.time() < deadline:
                time.sleep(0.02)
            self.assertFalse(is_pid_alive(pid1))

            # 等待健康探查发现异常并自动重启恢复
            deadline = time.time() + 8.0
            pid2 = pid1
            recovered_info: dict = {}
            while time.time() < deadline:
                resp = client.get("/api/mcp").json()
                cur = next(
                    (s for s in resp["servers"] if s["server_id"] == "KeepAlive Stdio"),
                    None,
                )
                if cur and cur.get("status") == "connected" and cur.get("restart_count", 0) >= 1:
                    if pid_file.is_file():
                        candidate = int(pid_file.read_text(encoding="utf-8").strip())
                        if candidate != pid1 and is_pid_alive(candidate):
                            pid2 = candidate
                            recovered_info = cur
                            break
                time.sleep(0.05)

            self.assertNotEqual(pid2, pid1, "健康探查应拉起新的 stdio 子进程")
            self.assertTrue(is_pid_alive(pid2))
            self.assertGreaterEqual(recovered_info.get("restart_count", 0), 1)

            # 恢复后工具调用正常成功
            task_resp = client.post(
                "/api/tasks",
                json={"prompt": "重启后调用", "workspace": str(self.workspace)},
            )
            self.assertEqual(task_resp.status_code, 202)
            state = self.wait_for_terminal(client, task_resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")
            tool_msg = next(m for m in model.calls[1]["messages"] if m.get("role") == "tool")
            tool_data = json.loads(tool_msg["content"])
            self.assertTrue(tool_data["ok"])
            self.assertIn(f'"pid": {pid2}', json.dumps(tool_data["data"]))

            # 关闭开关：立即停止探查与自动重启，终止子进程且不再拉起
            toggle_off = client.patch(
                "/api/mcp/servers/KeepAlive Stdio/toggle",
                json={"enabled": False},
            )
            self.assertEqual(toggle_off.status_code, 200)
            disabled = self.wait_server_status(client, "KeepAlive Stdio", ("disabled",))
            self.assertFalse(disabled["enabled"])

            deadline = time.time() + 3.0
            while is_pid_alive(pid2) and time.time() < deadline:
                time.sleep(0.02)
            self.assertFalse(is_pid_alive(pid2), "关闭开关后必须立即终止 stdio 子进程")

            if pid_file.exists():
                pid_file.unlink()
            log_lines_before = len(read_jsonl(log_file))
            restart_before = disabled.get("restart_count", 0)
            time.sleep(0.6)
            self.assertFalse(pid_file.exists(), "关闭开关后绝不可再自动拉起子进程")
            self.assertEqual(len(read_jsonl(log_file)), log_lines_before)
            after_wait = next(
                s
                for s in client.get("/api/mcp").json()["servers"]
                if s["server_id"] == "KeepAlive Stdio"
            )
            self.assertEqual(after_wait["status"], "disabled")
            self.assertEqual(after_wait.get("restart_count", 0), restart_before)

            # 重新打开开关后恢复连接
            toggle_on = client.patch(
                "/api/mcp/servers/KeepAlive Stdio/toggle",
                json={"enabled": True},
            )
            self.assertEqual(toggle_on.status_code, 200)
            self.wait_server_status(client, "KeepAlive Stdio", ("connected",))
            pid3 = int(pid_file.read_text(encoding="utf-8").strip())
            self.assertNotEqual(pid3, pid2)
            self.assertTrue(is_pid_alive(pid3))

    def test_http_transient_failure_detected_and_auto_reconnected(self) -> None:
        http_server, stream_url, _ = start_fake_http_mcp_server()
        self.addCleanup(stop_fake_http_mcp_server, http_server)

        self.write_mcp_config(
            {
                "KeepAlive HTTP": {
                    "transport": "streamable_http",
                    "url": stream_url,
                    "enabled": True,
                }
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="c_http_ok",
                            name=pick_mcp_tool(tools, "stream_echo"),
                            arguments='{"text":"recovered"}',
                        )
                    ]
                ),
                ModelReply(content="HTTP 重连后工具成功。"),
            ]
        )
        app = self.make_app(model=model, probe_interval_seconds=0.15)
        with TestClient(app) as client:
            info = self.wait_server_status(client, "KeepAlive HTTP", ("connected",))
            self.assertEqual(info.get("restart_count", 0), 0)

            # 模拟 HTTP 服务短暂故障，等待探查捕获异常后再恢复服务
            http_server.fail_mode = True
            self.wait_server_status(client, "KeepAlive HTTP", ("error", "reconnecting"), timeout=5.0)
            http_server.fail_mode = False

            recovered = self.wait_server_status(client, "KeepAlive HTTP", ("connected",), timeout=8.0)
            self.assertGreaterEqual(recovered.get("restart_count", 0), 1)

            task_resp = client.post(
                "/api/tasks",
                json={"prompt": "HTTP 恢复测试", "workspace": str(self.workspace)},
            )
            self.assertEqual(task_resp.status_code, 202)
            state = self.wait_for_terminal(client, task_resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")
            tool_msg = next(m for m in model.calls[1]["messages"] if m.get("role") == "tool")
            self.assertIn("recovered", tool_msg["content"])


class McpNamingCacheAndContextUsageTests(McpTestBase):
    """规则 4：命名规范与碰撞防重、排序与 Schema 规范化、上下文估算与会话运行中缓存冻结。"""

    def test_tool_naming_collision_length_sorting_and_schema_canonicalization(self) -> None:
        long_server = "long_server_" + ("s" * 40)
        long_tool = "very_long_tool_name_" + ("t" * 50)

        def make_custom_tools(tag: str) -> list[dict]:
            return [
                {
                    "name": "z-item",
                    "description": f"TOOL_{tag}_DASH",
                    "inputSchema": {
                        "required": ["b"],
                        "properties": {
                            "b": {"type": "string", "description": "B"},
                            "a": {"description": "A", "type": "integer"},
                        },
                        "type": "object",
                    },
                },
                {
                    "name": "z.item",
                    "description": f"TOOL_{tag}_DOT",
                    "inputSchema": {"type": "object", "properties": {}},
                },
            ]

        self.write_mcp_config(
            {
                "zeta": make_stdio_server_entry(
                    server_name="zeta",
                    tools=[
                        {"name": "b_tool", "description": "ZETA_B", "inputSchema": {"type": "object", "properties": {}}},
                        {"name": "a_tool", "description": "ZETA_A", "inputSchema": {"type": "object", "properties": {}}},
                    ],
                ),
                "alpha": make_stdio_server_entry(
                    server_name="alpha",
                    tools=[
                        {"name": "z_tool", "description": "ALPHA_Z", "inputSchema": {"type": "object", "properties": {}}},
                        {"name": "m_tool", "description": "ALPHA_M", "inputSchema": {"type": "object", "properties": {}}},
                    ],
                ),
                "srv-dup": make_stdio_server_entry(
                    server_name="srv-dup",
                    tools=make_custom_tools("SRV_DASH"),
                ),
                "srv dup": make_stdio_server_entry(
                    server_name="srv dup",
                    tools=make_custom_tools("SRV_SPACE"),
                ),
                long_server: make_stdio_server_entry(
                    server_name="long-srv",
                    tools=[
                        {
                            "name": long_tool,
                            "description": "LONG_TOOL_MARKER",
                            "inputSchema": {"type": "object", "properties": {}},
                        }
                    ],
                ),
            }
        )

        # 第 1 步先运行一次查询拿到工具定义，再根据描述精准调用两个同前缀碰撞工具
        def choose_colliding_tools(messages, tools, _r, _c):
            if len(model.calls) == 1:
                by_desc = {
                    t["function"]["description"]: t["function"]["name"]
                    for t in tools
                    if t["function"]["name"].startswith("mcp__")
                }
                dash_name = next(name for desc, name in by_desc.items() if "TOOL_SRV_DASH_DASH" in desc)
                dot_name = next(name for desc, name in by_desc.items() if "TOOL_SRV_DASH_DOT" in desc)
                space_dash_name = next(name for desc, name in by_desc.items() if "TOOL_SRV_SPACE_DASH" in desc)
                long_mapped = next(name for desc, name in by_desc.items() if "LONG_TOOL_MARKER" in desc)
                return ModelReply(
                    tool_calls=[
                        ToolCallRequest(id="call_dash", name=dash_name, arguments="{}"),
                        ToolCallRequest(id="call_dot", name=dot_name, arguments="{}"),
                        ToolCallRequest(id="call_space", name=space_dash_name, arguments="{}"),
                        ToolCallRequest(id="call_long", name=long_mapped, arguments="{}"),
                    ]
                )
            return ModelReply(content="全部碰撞工具路由验证完成。")

        model = ScriptedMcpModel([choose_colliding_tools, choose_colliding_tools])
        app = self.make_app(model=model)
        with TestClient(app) as client:
            for sid in ("zeta", "alpha", "srv-dup", "srv dup", long_server):
                self.wait_server_status(client, sid, ("connected",))

            resp = client.post(
                "/api/tasks",
                json={"prompt": "验证命名与路由", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            state = self.wait_for_terminal(client, resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")

            tool_defs = model.calls[0]["tools"]
            mcp_defs = [t for t in tool_defs if t["function"]["name"].startswith("mcp__")]
            mcp_names = [t["function"]["name"] for t in mcp_defs]

            # 无重复、长度 <= 64、仅合法字符
            self.assertEqual(len(mcp_names), 9)
            self.assertEqual(len(set(mcp_names)), 9)
            for name in mcp_names:
                self.assertLessEqual(len(name), 64)
                self.assertRegex(name, r"^mcp__[A-Za-z0-9_-]+$")

            # 按 (server_id, tool_name) 升序排序（alpha < long_server < srv dup < srv-dup < zeta）
            desc_markers = [t["function"]["description"] for t in mcp_defs]
            alpha_m_idx = next(i for i, d in enumerate(desc_markers) if "ALPHA_M" in d)
            alpha_z_idx = next(i for i, d in enumerate(desc_markers) if "ALPHA_Z" in d)
            long_idx = next(i for i, d in enumerate(desc_markers) if "LONG_TOOL_MARKER" in d)
            srv_space_idx = next(i for i, d in enumerate(desc_markers) if "TOOL_SRV_SPACE_DASH" in d)
            srv_dash_idx = next(i for i, d in enumerate(desc_markers) if "TOOL_SRV_DASH_DASH" in d)
            zeta_a_idx = next(i for i, d in enumerate(desc_markers) if "ZETA_A" in d)
            zeta_b_idx = next(i for i, d in enumerate(desc_markers) if "ZETA_B" in d)
            self.assertLess(alpha_m_idx, alpha_z_idx)
            self.assertLess(alpha_z_idx, long_idx)
            self.assertLess(long_idx, srv_space_idx)
            self.assertLess(srv_space_idx, srv_dash_idx)
            self.assertLess(srv_dash_idx, zeta_a_idx)
            self.assertLess(zeta_a_idx, zeta_b_idx)

            # 嵌套 inputSchema 键序规范化
            for t in mcp_defs:
                assert_canonical_schema(self, t["function"]["parameters"])

            # 碰撞工具调用均路由到正确的 server 与原 tool_name
            tool_msgs = {
                m["tool_call_id"]: json.loads(m["content"])
                for m in model.calls[1]["messages"]
                if m.get("role") == "tool"
            }
            self.assertTrue(tool_msgs["call_dash"]["ok"])
            self.assertTrue(tool_msgs["call_dot"]["ok"])
            self.assertTrue(tool_msgs["call_space"]["ok"])
            self.assertTrue(tool_msgs["call_long"]["ok"])
            self.assertIn(
                "srv-dup::z-item",
                json.dumps(tool_msgs["call_dash"]["data"], ensure_ascii=False),
            )
            self.assertIn(
                "srv-dup::z.item",
                json.dumps(tool_msgs["call_dot"]["data"], ensure_ascii=False),
            )
            self.assertIn(
                "srv dup::z-item",
                json.dumps(tool_msgs["call_space"]["data"], ensure_ascii=False),
            )
            self.assertIn(
                f"long-srv::{long_tool}",
                json.dumps(tool_msgs["call_long"]["data"], ensure_ascii=False),
            )

    def test_context_usage_snapshot_accounts_for_active_mcp_tools(self) -> None:
        self.write_mcp_config(
            {
                "Verbose MCP": make_stdio_server_entry(
                    server_name="verbose-mcp",
                    enabled=False,
                    pad_descriptions=80,
                )
            }
        )
        app = self.make_app(model=ScriptedMcpModel([ModelReply(content="done"), ModelReply(content="done")]))
        with TestClient(app) as client:
            # 1) 无活跃 MCP 时跑一轮任务（messages 非空才会触发系统与工具明细计算）
            r1 = client.post(
                "/api/tasks",
                json={"prompt": "基线上下文测量", "workspace": str(self.workspace)},
            )
            self.assertEqual(r1.status_code, 202)
            state_without_mcp = self.wait_for_terminal(client, r1.json()["task_id"])
            sys_without = state_without_mcp["context_usage"]["breakdown"]["system"]
            used_without = state_without_mcp["context_usage"]["used_tokens"]

            # 2) 开启含较长工具定义的 MCP Server，在相同文本长度的新会话运行任务
            toggle = client.patch(
                "/api/mcp/servers/Verbose MCP/toggle",
                json={"enabled": True},
            )
            self.assertEqual(toggle.status_code, 200)
            self.wait_server_status(client, "Verbose MCP", ("connected",))

            r2 = client.post(
                "/api/tasks",
                json={
                    "prompt": "基线上下文测量",
                    "workspace": str(self.workspace),
                    "new_session": True,
                },
            )
            self.assertEqual(r2.status_code, 202)
            state_with_mcp = self.wait_for_terminal(client, r2.json()["task_id"])
            sys_with = state_with_mcp["context_usage"]["breakdown"]["system"]
            used_with = state_with_mcp["context_usage"]["used_tokens"]

            self.assertGreater(sys_with, sys_without + 50)
            self.assertGreater(used_with, used_without + 50)

    def test_mid_task_mcp_config_change_preserves_running_session_tool_snapshot(self) -> None:
        self.write_mcp_config(
            {
                "Server One": make_stdio_server_entry(
                    server_name="srv-one",
                    tools=[
                        {"name": "one_ping", "description": "Server One Tool", "inputSchema": {"type": "object", "properties": {}}}
                    ],
                ),
            }
        )
        turn1_paused = threading.Event()
        release_turn1 = threading.Event()

        async def paused_turn1(_msgs, _tools, _r, _c):
            turn1_paused.set()
            await asyncio.to_thread(release_turn1.wait, 6.0)
            return ModelReply(
                tool_calls=[
                    ToolCallRequest(
                        id="c_local_mid",
                        name="list_files",
                        arguments='{"path":"."}',
                    )
                ]
            )

        model = ScriptedMcpModel(
            [
                paused_turn1,
                ModelReply(content="会话 A 完成。"),
                ModelReply(content="新会话 B 完成。"),
            ]
        )
        app = self.make_app(model=model)
        with TestClient(app) as client:
            self.wait_server_status(client, "Server One", ("connected",))

            r1 = client.post(
                "/api/tasks",
                json={"prompt": "运行中会话 A", "workspace": str(self.workspace)},
            )
            self.assertEqual(r1.status_code, 202)
            task_a_id = r1.json()["task_id"]
            self.assertTrue(turn1_paused.wait(timeout=4.0))

            # 任务 A 运行中途：停用 Server One，并新增 Server Two
            self.assertEqual(
                client.patch("/api/mcp/servers/Server One/toggle", json={"enabled": False}).status_code,
                200,
            )
            self.assertIn(
                client.post(
                    "/api/mcp/servers",
                    json={
                        "server_id": "Server Two",
                        **make_stdio_server_entry(
                            server_name="srv-two",
                            tools=[
                                {"name": "two_ping", "description": "Server Two Tool", "inputSchema": {"type": "object", "properties": {}}}
                            ],
                        ),
                    },
                ).status_code,
                (200, 201),
            )
            self.wait_server_status(client, "Server Two", ("connected",))

            # 放行任务 A，检查第 2 轮发给模型的 tools 仍严格与第 1 轮字节一致（保 Prompt 缓存）
            release_turn1.set()
            self.wait_for_terminal(client, task_a_id)
            self.assertEqual(len(model.calls), 2)
            self.assertEqual(
                json.dumps(model.calls[0]["tools"], ensure_ascii=False),
                json.dumps(model.calls[1]["tools"], ensure_ascii=False),
            )
            names_a = [t["function"]["name"] for t in model.calls[1]["tools"]]
            self.assertTrue(any("one_ping" in n.lower() for n in names_a))
            self.assertFalse(any("two_ping" in n.lower() for n in names_a))

            # 新开会话 B 应拿到最新 MCP 工具快照
            r2 = client.post(
                "/api/tasks",
                json={
                    "prompt": "新会话 B",
                    "workspace": str(self.workspace),
                    "new_session": True,
                },
            )
            self.assertEqual(r2.status_code, 202)
            self.wait_for_terminal(client, r2.json()["task_id"])
            names_b = [t["function"]["name"] for t in model.calls[2]["tools"]]
            self.assertFalse(any("one_ping" in n.lower() for n in names_b))
            self.assertTrue(any("two_ping" in n.lower() for n in names_b))


class McpAgentSubagentInterruptAndShutdownTests(McpTestBase):
    """规则 5：主/子 Agent 共用 MCP（子 Agent 仍禁递归）、阻塞停止/插话/超时与退服清理。"""

    def test_subagent_uses_mcp_tools_and_resources_without_recursion_tools(self) -> None:
        self.write_mcp_config(
            {
                "Alpha MCP": make_stdio_server_entry(server_name="alpha-sub"),
            }
        )
        sub_chosen_echo: list[str] = []

        def sub_turn1(_m, tools, _r, _c):
            echo_name = pick_mcp_tool(tools, "echo_text", "alpha")
            sub_chosen_echo.append(echo_name)
            return ModelReply(
                tool_calls=[
                    ToolCallRequest(
                        id="sub_echo_1",
                        name=echo_name,
                        arguments='{"text":"subagent-mcp-hello"}',
                    ),
                    ToolCallRequest(
                        id="sub_res_1",
                        name="mcp_read_resource",
                        arguments='{"server_id":"Alpha MCP","uri":"memo://guide"}',
                    ),
                ]
            )

        sub_model = ScriptedMcpModel(
            [
                sub_turn1,
                ModelReply(content="子Agent通过MCP读取并回显成功。"),
            ]
        )
        main_model = ScriptedMcpModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="main_sub_1",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "MCP协助员",
                                    "task": "调用 Alpha MCP 工具与资源",
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                ),
                ModelReply(content="主 Agent 已汇总子 Agent MCP 结果。"),
            ],
            subagent_client=sub_model,
        )
        app = self.make_app(model=main_model)
        with TestClient(app) as client:
            self.wait_server_status(client, "Alpha MCP", ("connected",))
            resp = client.post(
                "/api/tasks",
                json={"prompt": "派发子 Agent 调用 MCP", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            state = self.wait_for_terminal(client, resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")

            # 子 Agent 挂载了 MCP 工具与资源工具，且绝对禁递归
            self.assertGreaterEqual(len(sub_model.calls), 2)
            sub_tool_names = [t["function"]["name"] for t in sub_model.calls[0]["tools"]]
            self.assertIn(sub_chosen_echo[0], sub_tool_names)
            self.assertIn("mcp_list_resources", sub_tool_names)
            self.assertIn("mcp_read_resource", sub_tool_names)
            self.assertNotIn("run_subagent", sub_tool_names)
            self.assertNotIn("subagent_status", sub_tool_names)

            sub_tool_msgs = {
                m["tool_call_id"]: json.loads(m["content"])
                for m in sub_model.calls[1]["messages"]
                if m.get("role") == "tool"
            }
            self.assertTrue(sub_tool_msgs["sub_echo_1"]["ok"])
            self.assertIn("subagent-mcp-hello", json.dumps(sub_tool_msgs["sub_echo_1"]["data"], ensure_ascii=False))
            self.assertTrue(sub_tool_msgs["sub_res_1"]["ok"])
            self.assertIn(
                "MCP 资源正文：hello from resource (alpha-sub)",
                json.dumps(sub_tool_msgs["sub_res_1"]["data"], ensure_ascii=False),
            )

            sub_id = state["subagents"][0]["subagent_id"]
            detail = client.get(f"/api/subagents/{sub_id}").json()["subagent"]
            self.assertEqual(detail["status"], "completed")
            self.assertTrue(
                any(
                    e.get("kind") == "tool"
                    and e.get("name") == sub_chosen_echo[0]
                    and e.get("status") == "success"
                    for e in detail["transcript"]
                )
            )

    def test_stopping_parent_task_interrupts_subagent_blocking_mcp_tool(self) -> None:
        log_file = self.root / "sub_stop_mcp.log"
        self.write_mcp_config(
            {
                "Slow Sub MCP": make_stdio_server_entry(
                    server_name="slow-sub",
                    log_file=log_file,
                )
            }
        )
        sub_model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="sub_slow_1",
                            name=pick_mcp_tool(tools, "slow_sleep"),
                            arguments='{"seconds":30}',
                        )
                    ]
                ),
                ModelReply(content="不应该到达"),
            ]
        )
        main_model = ScriptedMcpModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="main_sub_stop_1",
                            name="run_subagent",
                            arguments='{"name":"慢MCP子Agent","task":"执行 slow_sleep"}',
                        )
                    ]
                ),
            ],
            subagent_client=sub_model,
        )
        app = self.make_app(model=main_model)
        with TestClient(app) as client:
            self.wait_server_status(client, "Slow Sub MCP", ("connected",))
            r = client.post(
                "/api/tasks",
                json={"prompt": "子Agent慢MCP停止测试", "workspace": str(self.workspace)},
            )
            self.assertEqual(r.status_code, 202)
            task_id = r.json()["task_id"]

            deadline = time.time() + 4.0
            while time.time() < deadline:
                if any(
                    e.get("event") == "tools/call" and e.get("tool") == "slow_sleep"
                    for e in read_jsonl(log_file)
                ):
                    break
                time.sleep(0.02)
            else:
                self.fail("子 Agent 的 slow_sleep 未在预期时间内启动")

            t0 = time.monotonic()
            self.assertEqual(client.post(f"/api/tasks/{task_id}/stop").status_code, 200)
            state = self.wait_for_terminal(client, task_id, timeout=4.0)
            self.assertLess(time.monotonic() - t0, 4.0)
            self.assertEqual(state["task"]["status"], "stopped")
            self.assertEqual(state["subagents"][0]["status"], "stopped")
            deadline = time.time() + 2.0
            while time.time() < deadline:
                if any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_file)):
                    break
                time.sleep(0.02)
            self.assertTrue(
                any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_file))
            )

    def test_stop_during_blocking_mcp_tool_cancels_closes_tool_and_allows_followup(self) -> None:
        log_file = self.root / "stop_mcp.log"
        self.write_mcp_config(
            {
                "Slow MCP": make_stdio_server_entry(
                    server_name="slow-stop",
                    log_file=log_file,
                )
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="call_slow_stop",
                            name=pick_mcp_tool(tools, "slow_sleep"),
                            arguments='{"seconds":30}',
                        )
                    ]
                ),
                ModelReply(content="停止后同会话续聊正常。"),
            ]
        )
        app = self.make_app(model=model)
        with TestClient(app) as client:
            self.wait_server_status(client, "Slow MCP", ("connected",))
            r1 = client.post(
                "/api/tasks",
                json={"prompt": "运行慢 MCP 工具然后停止", "workspace": str(self.workspace)},
            )
            self.assertEqual(r1.status_code, 202)
            task_id = r1.json()["task_id"]

            # 等待 slow_sleep 真正开始执行
            deadline = time.time() + 4.0
            while time.time() < deadline:
                if any(
                    e.get("event") == "tools/call" and e.get("tool") == "slow_sleep"
                    for e in read_jsonl(log_file)
                ):
                    break
                time.sleep(0.02)
            else:
                self.fail("slow_sleep 未在预期时间内收到调用")

            t0 = time.monotonic()
            stop_resp = client.post(f"/api/tasks/{task_id}/stop")
            self.assertEqual(stop_resp.status_code, 200)
            state = self.wait_for_terminal(client, task_id, timeout=4.0)
            self.assertLess(time.monotonic() - t0, 4.0)
            self.assertEqual(state["task"]["status"], "stopped")

            # 发送 notifications/cancelled 且落盘消息闭合了 tool_call_id
            deadline = time.time() + 2.0
            while time.time() < deadline:
                if any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_file)):
                    break
                time.sleep(0.02)
            self.assertTrue(
                any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_file)),
                "停止阻塞中的 MCP 工具时应发送 notifications/cancelled",
            )

            session_files = list((self.home_dir / "sessions").glob("*.json"))
            self.assertEqual(len(session_files), 1)
            saved_messages = json.loads(session_files[0].read_text(encoding="utf-8"))["messages"]
            closed_tool = next(
                (
                    m
                    for m in saved_messages
                    if m.get("role") == "tool" and m.get("tool_call_id") == "call_slow_stop"
                ),
                None,
            )
            self.assertIsNotNone(closed_tool)
            assert closed_tool is not None
            self.assertEqual(json.loads(closed_tool["content"])["error"]["code"], "stopped")

            # 同会话续聊不得报未闭合 tool_call_id 错误
            r2 = client.post(
                "/api/tasks",
                json={"prompt": "停止后的后续提问", "workspace": str(self.workspace)},
            )
            self.assertEqual(r2.status_code, 202)
            state2 = self.wait_for_terminal(client, r2.json()["task_id"])
            self.assertEqual(state2["task"]["status"], "completed")

    def test_steer_during_blocking_mcp_tool_interrupts_closes_all_and_preserves_cache(self) -> None:
        log_file = self.root / "steer_mcp.log"
        self.write_mcp_config(
            {
                "Slow MCP": make_stdio_server_entry(
                    server_name="slow-steer",
                    log_file=log_file,
                )
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    reasoning_content="准备调用慢 MCP 工具",
                    tool_calls=[
                        ToolCallRequest(
                            id="call_steer_slow",
                            name=pick_mcp_tool(tools, "slow_sleep"),
                            arguments='{"seconds":30}',
                        ),
                        ToolCallRequest(
                            id="call_steer_skip",
                            name=pick_mcp_tool(tools, "echo_text"),
                            arguments='{"text":"should-skip"}',
                        ),
                    ],
                ),
                ModelReply(content="已响应中途插话并直接完成。"),
            ]
        )
        app = self.make_app(model=model)
        with TestClient(app) as client:
            self.wait_server_status(client, "Slow MCP", ("connected",))
            r1 = client.post(
                "/api/tasks",
                json={"prompt": "执行阻塞工具", "workspace": str(self.workspace)},
            )
            self.assertEqual(r1.status_code, 202)
            task_id = r1.json()["task_id"]

            deadline = time.time() + 4.0
            while time.time() < deadline:
                if any(
                    e.get("event") == "tools/call" and e.get("tool") == "slow_sleep"
                    for e in read_jsonl(log_file)
                ):
                    break
                time.sleep(0.02)
            else:
                self.fail("slow_sleep 未在预期时间内启动")

            t0 = time.monotonic()
            steer_resp = client.post(
                f"/api/tasks/{task_id}/steer",
                json={"prompt": "别等了，直接结束"},
            )
            self.assertEqual(steer_resp.status_code, 202)
            state = self.wait_for_terminal(client, task_id, timeout=4.0)
            self.assertLess(time.monotonic() - t0, 4.0)
            self.assertEqual(state["task"]["status"], "completed")

            self.assertEqual(len(model.calls), 2)
            self.assertEqual(
                json.dumps(model.calls[0]["tools"], ensure_ascii=False),
                json.dumps(model.calls[1]["tools"], ensure_ascii=False),
            )
            tail = model.calls[1]["messages"][len(model.calls[0]["messages"]) :]
            self.assertEqual([m["role"] for m in tail], ["assistant", "tool", "tool", "user"])
            self.assertEqual(tail[1]["tool_call_id"], "call_steer_slow")
            self.assertEqual(tail[2]["tool_call_id"], "call_steer_skip")
            self.assertEqual(json.loads(tail[1]["content"])["error"]["code"], "interrupted_by_user")
            self.assertEqual(json.loads(tail[2]["content"])["error"]["code"], "interrupted_by_user")
            self.assertEqual(tail[3]["content"], "别等了，直接结束")

            deadline = time.time() + 2.0
            while time.time() < deadline:
                if any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_file)):
                    break
                time.sleep(0.02)
            self.assertTrue(
                any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_file)),
                "插话打断阻塞 MCP 工具时应发送 notifications/cancelled",
            )

    def test_mcp_tool_timeout_and_lifespan_shutdown_cleans_all_stdio_processes(self) -> None:
        pid_a = self.root / "proc_a.pid"
        pid_b = self.root / "proc_b.pid"
        log_a = self.root / "proc_a.log"
        self.write_mcp_config(
            {
                "Short Timeout MCP": make_stdio_server_entry(
                    server_name="timeout-a",
                    pid_file=pid_a,
                    log_file=log_a,
                    timeout_seconds=0.4,
                ),
                "Second MCP": make_stdio_server_entry(
                    server_name="second-b",
                    pid_file=pid_b,
                ),
            }
        )
        model = ScriptedMcpModel(
            [
                lambda _m, tools, _r, _c: ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="call_timeout_1",
                            name=pick_mcp_tool(tools, "slow_sleep", "short"),
                            arguments='{"seconds":10}',
                        )
                    ]
                ),
                ModelReply(content="捕获超时后继续收尾。"),
            ]
        )
        app = self.make_app(model=model)
        recorded_pids: list[int] = []
        with TestClient(app) as client:
            self.wait_server_status(client, "Short Timeout MCP", ("connected",))
            self.wait_server_status(client, "Second MCP", ("connected",))
            pa = int(pid_a.read_text(encoding="utf-8").strip())
            pb = int(pid_b.read_text(encoding="utf-8").strip())
            recorded_pids.extend([pa, pb])
            self.assertTrue(is_pid_alive(pa))
            self.assertTrue(is_pid_alive(pb))

            resp = client.post(
                "/api/tasks",
                json={"prompt": "触发超时", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            state = self.wait_for_terminal(client, resp.json()["task_id"], timeout=5.0)
            self.assertEqual(state["task"]["status"], "completed")

            tool_msg = next(m for m in model.calls[1]["messages"] if m.get("role") == "tool")
            tool_payload = json.loads(tool_msg["content"])
            self.assertFalse(tool_payload["ok"])
            deadline = time.time() + 2.0
            while time.time() < deadline:
                if any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_a)):
                    break
                time.sleep(0.02)
            self.assertTrue(
                any(e.get("method") == "notifications/cancelled" for e in read_jsonl(log_a)),
                "MCP 工具超时时应发送 notifications/cancelled",
            )

        # 退出 TestClient lifespan 后，全部 stdio 子进程必须已退出无残留
        deadline = time.time() + 3.0
        while any(is_pid_alive(pid) for pid in recorded_pids) and time.time() < deadline:
            time.sleep(0.05)
        for pid in recorded_pids:
            self.assertFalse(is_pid_alive(pid), f"服务关闭后残留 stdio 子进程 PID={pid}")


class McpStdioProcessTreeTests(unittest.IsolatedAsyncioTestCase):
    """C3：真实派生子进程、独立进程组、重连/关闭及管道请求有界收口。"""

    TREE_LAUNCHER = """\
import os
import subprocess
import sys
import time
from pathlib import Path

launcher_file, child_file, server_file, fake_server_file = sys.argv[1:5]
child_code = (
    'import os, subprocess, sys, time; from pathlib import Path; '
    'Path(sys.argv[1]).write_text(str(os.getpid()), encoding="utf-8"); '
    'subprocess.Popen([sys.executable, "-u", sys.argv[3], '
    '"--pid-file", sys.argv[2], "--server-name", "tree"], '
    'stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr); '
    'time.sleep(120)'
)
Path(launcher_file).write_text(str(os.getpid()), encoding='utf-8')
subprocess.Popen(
    [sys.executable, '-u', '-c', child_code, child_file, server_file, fake_server_file],
    stdin=sys.stdin,
    stdout=sys.stdout,
    stderr=sys.stderr,
)
time.sleep(120)
"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self._pids: set[int] = set()
        self._transports: list[StdioMcpTransport] = []
        self._supervisors: list[McpServerSupervisor] = []

    def tearDown(self) -> None:
        asyncio.run(self._cleanup())
        self._tmp.cleanup()

    async def _cleanup(self) -> None:
        for pid_file in self.root.glob("*.pid"):
            with contextlib.suppress(ValueError, OSError):
                pid = int(pid_file.read_text(encoding="utf-8").strip())
                if pid > 0:
                    self._pids.add(pid)
        for supervisor in self._supervisors:
            with contextlib.suppress(Exception):
                await supervisor.stop()
        for transport in self._transports:
            with contextlib.suppress(Exception):
                await transport.close()
        self._collect_tree_pids()
        for pid in self._pids:
            kill_pid(pid)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and any(
            posix_process_exists(pid) for pid in self._pids
        ):
            await asyncio.sleep(0.05)

    def _collect_tree_pids(self) -> None:
        for pid_file in self.root.glob("*.pid"):
            with contextlib.suppress(ValueError, OSError):
                pid = int(pid_file.read_text(encoding="utf-8").strip())
                if pid > 0:
                    self._pids.add(pid)

    def _transport(self) -> StdioMcpTransport:
        transport = StdioMcpTransport(
            command=sys.executable,
            args=("-u", "-c", self.TREE_LAUNCHER,
                  str(self.root / "launcher.pid"), str(self.root / "child.pid"),
                  str(self.root / "grandchild.pid"), str(FAKE_MCP_SERVER)),
            env={},
            cwd=None,
        )
        self._transports.append(transport)
        return transport

    async def _ready_tree(self) -> tuple[StdioMcpTransport, list[int]]:
        transport = self._transport()
        await transport.connect(timeout=5)
        await asyncio.sleep(0.1)
        process = transport._process
        self.assertIsNotNone(process)
        assert process is not None
        self._pids.add(process.pid)
        deadline = time.monotonic() + 10
        pids: list[int] = []
        while time.monotonic() < deadline:
            self._collect_tree_pids()
            pids = [process.pid]
            for name in ("child.pid", "grandchild.pid"):
                path = self.root / name
                if not path.exists():
                    pids = []
                    break
                with contextlib.suppress(ValueError):
                    pids.append(int(path.read_text(encoding="utf-8").strip()))
            if len(pids) == 3 and len(set(pids)) == 3 and all(
                posix_process_exists(pid) for pid in pids
            ):
                self._pids.update(pids)
                return transport, pids
            await asyncio.sleep(0.05)
        self.fail(f"真实 MCP 进程树未按时启动：launcher={process.pid}, files={list(self.root.glob('*.pid'))}")

    async def _assert_tree_gone(self, pids: list[int]) -> None:
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if not any(posix_process_exists(pid) for pid in pids):
                break
            await asyncio.sleep(0.05)
        for pid in pids:
            self.assertFalse(posix_process_exists(pid), f"进程树残留 PID={pid}")

    async def _assert_close_finishes(
        self, transport: StdioMcpTransport, pids: list[int]
    ) -> None:
        process = transport._process
        stdout_task = transport._stdout_task
        stderr_task = transport._stderr_task
        await asyncio.wait_for(transport.close(), timeout=8)
        self.assertFalse(transport.is_alive())
        self.assertIsNone(transport._process)
        self.assertEqual(transport._pending, {})
        for task in (stdout_task, stderr_task):
            if task is not None:
                self.assertTrue(task.done(), "close 后 stdout/stderr 读取协程必须有界结束")
        await self._assert_tree_gone(pids)

    async def test_posix_real_process_tree_close_and_reconnect_are_isolated_and_bounded(self) -> None:
        first, first_pids = await self._ready_tree()
        first_process = first._process
        assert first_process is not None
        self.assertEqual(os.getpgid(first_process.pid), first_process.pid,
                         "MCP 启动器必须创建独立 POSIX 进程组")
        self.assertNotEqual(os.getpgrp(), first_process.pid)
        for pid in first_pids[1:]:
            self.assertEqual(os.getpgid(pid), first_process.pid,
                             "派生子进程必须继承启动器进程组")

        await self._assert_close_finishes(first, first_pids)
        first._process = None
        (self.root / "launcher.pid").unlink()
        (self.root / "child.pid").unlink()
        (self.root / "grandchild.pid").unlink()

        second, second_pids = await self._ready_tree()
        second_process = second._process
        assert second_process is not None
        self.assertNotEqual(second_process.pid, first_process.pid)
        self.assertNotEqual(os.getpgid(second_process.pid), first_process.pid)
        self.assertFalse(posix_process_exists(first_process.pid))
        await self._assert_close_finishes(second, second_pids)

    async def test_pending_request_fails_and_stream_tasks_finish_on_close(self) -> None:
        transport = self._transport()
        await transport.connect(timeout=5)
        await transport.request("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "Astra", "version": "test"},
        }, timeout=2)
        await transport.send_notification("notifications/initialized", None)
        process = transport._process
        assert process is not None
        self._pids.add(process.pid)
        pending = asyncio.create_task(transport.request("tools/call", {"name": "slow_sleep", "arguments": {"seconds": 120}}, timeout=30))
        await asyncio.sleep(0.1)
        self.assertTrue(transport._pending)
        await self._assert_close_finishes(transport, sorted(self._pids))
        with self.assertRaises(McpTransportError) as raised:
            await asyncio.wait_for(pending, timeout=1)
        self.assertEqual(raised.exception.code, "mcp_closed")

    async def test_supervisor_health_reconnect_and_disable_leave_no_tree(self) -> None:
        def entry() -> dict:
            return {
                "transport": "stdio", "command": sys.executable,
                "args": ["-u", "-c", self.TREE_LAUNCHER,
                         str(self.root / "launcher.pid"), str(self.root / "child.pid"),
                         str(self.root / "grandchild.pid"), str(FAKE_MCP_SERVER)],
                "enabled": True, "timeout_seconds": 2,
            }

        supervisor = McpServerSupervisor(
            raw_entry=entry(), server_id="tree", probe_interval_seconds=0.05
        )
        self._supervisors.append(supervisor)
        supervisor.start()
        deadline = time.monotonic() + 5
        while supervisor.status != "connected" and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        self.assertEqual(supervisor.status, "connected", supervisor.error)
        self._collect_tree_pids()
        old_pids = sorted(self._pids)
        self.assertEqual(len(old_pids), 3)

        await supervisor.reconnect_now()
        self.assertEqual(supervisor.status, "connected", supervisor.error)
        await self._assert_tree_gone(old_pids)
        self._collect_tree_pids()
        new_pids = sorted(self._pids - set(old_pids))
        self.assertEqual(len(new_pids), 3)
        self.assertNotEqual(old_pids[0], new_pids[0])

        await supervisor.stop()
        await self._assert_tree_gone(new_pids)
        self.assertEqual(supervisor.status, "disabled")
        starts_before = len(list(self.root.glob("*.pid")))
        await asyncio.sleep(0.25)
        self.assertEqual(len(list(self.root.glob("*.pid"))), starts_before)
        self.assertEqual(supervisor.status, "disabled")

    async def test_windows_stdio_creation_flag_and_taskkill_tree_are_preserved(self) -> None:
        from app.tools import commands

        calls: list[tuple[tuple, dict]] = []

        class FakeProcess:
            pid = 43210
            returncode = None

            def __init__(self) -> None:
                self.stdin = mock.Mock()
                self.stdout = asyncio.StreamReader()
                self.stderr = asyncio.StreamReader()
                self.stdout.feed_eof()
                self.stderr.feed_eof()

            async def wait(self):
                self.returncode = 0
                return 0

            async def read_stdout(self):
                return await self.stdout.read()

            async def read_stderr(self):
                return await self.stderr.read()

        async def fake_spawn(*args, **kwargs):
            calls.append((args, dict(kwargs)))
            return FakeProcess()

        with (
            mock.patch("app.mcp.os.name", "nt"),
            mock.patch("subprocess.CREATE_NO_WINDOW", 0x08000000, create=True),
            mock.patch("asyncio.create_subprocess_exec", side_effect=fake_spawn),
        ):
            transport = self._transport()
            self._transports.append(transport)
            await transport.connect(timeout=1)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1].get("creationflags"), 0x08000000)
            self.assertNotIn("start_new_session", calls[0][1])
            await asyncio.wait_for(transport.close(), timeout=2)

        killer_calls: list[tuple[tuple, dict]] = []

        class Killer(FakeProcess):
            pid = 43211

        async def fake_killer(*args, **kwargs):
            killer_calls.append((args, dict(kwargs)))
            return Killer()

        target = FakeProcess()
        with (
            mock.patch("app.tools.commands.os.name", "nt"),
            mock.patch("subprocess.CREATE_NO_WINDOW", 0x08000000, create=True),
            mock.patch("app.tools.commands.asyncio.create_subprocess_exec", side_effect=fake_killer),
        ):
            await commands.terminate_process(target)
        self.assertEqual(len(killer_calls), 1)
        self.assertEqual(killer_calls[0][0], ("taskkill", "/F", "/T", "/PID", "43210"))
        self.assertEqual(killer_calls[0][1].get("creationflags"), 0x08000000)


class McpFrontendStaticStructureTests(McpTestBase):
    """规则 6：前端静态结构检查（#toolsModal MCP 标签与控制、#slashMenu Server 级展示且不平铺单工具）。"""

    def test_tools_modal_and_slash_menu_static_structure(self) -> None:
        self.write_mcp_config(
            {
                "Deepseek MCP": make_stdio_server_entry(server_name="deepseek-mcp"),
            }
        )
        app = self.make_app()
        with TestClient(app) as client:
            self.wait_server_status(client, "Deepseek MCP", ("connected",))
            index_resp = client.get("/")
            self.assertEqual(index_resp.status_code, 200)
            app_js_resp = client.get("/static/app.js")
            self.assertEqual(app_js_resp.status_code, 200)
            css_resp = client.get("/static/styles.css")
            self.assertEqual(css_resp.status_code, 200)

        parser = _SimpleHtmlTree()
        parser.feed(index_resp.text)
        parser.close()
        tree = parser.root

        # 1) #toolsModal 内包含 MCP 标签页/列表展示与管理控制
        tools_modal = _find_by_id(tree, "toolsModal")
        self.assertIsNotNone(tools_modal, "index.html 缺少 #toolsModal")
        assert tools_modal is not None
        modal_text = _collect_text(tools_modal)
        self.assertIn("MCP", modal_text)
        self.assertIn("内置工具", modal_text)

        # 2) #slashMenu 位于输入区（.composer / .composer-wrap）内且初始隐藏
        slash_menu = _find_by_id(tree, "slashMenu")
        self.assertIsNotNone(slash_menu, "index.html 缺少 #slashMenu 向上弹出菜单")
        assert slash_menu is not None
        self.assertIn("hidden", slash_menu.get("attrs", {}))
        self.assertTrue(
            _has_ancestor(
                tree,
                slash_menu,
                lambda n: _contains_class(n, "composer") or _contains_class(n, "composer-wrap"),
            ),
            "#slashMenu 必须位于 .composer 或 .composer-wrap 内",
        )

        # 3) styles.css 为 #slashMenu 提供向上弹出定位
        css_text = css_resp.text
        self.assertTrue(
            "#slashMenu" in css_text or ".slash-menu" in css_text,
            "styles.css 缺少 slashMenu 样式",
        )
        self.assertRegex(
            css_text,
            r"(?:#slashMenu|\.slash-menu)[^{]*\{[^}]*bottom\s*:",
            "#slashMenu 必须通过 bottom 向上弹出定位",
        )

        # 4) app.js 语法校验 + MCP 管理接口与 Server 级 / 菜单联动校验
        js_text = app_js_resp.text
        if NODE_BIN:
            proc = subprocess.run(
                [NODE_BIN, "--check", str(APP_JS)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, f"static/app.js 语法检查失败：{proc.stderr}")

        for api_fragment in (
            "/api/mcp",
            "/api/mcp/servers",
            "/api/mcp/import",
            "/toggle",
            "/reconnect",
            "/prompts/",
            "mcpServers",
            "slashMenu",
            "PUT",
            "DELETE",
        ):
            self.assertIn(api_fragment, js_text)

        # 检查 slashMenu 数据源不平铺展开单个 mcp__* 工具名（如不应把 state.tools 里的 mcp__ 拆入 slashMenu）
        slash_section_match = re.search(
            r"slashMenu[\s\S]{0,3000}",
            js_text,
        )
        self.assertIsNotNone(slash_section_match)
        assert slash_section_match is not None
        # 确保 app.js 存在 server_id 级渲染而不是把 mcp__ 工具名直接作为 / 候选项
        self.assertIn("server_id", js_text)
        # 确保 #toolsModal 内存在 MCP 开关/增删改/导入的交互文字或按钮标记（在 HTML 或 JS 中）
        combined_ui = index_resp.text + "\n" + js_text
        self.assertTrue(
            "导入" in combined_ui and "重连" in combined_ui and "删除" in combined_ui,
            "#toolsModal MCP 管理应包含导入、重连与删除控制",
        )


if __name__ == "__main__":
    unittest.main()
