"""会话持久化存储：按独立 JSON 文件保存在用户 ~/.astra/sessions/ 目录。"""

from __future__ import annotations

import copy
import errno
import json
import logging
import ntpath
import os
import posixpath
import re
import time
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODES


logger = logging.getLogger("astra.sessions")

SESSION_SCHEMA_VERSION = 1
_SAFE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_RETRYABLE_WINERRORS = frozenset({5, 32})
_ATOMIC_REPLACE_MAX_ATTEMPTS = 10


def _is_retryable_os_error(exc: OSError) -> bool:
    """判断是否为 Windows 上常见的瞬时文件占用错误（Defender / 索引器 / 并发读）。"""
    if isinstance(exc, PermissionError):
        return True
    if getattr(exc, "winerror", None) in _RETRYABLE_WINERRORS:
        return True
    return getattr(exc, "errno", None) in (errno.EACCES, errno.EPERM)


def _backoff_sleep(attempt: int) -> None:
    delay = min(0.015 * (1.4**attempt), 0.12)
    time.sleep(delay)


def replace_with_retry(
    src: Path,
    dst: Path,
    *,
    max_attempts: int = _ATOMIC_REPLACE_MAX_ATTEMPTS,
) -> None:
    """带瞬时权限占用重试的原子替换，缓解 Windows 下 PermissionError。"""
    attempts = max(1, int(max_attempts))
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            if not _is_retryable_os_error(exc) or attempt + 1 >= attempts:
                raise
            _backoff_sleep(attempt)


def _atomic_write(
    target: Path,
    writer: Callable[[Path], None],
    *,
    max_attempts: int = _ATOMIC_REPLACE_MAX_ATTEMPTS,
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.{os.getpid()}.{uuid4().hex}.tmp"
    try:
        writer(tmp)
        replace_with_retry(tmp, target, max_attempts=max_attempts)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def atomic_write_text(
    target: Path,
    content: str,
    *,
    encoding: str = "utf-8",
    max_attempts: int = _ATOMIC_REPLACE_MAX_ATTEMPTS,
) -> None:
    """先写入唯一临时文件，再带重试原子替换目标文本文件。"""
    _atomic_write(
        target,
        lambda tmp: tmp.write_text(content, encoding=encoding),
        max_attempts=max_attempts,
    )


def atomic_write_bytes(
    target: Path,
    content: bytes,
    *,
    max_attempts: int = _ATOMIC_REPLACE_MAX_ATTEMPTS,
) -> None:
    """先写入唯一临时文件，再带重试原子替换目标二进制文件。"""
    _atomic_write(
        target,
        lambda tmp: tmp.write_bytes(content),
        max_attempts=max_attempts,
    )


def is_valid_session_id(session_id: str) -> bool:
    return bool(session_id and _SAFE_SESSION_ID_RE.match(session_id))


def normalize_workspace_key(workspace: str) -> str:
    """按路径自身语义归一化分组键，Windows 忽略大小写，POSIX 保留大小写。"""
    cleaned = (workspace or "").strip()
    if not cleaned:
        return ""
    if _is_windows_workspace(cleaned):
        return ntpath.normpath(cleaned).replace("/", "\\").lower()
    return posixpath.normpath(cleaned)


def _is_windows_workspace(workspace: str) -> bool:
    return bool(
        re.match(r"^[A-Za-z]:(?:[\\/]|$)", workspace)
        or workspace.startswith(("\\\\", "//"))
    )


def _workspace_path_parts(workspace: str) -> tuple[str, str]:
    """返回末级与父目录名，避免用宿主 Path 误解异系统路径。"""
    cleaned = (workspace or "").strip()
    if _is_windows_workspace(cleaned):
        path = ntpath.normpath(cleaned)
        return ntpath.basename(path) or path, ntpath.basename(ntpath.dirname(path))
    path = posixpath.normpath(cleaned)
    return posixpath.basename(path) or path, posixpath.basename(posixpath.dirname(path))


def workspace_display_name(workspace: str) -> str:
    """返回工作目录的友好分组名（末级目录名，盘符根目录回退原路径）。"""
    cleaned = (workspace or "").strip()
    if not cleaned:
        return "未指定工作目录"
    return _workspace_path_parts(cleaned)[0]


def fallback_session_title(prompt: str, max_chars: int = 18) -> str:
    """用首条用户输入生成保底简短标题。"""
    compact = re.sub(r"\s+", " ", (prompt or "").strip())
    if not compact:
        return "新会话"
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 1].rstrip() + "…"


def sanitize_loaded_transcript(transcript: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """加载历史会话时清理上次异常退出遗留的 running/streaming 状态。"""
    cleaned: list[dict[str, Any]] = []
    for raw in transcript:
        if not isinstance(raw, dict):
            continue
        item = copy.deepcopy(raw)
        if item.get("kind") == "tool" and item.get("status") == "running":
            item["status"] = "stopped"
            item["error"] = {"code": "stopped", "message": "上次运行已中断。"}
        elif item.get("kind") == "thinking":
            item.pop("summaries", None)
            item.pop("summary_status", None)
            if item.get("status") == "streaming":
                item["status"] = "stopped"
        cleaned.append(item)
    return cleaned


def repair_unclosed_tool_calls(
    messages: list[dict[str, Any]],
    *,
    code: str = "stopped",
    message: str = "上次运行已中断，工具调用未完成。",
) -> tuple[list[dict[str, Any]], bool]:
    """为尚未产生 role="tool" 回应的 assistant.tool_calls 按原序补齐结构化错误消息。"""
    if not isinstance(messages, list):
        return [], False

    repaired: list[dict[str, Any]] = []
    changed = False
    index = 0
    total = len(messages)

    while index < total:
        raw = messages[index]
        if not isinstance(raw, dict):
            changed = True
            index += 1
            continue

        item = copy.deepcopy(raw)
        repaired.append(item)
        index += 1

        if item.get("role") != "assistant":
            continue
        tool_calls = item.get("tool_calls")
        if not isinstance(tool_calls, list) or not tool_calls:
            continue

        expected_ids: list[str] = []
        for call in tool_calls:
            if not isinstance(call, dict):
                continue
            call_id = str(call.get("id") or "").strip()
            if call_id and call_id not in expected_ids:
                expected_ids.append(call_id)
        if not expected_ids:
            continue

        answered: set[str] = set()
        while index < total:
            nxt = messages[index]
            if not isinstance(nxt, dict):
                changed = True
                index += 1
                continue
            if nxt.get("role") != "tool":
                break
            nxt_copy = copy.deepcopy(nxt)
            repaired.append(nxt_copy)
            nxt_id = str(nxt_copy.get("tool_call_id") or "").strip()
            if nxt_id:
                answered.add(nxt_id)
            index += 1

        missing_ids = [call_id for call_id in expected_ids if call_id not in answered]
        if missing_ids:
            error_payload = json.dumps(
                {
                    "ok": False,
                    "data": {},
                    "error": {"code": code, "message": message},
                    "duration_ms": 0,
                },
                ensure_ascii=False,
            )
            for call_id in missing_ids:
                repaired.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": error_payload,
                    }
                )
            changed = True

    return repaired, changed


def sanitize_loaded_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """加载历史会话时修复异常中断遗留的未闭合 tool_call_id。"""
    repaired, _ = repair_unclosed_tool_calls(
        messages,
        code="stopped",
        message="上次运行已中断，工具调用未完成。",
    )
    return repaired


class SessionStore:
    """管理 ~/.astra/sessions/ 下的持久化会话文件。"""

    def __init__(self, sessions_dir: Path) -> None:
        self.sessions_dir = Path(sessions_dir).resolve()

    def _path_for(self, session_id: str) -> Path:
        if not is_valid_session_id(session_id):
            raise ValueError(f"非法会话 ID：{session_id}")
        return self.sessions_dir / f"{session_id}.json"

    def save_record(self, payload: dict[str, Any]) -> Path:
        session_id = str(payload.get("id") or "")
        target = self._path_for(session_id)
        record = {
            "version": SESSION_SCHEMA_VERSION,
            **payload,
        }
        # 使用紧凑 JSON 减少大历史会话体积与序列化/落盘耗时。
        serialized = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        atomic_write_text(target, serialized)
        return target

    def load_record(self, session_id: str) -> dict[str, Any] | None:
        if not is_valid_session_id(session_id):
            return None
        path = self._path_for(session_id)
        if not path.is_file():
            return None
        return self._read_file(path)

    def delete_record(self, session_id: str) -> bool:
        if not is_valid_session_id(session_id):
            return False
        path = self._path_for(session_id)
        if not path.is_file():
            return False
        try:
            path.unlink()
            return True
        except OSError:
            logger.warning("删除会话文件失败 id=%s", session_id, exc_info=True)
            return False

    def list_records(self) -> list[dict[str, Any]]:
        if not self.sessions_dir.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in self.sessions_dir.glob("*.json"):
            if path.name.startswith("."):
                continue
            record = self._read_file(path)
            if record is not None:
                records.append(record)
        records.sort(
            key=lambda item: (
                str(item.get("updated_at") or ""),
                str(item.get("created_at") or ""),
            ),
            reverse=True,
        )
        return records

    def list_summaries(self) -> list[dict[str, Any]]:
        """启动时仅提取侧栏摘要，跳过整段消息修复与深拷贝以降低启动峰值耗时。"""
        if not self.sessions_dir.is_dir():
            return []
        summaries: list[dict[str, Any]] = []
        for path in self.sessions_dir.glob("*.json"):
            if path.name.startswith("."):
                continue
            record = self._read_file(path, sanitize=False)
            if record is None:
                continue
            transcript = record.get("transcript")
            transcript_len = len(transcript) if isinstance(transcript, list) else 0
            tool_count = record.get("tool_count")
            if not isinstance(tool_count, int) or tool_count < 0:
                tool_count = sum(
                    1
                    for item in (transcript if isinstance(transcript, list) else [])
                    if isinstance(item, dict) and item.get("kind") == "tool"
                )
            raw_perm = record.get("permission_mode")
            permission_mode = (
                raw_perm
                if isinstance(raw_perm, str) and raw_perm in PERMISSION_MODES
                else PERMISSION_MODE_AUTO
            )
            summaries.append(
                {
                    "id": str(record.get("id") or ""),
                    "title": str(record.get("title") or "").strip() or "新会话",
                    "title_source": str(record.get("title_source") or "fallback"),
                    "workspace": str(record.get("workspace") or ""),
                    "permission_mode": permission_mode,
                    "created_at": str(record.get("created_at") or ""),
                    "updated_at": str(record.get("updated_at") or ""),
                    "tool_count": tool_count,
                    "message_count": transcript_len,
                }
            )
        summaries.sort(
            key=lambda item: (
                str(item.get("updated_at") or ""),
                str(item.get("created_at") or ""),
            ),
            reverse=True,
        )
        return summaries

    def _read_file(self, path: Path, *, sanitize: bool = True) -> dict[str, Any] | None:
        raw: str | None = None
        for attempt in range(6):
            try:
                raw = path.read_text(encoding="utf-8")
                break
            except OSError as exc:
                if _is_retryable_os_error(exc) and attempt + 1 < 6:
                    _backoff_sleep(attempt)
                    continue
                logger.warning("跳过损坏的会话文件：%s", path.name)
                return None
        if raw is None:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            logger.warning("跳过损坏的会话文件：%s", path.name)
            return None
        if not isinstance(data, dict):
            return None
        session_id = data.get("id")
        if not isinstance(session_id, str) or not is_valid_session_id(session_id):
            return None
        if not sanitize:
            return data
        if not isinstance(data.get("messages"), list):
            data["messages"] = []
        else:
            data["messages"] = sanitize_loaded_messages(data["messages"])
        if not isinstance(data.get("transcript"), list):
            data["transcript"] = []
        data["transcript"] = sanitize_loaded_transcript(data["transcript"])
        if not isinstance(data.get("subagents"), list):
            data["subagents"] = []
        else:
            from app.subagents import sanitize_loaded_subagents

            data["subagents"] = sanitize_loaded_subagents(data["subagents"])
        return data


def group_sessions_by_workspace(
    summaries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """按工作目录归类会话：组内按最近更新时间倒序；组间按项目建立时间倒序（不随会话活动换位）。"""
    groups_map: dict[str, dict[str, Any]] = {}
    for summary in summaries:
        workspace = str(summary.get("workspace") or "")
        key = normalize_workspace_key(workspace)
        group = groups_map.get(key)
        if group is None:
            group = {
                "workspace_key": key,
                "workspace": workspace,
                "label": workspace_display_name(workspace),
                "created_at": "",
                "updated_at": str(summary.get("updated_at") or ""),
                "sessions": [],
            }
            groups_map[key] = group
        elif not group["workspace"] and workspace:
            group["workspace"] = workspace
            group["label"] = workspace_display_name(workspace)
        group["sessions"].append(summary)
        item_updated = str(summary.get("updated_at") or "")
        if item_updated > group["updated_at"]:
            group["updated_at"] = item_updated
        item_created = str(summary.get("created_at") or "")
        if item_created and (not group["created_at"] or item_created < group["created_at"]):
            group["created_at"] = item_created

    groups = list(groups_map.values())
    _apply_workspace_labels(groups)
    for group in groups:
        group["sessions"].sort(
            key=lambda item: (
                str(item.get("updated_at") or ""),
                str(item.get("created_at") or ""),
            ),
            reverse=True,
        )
    groups.sort(key=lambda item: (item["created_at"], item["workspace_key"]), reverse=True)
    return groups


def _apply_workspace_labels(groups: list[dict[str, Any]]) -> None:
    """当不同路径拥有相同的末级目录名时，附带父目录名便于区分。"""
    label_counts: dict[str, int] = {}
    for group in groups:
        label = group["label"]
        label_counts[label] = label_counts.get(label, 0) + 1
    for group in groups:
        if label_counts.get(group["label"], 0) > 1 and group["workspace"]:
            parent_name = _workspace_path_parts(group["workspace"])[1]
            if parent_name:
                group["label"] = f"{parent_name}/{group['label']}"


def merge_projects_with_groups(
    persisted_projects: list[dict[str, Any]],
    summaries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """合并持久化项目与历史会话分组：持久化项目可 0 会话，组间按项目建立时间倒序。"""
    merged_by_key: dict[str, dict[str, Any]] = {}
    for group in group_sessions_by_workspace(summaries):
        entry = dict(group)
        entry["sessions"] = list(group["sessions"])
        entry["persisted"] = False
        merged_by_key[entry["workspace_key"]] = entry

    persisted_seen: set[str] = set()
    for raw in persisted_projects:
        workspace = str(raw.get("workspace") or "").strip()
        key = normalize_workspace_key(workspace or str(raw.get("workspace_key") or ""))
        if not key or key in persisted_seen:
            continue
        persisted_seen.add(key)
        created_at = str(raw.get("created_at") or "")
        existing = merged_by_key.get(key)
        if existing is not None:
            if workspace:
                existing["workspace"] = workspace
            if created_at:
                existing["created_at"] = created_at
            existing["persisted"] = True
        else:
            merged_by_key[key] = {
                "workspace_key": key,
                "workspace": workspace,
                "label": workspace_display_name(workspace),
                "created_at": created_at,
                "updated_at": created_at,
                "sessions": [],
                "persisted": True,
            }

    merged = list(merged_by_key.values())
    for item in merged:
        if item["workspace"]:
            item["label"] = workspace_display_name(item["workspace"])
    _apply_workspace_labels(merged)
    merged.sort(
        key=lambda item: (str(item.get("created_at") or ""), item["workspace_key"]),
        reverse=True,
    )
    return merged
