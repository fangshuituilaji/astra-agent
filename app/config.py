"""环境变量与运行配置。"""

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
    """只读资源目录：打包后取解包目录，源码运行取项目根。"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()
    return PROJECT_ROOT


def data_root() -> Path:
    """程序目录：打包后取 exe 所在目录，源码运行取项目根。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return PROJECT_ROOT


def user_home_dir() -> Path:
    """用户持久化根目录：ASTRA_HOME 优先，兼容 MYAGENT_HOME，默认 ~/.astra。"""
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
    """新品牌变量优先；仅旧变量存在时用于兼容。"""
    return (
        os.environ.get(new_name, "").strip()
        or os.environ.get(legacy_name, "").strip()
    )


def user_global_skills_dir() -> Path:
    """全局 Skills 目录：默认 ~/.agents/skills（兼容新旧变量覆盖）。"""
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
    """读取用户 config.json；缺失或损坏时返回空字典。"""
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
    """原子合并写入用户 config.json，保留未修改字段。"""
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
    """旧版桌面端数据目录（%LOCALAPPDATA%\\MyAgent），仅用于首次平滑迁移。"""
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if not local_app_data:
        return None
    return (Path(local_app_data) / "MyAgent").resolve()


def migrate_legacy_user_files(home: Path | None = None) -> None:
    """从旧桌面目录与程序目录补齐缺失配置，不覆盖已有文件。"""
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
    """服务运行配置，来源于环境变量或项目根目录的 .env。"""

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

    未传入 env 时按优先级读取：真实环境变量 > ~/.astra/.env > 程序/项目目录 .env。
    """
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
    """将权限模式归一化为合法档位；未知或非字符串值回退至默认档位。"""
    if isinstance(value, str) and value in PERMISSION_MODES:
        return value
    return default if default in PERMISSION_MODES else PERMISSION_MODE_AUTO


def load_default_permission_mode(config_file: Path | None = None) -> str:
    """读取用户配置的新会话默认权限模式；缺失或损坏时回退 auto。"""
    config = load_user_config(config_file)
    return normalize_permission_mode(config.get("default_permission_mode"))


def save_default_permission_mode(
    mode: Any,
    config_file: Path | None = None,
) -> str:
    """校验并将新会话默认权限模式持久化到 config.json。"""
    if not isinstance(mode, str) or mode not in PERMISSION_MODES:
        raise ValueError("不支持的权限模式，仅允许 auto 或 bypass。")
    update_user_config({"default_permission_mode": mode}, config_file=config_file)
    return mode
