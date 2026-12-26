from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODES
from app.sessions import atomic_write_text


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LEGACY_HOME_DIR_NAME = ".myagent"
USER_HOME_DIR_NAME = ".astra"


def resource_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()
    return PROJECT_ROOT


def data_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return PROJECT_ROOT


def user_home_dir() -> Path:
    override = _setting("ASTRA_HOME", "MYAGENT_HOME")
    if override:
        return Path(override).expanduser().resolve()
    home = Path.home().resolve()
    target = home / USER_HOME_DIR_NAME
    legacy = home / LEGACY_HOME_DIR_NAME
    if not target.exists() and legacy.is_dir():
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(legacy, target, symlinks=True)
        except FileExistsError:
            pass
    return target


def _setting(new_name: str, legacy_name: str) -> str:
    return (
        os.environ.get(new_name, "").strip()
        or os.environ.get(legacy_name, "").strip()
    )


def user_global_skills_dir() -> Path:
    override = _setting("ASTRA_SKILLS_DIR", "MYAGENT_SKILLS_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".agents" / "skills").resolve()


def user_env_file(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / ".env"


def user_config_file(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / "config.json"


def user_sessions_dir(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / "sessions"


def user_logs_dir(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / "logs"


def user_webview_dir(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / "webview"


def user_attachments_dir(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / "attachments"


def user_jobs_dir(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / "jobs"


def user_mcp_config_file(home: Path | None = None) -> Path:
    return (home or user_home_dir()) / "mcp.json"


def load_user_config(config_file: Path | None = None) -> dict[str, Any]:
    target = config_file or user_config_file()
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def update_user_config(
    updates: dict[str, Any],
    config_file: Path | None = None,
) -> dict[str, Any]:
    target = config_file or user_config_file()
    current = load_user_config(target)
    merged = dict(current)
    for key, value in updates.items():
        if value is None:
            merged.pop(key, None)
        else:
            merged[key] = value
    serialized = json.dumps(merged, ensure_ascii=False, indent=2)
    atomic_write_text(target, serialized)
    return merged


def legacy_desktop_dir() -> Path | None:
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if not local_app_data:
        return None
    return (Path(local_app_data) / "MyAgent").resolve()


def migrate_legacy_user_files(home: Path | None = None) -> None:
    target = home or user_home_dir()
    target.mkdir(parents=True, exist_ok=True)
    target_config = user_config_file(target)
    if not target_config.is_file():
        legacy = legacy_desktop_dir()
        legacy_config = legacy / "config.json" if legacy else None
        if legacy_config and legacy_config.is_file():
            try:
                shutil.copy2(legacy_config, target_config)
            except OSError:
                pass
    target_env = user_env_file(target)
    if not target_env.is_file():
        fallback_env = data_root() / ".env"
        if fallback_env.is_file() and fallback_env.resolve() != target_env.resolve():
            try:
                shutil.copy2(fallback_env, target_env)
            except OSError:
                pass


RESOURCE_ROOT = resource_root()
DATA_ROOT = data_root()
ENV_FILE = DATA_ROOT / ".env"
_ENV_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_REASONING_EFFORTS = ("low", "high", "max")


@dataclass(frozen=True)
class Settings:
    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None
    host: str = "127.0.0.1"
    port: int = 8000
    reasoning_effort: str = "high"
    thinking_summary_enabled: bool = True
    thinking_summary_threshold: int = 100
    thinking_summary_chunk_chars: int = 600
    thinking_summary_max_chars: int = 40
    thinking_summary_timeout_seconds: float = 30.0
    thinking_summary_concurrency: int = 3
    compaction_model: str | None = None
    title_model: str | None = None

    @property
    def summary_model(self) -> None:
        return None
    magpie_enabled: bool = False
    magpie_base_url: str | None = None
    magpie_api_key: str | None = None
    magpie_gateway_file: str | None = None

    @property
    def model_ready(self) -> bool:
        return bool(self.api_key and self.base_url and self.model)

    @property
    def config_error(self) -> str | None:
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
            "模型配置缺失：请在 ~/.astra/.env 或环境变量中设置 "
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
        raise ValueError("ASTRA_PORT 必须是整数端口号。") from exc
    if not 1 <= port <= 65535:
        raise ValueError("ASTRA_PORT 必须在 1-65535 之间。")
    return port


def _read_int(
    raw: str | None,
    default: int,
    name: str,
    minimum: int = 1,
) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 必须是整数。") from exc
    if value < minimum:
        raise ValueError(f"{name} 必须大于等于 {minimum}。")
    return value


def _read_float(
    raw: str | None,
    default: float,
    name: str,
) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 必须是数字。") from exc
    if value <= 0:
        raise ValueError(f"{name} 必须大于 0。")
    return value


def _read_bool(raw: str | None, default: bool, name: str) -> bool:
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{name} 必须是布尔值（true/false）。")


def _read_effort(raw: str | None) -> str:
    if raw is None or not raw.strip():
        return "high"
    value = raw.strip().lower()
    if value not in _REASONING_EFFORTS:
        raise ValueError(
            "DEEPSEEK_REASONING_EFFORT 必须是 low、high 或 max。"
        )
    return value


def load_dotenv_into(
    target: dict[str, str],
    path: Path | None = None,
) -> None:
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
    if env is None:
        load_dotenv_into(os.environ, user_env_file())
        load_dotenv_into(os.environ, ENV_FILE)
        values: dict[str, str] = os.environ
        default_magpie_enabled = True
    else:
        values = env
        default_magpie_enabled = bool(
            (values.get("MAGPIE_BASE_URL") or "").strip()
            or (values.get("MAGPIE_GATEWAY_FILE") or "").strip()
        )
    chunk_chars = _read_int(
        values.get("THINKING_SUMMARY_CHUNK_CHARS"),
        600,
        "THINKING_SUMMARY_CHUNK_CHARS",
        minimum=101,
    )
    magpie_enabled = _read_bool(
        values.get("MAGPIE_ENABLED"),
        default_magpie_enabled,
        "MAGPIE_ENABLED",
    )
    return Settings(
        api_key=values.get("DEEPSEEK_API_KEY") or None,
        base_url=values.get("DEEPSEEK_BASE_URL") or None,
        model=values.get("DEEPSEEK_MODEL") or None,
        host=(values.get("ASTRA_HOST") or values.get("MYAGENT_HOST") or "127.0.0.1"),
        port=_read_port(values.get("ASTRA_PORT") or values.get("MYAGENT_PORT")),
        reasoning_effort=_read_effort(values.get("DEEPSEEK_REASONING_EFFORT")),
        thinking_summary_enabled=_read_bool(
            values.get("THINKING_SUMMARY_ENABLED"),
            True,
            "THINKING_SUMMARY_ENABLED",
        ),
        thinking_summary_threshold=_read_int(
            values.get("THINKING_SUMMARY_THRESHOLD"),
            100,
            "THINKING_SUMMARY_THRESHOLD",
        ),
        thinking_summary_chunk_chars=chunk_chars,
        thinking_summary_max_chars=_read_int(
            values.get("THINKING_SUMMARY_MAX_CHARS"),
            40,
            "THINKING_SUMMARY_MAX_CHARS",
        ),
        thinking_summary_timeout_seconds=_read_float(
            values.get("THINKING_SUMMARY_TIMEOUT_SECONDS"),
            30.0,
            "THINKING_SUMMARY_TIMEOUT_SECONDS",
        ),
        thinking_summary_concurrency=_read_int(
            values.get("THINKING_SUMMARY_CONCURRENCY"),
            3,
            "THINKING_SUMMARY_CONCURRENCY",
        ),
        compaction_model=(
            (values.get("COMPACTION_MODEL") or "").strip()
            or (values.get("THINKING_SUMMARY_MODEL") or "").strip()
            or None
        ),
        title_model=(values.get("TITLE_MODEL") or "").strip() or None,
        magpie_enabled=magpie_enabled,
        magpie_base_url=(values.get("MAGPIE_BASE_URL") or "").strip() or None,
        magpie_api_key=(values.get("MAGPIE_API_KEY") or "").strip() or None,
        magpie_gateway_file=(values.get("MAGPIE_GATEWAY_FILE") or "").strip() or None,
    )


def normalize_permission_mode(
    value: Any,
    *,
    default: str = PERMISSION_MODE_AUTO,
) -> str:
    if isinstance(value, str) and value in PERMISSION_MODES:
        return value
    return default if default in PERMISSION_MODES else PERMISSION_MODE_AUTO


def load_default_permission_mode(config_file: Path | None = None) -> str:
    config = load_user_config(config_file)
    return normalize_permission_mode(config.get("default_permission_mode"))


def save_default_permission_mode(
    mode: Any,
    config_file: Path | None = None,
) -> str:
    if not isinstance(mode, str) or mode not in PERMISSION_MODES:
        raise ValueError("不支持的权限模式，仅允许 auto 或 bypass。")
    update_user_config({"default_permission_mode": mode}, config_file=config_file)
    return mode
