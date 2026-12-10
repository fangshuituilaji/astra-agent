"""生成桌面版应用图标（多尺寸 ICO）。"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "assets" / "icon.ico"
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


if __name__ == "__main__":
    print(build_icon())
