"""MCP 客户端协议栈、全局配置存储、密钥脱敏与后台保活自愈监管。"""

from __future__ import annotations

import asyncio
from collections import deque
import contextlib
import copy
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import re
import shutil
import time
from typing import TYPE_CHECKING, Any, Callable, Iterable, Mapping
from urllib.parse import urljoin, urlparse
from uuid import uuid4

import httpx

from app import __version__
from app.config import user_mcp_config_file
from app.events import utc_now_iso
from app.sessions import atomic_write_text
from app.tools.base import ToolError
from app.tools.commands import _windows_no_window_kwargs, terminate_process
from app.tools.registry import ToolRegistry, clone_with_specs

if TYPE_CHECKING:
    from app.attachments import AttachmentStore
    from app.tools.registry import ToolSpec


logger = logging.getLogger("astra.mcp")

MCP_PROTOCOL_VERSION = "2025-03-26"
DEFAULT_MCP_TIMEOUT_SECONDS = 60.0
DEFAULT_MCP_PROBE_INTERVAL_SECONDS = 20.0
MAX_STDIO_LINE_BYTES = 32 * 1024 * 1024
NORMAL_RECONNECT_BACKOFF_SECONDS = (2.0, 5.0, 10.0, 30.0)
MASKED_SECRET = "••••••••"

_ENV_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_AUTH_HEADER_RE = re.compile(
    r"(?i)(authorization\s*[:=]\s*(?:bearer|basic)?\s*)([^\s,;'\"}]+)"
)
_BEARER_TOKEN_RE = re.compile(r"(?i)\b(bearer|basic)\s+([A-Za-z0-9._~+/=-]{4,})")
_URL_USERINFO_RE = re.compile(r"(https?://)([^/@\s:]+):([^/@\s]+)@")
_URL_SECRET_QUERY_RE = re.compile(
    r"(?i)([?&](?:token|key|secret|api_key|apikey|password|auth)=)([^&\s]+)"
)
_TRIVIAL_NON_SECRETS = frozenset(
    {"true", "false", "none", "null", "http", "https", "json", "utf-8"}
)


class McpError(Exception):
    """MCP 客户端基础异常（可读且已脱敏）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class McpTimeoutError(McpError):
    """MCP 请求超时。"""


class McpTransportError(McpError):
    """MCP 传输层断开或通信失败。"""


class McpRpcError(McpError):
    """MCP JSON-RPC 服务端错误响应。"""

    def __init__(self, rpc_code: int, message: str) -> None:
        super().__init__("mcp_rpc_error", message)
        self.rpc_code = rpc_code


class McpHttpStatusError(McpTransportError):
    """HTTP/SSE 传输收到非 2xx 状态码。"""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__("mcp_http_error", message)
        self.status_code = status_code


def expand_env_placeholders(
    value: str,
    env_map: Mapping[str, str] | None = None,
) -> str:
    """在运行时展开 ${ENV_VAR} 占位符，绝不回写磁盘配置。"""
    source = os.environ if env_map is None else env_map

    def _replace(match: re.Match[str]) -> str:
        return source.get(match.group(1), "")

    return _ENV_PLACEHOLDER_RE.sub(_replace, value)


def is_masked_secret(value: str | None) -> bool:
    """判断前端传回的值是否为脱敏掩码占位符。"""
    if not value or not isinstance(value, str):
        return False
    cleaned = value.strip()
    if not cleaned:
        return False
    if cleaned == MASKED_SECRET:
        return True
    if cleaned in ("***", "******", "********"):
        return True
    return len(cleaned) >= 4 and set(cleaned) <= {"•", "*"}


def mask_secret_dict(values: Mapping[str, str] | None) -> dict[str, str]:
    """对 env 或 headers 字典中的敏感值做统一掩码脱敏。"""
    if not isinstance(values, Mapping):
        return {}
    masked: dict[str, str] = {}
    for key, val in values.items():
        k = str(key).strip()
        if not k:
            continue
        masked[k] = MASKED_SECRET if str(val or "") else ""
    return masked


def unmask_secret_dict(
    incoming: Mapping[str, str] | None,
    existing: Mapping[str, str] | None,
) -> dict[str, str]:
    """编辑保存配置时，遇到未改动的掩码值则保留磁盘中的原值（含 ${ENV_VAR}）。"""
    if not isinstance(incoming, Mapping):
        return {}
    old = existing if isinstance(existing, Mapping) else {}
    merged: dict[str, str] = {}
    for key, val in incoming.items():
        k = str(key).strip()
        if not k or val is None:
            continue
        sval = str(val)
        if is_masked_secret(sval) and k in old:
            merged[k] = str(old[k])
        else:
            merged[k] = sval
    return merged


def collect_entry_secrets(raw: Mapping[str, Any] | None) -> set[str]:
    """提取单条 MCP Server 配置的明文与运行时展开后的敏感值，用于报错与日志脱敏。"""
    secrets: set[str] = set()
    if not isinstance(raw, Mapping):
        return secrets

    def _add(candidate: str) -> None:
        cleaned = (candidate or "").strip()
        if len(cleaned) < 4 or cleaned.lower() in _TRIVIAL_NON_SECRETS:
            return
        secrets.add(cleaned)
        lowered = cleaned.lower()
        for prefix in ("bearer ", "basic ", "token "):
            if lowered.startswith(prefix):
                tail = cleaned[len(prefix) :].strip()
                if len(tail) >= 4 and tail.lower() not in _TRIVIAL_NON_SECRETS:
                    secrets.add(tail)

    for section in ("env", "headers"):
        mapping = raw.get(section)
        if not isinstance(mapping, Mapping):
            continue
        for val in mapping.values():
            if val is None:
                continue
            raw_str = str(val)
            _add(raw_str)
            expanded = expand_env_placeholders(raw_str)
            _add(expanded)

    url = raw.get("url")
    if isinstance(url, str) and url.strip():
        expanded_url = expand_env_placeholders(url.strip())
        try:
            parsed = urlparse(expanded_url)
        except ValueError:
            parsed = None
        if parsed and parsed.password:
            _add(parsed.password)
    return secrets


def sanitize_mcp_text(text: str, secrets: Iterable[str] = ()) -> str:
    """将报错文本或日志中的敏感密钥、Token、请求头与 URL 凭据替换为 [REDACTED]。"""
    result = str(text or "")
    if not result:
        return ""
    ordered = sorted(
        {str(s) for s in secrets if s and len(str(s)) >= 4},
        key=len,
        reverse=True,
    )
    for secret in ordered:
        if secret in result:
            result = result.replace(secret, "[REDACTED]")
    result = _AUTH_HEADER_RE.sub(r"\1[REDACTED]", result)
    result = _BEARER_TOKEN_RE.sub(r"\1 [REDACTED]", result)
    result = _URL_USERINFO_RE.sub(r"\1\2:[REDACTED]@", result)
    result = _URL_SECRET_QUERY_RE.sub(r"\1[REDACTED]", result)
    return result


def _sanitize_obj(value: Any, secrets: Iterable[str]) -> Any:
    if isinstance(value, str):
        return sanitize_mcp_text(value, secrets)
    if isinstance(value, dict):
        return {str(k): _sanitize_obj(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_obj(item, secrets) for item in value]
    return value


def sanitize_url_for_display(raw_url: str | None) -> str:
    if not raw_url:
        return ""
    cleaned = _URL_USERINFO_RE.sub(r"\1\2:[REDACTED]@", str(raw_url).strip())
    return _URL_SECRET_QUERY_RE.sub(r"\1[REDACTED]", cleaned)


def _is_loopback_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").strip().lower()
    except ValueError:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def normalize_transport(
    raw_transport: str | None,
    *,
    command: str | None = None,
    url: str | None = None,
) -> str:
    text = (raw_transport or "").strip().lower().replace("-", "_")
    if text in ("streamable_http", "streamablehttp", "http"):
        return "streamable_http"
    if text in ("sse", "http+sse", "legacy_sse", "http_sse"):
        return "sse"
    if text == "stdio":
        return "stdio"
    if text in ("", "auto"):
        if url and not command:
            return "auto"
        return "stdio"
    raise ValueError(f"不支持的 MCP 传输协议：{raw_transport}")


@dataclass(frozen=True)
class McpServerConfig:
    """规范化后的单条 MCP Server 配置。"""

    server_id: str
    transport: str
    command: str | None = None
    args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    disabled_tools: tuple[str, ...] = ()
    timeout_seconds: float = DEFAULT_MCP_TIMEOUT_SECONDS


def _strip_outer_quotes(value: str | None) -> str | None:
    """去除首尾空白与成对引号（兼容 Windows 复制文件地址自带的双引号）。"""
    if value is None:
        return None
    cleaned = str(value).strip()
    while (
        len(cleaned) >= 2
        and cleaned[0] == cleaned[-1]
        and cleaned[0] in ('"', "'")
    ):
        cleaned = cleaned[1:-1].strip()
    return cleaned or None


def parse_server_entry(server_id: str, raw: Mapping[str, Any]) -> McpServerConfig:
    sid = str(server_id or "").strip()
    if not sid:
        raise ValueError("MCP server_id 不能为空。")
    if not isinstance(raw, Mapping):
        raise ValueError(f"MCP Server '{sid}' 配置必须是对象。")

    raw_transport = raw.get("transport") or raw.get("type")
    command = _strip_outer_quotes(raw.get("command"))
    url = _strip_outer_quotes(raw.get("url"))
    transport = normalize_transport(
        str(raw_transport) if raw_transport is not None else None,
        command=command,
        url=url,
    )

    if raw.get("enabled") is not None:
        enabled = bool(raw.get("enabled"))
    elif raw.get("disabled") is not None:
        enabled = not bool(raw.get("disabled"))
    else:
        enabled = True

    raw_args = raw.get("args") or []
    if not isinstance(raw_args, list):
        raise ValueError(f"MCP Server '{sid}' 的 args 必须是列表。")
    args = tuple(str(item) for item in raw_args if item is not None)

    raw_env = raw.get("env") or {}
    if not isinstance(raw_env, Mapping):
        raise ValueError(f"MCP Server '{sid}' 的 env 必须是对象。")
    env = {
        str(k).strip(): str(v)
        for k, v in raw_env.items()
        if str(k).strip() and v is not None
    }

    raw_headers = raw.get("headers") or {}
    if not isinstance(raw_headers, Mapping):
        raise ValueError(f"MCP Server '{sid}' 的 headers 必须是对象。")
    headers = {
        str(k).strip(): str(v)
        for k, v in raw_headers.items()
        if str(k).strip() and v is not None
    }

    cwd = _strip_outer_quotes(raw.get("cwd"))

    raw_disabled = raw.get("disabled_tools") or []
    if not isinstance(raw_disabled, list):
        raise ValueError(f"MCP Server '{sid}' 的 disabled_tools 必须是列表。")
    disabled_tools: list[str] = []
    for item in raw_disabled:
        name = str(item or "").strip()
        if name and name not in disabled_tools:
            disabled_tools.append(name)

    raw_timeout = raw.get("timeout_seconds")
    if raw_timeout is None:
        timeout_seconds = DEFAULT_MCP_TIMEOUT_SECONDS
    else:
        try:
            timeout_seconds = float(raw_timeout)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"MCP Server '{sid}' 的 timeout_seconds 必须是数字。"
            ) from exc
        if timeout_seconds <= 0 or timeout_seconds > 600:
            raise ValueError(
                f"MCP Server '{sid}' 的 timeout_seconds 必须在 (0, 600] 范围内。"
            )

    if transport == "stdio":
        if not command:
            raise ValueError(f"MCP Server '{sid}'（stdio）必须提供 command。")
    else:
        if not url:
            raise ValueError(f"MCP Server '{sid}'（{transport}）必须提供 url。")
        expanded_url = expand_env_placeholders(url)
        parsed = urlparse(expanded_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"MCP Server '{sid}' 的 url 无效。")

    return McpServerConfig(
        server_id=sid,
        transport=transport,
        command=command,
        args=args,
        env=env,
        cwd=cwd,
        url=url,
        headers=headers,
        enabled=enabled,
        disabled_tools=tuple(disabled_tools),
        timeout_seconds=timeout_seconds,
    )


def serialize_server_entry(config: McpServerConfig) -> dict[str, Any]:
    """将配置序列化为磁盘 mcp.json 条目（保留原明文密钥或 ${ENV_VAR} 占位符）。"""
    entry: dict[str, Any] = {}
    if config.transport != "auto":
        entry["transport"] = config.transport
    if config.transport == "stdio":
        entry["command"] = config.command or ""
        if config.args:
            entry["args"] = list(config.args)
        if config.cwd:
            entry["cwd"] = config.cwd
        if config.env:
            entry["env"] = dict(config.env)
    else:
        entry["url"] = config.url or ""
        if config.headers:
            entry["headers"] = dict(config.headers)
        if config.env:
            entry["env"] = dict(config.env)
    entry["enabled"] = bool(config.enabled)
    if config.disabled_tools:
        entry["disabled_tools"] = list(config.disabled_tools)
    if config.timeout_seconds != DEFAULT_MCP_TIMEOUT_SECONDS:
        entry["timeout_seconds"] = config.timeout_seconds
    return entry


class McpConfigStore:
    """仅读写全局 ~/.astra/mcp.json（支持 ASTRA_HOME 隔离），绝不扫描项目目录。"""

    def __init__(self, config_file: Path | None = None) -> None:
        self._explicit_config_file = (
            Path(config_file).resolve() if config_file is not None else None
        )

    @property
    def config_file(self) -> Path:
        return self._explicit_config_file or user_mcp_config_file()

    def load(self) -> dict[str, dict[str, Any]]:
        target = self.config_file
        if not target.is_file():
            return {}
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("无法解析全局 MCP 配置文件：%s", target.name)
            return {}
        if not isinstance(payload, dict):
            return {}
        raw_servers = payload.get("mcpServers")
        if not isinstance(raw_servers, dict):
            return {}
        result: dict[str, dict[str, Any]] = {}
        for key, value in raw_servers.items():
            sid = str(key or "").strip()
            if sid and isinstance(value, dict):
                result[sid] = copy.deepcopy(value)
        return result

    def save(self, mcp_servers: Mapping[str, Mapping[str, Any]]) -> None:
        target = self.config_file
        payload = {
            "mcpServers": {
                str(k): copy.deepcopy(dict(v)) for k, v in mcp_servers.items()
            }
        }
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        atomic_write_text(target, serialized)


class _SseEventParser:
    """增量解析 SSE 帧。"""

    def __init__(self) -> None:
        self._event_name = "message"
        self._data_lines: list[str] = []

    def feed_line(self, raw_line: str) -> tuple[str, str] | None:
        line = raw_line.rstrip("\r\n")
        if line == "":
            return self.flush()
        if line.startswith(":"):
            return None
        if line.startswith("event:"):
            self._event_name = line[6:].strip() or "message"
            return None
        if line.startswith("data:"):
            data_part = line[5:]
            if data_part.startswith(" "):
                data_part = data_part[1:]
            self._data_lines.append(data_part)
            return None
        return None

    def flush(self) -> tuple[str, str] | None:
        if not self._data_lines:
            self._event_name = "message"
            return None
        event_name = self._event_name
        data = "\n".join(self._data_lines)
        self._event_name = "message"
        self._data_lines.clear()
        return event_name, data


class _BaseMcpTransport:
    transport_name: str = "base"

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._secrets = tuple(secrets)
        self._next_id = 0

    def _alloc_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _sanitize(self, text: str) -> str:
        return sanitize_mcp_text(text, self._secrets)

    def is_alive(self) -> bool:
        return False

    async def connect(self, timeout: float) -> None:
        raise NotImplementedError

    async def request(
        self,
        method: str,
        params: dict[str, Any] | None,
        timeout: float,
    ) -> dict[str, Any]:
        raise NotImplementedError

    async def send_notification(
        self,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        raise NotImplementedError

    async def send_cancelled(self, request_id: Any, reason: str) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(
                self.send_notification(
                    "notifications/cancelled",
                    {"requestId": request_id, "reason": reason},
                ),
                timeout=0.4,
            )

    async def close(self) -> None:
        raise NotImplementedError


class StdioMcpTransport(_BaseMcpTransport):
    """基于 asyncio 子进程的 stdio JSON-RPC 2.0 传输（Windows 强制 CREATE_NO_WINDOW）。"""

    transport_name = "stdio"

    def __init__(
        self,
        *,
        command: str,
        args: tuple[str, ...],
        env: dict[str, str],
        cwd: str | None,
        secrets: Iterable[str] = (),
    ) -> None:
        super().__init__(secrets=secrets)
        self.command = command
        self.args = args
        self.env = env
        self.cwd = cwd
        self._process: asyncio.subprocess.Process | None = None
        self._stdout_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._write_lock = asyncio.Lock()
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._stderr_tail: deque[str] = deque(maxlen=60)
        self._eof = False

    def is_alive(self) -> bool:
        return (
            self._process is not None
            and self._process.returncode is None
            and not self._eof
        )

    def _stderr_summary(self) -> str:
        if not self._stderr_tail:
            return ""
        joined = " | ".join(line for line in list(self._stderr_tail)[-5:] if line)
        return self._sanitize(joined[:300])

    async def connect(self, timeout: float) -> None:
        del timeout
        resolved_cmd = _strip_outer_quotes(expand_env_placeholders(self.command)) or ""
        resolved_args = [expand_env_placeholders(arg) for arg in self.args]
        resolved_cwd = (
            _strip_outer_quotes(expand_env_placeholders(self.cwd))
            if self.cwd
            else None
        )
        if resolved_cwd:
            if os.path.isfile(resolved_cwd):
                raise McpTransportError(
                    "mcp_cwd_invalid",
                    f"工作目录必须是文件夹而非文件（脚本路径请填到 args 参数列表）：{resolved_cwd}",
                )
            if not os.path.isdir(resolved_cwd):
                raise McpTransportError(
                    "mcp_cwd_invalid", f"工作目录不存在：{resolved_cwd}"
                )

        proc_env = os.environ.copy()
        for k, v in self.env.items():
            proc_env[k] = expand_env_placeholders(v)

        exec_args: list[str]
        if os.name == "nt":
            which_path = shutil.which(resolved_cmd, path=proc_env.get("PATH"))
            if which_path and which_path.lower().endswith((".cmd", ".bat")):
                exec_args = ["cmd.exe", "/d", "/s", "/c", which_path, *resolved_args]
            else:
                exec_args = [resolved_cmd, *resolved_args]
        else:
            exec_args = [resolved_cmd, *resolved_args]

        try:
            self._process = await asyncio.create_subprocess_exec(
                *exec_args,
                cwd=resolved_cwd,
                env=proc_env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **_windows_no_window_kwargs(),
                **({"start_new_session": True} if os.name != "nt" else {}),
            )
        except OSError as exc:
            detail = self._sanitize(exc.strerror or str(exc) or type(exc).__name__)
            raise McpTransportError(
                "mcp_spawn_failed", f"启动 stdio MCP 子进程失败：{detail}"
            ) from exc

        self._eof = False
        self._stdout_task = asyncio.create_task(
            self._read_stdout_loop(), name="mcp-stdio-stdout"
        )
        self._stderr_task = asyncio.create_task(
            self._read_stderr_loop(), name="mcp-stdio-stderr"
        )

    async def _read_stdout_loop(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        reader = self._process.stdout
        buffer = bytearray()
        try:
            while True:
                chunk = await reader.read(65536)
                if not chunk:
                    break
                buffer.extend(chunk)
                while True:
                    nl_idx = buffer.find(b"\n")
                    if nl_idx < 0:
                        if len(buffer) > MAX_STDIO_LINE_BYTES:
                            raise McpTransportError(
                                "mcp_frame_too_large",
                                "MCP stdio 单行输出超过 32 MB 安全上限，已断开该服务。",
                            )
                        break
                    if nl_idx > MAX_STDIO_LINE_BYTES:
                        raise McpTransportError(
                            "mcp_frame_too_large",
                            "MCP stdio 单行输出超过 32 MB 安全上限，已断开该服务。",
                        )
                    raw_line = bytes(buffer[:nl_idx])
                    del buffer[: nl_idx + 1]
                    self._handle_stdout_line(raw_line)
            if buffer:
                self._handle_stdout_line(bytes(buffer))
        except asyncio.CancelledError:
            raise
        except McpTransportError as exc:
            self._fail_all_pending(exc)
        except Exception as exc:  # noqa: BLE001
            self._fail_all_pending(
                McpTransportError(
                    "mcp_stdio_read_error",
                    self._sanitize(f"读取 stdio 输出失败：{type(exc).__name__}"),
                )
            )
        finally:
            self._eof = True
            err_tail = self._stderr_summary()
            suffix = f"（{err_tail}）" if err_tail else ""
            self._fail_all_pending(
                McpTransportError("mcp_stdio_eof", f"MCP stdio 进程已断开{suffix}")
            )

    def _handle_stdout_line(self, raw_line: bytes) -> None:
        text = raw_line.decode("utf-8", errors="replace").strip()
        if not text:
            return
        try:
            msg = json.loads(text)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        req_id = msg.get("id")
        if req_id is None:
            return
        fut = self._pending.pop(str(req_id), None)
        if fut is None or fut.done():
            return
        if "error" in msg and msg["error"] is not None:
            err_obj = msg["error"] if isinstance(msg["error"], dict) else {}
            code = int(err_obj.get("code") or -32000)
            message = self._sanitize(str(err_obj.get("message") or "MCP RPC 错误"))
            fut.set_exception(McpRpcError(code, message))
            return
        result = msg.get("result")
        fut.set_result(result if isinstance(result, dict) else {"value": result})

    async def _read_stderr_loop(self) -> None:
        assert self._process is not None and self._process.stderr is not None
        reader = self._process.stderr
        try:
            while True:
                chunk = await reader.read(8192)
                if not chunk:
                    break
                for line in chunk.decode("utf-8", errors="replace").splitlines():
                    cleaned = self._sanitize(line.strip())
                    if cleaned:
                        self._stderr_tail.append(cleaned)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass

    def _fail_all_pending(self, exc: Exception) -> None:
        for key in list(self._pending):
            fut = self._pending.pop(key, None)
            if fut is not None and not fut.done():
                fut.set_exception(exc)

    async def _write_json(self, payload: dict[str, Any]) -> None:
        if not self.is_alive() or self._process is None or self._process.stdin is None:
            raise McpTransportError("mcp_not_connected", "MCP stdio 进程未运行。")
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        async with self._write_lock:
            if not self.is_alive() or self._process.stdin.is_closing():
                raise McpTransportError("mcp_not_connected", "MCP stdio 管道已关闭。")
            try:
                self._process.stdin.write(raw)
                await self._process.stdin.drain()
            except (OSError, BrokenPipeError, ConnectionResetError) as exc:
                raise McpTransportError(
                    "mcp_write_failed",
                    self._sanitize(f"写入 stdio 管道失败：{type(exc).__name__}"),
                ) from exc

    async def request(
        self,
        method: str,
        params: dict[str, Any] | None,
        timeout: float,
    ) -> dict[str, Any]:
        req_id = self._alloc_id()
        key = str(req_id)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[key] = fut

        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params

        try:
            # 写入（含背压 drain）与等待响应共用同一个总超时，避免服务端不读 stdin 时永久挂起。
            async with asyncio.timeout(timeout):
                await self._write_json(payload)
                return await fut
        except TimeoutError as exc:
            self._pending.pop(key, None)
            await self.send_cancelled(req_id, "timeout")
            raise McpTimeoutError(
                "mcp_timeout", f"MCP 请求超时（>{timeout:g}s）：{method}"
            ) from exc
        except asyncio.CancelledError:
            self._pending.pop(key, None)
            await self.send_cancelled(req_id, "cancelled")
            raise
        except Exception:
            self._pending.pop(key, None)
            raise

    async def send_notification(
        self,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        await self._write_json(payload)

    async def close(self) -> None:
        self._eof = True
        self._fail_all_pending(McpTransportError("mcp_closed", "MCP 连接已关闭"))
        proc = self._process
        self._process = None
        if proc is not None:
            if proc.stdin is not None:
                with contextlib.suppress(Exception):
                    proc.stdin.close()
            if proc.returncode is None:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(proc.wait(), timeout=0.25)
            await terminate_process(proc)
        tasks = [
            task
            for task in (self._stdout_task, self._stderr_task)
            if task is not None
        ]
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._stdout_task = None
        self._stderr_task = None


class StreamableHttpTransport(_BaseMcpTransport):
    """MCP Streamable HTTP 传输（支持 JSON 与 SSE 响应、Mcp-Session-Id、关闭 DELETE）。"""

    transport_name = "streamable_http"

    def __init__(
        self,
        *,
        url: str,
        headers: dict[str, str],
        secrets: Iterable[str] = (),
    ) -> None:
        super().__init__(secrets=secrets)
        self.raw_url = url
        self.url = expand_env_placeholders(url).strip()
        self.raw_headers = headers
        self._client: httpx.AsyncClient | None = None
        self.session_id: str | None = None
        self._closed = False

    def _build_headers(self) -> dict[str, str]:
        resolved: dict[str, str] = {}
        for k, v in self.raw_headers.items():
            resolved[k] = expand_env_placeholders(v)
        resolved["Accept"] = "application/json, text/event-stream"
        resolved["Content-Type"] = "application/json"
        if self.session_id:
            resolved["Mcp-Session-Id"] = self.session_id
        return resolved

    def is_alive(self) -> bool:
        return self._client is not None and not self._closed

    async def connect(self, timeout: float) -> None:
        del timeout
        self._closed = False
        self.session_id = None
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=None, write=10.0, pool=10.0),
            trust_env=not _is_loopback_url(self.url),
            follow_redirects=True,
        )

    async def _post_rpc(
        self,
        payload: dict[str, Any],
        *,
        expect_response: bool,
        req_id: Any = None,
    ) -> dict[str, Any]:
        if self._client is None or self._closed:
            raise McpTransportError("mcp_not_connected", "Streamable HTTP 未连接。")
        headers = self._build_headers()
        try:
            async with self._client.stream(
                "POST", self.url, json=payload, headers=headers
            ) as resp:
                sid = resp.headers.get("mcp-session-id")
                if sid:
                    self.session_id = sid.strip()

                if resp.status_code >= 400:
                    raw_err = await resp.aread()
                    err_text = raw_err[:1024].decode("utf-8", errors="replace").strip()
                    clean_err = self._sanitize(err_text) or f"HTTP {resp.status_code}"
                    raise McpHttpStatusError(
                        resp.status_code,
                        f"HTTP {resp.status_code}：{clean_err}",
                    )

                if resp.status_code in (202, 204) and not expect_response:
                    return {}

                content_type = (resp.headers.get("content-type") or "").lower()
                if "text/event-stream" in content_type:
                    parser = _SseEventParser()
                    async for line in resp.aiter_lines():
                        parsed_evt = parser.feed_line(line)
                        if parsed_evt is None:
                            continue
                        resp_data = self._handle_sse_frame(parsed_evt[1], req_id)
                        if resp_data is not None:
                            return resp_data
                    rem = parser.flush()
                    if rem is not None:
                        resp_data = self._handle_sse_frame(rem[1], req_id)
                        if resp_data is not None:
                            return resp_data
                    if not expect_response:
                        return {}
                    raise McpTransportError(
                        "mcp_empty_sse", "Streamable HTTP SSE 未返回响应消息。"
                    )

                raw_body = await resp.aread()
                if not raw_body.strip():
                    if not expect_response:
                        return {}
                    raise McpTransportError("mcp_empty_body", "MCP HTTP 返回空响应。")
                try:
                    msg = json.loads(raw_body.decode("utf-8", errors="replace"))
                except ValueError as exc:
                    raise McpHttpStatusError(
                        resp.status_code,
                        self._sanitize(f"MCP HTTP 返回非 JSON 响应：{exc}"),
                    ) from exc
                if not expect_response:
                    return {}
                return self._unwrap_rpc_msg(msg)
        except McpError:
            raise
        except httpx.HTTPError as exc:
            raise McpTransportError(
                "mcp_http_network",
                self._sanitize(f"HTTP 连接异常：{exc or type(exc).__name__}"),
            ) from exc

    def _handle_sse_frame(self, data: str, req_id: Any) -> dict[str, Any] | None:
        text = data.strip()
        if not text:
            return None
        try:
            msg = json.loads(text)
        except ValueError:
            return None
        if not isinstance(msg, dict):
            return None
        msg_id = msg.get("id")
        if msg_id is None:
            return None
        if req_id is not None and str(msg_id) != str(req_id):
            return None
        return self._unwrap_rpc_msg(msg)

    def _unwrap_rpc_msg(self, msg: Any) -> dict[str, Any]:
        if isinstance(msg, list) and msg:
            msg = msg[0]
        if not isinstance(msg, dict):
            raise McpTransportError("mcp_invalid_rpc", "MCP 响应格式无效。")
        if "error" in msg and msg["error"] is not None:
            err_obj = msg["error"] if isinstance(msg["error"], dict) else {}
            code = int(err_obj.get("code") or -32000)
            message = self._sanitize(str(err_obj.get("message") or "MCP RPC 错误"))
            raise McpRpcError(code, message)
        result = msg.get("result")
        return result if isinstance(result, dict) else {"value": result}

    async def request(
        self,
        method: str,
        params: dict[str, Any] | None,
        timeout: float,
    ) -> dict[str, Any]:
        req_id = self._alloc_id()
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        try:
            return await asyncio.wait_for(
                self._post_rpc(payload, expect_response=True, req_id=req_id),
                timeout=timeout,
            )
        except asyncio.TimeoutError as exc:
            await self.send_cancelled(req_id, "timeout")
            raise McpTimeoutError(
                "mcp_timeout", f"MCP 请求超时（>{timeout:g}s）：{method}"
            ) from exc
        except asyncio.CancelledError:
            await self.send_cancelled(req_id, "cancelled")
            raise

    async def send_notification(
        self,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        await asyncio.wait_for(
            self._post_rpc(payload, expect_response=False),
            timeout=5.0,
        )

    async def close(self) -> None:
        self._closed = True
        client = self._client
        sid = self.session_id
        self._client = None
        if client is not None:
            if sid:
                headers = {
                    k: expand_env_placeholders(v) for k, v in self.raw_headers.items()
                }
                headers["Mcp-Session-Id"] = sid
                with contextlib.suppress(Exception):
                    await client.delete(self.url, headers=headers, timeout=2.0)
            with contextlib.suppress(Exception):
                await client.aclose()


class LegacySseTransport(_BaseMcpTransport):
    """Legacy MCP HTTP+SSE 传输（GET 接收 endpoint 与响应流，POST 发送 JSON-RPC）。"""

    transport_name = "sse"

    def __init__(
        self,
        *,
        url: str,
        headers: dict[str, str],
        secrets: Iterable[str] = (),
    ) -> None:
        super().__init__(secrets=secrets)
        self.raw_url = url
        self.url = expand_env_placeholders(url).strip()
        self.raw_headers = headers
        self._client: httpx.AsyncClient | None = None
        self._sse_task: asyncio.Task[None] | None = None
        self._endpoint_event = asyncio.Event()
        self._post_url: str | None = None
        self._connect_error: Exception | None = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._closed = False

    def _custom_headers(self) -> dict[str, str]:
        return {k: expand_env_placeholders(v) for k, v in self.raw_headers.items()}

    def is_alive(self) -> bool:
        return (
            not self._closed
            and self._client is not None
            and self._post_url is not None
            and self._sse_task is not None
            and not self._sse_task.done()
        )

    async def connect(self, timeout: float) -> None:
        self._closed = False
        self._endpoint_event.clear()
        self._post_url = None
        self._connect_error = None
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=None, write=10.0, pool=10.0),
            trust_env=not _is_loopback_url(self.url),
            follow_redirects=True,
        )
        self._sse_task = asyncio.create_task(self._sse_loop(), name="mcp-legacy-sse")
        try:
            await asyncio.wait_for(self._endpoint_event.wait(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            await self.close()
            raise McpTimeoutError(
                "mcp_sse_timeout", "等待 Legacy SSE endpoint 握手超时。"
            ) from exc
        if self._connect_error is not None:
            err = self._connect_error
            await self.close()
            raise err
        if not self._post_url:
            await self.close()
            raise McpTransportError("mcp_sse_no_endpoint", "未收到 Legacy SSE endpoint。")

    async def _sse_loop(self) -> None:
        assert self._client is not None
        headers = {**self._custom_headers(), "Accept": "text/event-stream"}
        parser = _SseEventParser()
        try:
            async with self._client.stream("GET", self.url, headers=headers) as resp:
                if resp.status_code >= 400:
                    raw_err = await resp.aread()
                    err_text = raw_err[:1024].decode("utf-8", errors="replace").strip()
                    clean_err = self._sanitize(err_text) or f"HTTP {resp.status_code}"
                    self._connect_error = McpHttpStatusError(
                        resp.status_code, f"SSE HTTP {resp.status_code}：{clean_err}"
                    )
                    self._endpoint_event.set()
                    return

                async for line in resp.aiter_lines():
                    evt = parser.feed_line(line)
                    if evt is not None:
                        self._dispatch_sse_event(*evt)
                rem = parser.flush()
                if rem is not None:
                    self._dispatch_sse_event(*rem)
        except asyncio.CancelledError:
            raise
        except httpx.HTTPError as exc:
            err = McpTransportError(
                "mcp_sse_network",
                self._sanitize(f"Legacy SSE 连接异常：{exc or type(exc).__name__}"),
            )
            if not self._endpoint_event.is_set():
                self._connect_error = err
                self._endpoint_event.set()
            self._fail_all_pending(err)
        finally:
            if not self._endpoint_event.is_set():
                if self._connect_error is None:
                    self._connect_error = McpTransportError(
                        "mcp_sse_closed", "Legacy SSE 流已结束。"
                    )
                self._endpoint_event.set()
            self._fail_all_pending(
                McpTransportError("mcp_sse_closed", "Legacy SSE 连接已断开。")
            )

    def _dispatch_sse_event(self, event_name: str, data: str) -> None:
        if event_name == "endpoint":
            target = data.strip()
            if target:
                self._post_url = urljoin(self.url, target)
                self._endpoint_event.set()
            return
        if event_name == "message":
            text = data.strip()
            if not text:
                return
            try:
                msg = json.loads(text)
            except ValueError:
                return
            if not isinstance(msg, dict):
                return
            req_id = msg.get("id")
            if req_id is None:
                return
            fut = self._pending.pop(str(req_id), None)
            if fut is None or fut.done():
                return
            if "error" in msg and msg["error"] is not None:
                err_obj = msg["error"] if isinstance(msg["error"], dict) else {}
                code = int(err_obj.get("code") or -32000)
                message = self._sanitize(str(err_obj.get("message") or "MCP RPC 错误"))
                fut.set_exception(McpRpcError(code, message))
                return
            result = msg.get("result")
            fut.set_result(result if isinstance(result, dict) else {"value": result})

    def _fail_all_pending(self, exc: Exception) -> None:
        for key in list(self._pending):
            fut = self._pending.pop(key, None)
            if fut is not None and not fut.done():
                fut.set_exception(exc)

    async def _post_message(self, payload: dict[str, Any]) -> None:
        if not self.is_alive() or self._client is None or self._post_url is None:
            raise McpTransportError("mcp_not_connected", "Legacy SSE 未就绪。")
        headers = {**self._custom_headers(), "Content-Type": "application/json"}
        try:
            resp = await self._client.post(
                self._post_url, json=payload, headers=headers, timeout=10.0
            )
            if resp.status_code >= 400:
                clean_err = self._sanitize(resp.text[:512]) or f"HTTP {resp.status_code}"
                raise McpHttpStatusError(
                    resp.status_code, f"SSE POST HTTP {resp.status_code}：{clean_err}"
                )
        except McpError:
            raise
        except httpx.HTTPError as exc:
            raise McpTransportError(
                "mcp_sse_post_failed",
                self._sanitize(f"SSE POST 失败：{exc or type(exc).__name__}"),
            ) from exc

    async def request(
        self,
        method: str,
        params: dict[str, Any] | None,
        timeout: float,
    ) -> dict[str, Any]:
        req_id = self._alloc_id()
        key = str(req_id)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[key] = fut
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        try:
            await self._post_message(payload)
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError as exc:
            self._pending.pop(key, None)
            await self.send_cancelled(req_id, "timeout")
            raise McpTimeoutError(
                "mcp_timeout", f"MCP 请求超时（>{timeout:g}s）：{method}"
            ) from exc
        except asyncio.CancelledError:
            self._pending.pop(key, None)
            await self.send_cancelled(req_id, "cancelled")
            raise
        except Exception:
            self._pending.pop(key, None)
            raise

    async def send_notification(
        self,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        await self._post_message(payload)

    async def close(self) -> None:
        self._closed = True
        self._fail_all_pending(McpTransportError("mcp_closed", "Legacy SSE 连接已关闭"))
        task = self._sse_task
        self._sse_task = None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        client = self._client
        self._client = None
        if client is not None:
            with contextlib.suppress(Exception):
                await client.aclose()


@dataclass
class _DiscoveredCapabilities:
    effective_transport: str
    protocol_version: str
    server_info: dict[str, Any]
    capabilities: dict[str, Any]
    tools: list[dict[str, Any]]
    resources: list[dict[str, Any]]
    prompts: list[dict[str, Any]]


async def _paginated_list(
    transport: _BaseMcpTransport,
    method: str,
    result_key: str,
    *,
    timeout: float,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(50):
        params = {"cursor": cursor} if cursor else {}
        try:
            res = await transport.request(method, params, timeout=timeout)
        except McpRpcError as exc:
            if exc.rpc_code == -32601:
                return []
            raise
        batch = res.get(result_key)
        if isinstance(batch, list):
            for entry in batch:
                if isinstance(entry, dict):
                    items.append(copy.deepcopy(entry))
        next_cursor = res.get("nextCursor")
        if not next_cursor:
            break
        cursor = str(next_cursor)
    return items


async def _handshake_and_discover(
    transport: _BaseMcpTransport,
    *,
    timeout: float,
) -> _DiscoveredCapabilities:
    init_timeout = min(max(timeout, 5.0), 15.0)
    await transport.connect(timeout=init_timeout)
    init_res = await transport.request(
        "initialize",
        {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "Astra", "version": __version__},
        },
        timeout=init_timeout,
    )
    await transport.send_notification("notifications/initialized", None)

    caps = init_res.get("capabilities")
    capabilities = dict(caps) if isinstance(caps, dict) else {}
    server_info = (
        dict(init_res.get("serverInfo"))
        if isinstance(init_res.get("serverInfo"), dict)
        else {}
    )
    protocol_version = str(init_res.get("protocolVersion") or MCP_PROTOCOL_VERSION)

    tools = (
        await _paginated_list(transport, "tools/list", "tools", timeout=init_timeout)
        if "tools" in capabilities or not capabilities
        else []
    )
    resources = (
        await _paginated_list(
            transport, "resources/list", "resources", timeout=init_timeout
        )
        if "resources" in capabilities
        else []
    )
    prompts = (
        await _paginated_list(
            transport, "prompts/list", "prompts", timeout=init_timeout
        )
        if "prompts" in capabilities
        else []
    )
    return _DiscoveredCapabilities(
        effective_transport=transport.transport_name,
        protocol_version=protocol_version,
        server_info=server_info,
        capabilities=capabilities,
        tools=tools,
        resources=resources,
        prompts=prompts,
    )


class McpServerSupervisor:
    """单个 MCP Server 的独立连接监管与开启态周期探查/指数退避自愈协程。"""

    def __init__(
        self,
        *,
        raw_entry: dict[str, Any],
        server_id: str,
        probe_interval_seconds: float = DEFAULT_MCP_PROBE_INTERVAL_SECONDS,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self.server_id = server_id
        self.raw_entry = copy.deepcopy(raw_entry)
        self.probe_interval_seconds = max(0.05, float(probe_interval_seconds))
        self._on_change = on_change
        self._secrets: set[str] = collect_entry_secrets(raw_entry)

        self.config: McpServerConfig | None = None
        self.config_error: str | None = None
        self._reload_parsed_config(raw_entry)

        self.status: str = (
            "disabled"
            if not self.enabled
            else ("error" if self.config_error else "connecting")
        )
        self.effective_transport: str = (
            self.config.transport if self.config is not None else "stdio"
        )
        self.error: str | None = self.config_error
        self.restart_count: int = 0
        self.server_info: dict[str, Any] = {}
        self.capabilities: dict[str, Any] = {}
        self.tools: list[dict[str, Any]] = []
        self.resources: list[dict[str, Any]] = []
        self.prompts: list[dict[str, Any]] = []
        self.last_probe_at: str | None = None
        self.last_connected_at: str | None = None

        self._transport: _BaseMcpTransport | None = None
        self._task: asyncio.Task[None] | None = None
        self._probe_trigger = asyncio.Event()
        self._connected_event = asyncio.Event()
        self._stopping = False

    def _reload_parsed_config(self, raw_entry: dict[str, Any]) -> None:
        self.raw_entry = copy.deepcopy(raw_entry)
        self._secrets = collect_entry_secrets(raw_entry)
        try:
            self.config = parse_server_entry(self.server_id, raw_entry)
            self.config_error = None
        except ValueError as exc:
            self.config = None
            self.config_error = sanitize_mcp_text(str(exc), self._secrets)

    @property
    def enabled(self) -> bool:
        if self.config is not None:
            return self.config.enabled
        if self.raw_entry.get("enabled") is not None:
            return bool(self.raw_entry.get("enabled"))
        if self.raw_entry.get("disabled") is not None:
            return not bool(self.raw_entry.get("disabled"))
        return True

    @property
    def timeout_seconds(self) -> float:
        return (
            self.config.timeout_seconds
            if self.config is not None
            else DEFAULT_MCP_TIMEOUT_SECONDS
        )

    @property
    def supports_resources(self) -> bool:
        return self.status == "connected" and "resources" in self.capabilities

    @property
    def active_tools(self) -> list[dict[str, Any]]:
        if self.status != "connected" or self.config is None:
            return []
        disabled = set(self.config.disabled_tools)
        return [
            t
            for t in self.tools
            if str(t.get("name") or "") not in disabled
        ]

    def _sanitize(self, text: str) -> str:
        return sanitize_mcp_text(text, self._secrets)

    def _notify_change(self) -> None:
        if self._on_change is not None:
            self._on_change()

    def _next_backoff(self, attempt_idx: int) -> float:
        if self.probe_interval_seconds < 1.0:
            base = max(0.05, self.probe_interval_seconds)
            return min(1.5, base * (2 ** min(attempt_idx, 4)))
        idx = min(attempt_idx, len(NORMAL_RECONNECT_BACKOFF_SECONDS) - 1)
        return NORMAL_RECONNECT_BACKOFF_SECONDS[idx]

    def start(self) -> None:
        if self.config_error:
            self.status = "error"
            self.error = self.config_error
            return
        if not self.enabled:
            self.status = "disabled"
            self.error = None
            return
        if self._task is not None and not self._task.done():
            return
        self._stopping = False
        self._connected_event.clear()
        self.status = "connecting" if self.restart_count == 0 else "reconnecting"
        self.error = None
        self._task = asyncio.create_task(
            self._run_loop(), name=f"mcp-supervisor-{self.server_id}"
        )

    async def stop(self, *, mark_disabled: bool = True) -> None:
        self._stopping = True
        self._probe_trigger.set()
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        await self._close_transport()
        self._connected_event.clear()
        if mark_disabled:
            self.status = "disabled"
            self.error = None
            self.tools = []
            self.resources = []
            self.prompts = []
            self.capabilities = {}
        self._notify_change()

    async def reconnect_now(self) -> None:
        await self.stop(mark_disabled=False)
        if not self.enabled:
            self.status = "disabled"
            return
        self.start()
        if self._task is not None:
            with contextlib.suppress(asyncio.TimeoutError, Exception):
                await asyncio.wait_for(self._connected_event.wait(), timeout=2.0)

    def trigger_probe(self) -> None:
        self._probe_trigger.set()

    def update_runtime_policies(self, raw_entry: dict[str, Any]) -> bool:
        """若仅更改 disabled_tools 或 timeout_seconds 等轻量配置，原地更新无需重启进程。"""
        old_cfg = self.config
        self._reload_parsed_config(raw_entry)
        new_cfg = self.config
        if old_cfg is None or new_cfg is None:
            return False
        same_conn = (
            old_cfg.transport == new_cfg.transport
            and old_cfg.command == new_cfg.command
            and old_cfg.args == new_cfg.args
            and old_cfg.env == new_cfg.env
            and old_cfg.cwd == new_cfg.cwd
            and old_cfg.url == new_cfg.url
            and old_cfg.headers == new_cfg.headers
            and old_cfg.enabled == new_cfg.enabled
        )
        if same_conn:
            self._notify_change()
        return same_conn

    async def _close_transport(self) -> None:
        transport = self._transport
        self._transport = None
        if transport is not None:
            with contextlib.suppress(Exception):
                await transport.close()

    async def _open_and_discover(self) -> tuple[_BaseMcpTransport, _DiscoveredCapabilities]:
        assert self.config is not None
        cfg = self.config
        if cfg.transport == "stdio":
            transport = StdioMcpTransport(
                command=cfg.command or "",
                args=cfg.args,
                env=cfg.env,
                cwd=cfg.cwd,
                secrets=self._secrets,
            )
            try:
                discovered = await _handshake_and_discover(
                    transport, timeout=cfg.timeout_seconds
                )
                return transport, discovered
            except Exception:
                await transport.close()
                raise

        if cfg.transport == "streamable_http":
            transport = StreamableHttpTransport(
                url=cfg.url or "", headers=cfg.headers, secrets=self._secrets
            )
            try:
                discovered = await _handshake_and_discover(
                    transport, timeout=cfg.timeout_seconds
                )
                return transport, discovered
            except Exception:
                await transport.close()
                raise

        if cfg.transport == "sse":
            transport = LegacySseTransport(
                url=cfg.url or "", headers=cfg.headers, secrets=self._secrets
            )
            try:
                discovered = await _handshake_and_discover(
                    transport, timeout=cfg.timeout_seconds
                )
                return transport, discovered
            except Exception:
                await transport.close()
                raise

        # transport == "auto"：先尝试 Streamable HTTP，特定协议拒绝状态码回退 Legacy SSE
        sh_transport = StreamableHttpTransport(
            url=cfg.url or "", headers=cfg.headers, secrets=self._secrets
        )
        try:
            discovered = await _handshake_and_discover(
                sh_transport, timeout=cfg.timeout_seconds
            )
            return sh_transport, discovered
        except McpHttpStatusError as exc:
            await sh_transport.close()
            if exc.status_code not in (400, 404, 405, 406, 501):
                raise
        except Exception:
            await sh_transport.close()
            raise

        sse_transport = LegacySseTransport(
            url=cfg.url or "", headers=cfg.headers, secrets=self._secrets
        )
        try:
            discovered = await _handshake_and_discover(
                sse_transport, timeout=cfg.timeout_seconds
            )
            return sse_transport, discovered
        except Exception:
            await sse_transport.close()
            raise

    async def _probe_once(self) -> None:
        transport = self._transport
        if transport is None or not transport.is_alive():
            raise McpTransportError("mcp_probe_dead", "MCP 连接或子进程已退出。")
        probe_timeout = min(5.0, max(1.0, self.probe_interval_seconds * 4.0))
        try:
            await transport.request("ping", {}, timeout=probe_timeout)
        except McpRpcError as exc:
            if exc.rpc_code == -32601:
                await transport.request("tools/list", {}, timeout=probe_timeout)
            else:
                raise
        self.last_probe_at = utc_now_iso()

    async def _run_loop(self) -> None:
        backoff_idx = 0
        try:
            while self.enabled and not self._stopping:
                try:
                    self.status = (
                        "connecting" if self.restart_count == 0 else "reconnecting"
                    )
                    transport, discovered = await self._open_and_discover()
                    if not self.enabled or self._stopping:
                        await transport.close()
                        break
                    self._transport = transport
                    self.effective_transport = discovered.effective_transport
                    self.server_info = discovered.server_info
                    self.capabilities = discovered.capabilities
                    self.tools = discovered.tools
                    self.resources = discovered.resources
                    self.prompts = discovered.prompts
                    self.status = "connected"
                    self.error = None
                    self.last_connected_at = utc_now_iso()
                    self.last_probe_at = self.last_connected_at
                    backoff_idx = 0
                    self._connected_event.set()
                    self._notify_change()

                    while self.enabled and not self._stopping:
                        self._probe_trigger.clear()
                        try:
                            await asyncio.wait_for(
                                self._probe_trigger.wait(),
                                timeout=self.probe_interval_seconds,
                            )
                        except asyncio.TimeoutError:
                            pass
                        if not self.enabled or self._stopping:
                            break
                        await self._probe_once()
                except asyncio.CancelledError:
                    await self._close_transport()
                    raise
                except Exception as exc:  # noqa: BLE001 - 单 Server 故障绝不拖垮主进程
                    await self._close_transport()
                    self._connected_event.clear()
                    if not self.enabled or self._stopping:
                        break
                    self.restart_count += 1
                    msg = (
                        exc.message
                        if isinstance(exc, McpError)
                        else (str(exc) or type(exc).__name__)
                    )
                    self.error = self._sanitize(msg)
                    self.status = "reconnecting"
                    self._notify_change()
                    logger.warning(
                        "MCP Server 异常，准备自动重启 server=%s restart_count=%s err=%s",
                        self.server_id,
                        self.restart_count,
                        self.error,
                    )
                    delay = self._next_backoff(backoff_idx)
                    backoff_idx += 1
                    await asyncio.sleep(delay)
        except asyncio.CancelledError:
            await self._close_transport()
            raise

    async def request_active(
        self,
        method: str,
        params: dict[str, Any] | None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        if not self.enabled:
            raise ToolError(
                "mcp_server_disabled", f"MCP 服务已禁用：{self.server_id}"
            )
        transport = self._transport
        if self.status != "connected" or transport is None or not transport.is_alive():
            self.trigger_probe()
            raise ToolError(
                "mcp_unavailable",
                f"MCP 服务当前不可用（{self.status}）：{self.server_id}",
            )
        effective_timeout = timeout if timeout is not None else self.timeout_seconds
        try:
            return await transport.request(method, params, timeout=effective_timeout)
        except asyncio.CancelledError:
            raise
        except McpTimeoutError as exc:
            raise ToolError("mcp_timeout", self._sanitize(exc.message)) from exc
        except McpRpcError as exc:
            raise ToolError("mcp_rpc_error", self._sanitize(exc.message)) from exc
        except McpTransportError as exc:
            self.trigger_probe()
            raise ToolError("mcp_transport_error", self._sanitize(exc.message)) from exc
        except Exception as exc:  # noqa: BLE001
            self.trigger_probe()
            raise ToolError(
                "mcp_error",
                self._sanitize(f"MCP 调用失败：{type(exc).__name__}"),
            ) from exc

    def snapshot(self, exposed_name_map: Mapping[str, str] | None = None) -> dict[str, Any]:
        cfg = self.config
        disabled_set = set(cfg.disabled_tools) if cfg else set()
        name_map = exposed_name_map or {}
        tools_view: list[dict[str, Any]] = []
        for tool in self.tools:
            tname = str(tool.get("name") or "")
            tools_view.append(
                {
                    "name": tname,
                    "tool_name": tname,
                    "exposed_name": name_map.get(tname, ""),
                    "description": self._sanitize(str(tool.get("description") or "")),
                    "enabled": tname not in disabled_set,
                    "inputSchema": copy.deepcopy(
                        tool.get("inputSchema")
                        if isinstance(tool.get("inputSchema"), dict)
                        else {"type": "object", "properties": {}}
                    ),
                }
            )

        raw_env = cfg.env if cfg is not None else (
            self.raw_entry.get("env") if isinstance(self.raw_entry.get("env"), dict) else {}
        )
        raw_headers = cfg.headers if cfg is not None else (
            self.raw_entry.get("headers") if isinstance(self.raw_entry.get("headers"), dict) else {}
        )
        raw_url = cfg.url if cfg is not None else str(self.raw_entry.get("url") or "")
        raw_cmd = cfg.command if cfg is not None else str(self.raw_entry.get("command") or "")
        raw_args = list(cfg.args) if cfg is not None else list(self.raw_entry.get("args") or [])
        raw_cwd = cfg.cwd if cfg is not None else self.raw_entry.get("cwd")

        return {
            "server_id": self.server_id,
            "transport": self.effective_transport,
            "configured_transport": cfg.transport if cfg is not None else str(self.raw_entry.get("transport") or "auto"),
            "enabled": self.enabled,
            "status": self.status,
            "error": self.error,
            "restart_count": self.restart_count,
            "probe_interval_seconds": self.probe_interval_seconds,
            "timeout_seconds": self.timeout_seconds,
            "command": self._sanitize(raw_cmd) if raw_cmd else "",
            "args": [self._sanitize(str(a)) for a in raw_args],
            "cwd": self._sanitize(str(raw_cwd)) if raw_cwd else None,
            "env": mask_secret_dict(raw_env),
            "url": self._sanitize(sanitize_url_for_display(raw_url)),
            "headers": mask_secret_dict(raw_headers),
            "disabled_tools": list(cfg.disabled_tools) if cfg is not None else [],
            "capabilities": {
                "tools": "tools" in self.capabilities or bool(self.tools),
                "resources": "resources" in self.capabilities,
                "prompts": "prompts" in self.capabilities,
            },
            "tools": tools_view,
            "tool_count": sum(1 for item in tools_view if item["enabled"]),
            "total_tool_count": len(tools_view),
            "resources": _sanitize_obj(copy.deepcopy(self.resources), self._secrets),
            "prompts": _sanitize_obj(copy.deepcopy(self.prompts), self._secrets),
            "server_info": _sanitize_obj(copy.deepcopy(self.server_info), self._secrets),
            "last_probe_at": self.last_probe_at,
            "last_connected_at": self.last_connected_at,
        }


class McpManager:
    """管理全局 ~/.astra/mcp.json 中所有 MCP Server 的生命周期、工具映射与调用路由。"""

    def __init__(
        self,
        *,
        config_file: Path | None = None,
        attachment_store: "AttachmentStore | None" = None,
        probe_interval_seconds: float = DEFAULT_MCP_PROBE_INTERVAL_SECONDS,
    ) -> None:
        self.store = McpConfigStore(config_file=config_file)
        self.attachment_store = attachment_store
        self.probe_interval_seconds = max(0.05, float(probe_interval_seconds))
        self._supervisors: dict[str, McpServerSupervisor] = {}
        self._started = False
        self._lock = asyncio.Lock()

    def _collect_all_secrets(self) -> set[str]:
        secrets: set[str] = set()
        for sup in self._supervisors.values():
            secrets.update(sup._secrets)
        return secrets

    def sanitize_text(self, text: str) -> str:
        return sanitize_mcp_text(text, self._collect_all_secrets())

    def _sync_supervisors_from_disk(self) -> None:
        raw_servers = self.store.load()
        for sid, raw_entry in raw_servers.items():
            if sid not in self._supervisors:
                self._supervisors[sid] = McpServerSupervisor(
                    raw_entry=raw_entry,
                    server_id=sid,
                    probe_interval_seconds=self.probe_interval_seconds,
                )

    async def startup(self) -> None:
        async with self._lock:
            self._started = True
            self._sync_supervisors_from_disk()
            for sup in self._supervisors.values():
                if sup.enabled:
                    sup.start()
            # 让事件循环调度一轮，使无延迟的本地 Server 尽快完成初始建立
            await asyncio.sleep(0)

    async def shutdown(self) -> None:
        async with self._lock:
            self._started = False
            supervisors = list(self._supervisors.values())
        if supervisors:
            await asyncio.gather(
                *(sup.stop(mark_disabled=False) for sup in supervisors),
                return_exceptions=True,
            )

    def _exposed_tool_names_by_server(self) -> dict[str, dict[str, str]]:
        from app.tools.mcp import assign_mcp_tool_names

        pairs: list[tuple[str, str]] = []
        for sid in sorted(self._supervisors):
            sup = self._supervisors[sid]
            if not (sup.enabled and sup.status == "connected"):
                continue
            for tool in sorted(sup.active_tools, key=lambda t: str(t.get("name") or "")):
                tname = str(tool.get("name") or "")
                if tname:
                    pairs.append((sid, tname))
        mapping = assign_mcp_tool_names(pairs)
        per_server: dict[str, dict[str, str]] = {}
        for (sid, tname), exposed in mapping.items():
            per_server.setdefault(sid, {})[tname] = exposed
        return per_server

    def list_servers(self) -> list[dict[str, Any]]:
        if not self._supervisors and not self._started:
            self._sync_supervisors_from_disk()
        per_server = self._exposed_tool_names_by_server()
        return [
            self._supervisors[sid].snapshot(per_server.get(sid))
            for sid in sorted(self._supervisors)
        ]

    def get_server_snapshot(self, server_id: str) -> dict[str, Any] | None:
        sup = self._supervisors.get(server_id)
        if sup is None:
            return None
        per_server = self._exposed_tool_names_by_server()
        return sup.snapshot(per_server.get(server_id))

    def state_payload(self) -> dict[str, Any]:
        servers = self.list_servers()
        return {
            "config_file": str(self.store.config_file),
            "servers": servers,
            "summary": {
                "total": len(servers),
                "enabled": sum(1 for s in servers if s["enabled"]),
                "connected": sum(1 for s in servers if s["status"] == "connected"),
                "error": sum(
                    1 for s in servers if s["status"] in ("error", "reconnecting")
                ),
                "tools": sum(int(s.get("tool_count") or 0) for s in servers),
            },
        }

    def active_tool_specs(self) -> tuple["ToolSpec", ...]:
        from app.tools.mcp import (
            build_mcp_resource_specs,
            build_mcp_tool_specs,
        )

        if not self._supervisors and not self._started:
            self._sync_supervisors_from_disk()

        connected_servers = [
            self._supervisors[sid]
            for sid in sorted(self._supervisors)
            if self._supervisors[sid].enabled
            and self._supervisors[sid].status == "connected"
        ]
        specs: list[ToolSpec] = build_mcp_tool_specs(self, connected_servers)
        if any(sup.supports_resources for sup in connected_servers):
            specs.extend(build_mcp_resource_specs(self))
        return tuple(specs)

    def augment_registry(
        self,
        base_registry: ToolRegistry,
        *,
        exclude_names: Iterable[str] = (),
    ) -> ToolRegistry:
        return clone_with_specs(
            base_registry,
            self.active_tool_specs(),
            exclude_names=exclude_names,
        )

    async def upsert_server(
        self,
        server_id: str,
        raw_entry: dict[str, Any],
        *,
        must_exist: bool | None = None,
    ) -> dict[str, Any]:
        sid = str(server_id or "").strip()
        if not sid:
            raise ValueError("MCP server_id 不能为空。")

        async with self._lock:
            disk = self.store.load()
            exists = sid in disk or sid in self._supervisors
            if must_exist is True and not exists:
                raise KeyError(f"MCP Server 不存在：{sid}")
            if must_exist is False and exists:
                raise FileExistsError(f"MCP Server 已存在：{sid}")

            old_raw = disk.get(sid) or (
                self._supervisors[sid].raw_entry if sid in self._supervisors else {}
            )
            if must_exist is True and old_raw:
                merged_entry = copy.deepcopy(old_raw)
                merged_entry.update(copy.deepcopy(raw_entry))
            else:
                merged_entry = copy.deepcopy(raw_entry)
            if "env" in raw_entry:
                merged_entry["env"] = unmask_secret_dict(
                    raw_entry.get("env"), old_raw.get("env")
                )
            elif "env" in old_raw and must_exist is True:
                merged_entry["env"] = copy.deepcopy(old_raw["env"])

            if "headers" in raw_entry:
                merged_entry["headers"] = unmask_secret_dict(
                    raw_entry.get("headers"), old_raw.get("headers")
                )
            elif "headers" in old_raw and must_exist is True:
                merged_entry["headers"] = copy.deepcopy(old_raw["headers"])

            if must_exist is True and old_raw:
                old_secrets = collect_entry_secrets(old_raw)
                if "args" in raw_entry and isinstance(raw_entry.get("args"), list):
                    old_args = list(old_raw.get("args") or [])
                    restored_args: list[str] = []
                    for idx, arg in enumerate(raw_entry["args"]):
                        s_arg = str(arg)
                        if (
                            "[REDACTED]" in s_arg
                            and idx < len(old_args)
                            and sanitize_mcp_text(str(old_args[idx]), old_secrets) == s_arg
                        ):
                            restored_args.append(str(old_args[idx]))
                        else:
                            restored_args.append(s_arg)
                    merged_entry["args"] = restored_args
                for field_name in ("command", "cwd", "url"):
                    if field_name in raw_entry and isinstance(raw_entry.get(field_name), str):
                        inc_val = str(raw_entry[field_name])
                        old_val = str(old_raw.get(field_name) or "")
                        if (
                            "[REDACTED]" in inc_val
                            and old_val
                            and sanitize_mcp_text(old_val, old_secrets) == inc_val
                        ):
                            merged_entry[field_name] = old_val

            parsed = parse_server_entry(sid, merged_entry)
            serialized = serialize_server_entry(parsed)
            disk[sid] = serialized
            self.store.save(disk)

            sup = self._supervisors.get(sid)
            if sup is None:
                sup = McpServerSupervisor(
                    raw_entry=serialized,
                    server_id=sid,
                    probe_interval_seconds=self.probe_interval_seconds,
                )
                self._supervisors[sid] = sup
                if self._started and sup.enabled:
                    sup.start()
            else:
                if not sup.update_runtime_policies(serialized):
                    await sup.stop(mark_disabled=not parsed.enabled)
                    sup._reload_parsed_config(serialized)
                    if self._started and sup.enabled:
                        sup.start()
                    elif not sup.enabled:
                        sup.status = "disabled"
        return self.get_server_snapshot(sid) or {}

    async def delete_server(self, server_id: str) -> None:
        sid = str(server_id or "").strip()
        async with self._lock:
            disk = self.store.load()
            sup = self._supervisors.pop(sid, None)
            if sid not in disk and sup is None:
                raise KeyError(f"MCP Server 不存在：{sid}")
            disk.pop(sid, None)
            self.store.save(disk)
        if sup is not None:
            await sup.stop(mark_disabled=True)

    async def toggle_server(self, server_id: str, enabled: bool) -> dict[str, Any]:
        sid = str(server_id or "").strip()
        async with self._lock:
            disk = self.store.load()
            sup = self._supervisors.get(sid)
            if sid not in disk and sup is None:
                raise KeyError(f"MCP Server 不存在：{sid}")
            raw_entry = copy.deepcopy(
                disk.get(sid) or (sup.raw_entry if sup is not None else {})
            )
            raw_entry["enabled"] = bool(enabled)
            raw_entry.pop("disabled", None)
            parsed = parse_server_entry(sid, raw_entry)
            disk[sid] = raw_entry
            self.store.save(disk)

            if sup is None:
                sup = McpServerSupervisor(
                    raw_entry=raw_entry,
                    server_id=sid,
                    probe_interval_seconds=self.probe_interval_seconds,
                )
                self._supervisors[sid] = sup
            else:
                sup._reload_parsed_config(raw_entry)

        if not parsed.enabled:
            await sup.stop(mark_disabled=True)
        elif self._started:
            if sup._task is None or sup._task.done() or sup.status == "disabled":
                await sup.stop(mark_disabled=False)
                sup.start()
        return self.get_server_snapshot(sid) or {}

    async def reconnect_server(self, server_id: str) -> dict[str, Any]:
        sid = str(server_id or "").strip()
        sup = self._supervisors.get(sid)
        if sup is None:
            raise KeyError(f"MCP Server 不存在：{sid}")
        if not sup.enabled:
            return await self.toggle_server(sid, True)
        await sup.reconnect_now()
        return self.get_server_snapshot(sid) or {}

    async def import_servers(
        self,
        mcp_servers: Mapping[str, Mapping[str, Any]],
        *,
        overwrite: bool = True,
    ) -> list[dict[str, Any]]:
        if not isinstance(mcp_servers, Mapping):
            raise ValueError("mcpServers 必须是对象。")

        validated: dict[str, dict[str, Any]] = {}
        async with self._lock:
            disk = self.store.load()
            for raw_id, raw_entry in mcp_servers.items():
                sid = str(raw_id or "").strip()
                if not sid:
                    raise ValueError("导入的 MCP Server 名称不能为空。")
                if not overwrite and sid in disk:
                    continue
                if not isinstance(raw_entry, Mapping):
                    raise ValueError(f"MCP Server '{sid}' 配置必须是对象。")
                old_raw = disk.get(sid, {})
                merged = copy.deepcopy(dict(raw_entry))
                if "env" in merged and isinstance(merged["env"], Mapping):
                    merged["env"] = unmask_secret_dict(
                        merged["env"], old_raw.get("env")
                    )
                if "headers" in merged and isinstance(merged["headers"], Mapping):
                    merged["headers"] = unmask_secret_dict(
                        merged["headers"], old_raw.get("headers")
                    )
                parsed = parse_server_entry(sid, merged)
                validated[sid] = serialize_server_entry(parsed)

            for sid, serialized in validated.items():
                disk[sid] = serialized
            self.store.save(disk)

            for sid, serialized in validated.items():
                sup = self._supervisors.get(sid)
                if sup is None:
                    sup = McpServerSupervisor(
                        raw_entry=serialized,
                        server_id=sid,
                        probe_interval_seconds=self.probe_interval_seconds,
                    )
                    self._supervisors[sid] = sup
                    if self._started and sup.enabled:
                        sup.start()
                else:
                    await sup.stop(mark_disabled=True)
                    sup._reload_parsed_config(serialized)
                    if self._started and sup.enabled:
                        sup.start()
                    elif not sup.enabled:
                        sup.status = "disabled"
        return [
            self.get_server_snapshot(sid) or {}
            for sid in sorted(validated)
        ]

    async def call_tool(
        self,
        *,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        attachment_store: "AttachmentStore | None" = None,
    ) -> dict[str, Any]:
        from app.tools.mcp import format_mcp_tool_result

        sup = self._supervisors.get(server_id)
        if sup is None:
            raise ToolError("mcp_server_not_found", f"MCP Server 不存在：{server_id}")
        raw_res = await sup.request_active(
            "tools/call",
            {"name": tool_name, "arguments": arguments},
        )
        store = attachment_store or self.attachment_store
        return format_mcp_tool_result(
            server_id=server_id,
            tool_name=tool_name,
            result=raw_res,
            attachment_store=store,
            secrets=self._collect_all_secrets(),
        )

    async def _list_server_resources(
        self, supervisor: McpServerSupervisor
    ) -> tuple[list[dict[str, Any]], bool]:
        """按 nextCursor 完整拉取单个 Server 的资源；检测重复游标与页数上限。"""
        collected: list[dict[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        truncated = False
        for page in range(50):
            params = {"cursor": cursor} if cursor else {}
            res = await supervisor.request_active("resources/list", params)
            batch = res.get("resources") if isinstance(res.get("resources"), list) else []
            for item in batch:
                if isinstance(item, dict):
                    collected.append(copy.deepcopy(item))
            next_cursor = res.get("nextCursor")
            if not next_cursor:
                break
            next_cursor_str = str(next_cursor)
            if next_cursor_str in seen_cursors:
                truncated = True
                logger.warning(
                    "MCP resources/list 返回重复游标 server=%s cursor=%s",
                    supervisor.server_id,
                    next_cursor_str,
                )
                break
            if page >= 49:
                truncated = True
                break
            seen_cursors.add(next_cursor_str)
            cursor = next_cursor_str
        return collected, truncated

    async def list_resources(
        self,
        *,
        server_id: str | None = None,
    ) -> dict[str, Any]:
        if server_id:
            sup = self._supervisors.get(server_id)
            if sup is None:
                raise ToolError(
                    "mcp_server_not_found", f"MCP Server 不存在：{server_id}"
                )
            items, truncated = await self._list_server_resources(sup)
            payload: dict[str, Any] = {
                "server_id": server_id,
                "resources": [
                    {**item, "server_id": server_id} for item in items
                ],
            }
            if truncated:
                payload["truncated"] = True
            return payload

        combined: list[dict[str, Any]] = []
        truncated_any = False
        for sid in sorted(self._supervisors):
            sup = self._supervisors[sid]
            if not (sup.enabled and sup.supports_resources):
                continue
            items, truncated = await self._list_server_resources(sup)
            if truncated:
                truncated_any = True
            for item in items:
                combined.append({**item, "server_id": sid})
        result: dict[str, Any] = {"resources": combined}
        if truncated_any:
            result["truncated"] = True
        return result

    async def read_resource(
        self,
        *,
        uri: str,
        server_id: str | None = None,
        attachment_store: "AttachmentStore | None" = None,
    ) -> dict[str, Any]:
        from app.tools.mcp import format_mcp_resource_result

        target_sup: McpServerSupervisor | None = None
        if server_id:
            target_sup = self._supervisors.get(server_id)
            if target_sup is None:
                raise ToolError(
                    "mcp_server_not_found", f"MCP Server 不存在：{server_id}"
                )
        else:
            for sid in sorted(self._supervisors):
                sup = self._supervisors[sid]
                if sup.enabled and sup.supports_resources and any(
                    r.get("uri") == uri for r in sup.resources
                ):
                    target_sup = sup
                    break
            if target_sup is None:
                for sid in sorted(self._supervisors):
                    sup = self._supervisors[sid]
                    if sup.enabled and sup.supports_resources:
                        target_sup = sup
                        break
        if target_sup is None:
            raise ToolError(
                "mcp_resource_unavailable", "当前没有支持 Resources 的已连接 MCP 服务。"
            )

        raw_res = await target_sup.request_active("resources/read", {"uri": uri})
        return format_mcp_resource_result(
            server_id=target_sup.server_id,
            uri=uri,
            result=raw_res,
            attachment_store=attachment_store or self.attachment_store,
            secrets=self._collect_all_secrets(),
        )

    async def get_prompt(
        self,
        *,
        server_id: str,
        prompt_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        sup = self._supervisors.get(server_id)
        if sup is None:
            raise KeyError(f"MCP Server 不存在：{server_id}")
        res = await sup.request_active(
            "prompts/get",
            {"name": prompt_name, "arguments": arguments or {}},
        )
        messages = res.get("messages") if isinstance(res.get("messages"), list) else []
        rendered_parts: list[str] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if isinstance(content, dict) and content.get("type") == "text":
                text = str(content.get("text") or "").strip()
                if text:
                    rendered_parts.append(text)
            elif isinstance(content, str) and content.strip():
                rendered_parts.append(content.strip())
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        text = str(part.get("text") or "").strip()
                        if text:
                            rendered_parts.append(text)
        return {
            "ok": True,
            "server_id": server_id,
            "name": prompt_name,
            "description": sanitize_mcp_text(
                str(res.get("description") or ""), self._collect_all_secrets()
            ),
            "messages": copy.deepcopy(messages),
            "rendered_text": "\n\n".join(rendered_parts),
        }
