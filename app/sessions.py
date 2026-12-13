"""会话持久化存储：按独立 JSON 文件保存在用户 ~/.myagent/sessions/ 目录。"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from pathlib import Path
from typing import Any
from uuid import uuid4


logger = logging.getLogger("myagent.sessions")

SESSION_SCHEMA_VERSION = 1
_SAFE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def is_valid_session_id(session_id: str) -> bool:
    return bool(session_id and _SAFE_SESSION_ID_RE.match(session_id))


def normalize_workspace_key(workspace: str) -> str:
    """将工作目录归一化为跨大小写/斜杠一致的分组键。"""
    cleaned = (workspace or "").strip()
    if not cleaned:
        return ""
    return os.path.normcase(os.path.normpath(cleaned))


def workspace_display_name(workspace: str) -> str:
    """返回工作目录的友好分组名（末级目录名，盘符根目录回退原路径）。"""
    cleaned = (workspace or "").strip()
    if not cleaned:
        return "未指定工作目录"
    path = Path(cleaned)
    return path.name or cleaned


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
        elif item.get("kind") == "thinking" and item.get("summary_status") == "streaming":
            item["summary_status"] = "stopped"
        cleaned.append(item)
    return cleaned


class SessionStore:
    """管理 ~/.myagent/sessions/ 下的持久化会话文件。"""

    def __init__(self, sessions_dir: Path) -> None:
        self.sessions_dir = Path(sessions_dir).resolve()

    def _path_for(self, session_id: str) -> Path:
        if not is_valid_session_id(session_id):
            raise ValueError(f"非法会话 ID：{session_id}")
        return self.sessions_dir / f"{session_id}.json"

    def save_record(self, payload: dict[str, Any]) -> Path:
        session_id = str(payload.get("id") or "")
        target = self._path_for(session_id)
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "version": SESSION_SCHEMA_VERSION,
            **payload,
        }
        tmp = self.sessions_dir / f".{session_id}.{os.getpid()}.{uuid4().hex}.tmp"
        serialized = json.dumps(record, ensure_ascii=False, indent=2)
        try:
            tmp.write_text(serialized, encoding="utf-8")
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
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

    def _read_file(self, path: Path) -> dict[str, Any] | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("跳过损坏的会话文件：%s", path.name)
            return None
        if not isinstance(data, dict):
            return None
        session_id = data.get("id")
        if not isinstance(session_id, str) or not is_valid_session_id(session_id):
            return None
        if not isinstance(data.get("messages"), list):
            data["messages"] = []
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
    """按工作目录归类会话，组内和组间均按最近更新时间倒序排列。"""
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

    groups = list(groups_map.values())
    # 当不同路径拥有相同的末级目录名时，附带父目录名便于区分。
    label_counts: dict[str, int] = {}
    for group in groups:
        label = group["label"]
        label_counts[label] = label_counts.get(label, 0) + 1
    for group in groups:
        if label_counts.get(group["label"], 0) > 1 and group["workspace"]:
            parent_name = Path(group["workspace"]).parent.name
            if parent_name:
                group["label"] = f"{parent_name}/{group['label']}"

    for group in groups:
        group["sessions"].sort(
            key=lambda item: (
                str(item.get("updated_at") or ""),
                str(item.get("created_at") or ""),
            ),
            reverse=True,
        )
    groups.sort(key=lambda item: item["updated_at"], reverse=True)
    return groups
