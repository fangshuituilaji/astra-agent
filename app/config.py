"""环境变量与运行配置。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    """服务运行配置，全部来源于环境变量。"""

    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None
    host: str = "127.0.0.1"
    port: int = 8000

    @property
    def model_ready(self) -> bool:
        return bool(self.api_key and self.base_url and self.model)

    @property
    def config_error(self) -> str | None:
        """返回可读的配置缺失说明，不包含任何密钥内容。"""
        missing = []
        if not self.api_key:
            missing.append("DEEPSEEK_API_KEY")
        if not self.base_url:
            missing.append("DEEPSEEK_BASE_URL")
        if not self.model:
            missing.append("DEEPSEEK_MODEL")
        if not missing:
            return None
        return "模型配置缺失：请设置环境变量 " + "、".join(missing) + " 后重启服务。"

    @property
    def model_label(self) -> str:
        return self.model or "未配置"


def _read_port(raw: str | None) -> int:
    if raw is None or not raw.strip():
        return 8000
    try:
        port = int(raw)
    except ValueError as exc:
        raise ValueError("MYAGENT_PORT 必须是整数端口号。") from exc
    if not 1 <= port <= 65535:
        raise ValueError("MYAGENT_PORT 必须在 1-65535 之间。")
    return port


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """从环境变量加载配置；密钥不提供默认值。"""
    values = os.environ if env is None else env
    return Settings(
        api_key=values.get("DEEPSEEK_API_KEY") or None,
        base_url=values.get("DEEPSEEK_BASE_URL") or None,
        model=values.get("DEEPSEEK_MODEL") or None,
        host=values.get("MYAGENT_HOST") or "127.0.0.1",
        port=_read_port(values.get("MYAGENT_PORT")),
    )
