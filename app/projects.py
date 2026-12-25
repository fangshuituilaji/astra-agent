"""项目一级实体持久化：原子读写 ~/.astra/projects.json 并按归一化目录键去重。"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from app.events import utc_now_iso
from app.sessions import atomic_write_text, normalize_workspace_key
from app.tools.base import ToolError
from app.tools.files import resolve_workspace


logger = logging.getLogger("astra.projects")

PROJECTS_SCHEMA_VERSION = 1


class ProjectNotFoundError(Exception):
    """目标项目不在持久化项目与历史会话项目的并集中。"""


def validate_project_workspace(raw: Any) -> str:
    """校验项目目录并返回真实绝对路径，失败时抛出可读 ValueError。"""
    if not isinstance(raw, str):
        raise ValueError("工作目录必须是字符串。")
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("工作目录不能为空。")
    if "\x00" in cleaned:
        raise ValueError("工作目录包含非法空字符。")
    try:
        return resolve_workspace(cleaned)
    except ToolError as exc:
        raise ValueError(exc.message) from exc
    except (OSError, ValueError) as exc:
        raise ValueError(f"工作目录无效：{exc}") from exc


class ProjectStore:
    """管理 projects.json 中的项目记录，键为 normalize_workspace_key(workspace)。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def list_projects(self) -> list[dict[str, str]]:
        with self._lock:
            items = self._dedupe(self._read_items_locked())
        items.sort(
            key=lambda item: (item["created_at"], item["workspace_key"]),
            reverse=True,
        )
        return [dict(item) for item in items]

    def add(self, workspace: str) -> dict[str, str]:
        cleaned = str(workspace or "").strip()
        key = normalize_workspace_key(cleaned)
        if not key:
            raise ValueError("工作目录不能为空。")
        with self._lock:
            items = self._dedupe(self._read_items_locked())
            for item in items:
                if item["workspace_key"] == key:
                    return dict(item)
            record = {
                "workspace_key": key,
                "workspace": cleaned,
                "created_at": utc_now_iso(),
            }
            items.append(record)
            self._write_items_locked(items)
            return dict(record)

    def _read_items_locked(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("读取 projects.json 失败，按空项目列表处理：%s", exc)
            return []
        if isinstance(data, dict):
            raw_items = data.get("projects")
        elif isinstance(data, list):
            raw_items = data
        else:
            raw_items = None
        if not isinstance(raw_items, list):
            return []
        return [item for item in raw_items if isinstance(item, dict)]

    def _write_items_locked(self, items: list[dict[str, str]]) -> None:
        payload = {
            "version": PROJECTS_SCHEMA_VERSION,
            "projects": items,
        }
        atomic_write_text(
            self.path,
            json.dumps(payload, ensure_ascii=False, indent=2),
        )

    @staticmethod
    def _dedupe(raw_items: list[dict[str, Any]]) -> list[dict[str, str]]:
        seen: dict[str, dict[str, str]] = {}
        for raw in raw_items:
            workspace = str(raw.get("workspace") or "").strip()
            if not workspace:
                continue
            key = normalize_workspace_key(workspace)
            if not key or key in seen:
                continue
            seen[key] = {
                "workspace_key": key,
                "workspace": workspace,
                "created_at": str(raw.get("created_at") or ""),
            }
        return list(seen.values())
