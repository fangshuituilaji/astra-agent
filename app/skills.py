"""Skills 技能发现、YAML frontmatter 解析、渐进式披露索引与安全边界管理。"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path, PureWindowsPath
from typing import Any

import yaml

from app.config import load_user_config, update_user_config, user_config_file, user_global_skills_dir
from app.tools.base import ToolError


MAX_SKILL_FILE_BYTES = 256 * 1024
MAX_SKILL_RESOURCES = 200
SCOPE_GLOBAL = "global"
SCOPE_PROJECT = "project"
_SENSITIVE_ENV_ALLOWED = frozenset({".env.example", ".env.sample", ".env.template"})
_IGNORED_RESOURCE_DIRS = frozenset({".git", "__pycache__", ".hg", ".svn"})
_IGNORED_RESOURCE_FILES = frozenset({".ds_store", "thumbs.db"})
_REPARSE_TAG_MOUNT_POINT = 0xA0000003
_REPARSE_TAG_SYMLINK = 0xA000000C


@dataclass(frozen=True)
class SkillDefinition:
    """单个已发现技能的元数据、根目录边界与运行状态。"""

    name: str
    description: str
    scope: str
    dir_name: str
    root_dir: Path
    skill_md_path: Path
    resources: tuple[str, ...] = ()
    enabled: bool = True
    error: str | None = None
    license: str | None = None
    compatibility: str | None = None
    allowed_tools: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return not self.error

    @property
    def is_active(self) -> bool:
        return self.enabled and self.is_valid

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "scope": self.scope,
            "dir_name": self.dir_name,
            "enabled": self.enabled,
            "resource_count": len(self.resources),
            "resources": list(self.resources),
            "error": self.error,
            "license": self.license,
            "compatibility": self.compatibility,
            "allowed_tools": self.allowed_tools,
        }


def _is_sensitive_segment(segment: str) -> bool:
    low = segment.strip().lower()
    if not low:
        return False
    return low == ".env" or (
        low.startswith(".env.") and low not in _SENSITIVE_ENV_ALLOWED
    )


def _has_sensitive_part(raw_path: str) -> bool:
    normalized = str(raw_path or "").replace("\\", "/")
    return any(_is_sensitive_segment(part) for part in normalized.split("/"))


def _is_within_root(root_real: str, target_real: str) -> bool:
    root_key = os.path.normcase(root_real)
    target_key = os.path.normcase(target_real)
    try:
        return os.path.commonpath([root_key, target_key]) == root_key
    except ValueError:
        return False


def _decode_bounded_utf8_text(data: bytes, truncated: bool) -> tuple[str, str]:
    """解码技能文本；若截断在多字节 UTF-8 字符中间则回退边界，保证 UTF-8 字节数不超限。"""
    has_bom = data.startswith(b"\xef\xbb\xbf")
    encoding = "utf-8-sig" if has_bom else "utf-8"
    if truncated:
        for trim in range(0, min(4, len(data))):
            candidate = data[: len(data) - trim] if trim else data
            try:
                return candidate.decode(encoding), encoding
            except UnicodeDecodeError as exc:
                if exc.start >= len(candidate) - 4:
                    continue
                break
    else:
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            pass

    try:
        text = data.decode("gbk")
        return text, "gbk"
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
        return text, "utf-8 (replaced)"


def read_bounded_skill_text(
    file_path: Path, max_bytes: int = MAX_SKILL_FILE_BYTES
) -> tuple[str, str, int, bool]:
    """以字节上限安全读取技能文本文件，超限时截断并标记 truncated。"""
    stat = os.stat(file_path)
    with open(file_path, "rb") as handle:
        raw = handle.read(max_bytes + 1)
    truncated = len(raw) > max_bytes or stat.st_size > max_bytes
    raw = raw[:max_bytes]
    text, encoding = _decode_bounded_utf8_text(raw, truncated)
    if truncated and len(text.encode("utf-8")) > max_bytes:
        # 极少数非 UTF-8 编码解码后 UTF-8 变长时，继续按字符收窄至字节上限以内
        while text and len(text.encode("utf-8")) > max_bytes:
            text = text[:-1]
    return text, encoding, stat.st_size, truncated


def resolve_skill_resource_path(
    skill: SkillDefinition,
    raw_path: str,
    *,
    bypass_permissions: bool = False,
) -> tuple[Path, str]:
    """解析并校验技能附带资源路径；Bypass 模式下允许绝对/父级路径与 .env 敏感文件。"""
    if not raw_path or not raw_path.strip():
        raise ToolError("invalid_path", "资源路径不能为空。")
    cleaned = raw_path.strip()
    if "\x00" in cleaned:
        raise ToolError("invalid_path", "资源路径包含非法空字符。", {"path": raw_path})

    root_real = os.path.realpath(os.path.abspath(str(skill.root_dir)))
    is_abs_input = (
        os.path.isabs(cleaned)
        or cleaned.startswith(("/", "\\"))
        or PureWindowsPath(cleaned).is_absolute()
        or (len(cleaned) >= 2 and cleaned[1] == ":")
    )

    if bypass_permissions:
        candidate = (
            cleaned if is_abs_input else os.path.abspath(os.path.join(root_real, cleaned))
        )
        resolved = os.path.realpath(os.path.abspath(candidate))
        if os.path.normcase(resolved) == os.path.normcase(root_real):
            raise ToolError(
                "not_a_file",
                "目标路径是技能根目录本身，请指定具体文件相对路径。",
                {"name": skill.name, "path": raw_path},
            )
        display = (
            os.path.relpath(resolved, root_real).replace(os.sep, "/")
            if _is_within_root(root_real, resolved)
            else resolved
        )
        return Path(resolved), display

    if is_abs_input:
        raise ToolError(
            "path_outside_skill",
            "禁止使用绝对路径读取技能资源，必须提供相对技能根目录的路径。",
            {"name": skill.name, "path": raw_path},
        )

    if _has_sensitive_part(cleaned):
        raise ToolError(
            "forbidden_path",
            "出于安全边界限制，禁止读取 .env 敏感文件。",
            {"name": skill.name, "path": raw_path},
        )

    candidate = os.path.abspath(os.path.join(root_real, cleaned))
    resolved = os.path.realpath(candidate)

    if not _is_within_root(root_real, resolved):
        raise ToolError(
            "path_outside_skill",
            "目标路径超出技能根目录边界，已拒绝访问。",
            {"name": skill.name, "path": raw_path},
        )

    if os.path.normcase(resolved) == os.path.normcase(root_real):
        raise ToolError(
            "not_a_file",
            "目标路径是技能根目录本身，请指定具体文件相对路径。",
            {"name": skill.name, "path": raw_path},
        )

    rel_display = os.path.relpath(resolved, root_real).replace(os.sep, "/")
    if _has_sensitive_part(rel_display):
        raise ToolError(
            "forbidden_path",
            "出于安全边界限制，禁止读取 .env 敏感文件。",
            {"name": skill.name, "path": raw_path},
        )

    return Path(resolved), rel_display


def _is_link_like_entry(entry: os.DirEntry) -> bool:
    """判断目录项是否为符号链接或 NTFS 联接点；只读目录项自带属性，不触发路径解析。"""
    try:
        if entry.is_symlink():
            return True
        stat_result = entry.stat(follow_symlinks=False)
    except OSError:
        return False
    return getattr(stat_result, "st_reparse_tag", 0) in (
        _REPARSE_TAG_MOUNT_POINT,
        _REPARSE_TAG_SYMLINK,
    )


def _collect_skill_resources(root_real: Path) -> tuple[str, ...]:
    """枚举技能根目录内的附带资源相对路径，自动跳过逃逸软链、SKILL.md 与 .env。

    仅对符号链接/联接点解析真实路径做边界与环检测，普通目录项直接继承父目录边界，
    避免在 Windows 上对每个文件调用 realpath（单次约数毫秒，超大技能会冻结事件循环）；
    资源清单最多列出 MAX_SKILL_RESOURCES 条，防止超大技能目录拖垮状态接口。
    """
    root_str = os.path.realpath(os.path.abspath(str(root_real)))
    visited_dirs: set[str] = {os.path.normcase(root_str)}
    resources: list[str] = []
    pending: list[tuple[str, str, str]] = [(root_str, "", root_str)]

    while pending and len(resources) < MAX_SKILL_RESOURCES:
        dir_path, rel_prefix, dir_real = pending.pop()
        try:
            with os.scandir(dir_path) as iterator:
                entries = sorted(iterator, key=lambda item: item.name.lower())
        except OSError:
            continue
        sub_dirs: list[tuple[str, str, str]] = []
        for entry in entries:
            name = entry.name
            rel = f"{rel_prefix}{name}"
            try:
                is_dir = entry.is_dir(follow_symlinks=True)
            except OSError:
                continue
            if is_dir:
                if name.lower() in _IGNORED_RESOURCE_DIRS or _is_sensitive_segment(name):
                    continue
                if _is_link_like_entry(entry):
                    sub_real = os.path.realpath(entry.path)
                    if not _is_within_root(root_str, sub_real):
                        continue
                else:
                    # 普通目录项不解析链接：父目录已校验在根内，真实路径可直接拼接
                    sub_real = os.path.join(dir_real, name)
                sub_key = os.path.normcase(sub_real)
                if sub_key in visited_dirs:
                    continue
                visited_dirs.add(sub_key)
                sub_dirs.append((entry.path, f"{rel}/", sub_real))
                continue
            if name.lower() in _IGNORED_RESOURCE_FILES:
                continue
            if _is_link_like_entry(entry):
                file_real = os.path.realpath(entry.path)
                if not _is_within_root(root_str, file_real):
                    continue
            if rel == "SKILL.md" or _has_sensitive_part(rel):
                continue
            resources.append(rel)
            if len(resources) >= MAX_SKILL_RESOURCES:
                break
        else:
            # 逆序入栈保证与排序后的目录遍历顺序一致（结果确定、可复现）
            pending.extend(reversed(sub_dirs))

    resources.sort(key=lambda item: (item.lower(), item))
    return tuple(resources)


def _parse_skill_md(
    skill_md_path: Path, dir_name: str
) -> tuple[dict[str, Any], str | None]:
    """解析 SKILL.md 的 YAML frontmatter；异常时返回可读错误而不抛出。"""
    try:
        raw_text = skill_md_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return {"name": dir_name, "description": ""}, f"无法读取 SKILL.md：{exc}"

    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        return (
            {"name": dir_name, "description": ""},
            "缺少 YAML frontmatter（文件须以 --- 开头）。",
        )

    close_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            close_idx = idx
            break
    if close_idx is None:
        return (
            {"name": dir_name, "description": ""},
            "YAML frontmatter 缺少闭合分隔线 ---。",
        )

    fm_source = "\n".join(lines[1:close_idx])
    try:
        parsed = yaml.safe_load(fm_source)
    except yaml.YAMLError as exc:
        return (
            {"name": dir_name, "description": ""},
            f"YAML frontmatter 解析失败：{exc}",
        )

    if not isinstance(parsed, dict):
        return (
            {"name": dir_name, "description": ""},
            "YAML frontmatter 必须是键值映射对象。",
        )

    raw_name = parsed.get("name")
    if raw_name is None:
        name = dir_name
    elif isinstance(raw_name, (str, int, float)) and str(raw_name).strip():
        name = str(raw_name).strip()
    else:
        return (
            {"name": dir_name, "description": ""},
            "YAML frontmatter 的 name 字段无效。",
        )

    raw_desc = parsed.get("description")
    if not isinstance(raw_desc, str) or not raw_desc.strip():
        return (
            {"name": name, "description": ""},
            "缺少有效的 description 字段。",
        )

    raw_allowed = (
        parsed.get("allowed-tools")
        if "allowed-tools" in parsed
        else parsed.get("allowed_tools")
    )
    if isinstance(raw_allowed, list):
        allowed_tools = ", ".join(str(item).strip() for item in raw_allowed if str(item).strip()) or None
    elif raw_allowed is not None:
        allowed_tools = str(raw_allowed).strip() or None
    else:
        allowed_tools = None

    raw_license = parsed.get("license")
    license_str = str(raw_license).strip() if raw_license is not None else None
    raw_compat = parsed.get("compatibility")
    compat_str = str(raw_compat).strip() if raw_compat is not None else None
    raw_meta = parsed.get("metadata")
    metadata = dict(raw_meta) if isinstance(raw_meta, dict) else {}

    return (
        {
            "name": name,
            "description": raw_desc.strip(),
            "license": license_str or None,
            "compatibility": compat_str or None,
            "allowed_tools": allowed_tools,
            "metadata": metadata,
        },
        None,
    )


class SkillManager:
    """管理全局 ~/.agents/skills/ 与项目 <workspace>/skills/ 的扫描、覆盖与启停配置。"""

    def __init__(
        self,
        *,
        config_file: Path | str | None = None,
        global_skills_dir: Path | str | None = None,
    ) -> None:
        self.config_file = (
            Path(config_file).expanduser().resolve()
            if config_file is not None
            else user_config_file()
        )
        self._global_skills_dir_override = (
            Path(global_skills_dir).expanduser().resolve()
            if global_skills_dir is not None
            else None
        )

    @property
    def global_skills_dir(self) -> Path:
        if self._global_skills_dir_override is not None:
            return self._global_skills_dir_override
        return user_global_skills_dir()

    @staticmethod
    def project_skills_dir(workspace: str | Path | None) -> Path | None:
        cleaned = str(workspace or "").strip()
        if not cleaned:
            return None
        return (Path(cleaned).resolve() / "skills")

    def _load_disabled_names(self) -> set[str]:
        cfg = load_user_config(self.config_file)
        skills_cfg = cfg.get("skills")
        if not isinstance(skills_cfg, dict):
            return set()
        raw_disabled = skills_cfg.get("disabled")
        if not isinstance(raw_disabled, list):
            return set()
        return {
            str(item).strip()
            for item in raw_disabled
            if isinstance(item, str) and item.strip()
        }

    def _save_disabled_names(self, disabled: set[str]) -> None:
        cfg = load_user_config(self.config_file)
        raw_skills_cfg = cfg.get("skills")
        next_skills_cfg = dict(raw_skills_cfg) if isinstance(raw_skills_cfg, dict) else {}
        next_skills_cfg["disabled"] = sorted(disabled)
        update_user_config({"skills": next_skills_cfg}, config_file=self.config_file)

    def _scan_directory(
        self,
        root_dir: Path,
        *,
        scope: str,
        disabled_names: set[str],
    ) -> list[SkillDefinition]:
        if not root_dir.is_dir():
            return []
        try:
            entries = sorted(os.scandir(root_dir), key=lambda e: e.name.lower())
        except OSError:
            return []

        discovered: list[SkillDefinition] = []
        for entry in entries:
            try:
                if not entry.is_dir(follow_symlinks=True):
                    continue
            except OSError:
                continue

            entry_path = Path(entry.path)
            skill_md = entry_path / "SKILL.md"
            if not skill_md.is_file():
                continue

            root_real = Path(os.path.realpath(str(entry_path)))
            skill_md_real = Path(os.path.realpath(str(skill_md)))
            meta, error = _parse_skill_md(skill_md_real, entry.name)
            name = str(meta["name"])
            resources = _collect_skill_resources(root_real) if error is None else ()
            enabled = (error is None) and (name not in disabled_names)
            discovered.append(
                SkillDefinition(
                    name=name,
                    description=str(meta["description"]),
                    scope=scope,
                    dir_name=entry.name,
                    root_dir=root_real,
                    skill_md_path=skill_md_real,
                    resources=resources,
                    enabled=enabled,
                    error=error,
                    license=meta.get("license"),
                    compatibility=meta.get("compatibility"),
                    allowed_tools=meta.get("allowed_tools"),
                    metadata=dict(meta.get("metadata") or {}),
                )
            )
        return discovered

    def scan(self, workspace: str | Path | None = None) -> list[SkillDefinition]:
        """仅扫描全局 ~/.agents/skills 与项目 <workspace>/skills（绝不扫描 .agents 项目目录）。"""
        disabled_names = self._load_disabled_names()
        merged: dict[str, SkillDefinition] = {}

        for skill in self._scan_directory(
            self.global_skills_dir,
            scope=SCOPE_GLOBAL,
            disabled_names=disabled_names,
        ):
            merged[skill.name] = skill

        proj_dir = self.project_skills_dir(workspace)
        if proj_dir is not None and proj_dir.is_dir():
            for skill in self._scan_directory(
                proj_dir,
                scope=SCOPE_PROJECT,
                disabled_names=disabled_names,
            ):
                merged[skill.name] = skill

        return sorted(merged.values(), key=lambda item: (item.name.lower(), item.name))

    def list_skills(self, workspace: str | Path | None = None) -> list[dict[str, Any]]:
        return [skill.to_dict() for skill in self.scan(workspace)]

    def skills_payload(self, workspace: str | Path | None = None) -> dict[str, Any]:
        proj_dir = self.project_skills_dir(workspace)
        return {
            "skills": self.list_skills(workspace),
            "global_dir": str(self.global_skills_dir),
            "project_dir": str(proj_dir) if proj_dir is not None else "",
        }

    def refresh(self, workspace: str | Path | None = None) -> dict[str, Any]:
        return self.skills_payload(workspace)

    def prompt_index(self, workspace: str | Path | None = None) -> list[dict[str, str]]:
        """返回首轮 system_prompt 注入的最小元数据索引（仅 name、description、scope）。"""
        return [
            {
                "name": skill.name,
                "description": skill.description,
                "scope": skill.scope,
            }
            for skill in self.scan(workspace)
            if skill.is_active
        ]

    def get_skill(
        self, name: str, workspace: str | Path | None = None
    ) -> SkillDefinition | None:
        cleaned = (name or "").strip()
        if not cleaned:
            return None
        for skill in self.scan(workspace):
            if skill.name == cleaned:
                return skill
        return None

    def set_enabled(
        self,
        name: str,
        enabled: bool,
        workspace: str | Path | None = None,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str | None]:
        """更新指定技能的启停状态并原子写入 ~/.astra/config.json。"""
        cleaned = (name or "").strip()
        skills = self.scan(workspace)
        target = next((item for item in skills if item.name == cleaned), None)
        if target is None:
            return None, [s.to_dict() for s in skills], "not_found"
        if target.error and enabled:
            return (
                target.to_dict(),
                [s.to_dict() for s in skills],
                f"技能 `{cleaned}` 解析异常，无法启用：{target.error}",
            )

        disabled = self._load_disabled_names()
        if enabled:
            disabled.discard(cleaned)
        else:
            disabled.add(cleaned)
        self._save_disabled_names(disabled)

        refreshed = self.scan(workspace)
        updated = next((item for item in refreshed if item.name == cleaned), None)
        return (
            updated.to_dict() if updated is not None else None,
            [s.to_dict() for s in refreshed],
            None,
        )
