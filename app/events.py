"""SSE 事件定义与序列化。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class Event:
    index: int
    type: str
    task_id: str
    timestamp: str
    data: dict[str, Any]

    def to_sse(self) -> str:
        payload = {
            "type": self.type,
            "task_id": self.task_id,
            "timestamp": self.timestamp,
            "data": self.data,
        }
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return f"id: {self.index}\ndata: {body}\n\n"
