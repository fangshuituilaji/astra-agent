"""环境变量与运行配置。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"
_ENV_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Settings:
    """服务运行配置，来源于环境变量或项目根目录的 .env。"""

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
        return (
            "模型配置缺失：请在 .env 或环境变量中设置 "
            + "、".join(missing)
            + " 后重启服务。"
        )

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


def load_dotenv_into(
    target: dict[str, str],
    path: Path | None = None,
) -> None:
    """把 .env 中的配置写入 target，不覆盖已存在的非空环境变量。"""
    env_path = path or ENV_FILE
    if not env_path.is_file():
        return
    try:
        content = env_path.read_text(encoding="utf-8-sig")
    except OSError:
        return

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not _ENV_KEY_PATTERN.match(key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if not target.get(key):
            target[key] = value


def load_settings(env: dict[str, str] | None = None) -> Settings:
    """从环境变量加载配置；密钥不提供默认值。

    未传入 env 时会读取项目根目录的 .env，但真实环境变量优先。
    """
    if env is None:
        load_dotenv_into(os.environ)
        values: dict[str, str] = os.environ
    else:
        values = env
    return Settings(
        api_key=values.get("DEEPSEEK_API_KEY") or None,
        base_url=values.get("DEEPSEEK_BASE_URL") or None,
        model=values.get("DEEPSEEK_MODEL") or None,
        host=values.get("MYAGENT_HOST") or "127.0.0.1",
        port=_read_port(values.get("MYAGENT_PORT")),
    )
