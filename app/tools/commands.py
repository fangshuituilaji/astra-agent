"""命令执行、超时和终止。"""

from __future__ import annotations

import asyncio
import contextlib
import os
import subprocess
from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import ToolContext, ToolError
from app.tools.files import resolve_workspace
from app.tools.registry import ToolSpec


MAX_COMMAND_OUTPUT_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 60.0
MAX_TIMEOUT_SECONDS = 600.0


def _windows_no_window_kwargs() -> dict[str, Any]:
    """Windows 下隐藏控制台窗口，避免无控制台桌面版执行命令时弹出黑框。"""
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if flags:
            return {"creationflags": flags}
    return {}


class RunCommandArgs(BaseModel):
    command: str = Field(
        min_length=1,
        max_length=10_000,
        description="要执行的非交互式 Shell 命令字符串。",
    )
    timeout_seconds: float = Field(
        default=DEFAULT_TIMEOUT_SECONDS,
        ge=0.1,
        le=MAX_TIMEOUT_SECONDS,
        description=(
            f"命令超时时间（秒），默认 {DEFAULT_TIMEOUT_SECONDS:g}，"
            f"最大 {MAX_TIMEOUT_SECONDS:g}；超时后进程会被终止。"
        ),
    )


async def _read_stream(
    stream: asyncio.StreamReader,
    limit: int,
) -> tuple[bytes, bool]:
    """持续读取以排空管道，只保留前 limit 字节。"""
    kept = bytearray()
    truncated = False
    while True:
        chunk = await stream.read(8192)
        if not chunk:
            break
        remaining = limit - len(kept)
        if remaining > 0:
            kept.extend(chunk[:remaining])
        if len(chunk) > max(remaining, 0):
            truncated = True
    return bytes(kept), truncated


def _decode_output(data: bytes) -> tuple[str, str]:
    for encoding in ("utf-8", "gbk"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8 (replaced)"


async def terminate_process(process: asyncio.subprocess.Process) -> None:
    """终止进程；Windows 上同时终止子进程树。"""
    if process.returncode is not None:
        return
    if os.name == "nt":
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/F",
                "/T",
                "/PID",
                str(process.pid),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                **_windows_no_window_kwargs(),
            )
            try:
                await asyncio.wait_for(killer.wait(), timeout=5)
            except asyncio.TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    killer.kill()
                with contextlib.suppress(Exception):
                    await killer.wait()
        except OSError:
            pass
    else:
        with contextlib.suppress(ProcessLookupError):
            process.terminate()

    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        with contextlib.suppress(asyncio.TimeoutError, ProcessLookupError):
            await asyncio.wait_for(process.wait(), timeout=2)
    except ProcessLookupError:
        pass


async def run_command(params: RunCommandArgs, ctx: ToolContext) -> dict:
    command = params.command.strip()
    if not command:
        raise ToolError("invalid_arguments", "命令不能为空。")
    root = resolve_workspace(ctx.workspace)

    if os.name == "nt":
        program = ["cmd.exe", "/d", "/s", "/c", command]
    else:
        program = ["/bin/sh", "-c", command]

    try:
        process = await asyncio.create_subprocess_exec(
            *program,
            cwd=root,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **_windows_no_window_kwargs(),
        )
    except OSError as exc:
        raise ToolError(
            "command_start_failed",
            f"命令启动失败：{exc.strerror or type(exc).__name__}",
            {"command": command},
        ) from exc

    if ctx.task is not None:
        ctx.task.current_process = process

    assert process.stdout is not None
    assert process.stderr is not None
    stdout_task = asyncio.create_task(
        _read_stream(process.stdout, MAX_COMMAND_OUTPUT_BYTES)
    )
    stderr_task = asyncio.create_task(
        _read_stream(process.stderr, MAX_COMMAND_OUTPUT_BYTES)
    )
    timed_out = False

    try:
        try:
            await asyncio.wait_for(process.wait(), timeout=params.timeout_seconds)
        except asyncio.TimeoutError:
            timed_out = True
            await terminate_process(process)
        except asyncio.CancelledError:
            await terminate_process(process)
            raise
        stdout_bytes, stdout_truncated = await stdout_task
        stderr_bytes, stderr_truncated = await stderr_task
    finally:
        if process.returncode is None:
            await terminate_process(process)
        for reader in (stdout_task, stderr_task):
            if not reader.done():
                reader.cancel()
        if ctx.task is not None and ctx.task.current_process is process:
            ctx.task.current_process = None

    stdout, stdout_encoding = _decode_output(stdout_bytes)
    stderr, stderr_encoding = _decode_output(stderr_bytes)
    data = {
        "command": command,
        "exit_code": process.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "stdout_truncated": stdout_truncated,
        "stderr_truncated": stderr_truncated,
        "encoding": stdout_encoding,
        "timed_out": timed_out,
        "timeout_seconds": params.timeout_seconds,
        "workdir": root,
    }

    if timed_out:
        raise ToolError(
            "command_timeout",
            f"命令执行超过 {params.timeout_seconds:g} 秒，已终止进程。",
            data,
        )
    if process.returncode != 0:
        raise ToolError(
            "command_failed",
            f"命令退出码为 {process.returncode}，请查看标准错误输出。",
            data,
        )
    return data


RUN_COMMAND_SPEC = ToolSpec(
    name="run_command",
    description=(
        "在当前工作目录内执行非交互式 Shell 命令。Windows 使用 cmd.exe /c，"
        "其他平台使用 /bin/sh -c。返回退出码、标准输出和标准错误；"
        f"每条输出最多保留 {MAX_COMMAND_OUTPUT_BYTES} 字节，"
        f"超时时间默认 {DEFAULT_TIMEOUT_SECONDS:g} 秒、最大 {MAX_TIMEOUT_SECONDS:g} 秒，"
        "超时后进程会被终止。不要执行需要交互输入的命令。"
    ),
    args_model=RunCommandArgs,
    handler=run_command,
)
