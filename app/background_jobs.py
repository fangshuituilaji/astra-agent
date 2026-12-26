from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import time
from typing import Any, Callable
from uuid import uuid4

from app.events import utc_now_iso
from app.tools.commands import (
    _decode_output,
    _windows_no_window_kwargs,
    build_shell_program,
    terminate_process,
)


logger = logging.getLogger("myagent.jobs")

DEFAULT_LOG_TAIL_LINES = 80
MAX_LOG_READ_BYTES = 64 * 1024
MAX_INITIAL_WAIT_SECONDS = 10.0
MAX_STATUS_WAIT_SECONDS = 30.0
MAX_CONCURRENT_JOBS = 16


@dataclass
class BackgroundJob:
    job_id: str
    command: str
    workspace: str
    pid: int
    log_path: Path
    status: str = "running"
    exit_code: int | None = None
    started_at: str = field(default_factory=utc_now_iso)
    finished_at: str | None = None
    _started_monotonic: float = field(default_factory=time.monotonic, repr=False)
    _finished_monotonic: float | None = field(default=None, repr=False)
    _process: asyncio.subprocess.Process | None = field(default=None, repr=False)
    _monitor_task: asyncio.Task[None] | None = field(default=None, repr=False)
    _done_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    _stop_requested: bool = field(default=False, repr=False)

    @property
    def elapsed_seconds(self) -> float:
        end = self._finished_monotonic if self._finished_monotonic is not None else time.monotonic()
        return round(max(0.0, end - self._started_monotonic), 1)

    @property
    def log_bytes(self) -> int:
        try:
            return self.log_path.stat().st_size
        except OSError:
            return 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "command": self.command,
            "workspace": self.workspace,
            "pid": self.pid,
            "status": self.status,
            "exit_code": self.exit_code,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_seconds": self.elapsed_seconds,
            "log_bytes": self.log_bytes,
            "log_file": str(self.log_path),
        }


class BackgroundJobManager:
    def __init__(self, jobs_dir: Path) -> None:
        self.jobs_dir = Path(jobs_dir).resolve()
        self._jobs: dict[str, BackgroundJob] = {}

    def _running_count(self) -> int:
        return sum(1 for job in self._jobs.values() if job.status == "running")

    async def start(
        self,
        command: str,
        workspace: str,
        initial_wait: float = 1.0,
        *,
        on_started: Callable[[BackgroundJob], None] | None = None,
    ) -> BackgroundJob:
        if self._running_count() >= MAX_CONCURRENT_JOBS:
            raise RuntimeError(
                f"运行中的后台任务已达到上限（{MAX_CONCURRENT_JOBS} 个），请先停止不需要的任务。"
            )
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        job_id = f"job_{uuid4().hex[:10]}"
        log_path = self.jobs_dir / f"{job_id}.log"
        log_path.write_bytes(b"")

        if os.name == "nt":
            process = await asyncio.create_subprocess_exec(
                *build_shell_program(command),
                cwd=workspace,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                **_windows_no_window_kwargs(),
            )
        else:
            process = await asyncio.create_subprocess_shell(
                command,
                cwd=workspace,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
            )
        job = BackgroundJob(
            job_id=job_id,
            command=command,
            workspace=workspace,
            pid=process.pid,
            log_path=log_path,
            _process=process,
        )
        self._jobs[job_id] = job
        if on_started is not None:
            on_started(job)
        job._monitor_task = asyncio.create_task(
            self._monitor_job(job), name=f"myagent-bg-{job_id}"
        )
        logger.info("后台任务已启动 job=%s pid=%s workspace=%s", job_id, process.pid, workspace)

        wait_sec = max(0.0, min(float(initial_wait), MAX_INITIAL_WAIT_SECONDS))
        if wait_sec > 0:
            try:
                await asyncio.wait_for(job._done_event.wait(), timeout=wait_sec)
            except asyncio.TimeoutError:
                pass
        return job

    async def _monitor_job(self, job: BackgroundJob) -> None:
        process = job._process
        assert process is not None
        try:
            if process.stdout is not None:
                with open(job.log_path, "ab") as handle:
                    while True:
                        chunk = await process.stdout.read(8192)
                        if not chunk:
                            break
                        handle.write(chunk)
                        handle.flush()
            code = await process.wait()
        except asyncio.CancelledError:
            await terminate_process(process)
            code = process.returncode
            job._stop_requested = True
            raise
        except Exception:
            logger.warning("后台任务日志读取异常 job=%s", job.job_id, exc_info=True)
            with contextlib.suppress(Exception):
                await terminate_process(process)
            with contextlib.suppress(Exception):
                await asyncio.wait_for(process.wait(), timeout=2.0)
            code = process.returncode if process.returncode is not None else -1
        finally:
            job.exit_code = code
            job.finished_at = utc_now_iso()
            job._finished_monotonic = time.monotonic()
            if job._stop_requested:
                job.status = "stopped"
            elif code == 0:
                job.status = "completed"
            else:
                job.status = "failed"
            job._done_event.set()
            logger.info(
                "后台任务结束 job=%s status=%s exit_code=%s",
                job.job_id,
                job.status,
                job.exit_code,
            )

    def get(self, job_id: str) -> BackgroundJob | None:
        return self._jobs.get((job_id or "").strip())

    def list_jobs(self) -> list[dict[str, Any]]:
        ordered = sorted(
            self._jobs.values(),
            key=lambda item: item._started_monotonic,
            reverse=True,
        )
        return [item.snapshot() for item in ordered]

    async def wait(self, job_id: str, wait_seconds: float = 0.0) -> BackgroundJob | None:
        job = self.get(job_id)
        if job is None:
            return None
        wait_sec = max(0.0, min(float(wait_seconds), MAX_STATUS_WAIT_SECONDS))
        if wait_sec > 0 and job.status == "running":
            try:
                await asyncio.wait_for(job._done_event.wait(), timeout=wait_sec)
            except asyncio.TimeoutError:
                pass
        return job

    def read_log(
        self,
        job_id: str,
        *,
        tail_lines: int = DEFAULT_LOG_TAIL_LINES,
        offset: int | None = None,
        max_bytes: int = MAX_LOG_READ_BYTES,
    ) -> dict[str, Any]:
        job = self.get(job_id)
        if job is None:
            raise KeyError(f"后台任务不存在：{job_id}")
        limit = max(1024, min(int(max_bytes), MAX_LOG_READ_BYTES))
        total_bytes = job.log_bytes
        if not job.log_path.is_file() or total_bytes == 0:
            return {
                "output": "",
                "next_offset": 0,
                "total_bytes": 0,
                "truncated": False,
                "encoding": "utf-8",
            }

        if offset is not None:
            start = max(0, min(int(offset), total_bytes))
            with open(job.log_path, "rb") as handle:
                handle.seek(start)
                raw = handle.read(limit + 1)
            truncated = len(raw) > limit
            raw = raw[:limit]
            text, encoding = _decode_output(raw)
            return {
                "output": text,
                "next_offset": start + len(raw),
                "total_bytes": total_bytes,
                "truncated": truncated,
                "encoding": encoding,
            }

        read_start = max(0, total_bytes - limit)
        with open(job.log_path, "rb") as handle:
            handle.seek(read_start)
            raw = handle.read(limit)
        truncated = read_start > 0
        text, encoding = _decode_output(raw)
        lines = text.splitlines()
        clamped_lines = max(1, min(int(tail_lines), 1000))
        if len(lines) > clamped_lines:
            lines = lines[-clamped_lines:]
            truncated = True
        output = "\n".join(lines)
        if text.endswith("\r\n"):
            output += "\r\n"
        elif text.endswith(("\n", "\r")):
            output += text[-1]
        return {
            "output": output,
            "next_offset": total_bytes,
            "total_bytes": total_bytes,
            "truncated": truncated,
            "encoding": encoding,
        }

    async def stop(self, job_id: str) -> BackgroundJob:
        job = self.get(job_id)
        if job is None:
            raise KeyError(f"后台任务不存在：{job_id}")
        if job.status != "running":
            return job
        job._stop_requested = True
        if job._process is not None:
            await terminate_process(job._process)
        if job._monitor_task is not None and not job._monitor_task.done():
            try:
                await asyncio.wait_for(job._monitor_task, timeout=5.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                job._monitor_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await job._monitor_task
        job.status = "stopped"
        if job.finished_at is None:
            job.finished_at = utc_now_iso()
            job._finished_monotonic = time.monotonic()
        job._done_event.set()
        return job

    async def stop_all(self) -> None:
        running = [job.job_id for job in self._jobs.values() if job.status == "running"]
        for job_id in running:
            with contextlib.suppress(Exception):
                await self.stop(job_id)
