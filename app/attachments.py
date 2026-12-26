from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import struct
from typing import Any
from urllib.parse import unquote
from uuid import uuid4
import zlib

from app.sessions import atomic_write_bytes, atomic_write_text


MAX_IMAGE_BYTES = 10 * 1024 * 1024
_SAFE_ATTACHMENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})

_MIME_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
}


class AttachmentError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def is_valid_attachment_id(attachment_id: str) -> bool:
    return bool(attachment_id and _SAFE_ATTACHMENT_ID_RE.match(attachment_id))


def is_image_filename(path: str | Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def _parse_jpeg_size(data: bytes) -> tuple[int | None, int | None]:
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None, None
    idx = 2
    size = len(data)
    sof_markers = {
        0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
    }
    while idx + 4 <= size:
        if data[idx] != 0xFF:
            idx += 1
            continue
        while idx < size and data[idx] == 0xFF:
            idx += 1
        if idx >= size:
            break
        marker = data[idx]
        idx += 1
        if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
            continue
        if idx + 2 > size:
            break
        seg_len = struct.unpack(">H", data[idx:idx + 2])[0]
        if seg_len < 2 or idx + seg_len > size:
            break
        if marker in sof_markers and seg_len >= 7:
            height, width = struct.unpack(">HH", data[idx + 3:idx + 7])
            return width, height
        idx += seg_len
    return None, None


def _parse_webp_size(data: bytes) -> tuple[int | None, int | None]:
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None, None
    chunk = data[12:16]
    if chunk == b"VP8X" and len(data) >= 30:
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
        return width, height
    if chunk == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return width, height
    if chunk == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        width = struct.unpack("<H", data[26:28])[0] & 0x3FFF
        height = struct.unpack("<H", data[28:30])[0] & 0x3FFF
        return width, height
    return None, None


def detect_image_info(data: bytes) -> tuple[str, str, int | None, int | None] | None:
    if not data:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        width = height = None
        if len(data) >= 24 and data[12:16] == b"IHDR":
            width, height = struct.unpack(">II", data[16:24])
        return "image/png", ".png", width, height
    if data.startswith(b"\xff\xd8\xff"):
        width, height = _parse_jpeg_size(data)
        return "image/jpeg", ".jpg", width, height
    if data.startswith((b"GIF87a", b"GIF89a")):
        width = height = None
        if len(data) >= 10:
            width, height = struct.unpack("<HH", data[6:10])
        return "image/gif", ".gif", width, height
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        width, height = _parse_webp_size(data)
        return "image/webp", ".webp", width, height
    if data.startswith(b"BM") and len(data) >= 26:
        width = abs(struct.unpack("<i", data[18:22])[0])
        height = abs(struct.unpack("<i", data[22:26])[0])
        return "image/bmp", ".bmp", width, height
    return None


def _validate_png(data: bytes) -> bool:
    pos = 8
    size = len(data)
    header: tuple[int, int, int, int, int] | None = None
    idat = bytearray()
    seen_iend = False
    while pos + 12 <= size:
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > size:
            return False
        body = data[pos + 8:pos + 8 + length]
        expected_crc = struct.unpack(">I", data[pos + 8 + length:end])[0]
        if zlib.crc32(kind + body) & 0xFFFFFFFF != expected_crc:
            return False
        if header is None:
            if kind != b"IHDR" or length != 13:
                return False
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", body
            )
            if width <= 0 or height <= 0:
                return False
            header = (width, height, bit_depth, color_type, interlace)
        elif kind == b"IDAT":
            idat.extend(body)
        elif kind == b"IEND":
            seen_iend = True
            break
        pos = end
    if header is None or not seen_iend or not idat:
        return False
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error:
        return False
    width, height, bit_depth, color_type, interlace = header
    if interlace == 0:
        channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
        if channels is None or bit_depth not in (1, 2, 4, 8, 16):
            return False
        row_bytes = (width * channels * bit_depth + 7) // 8
        if len(raw) != height * (row_bytes + 1):
            return False
    return True


def _validate_jpeg(data: bytes) -> bool:
    eoi = data.rfind(b"\xff\xd9")
    if eoi < 4:
        return False
    end = eoi + 2
    pos = 2
    saw_frame = False
    while pos < end:
        if data[pos] != 0xFF:
            return False
        while pos < end and data[pos] == 0xFF:
            pos += 1
        if pos >= end:
            return False
        marker = data[pos]
        pos += 1
        if marker == 0xD9:
            return saw_frame
        if marker == 0xD8 or marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > end:
            return False
        seg_len = struct.unpack(">H", data[pos:pos + 2])[0]
        if seg_len < 2 or pos + seg_len > end:
            return False
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            saw_frame = True
        if marker == 0xDA:
            return saw_frame
        pos += seg_len
    return False


def _validate_gif(data: bytes) -> bool:
    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        return False
    width, height = struct.unpack("<HH", data[6:10])
    if width == 0 or height == 0:
        return False
    pos = 13
    packed = data[10]
    if packed & 0x80:
        pos += 3 * (1 << ((packed & 0x07) + 1))

    def _skip_blocks(start: int) -> int:
        p = start
        while p < len(data):
            block = data[p]
            p += 1
            if block == 0:
                return p
            p += block
        return -1

    while pos < len(data):
        block = data[pos]
        pos += 1
        if block == 0x3B:
            return True
        if block == 0x21:
            if pos >= len(data):
                return False
            pos = _skip_blocks(pos + 1)
        elif block == 0x2C:
            if pos + 9 > len(data):
                return False
            local_packed = data[pos + 8]
            pos += 9
            if local_packed & 0x80:
                pos += 3 * (1 << ((local_packed & 0x07) + 1))
            if pos >= len(data):
                return False
            pos = _skip_blocks(pos + 1)
        else:
            return False
        if pos < 0:
            return False
    return False


def _validate_webp(data: bytes) -> bool:
    if len(data) < 12:
        return False
    declared = struct.unpack("<I", data[4:8])[0] + 8
    if declared != len(data):
        return False
    pos = 12
    seen_chunk = False
    while pos < declared:
        if pos + 8 > declared:
            return False
        chunk_size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        pos += 8 + chunk_size + (chunk_size & 1)
        if pos > declared:
            return False
        seen_chunk = True
    return seen_chunk and pos == declared


def _validate_bmp(data: bytes) -> bool:
    if len(data) < 26:
        return False
    declared = struct.unpack("<I", data[2:6])[0]
    if declared and declared != len(data):
        return False
    offset = struct.unpack("<I", data[10:14])[0]
    dib_size = struct.unpack("<I", data[14:18])[0]
    return 12 <= dib_size <= 124 and 14 + dib_size <= len(data) and offset < len(data)


def is_valid_image_data(data: bytes) -> bool:
    detected = detect_image_info(data)
    if detected is None:
        return False
    mime_type = detected[0]
    if mime_type == "image/png":
        return _validate_png(data)
    if mime_type == "image/jpeg":
        return _validate_jpeg(data)
    if mime_type == "image/gif":
        return _validate_gif(data)
    if mime_type == "image/webp":
        return _validate_webp(data)
    if mime_type == "image/bmp":
        return _validate_bmp(data)
    return False


def _clean_filename(raw: str | None, ext: str) -> str:
    base = os.path.basename((raw or "").strip())
    base = re.sub(r"[\x00-\x1f<>:\"/\\|?*]", "_", base).strip(" .")
    if not base:
        return f"image{ext}"
    if len(base) > 120:
        stem, suffix = os.path.splitext(base)
        base = stem[: 120 - len(suffix)] + suffix
    if not Path(base).suffix:
        base += ext
    return base


@dataclass(frozen=True)
class AttachmentInfo:
    id: str
    filename: str
    mime_type: str
    size_bytes: int
    width: int | None = None
    height: int | None = None

    @property
    def url(self) -> str:
        return f"/api/attachments/{self.id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "mime_type": self.mime_type,
            "size_bytes": self.size_bytes,
            "width": self.width,
            "height": self.height,
            "url": self.url,
        }


class AttachmentStore:
    def __init__(self, attachments_dir: Path) -> None:
        self.attachments_dir = Path(attachments_dir).resolve()
        self._blob_validity: dict[tuple[str, int, int], bool] = {}

    def _meta_path(self, attachment_id: str) -> Path:
        if not is_valid_attachment_id(attachment_id):
            raise AttachmentError("invalid_attachment_id", f"非法附件 ID：{attachment_id}")
        return self.attachments_dir / f"{attachment_id}.meta.json"

    def save_bytes(
        self,
        data: bytes,
        filename: str | None = None,
    ) -> AttachmentInfo:
        if not data:
            raise AttachmentError("empty_image", "图片内容不能为空。")
        if len(data) > MAX_IMAGE_BYTES:
            raise AttachmentError(
                "image_too_large",
                f"单张图片不能超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB。",
            )
        detected = detect_image_info(data)
        if detected is None:
            raise AttachmentError(
                "unsupported_image",
                "仅支持 PNG、JPEG、WEBP、GIF、BMP 格式的有效图片文件。",
            )
        if not is_valid_image_data(data):
            raise AttachmentError(
                "invalid_image",
                "图片文件已损坏或无法解码，请更换有效的图片文件后重试。",
            )
        mime_type, ext, width, height = detected
        attachment_id = f"img_{uuid4().hex[:20]}"
        safe_name = _clean_filename(filename, ext)
        self.attachments_dir.mkdir(parents=True, exist_ok=True)

        blob_path = self.attachments_dir / f"{attachment_id}{ext}"
        meta_path = self._meta_path(attachment_id)
        info = AttachmentInfo(
            id=attachment_id,
            filename=safe_name,
            mime_type=mime_type,
            size_bytes=len(data),
            width=width,
            height=height,
        )
        meta_payload = {
            **info.to_dict(),
            "ext": ext,
        }
        atomic_write_bytes(blob_path, data)
        atomic_write_text(
            meta_path,
            json.dumps(meta_payload, ensure_ascii=False, indent=2),
        )
        return info

    def save_file(
        self,
        source_path: str | Path,
        display_name: str | None = None,
    ) -> AttachmentInfo:
        target = Path(source_path)
        stat = target.stat()
        if stat.st_size > MAX_IMAGE_BYTES:
            raise AttachmentError(
                "image_too_large",
                f"图片超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB 上限。",
            )
        raw = target.read_bytes()
        return self.save_bytes(raw, filename=display_name or target.name)

    def get_meta(self, attachment_id: str) -> AttachmentInfo | None:
        if not is_valid_attachment_id(attachment_id):
            return None
        meta_path = self._meta_path(attachment_id)
        if not meta_path.is_file():
            return None
        try:
            payload = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(payload, dict):
            return None
        mime_type = str(payload.get("mime_type") or "")
        ext = str(payload.get("ext") or _MIME_TO_EXT.get(mime_type, ""))
        if not ext or not (self.attachments_dir / f"{attachment_id}{ext}").is_file():
            return None
        return AttachmentInfo(
            id=attachment_id,
            filename=str(payload.get("filename") or f"{attachment_id}{ext}"),
            mime_type=mime_type or "application/octet-stream",
            size_bytes=int(payload.get("size_bytes") or 0),
            width=payload.get("width"),
            height=payload.get("height"),
        )

    def get_file(self, attachment_id: str) -> tuple[Path, AttachmentInfo] | None:
        info = self.get_meta(attachment_id)
        if info is None:
            return None
        ext = _MIME_TO_EXT.get(info.mime_type, "")
        blob_path = self.attachments_dir / f"{attachment_id}{ext}"
        if not blob_path.is_file():
            return None
        return blob_path, info

    def to_data_uri(self, attachment_id: str) -> str | None:
        found = self.get_file(attachment_id)
        if found is None:
            return None
        blob_path, info = found
        try:
            stat = blob_path.stat()
            raw = blob_path.read_bytes()
        except OSError:
            return None
        cache_key = (str(blob_path), stat.st_mtime_ns, stat.st_size)
        valid = self._blob_validity.get(cache_key)
        if valid is None:
            valid = is_valid_image_data(raw)
            self._blob_validity[cache_key] = valid
        if not valid:
            return None
        encoded = base64.b64encode(raw).decode("ascii")
        return f"data:{info.mime_type};base64,{encoded}"


_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\s*\(([^)\r\n]+)\)")


def hydrate_message_for_api(
    raw: dict[str, Any], attachment_store: "AttachmentStore | None"
) -> dict[str, Any]:
    attachments = raw.get("attachments")
    if not attachments or not isinstance(attachments, list):
        return raw
    cleaned = {k: v for k, v in raw.items() if k != "attachments"}
    text = str(cleaned.get("content") or "")
    parts: list[dict[str, Any]] = []
    if text:
        parts.append({"type": "text", "text": text})
    image_count = 0
    if attachment_store is not None:
        for item in attachments:
            att_id = str((item or {}).get("id") or "")
            if not att_id:
                continue
            data_uri = attachment_store.to_data_uri(att_id)
            if data_uri:
                parts.append({"type": "image_url", "image_url": {"url": data_uri}})
                image_count += 1
    if image_count == 0:
        cleaned["content"] = text or "（附带的图片暂不可用）"
        return cleaned
    cleaned["content"] = parts
    return cleaned


def _extract_markdown_image_target(raw_inside: str) -> str:
    cleaned = raw_inside.strip()
    if cleaned.startswith("<") and ">" in cleaned:
        cleaned = cleaned[1:cleaned.index(">")].strip()
    elif " " in cleaned or "\t" in cleaned:
        cleaned = re.split(r"\s+(?=[\"'])", cleaned, maxsplit=1)[0].strip()
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", "", cleaned).strip()
    if not cleaned or any(ch in cleaned for ch in ('"', "'", "<", ">")):
        return ""
    if re.match(r"^(?:https?|javascript|vbscript|data|blob):", cleaned, re.IGNORECASE):
        return ""
    if cleaned.startswith("/api/"):
        return ""
    if re.match(r"^file://", cleaned, re.IGNORECASE):
        cleaned = re.sub(r"^file://(?:localhost)?/+", "", cleaned, flags=re.IGNORECASE)
        if not re.match(r"^[a-zA-Z]:", cleaned) and not cleaned.startswith("/"):
            cleaned = "/" + cleaned
        try:
            cleaned = unquote(cleaned)
        except Exception:
            return ""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]{1,}:", cleaned) and not re.match(
        r"^[a-zA-Z]:[\\/]", cleaned
    ):
        return ""
    return cleaned


def snapshot_markdown_workspace_images(
    content: str,
    workspace: str,
    attachment_store: AttachmentStore | None,
    *,
    allow_outside_workspace: bool = False,
) -> dict[str, str]:
    if not content or not workspace or attachment_store is None:
        return {}
    from app.tools.base import ToolError
    from app.tools.files import resolve_path

    stripped = _FENCED_CODE_RE.sub("", content)
    snapshots: dict[str, str] = {}
    resolved_cache: dict[str, str] = {}

    for match in _MD_IMAGE_RE.finditer(stripped):
        cleaned = _extract_markdown_image_target(match.group(1))
        if not cleaned or not is_image_filename(cleaned):
            continue
        if cleaned in snapshots:
            continue
        try:
            target = resolve_path(
                workspace,
                cleaned,
                allow_outside_workspace=allow_outside_workspace,
            )
        except ToolError:
            continue
        if not os.path.isfile(target):
            continue
        norm_target = os.path.normcase(os.path.normpath(target))
        url = resolved_cache.get(norm_target)
        if url is None:
            try:
                info = attachment_store.save_file(target, display_name=Path(target).name)
            except (AttachmentError, OSError):
                continue
            url = info.url
            resolved_cache[norm_target] = url
        snapshots[cleaned] = url
        alt_slash = cleaned.replace("\\", "/")
        if alt_slash != cleaned:
            snapshots[alt_slash] = url
    return snapshots
