"""生成桌面版应用图标（Windows ICO 与 macOS ICNS）。"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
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
    iconutil = shutil.which("iconutil")
    if not iconutil:
        raise RuntimeError("生成 macOS ICNS 需要系统提供的 iconutil")
    image = _render_icon()
    MACOS_ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="myagent-icon-") as temporary_directory:
        iconset = Path(temporary_directory) / "icon.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                pixel_size = size * scale
                filename = f"icon_{size}x{size}.png"
                if scale == 2:
                    filename = f"icon_{size}x{size}@2x.png"
                chunk = image.resize((pixel_size, pixel_size), Image.Resampling.LANCZOS)
                chunk.save(iconset / filename, format="PNG")
        generated_icon = Path(temporary_directory) / "icon.icns"
        subprocess.run(
            [iconutil, "-c", "icns", str(iconset), "-o", str(generated_icon)],
            check=True,
            capture_output=True,
            text=True,
        )
        generated_icon.replace(MACOS_ICON_PATH)
    return MACOS_ICON_PATH


def _render_icon() -> Image.Image:
    image = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, 248, 248), radius=58, fill=ACCENT)
    draw.polygon(_star_points(128, 92, 28), fill=WHITE)
    draw.polygon(_star_points(196, 26, 8), fill=WHITE)
    return image


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="生成 MyAgent 应用图标")
    parser.add_argument("--macos", action="store_true", help="生成 macOS ICNS 图标")
    args = parser.parse_args()
    print(build_macos_icon() if args.macos else build_icon())
