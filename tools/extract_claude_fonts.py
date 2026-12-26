from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEST = ROOT / "static" / "vendor" / "fonts"
WOFF2_MAGIC = b"wOF2"
NO_GRADE_MARKER = "no-grade"
FONT_PATTERNS = {
    "anthropic-sans-roman-var.woff2": re.compile(r"^AnthropicInterface-Variable-.+\.woff2$"),
    "anthropic-sans-italic-var.woff2": re.compile(r"^AnthropicInterface-Italic-Variable-.+\.woff2$"),
    "anthropic-mono-roman.woff2": re.compile(r"^AnthropicMono-Roman-Web.*\.woff2$"),
}
FONT_HINTS = {
    "anthropic-sans-roman-var.woff2": "AnthropicInterface-Variable-*.woff2，排除 -no-grade",
    "anthropic-sans-italic-var.woff2": "AnthropicInterface-Italic-Variable-*.woff2，排除 -no-grade",
    "anthropic-mono-roman.woff2": "AnthropicMono-Roman-Web*.woff2",
}
VERSION_PATTERN = re.compile(r"-(\d+(?:-\d+)+)(?:-no-grade)?\.")
INSTALL_VERSION_PATTERN = re.compile(r"(?:Claude_|app-)(\d+(?:\.\d+)*)")
APP_BUNDLE_ASAR_PATHS = (
    "app.asar",
    "resources/app.asar",
    "Contents/Resources/app.asar",
    "Resources/app.asar",
    "app/resources/app.asar",
)


class FontExtractionError(RuntimeError):
    pass


def _env_value(env: dict[str, str], *names: str) -> str:
    normalized = {str(key).lower(): value for key, value in env.items()}
    for name in names:
        value = normalized.get(name.lower())
        if value:
            return str(value)
    return ""


def _install_version(path: Path) -> tuple[int, ...]:
    best: tuple[int, ...] = ()
    for part in path.parts:
        match = INSTALL_VERSION_PATTERN.search(part)
        if not match:
            continue
        version = tuple(int(piece) for piece in match.group(1).split("."))
        if version > best:
            best = version
    return best


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _glob_paths(root: Path, pattern: str) -> list[Path]:
    try:
        return list(root.glob(pattern))
    except OSError:
        return []


def _registry_msix_roots() -> list[Path]:
    try:
        import winreg
    except ImportError:
        return []
    key_path = (
        r"Software\Classes\Local Settings\Software\Microsoft\Windows"
        r"\CurrentVersion\AppModel\Repository\Packages"
    )
    roots: list[Path] = []
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path)
    except OSError:
        return roots
    with key:
        index = 0
        while True:
            try:
                sub_name = winreg.EnumKey(key, index)
            except OSError:
                break
            index += 1
            try:
                with winreg.OpenKey(key, sub_name) as sub_key:
                    root_folder, _ = winreg.QueryValueEx(sub_key, "PackageRootFolder")
                    try:
                        display_name, _ = winreg.QueryValueEx(sub_key, "DisplayName")
                    except OSError:
                        display_name = ""
            except OSError:
                continue
            is_claude = sub_name.lower().startswith("claude_") or (
                isinstance(display_name, str) and display_name.strip().lower() == "claude"
            )
            if is_claude and isinstance(root_folder, str) and root_folder:
                roots.append(Path(root_folder))
    return roots


def _windows_candidates(
    env: dict[str, str],
    home: Path,
    msix_roots=None,
) -> list[Path]:
    candidates: list[Path] = []
    program_roots: list[Path] = []
    for name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        value = _env_value(env, name)
        if not value:
            continue
        root = Path(value)
        if root not in program_roots:
            program_roots.append(root)
    for root in program_roots:
        windows_apps = root / "WindowsApps"
        candidates.extend(_glob_paths(windows_apps, "Claude_*/app/resources/app.asar"))
        candidates.extend(_glob_paths(windows_apps, "Claude_*/resources/app.asar"))
        candidates.append(root / "Claude" / "resources" / "app.asar")
    registry_roots = _registry_msix_roots() if msix_roots is None else msix_roots
    for root in registry_roots:
        root_path = Path(root)
        candidates.append(root_path / "app" / "resources" / "app.asar")
        candidates.append(root_path / "resources" / "app.asar")
    local = _env_value(env, "LOCALAPPDATA")
    if not local and home is not None:
        local = str(home / "AppData" / "Local")
    if local:
        local_root = Path(local)
        for pattern in (
            "AnthropicClaude/app-*/resources/app.asar",
            "AnthropicClaude/resources/app.asar",
            "Programs/Claude/resources/app.asar",
            "Programs/Claude/app-*/resources/app.asar",
            "Claude/resources/app.asar",
            "Claude/app-*/resources/app.asar",
        ):
            candidates.extend(_glob_paths(local_root, pattern))
    return candidates


def _macos_candidates(home: Path, system_roots) -> list[Path]:
    roots = list(system_roots) if system_roots is not None else [Path("/Applications")]
    if home is not None:
        roots.append(home / "Applications")
    candidates: list[Path] = []
    for root in roots:
        resources = root / "Claude.app" / "Contents" / "Resources"
        candidates.append(resources / "app.asar")
        candidates.append(resources / "app" / "resources" / "app.asar")
    return candidates


def detect_asar_paths(
    platform_name=None,
    env=None,
    home=None,
    system_roots=None,
    msix_roots=None,
) -> list[Path]:
    platform_name = sys.platform if platform_name is None else platform_name
    environment = os.environ if env is None else env
    home_path = Path.home() if home is None else Path(home)
    if platform_name.startswith("win"):
        raw = _windows_candidates(environment, home_path, msix_roots)
    elif platform_name == "darwin":
        raw = _macos_candidates(home_path, system_roots)
    else:
        raw = []
    unique: dict[str, Path] = {}
    for candidate in raw:
        try:
            if not candidate.is_file():
                continue
            resolved = candidate.resolve()
        except OSError:
            continue
        unique.setdefault(str(resolved).lower(), resolved)
    ordered = list(unique.values())
    ordered.sort(
        key=lambda item: (_install_version(item), _mtime(item), str(item)),
        reverse=True,
    )
    return ordered


def resolve_source(source=None) -> Path:
    if source is not None and str(source).strip():
        raw = Path(str(source).strip().strip('"')).expanduser()
        if not raw.exists():
            raise FontExtractionError(
                f"指定的字体来源不存在：{raw}\n请用 --source 指定 Claude 桌面版的 app.asar 文件或其 resources 目录。"
            )
        if raw.is_file():
            return raw.resolve()
        for relative in APP_BUNDLE_ASAR_PATHS:
            candidate = raw / relative
            if candidate.is_file():
                return candidate.resolve()
        return raw.resolve()
    candidates = detect_asar_paths()
    if not candidates:
        raise FontExtractionError(
            "未找到本机 Claude 桌面版的 app.asar。\n"
            "已自动探测 Windows 的 WindowsApps/Claude_*、%LOCALAPPDATA%\\AnthropicClaude、"
            "%LOCALAPPDATA%\\Programs\\Claude，以及 macOS 的 /Applications/Claude.app 与 "
            "~/Applications/Claude.app。\n"
            "请确认已安装 Claude 桌面版，或用 --source 指定 app.asar 路径或其 resources 目录。"
        )
    return candidates[0]


def _flatten_asar(node: dict, prefix: str, result: dict[str, dict]) -> None:
    files = node.get("files")
    if not isinstance(files, dict):
        return
    for name, entry in files.items():
        if not isinstance(entry, dict):
            continue
        path = f"{prefix}/{name}" if prefix else name
        if isinstance(entry.get("files"), dict):
            _flatten_asar(entry, path, result)
        else:
            result[path] = entry


def read_asar_index(asar_path: Path) -> tuple[dict[str, dict], int]:
    try:
        with asar_path.open("rb") as handle:
            prefix = handle.read(16)
            if len(prefix) < 16:
                raise FontExtractionError(f"不是有效的 app.asar 归档：{asar_path}")
            pickle_size, header_size, payload_size, json_size = struct.unpack("<4I", prefix)
            if (
                pickle_size != 4
                or json_size == 0
                or json_size > 256 * 1024 * 1024
                or header_size < json_size
                or payload_size < json_size
            ):
                raise FontExtractionError(f"不是有效的 app.asar 归档：{asar_path}")
            raw = handle.read(json_size)
    except OSError as exc:
        raise FontExtractionError(f"无法读取 app.asar：{asar_path}（{exc}）") from exc
    try:
        header = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FontExtractionError(f"app.asar 头部不是有效的 JSON：{asar_path}") from exc
    if not isinstance(header, dict) or not isinstance(header.get("files"), dict):
        raise FontExtractionError(f"app.asar 头部缺少文件清单：{asar_path}")
    entries: dict[str, dict] = {}
    _flatten_asar(header, "", entries)
    data_offset = 16 + ((json_size + 3) & ~3)
    return entries, data_offset


def read_asar_entry(
    asar_path: Path,
    entries: dict[str, dict],
    entry_path: str,
    data_offset: int,
) -> bytes:
    seen: set[str] = set()
    current = entry_path
    while True:
        if current in seen:
            raise FontExtractionError(f"app.asar 内的文件链接存在循环：{entry_path}")
        seen.add(current)
        entry = entries.get(current)
        if entry is None:
            raise FontExtractionError(f"app.asar 内缺少文件：{current}")
        link = entry.get("link")
        if isinstance(link, str) and link:
            current = link.lstrip("/")
            continue
        break
    if entry.get("unpacked"):
        unpacked = asar_path.with_name(asar_path.name + ".unpacked") / current
        try:
            return unpacked.read_bytes()
        except OSError as exc:
            raise FontExtractionError(f"无法读取未打包字体：{unpacked}") from exc
    try:
        offset = int(entry["offset"])
        size = int(entry["size"])
    except (KeyError, TypeError, ValueError) as exc:
        raise FontExtractionError(f"app.asar 文件条目无效：{current}") from exc
    try:
        with asar_path.open("rb") as handle:
            handle.seek(data_offset + offset)
            data = handle.read(size)
    except OSError as exc:
        raise FontExtractionError(f"无法读取 app.asar 内容：{current}") from exc
    if len(data) != size:
        raise FontExtractionError(f"app.asar 内容被截断：{current}")
    return data


def _font_version(entry_path: str) -> tuple[int, ...]:
    filename = entry_path.rsplit("/", 1)[-1]
    match = VERSION_PATTERN.search(filename)
    if not match:
        return (0,) * 8
    parts = [int(piece) for piece in match.group(1).split("-")][:8]
    return tuple(parts + [0] * (8 - len(parts)))


def _entry_rank(entry_path: str) -> tuple:
    normalized = entry_path.replace("\\", "/").lower()
    preferred = 0 if "/main_window/assets/" in f"/{normalized}" else 1
    version = tuple(-piece for piece in _font_version(normalized))
    return (preferred, normalized.count("/"), version, normalized)


def _missing_message(missing: list[str]) -> str:
    wanted = "、".join(f"{name}（{FONT_HINTS[name]}）" for name in missing)
    return (
        f"Claude 安装包中缺少所需字体：{wanted}。\n"
        "请确认 Claude 桌面版版本足够新且安装包完整，或用 --source 指定包含这些字体的 asar 或资源目录。"
    )


def select_font_entries(entries: dict[str, dict]) -> dict[str, str]:
    selected: dict[str, str] = {}
    missing: list[str] = []
    for output_name, pattern in FONT_PATTERNS.items():
        candidates = []
        for entry_path in entries:
            filename = entry_path.rsplit("/", 1)[-1]
            if NO_GRADE_MARKER in filename.lower():
                continue
            if pattern.match(filename):
                candidates.append(entry_path)
        if not candidates:
            missing.append(output_name)
            continue
        selected[output_name] = min(candidates, key=_entry_rank)
    if missing:
        raise FontExtractionError(_missing_message(missing))
    return selected


def _collect_asar_fonts(asar_path: Path) -> dict[str, tuple[str, bytes]]:
    entries, data_offset = read_asar_index(asar_path)
    selected = select_font_entries(entries)
    return {
        output_name: (
            entry_path,
            read_asar_entry(asar_path, entries, entry_path, data_offset),
        )
        for output_name, entry_path in selected.items()
    }


def _collect_directory_fonts(source_dir: Path) -> dict[str, tuple[str, bytes]]:
    try:
        files = [path for path in source_dir.rglob("*.woff2") if path.is_file()]
    except OSError as exc:
        raise FontExtractionError(f"无法扫描字体资源目录：{source_dir}（{exc}）") from exc
    result: dict[str, tuple[str, bytes]] = {}
    missing: list[str] = []
    for output_name, pattern in FONT_PATTERNS.items():
        ranked: list[tuple[tuple, str, Path]] = []
        for path in files:
            if NO_GRADE_MARKER in path.name.lower() or not pattern.match(path.name):
                continue
            try:
                relative = path.relative_to(source_dir).as_posix()
            except ValueError:
                relative = path.as_posix()
            ranked.append((_entry_rank(relative), relative, path))
        if not ranked:
            missing.append(output_name)
            continue
        ranked.sort(key=lambda item: item[0])
        _, relative, path = ranked[0]
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise FontExtractionError(f"无法读取字体文件：{path}（{exc}）") from exc
        result[output_name] = (relative, data)
    if missing:
        raise FontExtractionError(_missing_message(missing))
    return result


def _validate_woff2(data: bytes, label: str) -> None:
    if not data.startswith(WOFF2_MAGIC):
        raise FontExtractionError(f"提取内容不是有效的 woff2 字体：{label}")


def _write_font(dest_dir: Path, filename: str, data: bytes) -> Path:
    target = dest_dir / filename
    temp = target.with_name(f"{filename}.tmp")
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        temp.write_bytes(data)
        os.replace(temp, target)
    except OSError as exc:
        try:
            temp.unlink()
        except OSError:
            pass
        raise FontExtractionError(f"无法写入字体文件：{target}（{exc}）") from exc
    return target


def _extract_resolved(resolved: Path, dest_dir: Path) -> dict[str, dict[str, object]]:
    if resolved.is_dir():
        extracted = _collect_directory_fonts(resolved)
    else:
        extracted = _collect_asar_fonts(resolved)
    for output_name in FONT_PATTERNS:
        entry_name, data = extracted[output_name]
        _validate_woff2(data, f"{entry_name}（来自 {resolved}）")
    results: dict[str, dict[str, object]] = {}
    for output_name in FONT_PATTERNS:
        entry_name, data = extracted[output_name]
        target = _write_font(dest_dir, output_name, data)
        results[output_name] = {
            "source": entry_name,
            "size": len(data),
            "path": str(target),
        }
    return results


def extract_fonts(source=None, dest=None) -> dict[str, dict[str, object]]:
    resolved = resolve_source(source)
    dest_dir = (
        Path(dest).expanduser()
        if dest is not None and str(dest).strip()
        else DEFAULT_DEST
    )
    return _extract_resolved(resolved, dest_dir)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_claude_fonts.py",
        description=(
            "从本机 Claude 桌面版 app.asar 提取 Anthropic Sans / Anthropic Mono 字体到 "
            "static/vendor/fonts/（仅限本机个人使用，不提交、不推送）。"
        ),
    )
    parser.add_argument(
        "--source",
        help=(
            "Claude 桌面版的 app.asar 路径，或包含 app.asar / 字体文件的资源目录"
            "（Windows 示例：app\\resources\\app.asar；macOS 示例：/Applications/Claude.app/"
            "Contents/Resources/app.asar）；省略时自动探测本机安装。"
        ),
    )
    parser.add_argument(
        "--dest",
        help=f"字体输出目录，默认 {DEFAULT_DEST}。",
    )
    return parser


def main(argv=None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    dest_dir = (
        Path(args.dest).expanduser()
        if args.dest is not None and str(args.dest).strip()
        else DEFAULT_DEST
    )
    try:
        resolved = resolve_source(args.source)
        results = _extract_resolved(resolved, dest_dir)
    except FontExtractionError as exc:
        print(f"提取失败：{exc}", file=sys.stderr)
        return 1
    print(f"字体来源：{resolved}")
    for output_name, info in results.items():
        print(f"  {output_name} <- {info['source']}（{info['size']} 字节）")
    print(f"已写入 {len(results)} 个字体文件：{dest_dir}")
    print("字体文件仅限本机个人使用，已被 .gitignore 忽略，请勿提交或推送。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
