from __future__ import annotations

import asyncio
import contextlib
import functools
import os
import shutil
import signal
import subprocess
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.tools.base import (
    ToolContext,
    ToolError,
    coerce_optional_int,
    is_bypass_permissions,
)
from app.tools.files import resolve_path, resolve_workspace
from app.tools.registry import ToolSpec


MAX_COMMAND_OUTPUT_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 60.0
MAX_TIMEOUT_SECONDS = 600.0
POWERSHELL_UTF8_BOOTSTRAP = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    "$OutputEncoding = [System.Text.Encoding]::UTF8;"
)
_POWERSHELL_EXIT_GUARD = (
    "if (-not $?) { if ($LASTEXITCODE) { exit $LASTEXITCODE } else { exit 1 } }"
)


def _windows_no_window_kwargs() -> dict[str, Any]:
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if flags:
            return {"creationflags": flags}
    return {}


@functools.lru_cache(maxsize=1)
def _windows_powershell() -> str:
    if shutil.which("pwsh"):
        return "pwsh"
    return "powershell.exe"


def build_shell_program(command: str) -> list[str]:
    if os.name == "nt":
        script = (
            f"{POWERSHELL_UTF8_BOOTSTRAP}; {command}\n"
            f"{_POWERSHELL_EXIT_GUARD}"
        )
        return [
            _windows_powershell(),
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            script,
        ]
    return ["/bin/sh", "-c", command]


class RunCommandArgs(BaseModel):
    command: str = Field(
        min_length=1,
        max_length=10_000,
        description=(
            "要执行的非交互式命令字符串；Windows 在 PowerShell 中执行（多步命令使用 ; 或换行，"
            "不要使用 && 或 ||），其他平台在 /bin/sh 中执行。"
        ),
    )
    timeout_seconds: float = Field(
        default=DEFAULT_TIMEOUT_SECONDS,
        ge=0.1,
        le=MAX_TIMEOUT_SECONDS,
        description=(
            f"前台模式命令超时时间（秒），默认 {DEFAULT_TIMEOUT_SECONDS:g}，"
            f"最大 {MAX_TIMEOUT_SECONDS:g}；超时后进程会被终止。后台模式下忽略。"
        ),
    )
    background: bool = Field(
        default=False,
        description=(
            "是否以后台模式启动长时间运行的命令（例如模型训练、长编译、持续构建等）。"
            "设为 true 时立即在后台启动并返回 job_id，不受单轮超时限制，随后可用 command_status 查看日志、stop_command 终止。"
        ),
    )
    initial_wait_seconds: float = Field(
        default=1.0,
        ge=0.0,
        le=10.0,
        description="仅 background=true 时生效：启动后短暂等待秒数（默认 1 秒），用于捕获启动报错或初始输出。",
    )
    cwd: str | None = Field(
        default=None,
        max_length=1_000,
        description=(
            "可选命令工作目录；默认使用当前会话工作目录。"
            "Auto 模式下仅允许当前工作目录及其子目录，Bypass 模式下可指定任意已存在目录。"
        ),
    )


class CommandStatusArgs(BaseModel):
    job_id: str | None = Field(
        default=None,
        max_length=64,
        description="后台任务 job_id；不传则返回当前所有后台任务摘要列表。",
    )
    tail_lines: int = Field(
        default=80,
        ge=1,
        le=1000,
        description="读取日志末尾行数（未传 offset 时生效），默认 80 行。",
    )
    offset: int | None = Field(
        default=None,
        ge=0,
        description="按字节偏移增量读取日志（传入上次返回的 next_offset 可持续追踪训练日志）。",
    )
    wait_seconds: float = Field(
        default=0.0,
        ge=0.0,
        le=30.0,
        description="可选：若任务仍在运行，最多等待多少秒看其是否结束或产生更多日志（0-30 秒）。",
    )

    @field_validator("offset", mode="before")
    @classmethod
    def _coerce_null_like(cls, value: Any) -> Any:
        return coerce_optional_int(value)


class StopCommandArgs(BaseModel):
    job_id: str = Field(
        min_length=1,
        max_length=64,
        description="要终止的后台任务 job_id。",
    )


async def _read_stream(
    stream: asyncio.StreamReader,
    limit: int,
) -> tuple[bytes, bool]:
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


async def _taskkill_tree(pid: int) -> None:
    try:
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/F",
            "/T",
            "/PID",
            str(pid),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            **_windows_no_window_kwargs(),
        )
    except OSError:
        return
    try:
        await asyncio.wait_for(killer.wait(), timeout=5)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            killer.kill()
        with contextlib.suppress(Exception):
            await killer.wait()


def _windows_descendant_pids(root_pid: int) -> list[int]:
    import ctypes

    if not hasattr(ctypes, "windll"):
        return []
    import ctypes.wintypes

    class ProcessEntry32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.wintypes.DWORD),
            ("cntUsage", ctypes.wintypes.DWORD),
            ("th32ProcessID", ctypes.wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", ctypes.wintypes.DWORD),
            ("cntThreads", ctypes.wintypes.DWORD),
            ("th32ParentProcessID", ctypes.wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", ctypes.wintypes.DWORD),
            ("szExeFile", ctypes.wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.argtypes = [
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
    ]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.c_void_p,
    ]
    kernel32.Process32FirstW.restype = ctypes.wintypes.BOOL
    kernel32.Process32NextW.argtypes = [
        ctypes.wintypes.HANDLE,
        ctypes.c_void_p,
    ]
    kernel32.Process32NextW.restype = ctypes.wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
    kernel32.CloseHandle.restype = ctypes.wintypes.BOOL
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return []
    children: dict[int, list[int]] = {}
    try:
        entry = ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(ProcessEntry32W)
        if kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                parent = int(entry.th32ParentProcessID)
                child = int(entry.th32ProcessID)
                if child != parent:
                    children.setdefault(parent, []).append(child)
                if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snapshot)
    descendants: list[int] = []
    seen = {int(root_pid)}
    stack = [int(root_pid)]
    while stack:
        for child in children.get(stack.pop(), ()):
            if child not in seen:
                seen.add(child)
                descendants.append(child)
                stack.append(child)
    return descendants


async def terminate_process(process: asyncio.subprocess.Process) -> None:
    if os.name == "nt":
        if process.returncode is not None:
            return
        await _taskkill_tree(process.pid)
        for _ in range(3):
            orphans = _windows_descendant_pids(process.pid)
            if not orphans:
                break
            for orphan in orphans:
                await _taskkill_tree(orphan)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)

        try:
            await asyncio.wait_for(process.wait(), timeout=0.5)
        except (asyncio.TimeoutError, ProcessLookupError):
            pass
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        with contextlib.suppress(asyncio.TimeoutError, ProcessLookupError):
            await asyncio.wait_for(process.wait(), timeout=2)
        return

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
    workdir = root
    if params.cwd is not None and params.cwd.strip():
        workdir = resolve_path(
            root,
            params.cwd,
            allow_outside_workspace=is_bypass_permissions(ctx),
        )
        if not os.path.exists(workdir):
            raise ToolError(
                "path_not_found",
                "指定的命令工作目录不存在。",
                {"cwd": workdir},
            )
        if not os.path.isdir(workdir):
            raise ToolError(
                "not_a_directory",
                "指定的命令工作目录不是目录。",
                {"cwd": workdir},
            )

    if params.background:
        if ctx.job_manager is None:
            raise ToolError(
                "background_unavailable",
                "当前环境未启用后台任务管理器，无法后台启动命令。",
                {"command": command},
            )
        on_started_cb = (
            (lambda started_job: ctx.task.register_background_job(started_job.job_id))
            if ctx.task is not None
            and callable(getattr(ctx.task, "register_background_job", None))
            else None
        )
        try:
            job = await ctx.job_manager.start(
                command=command,
                workspace=workdir,
                initial_wait=params.initial_wait_seconds,
                on_started=on_started_cb,
            )
        except RuntimeError as exc:
            raise ToolError("background_limit", str(exc), {"command": command}) from exc
        except OSError as exc:
            raise ToolError(
                "command_start_failed",
                f"后台命令启动失败：{exc.strerror or type(exc).__name__}",
                {"command": command},
            ) from exc
        log_info = ctx.job_manager.read_log(job.job_id, tail_lines=60)
        return {
            "background": True,
            **job.snapshot(),
            "workdir": workdir,
            "output": log_info["output"],
            "next_offset": log_info["next_offset"],
            "truncated": log_info["truncated"],
        }

    program = build_shell_program(command)

    try:
        process = await asyncio.create_subprocess_exec(
            *program,
            cwd=workdir,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **(
                {"start_new_session": True}
                if os.name != "nt"
                else _windows_no_window_kwargs()
            ),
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
        if not timed_out:
            _, pending = await asyncio.wait(
                {stdout_task, stderr_task}, timeout=0.5
            )
            if pending:
                await terminate_process(process)
                for reader in pending:
                    reader.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
        stdout_result, stderr_result = await asyncio.gather(
            stdout_task, stderr_task, return_exceptions=True
        )
        stdout_bytes, stdout_truncated = (
            stdout_result
            if not isinstance(stdout_result, BaseException)
            else (b"", False)
        )
        stderr_bytes, stderr_truncated = (
            stderr_result
            if not isinstance(stderr_result, BaseException)
            else (b"", False)
        )
    finally:
        if process.returncode is None:
            await terminate_process(process)
        for reader in (stdout_task, stderr_task):
            if not reader.done():
                reader.cancel()
        if ctx.task is not None and ctx.task.current_process is process:
            ctx.task.current_process = None

    stdout, stdout_encoding = _decode_output(stdout_bytes)
    stderr = _decode_output(stderr_bytes)[0]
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
        "workdir": workdir,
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


async def command_status(params: CommandStatusArgs, ctx: ToolContext) -> dict:
    if ctx.job_manager is None:
        raise ToolError("background_unavailable", "当前环境未启用后台任务管理器。")
    if not params.job_id:
        jobs = ctx.job_manager.list_jobs()
        return {"jobs": jobs, "total": len(jobs)}

    job = await ctx.job_manager.wait(params.job_id, wait_seconds=params.wait_seconds)
    if job is None:
        raise ToolError(
            "job_not_found",
            f"后台任务不存在：{params.job_id}",
            {"job_id": params.job_id},
        )
    log_info = ctx.job_manager.read_log(
        job.job_id,
        tail_lines=params.tail_lines,
        offset=params.offset,
    )
    return {
        **job.snapshot(),
        "output": log_info["output"],
        "next_offset": log_info["next_offset"],
        "truncated": log_info["truncated"],
    }


async def stop_command(params: StopCommandArgs, ctx: ToolContext) -> dict:
    if ctx.job_manager is None:
        raise ToolError("background_unavailable", "当前环境未启用后台任务管理器。")
    try:
        job = await ctx.job_manager.stop(params.job_id)
    except KeyError as exc:
        raise ToolError(
            "job_not_found",
            f"后台任务不存在：{params.job_id}",
            {"job_id": params.job_id},
        ) from exc
    log_info = ctx.job_manager.read_log(job.job_id, tail_lines=40)
    return {
        **job.snapshot(),
        "output": log_info["output"],
        "next_offset": log_info["next_offset"],
    }


RUN_COMMAND_SPEC = ToolSpec(
    name="run_command",
    description=(
        "在指定工作目录（默认当前会话工作目录，可通过 cwd 覆盖）执行非交互式命令。"
        "Windows 下命令在 PowerShell 中执行（优先 PowerShell 7 的 pwsh，不存在时使用 Windows PowerShell 5.1 的 powershell.exe），"
        "支持变量、管道、分号 (;)、$env:变量 与多行脚本；为同时兼容 PowerShell 5.1 和 7，"
        "多步命令使用 ; 或换行分隔，不要使用 && 或 ||。"
        "其他平台使用 /bin/sh -c。前台模式返回退出码、标准输出和标准错误，"
        f"每条输出最多保留 {MAX_COMMAND_OUTPUT_BYTES} 字节，"
        f"超时默认 {DEFAULT_TIMEOUT_SECONDS:g} 秒、最大 {MAX_TIMEOUT_SECONDS:g} 秒。"
        "若需执行模型训练、长编译等长时间运行的指令，请设置 background=true 在后台启动并返回 job_id，"
        "后续使用 command_status 查看状态与日志，使用 stop_command 终止。"
    ),
    args_model=RunCommandArgs,
    handler=run_command,
)

COMMAND_STATUS_SPEC = ToolSpec(
    name="command_status",
    description=(
        "查看后台长时间命令的运行状态、耗时、退出码和最新日志输出；"
        "不传 job_id 时列出全部后台任务，支持传 offset 增量追踪日志或 wait_seconds 短暂等待。"
    ),
    args_model=CommandStatusArgs,
    handler=command_status,
)

STOP_COMMAND_SPEC = ToolSpec(
    name="stop_command",
    description="终止指定 job_id 的后台长时间命令及其子进程树。",
    args_model=StopCommandArgs,
    handler=stop_command,
)
