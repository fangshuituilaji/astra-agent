"""生成桌面版应用图标（Windows ICO 与 macOS ICNS）。"""

from __future__ import annotations

import math
import struct
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "assets" / "icon.ico"
MACOS_ICON_PATH = ROOT / "assets" / "icon.icns"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
CANVAS = 256
ACCENT = (79, 99, 232, 255)
WHITE = (255, 255, 255, 255)


def _star_points(center: float, outer: float, inner: float) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for index in range(8):
        radius = outer if index % 2 == 0 else inner
        angle = math.radians(-90 + index * 45)
        points.append(
            (center + radius * math.cos(angle), center + radius * math.sin(angle))
        )
    return points


def build_icon() -> Path:
    image = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, 248, 248), radius=58, fill=ACCENT)
    draw.polygon(_star_points(128, 92, 28), fill=WHITE)
    draw.polygon(_star_points(196, 26, 8), fill=WHITE)
    ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
    image.save(ICON_PATH, format="ICO", sizes=[(size, size) for size in ICON_SIZES])
    return ICON_PATH


def build_macos_icon() -> Path:
    image = _render_icon()
    MACOS_ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
    entries: list[tuple[bytes, bytes]] = []
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixel_size = size * scale
            if pixel_size > 1024:
                continue
            chunk = image.resize((pixel_size, pixel_size), Image.Resampling.LANCZOS)
            png = _png_bytes(chunk)
            icon_type = f"ic{pixel_size:02d}".encode("ascii")
            entries.append((icon_type, png))
    encoded_entries = b"".join(_icns_chunk(icon_type, payload) for icon_type, payload in entries)
    container_size = len(encoded_entries) + 8
    MACOS_ICON_PATH.write_bytes(b"icns" + struct.pack(">I", container_size) + encoded_entries)
    return MACOS_ICON_PATH


def _render_icon() -> Image.Image:
    image = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, 248, 248), radius=58, fill=ACCENT)
    draw.polygon(_star_points(128, 92, 28), fill=WHITE)
    draw.polygon(_star_points(196, 26, 8), fill=WHITE)
    return image


def _png_bytes(image: Image.Image) -> bytes:
    from io import BytesIO

    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _icns_chunk(icon_type: bytes, payload: bytes) -> bytes:
    return icon_type + struct.pack(">I", len(payload) + 8) + payload


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="生成 MyAgent 应用图标")
    parser.add_argument("--macos", action="store_true", help="生成 macOS ICNS 图标")
    args = parser.parse_args()
    print(build_macos_icon() if args.macos else build_icon())
