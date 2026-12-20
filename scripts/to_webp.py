"""Convert raster images to WebP in place (source deleted). Videos/SVG/WebP pass through.

Used by the ad pipeline so every local creative asset is WebP — efficient for
websites and directly readable by multimodal agents. Requires Pillow.
"""

from __future__ import annotations

import sys
from pathlib import Path

RASTER_SUFFIXES = {".jpg", ".jpeg", ".png"}


def convert_to_webp(path: Path) -> Path | None:
    """Convert one jpg/png to webp, delete the source, return the new path.

    Returns None for non-raster files (mp4/svg/webp) or when Pillow is missing.
    """
    if path.suffix.lower() not in RASTER_SUFFIXES:
        return None
    try:
        from PIL import Image
    except ImportError:
        print("[to_webp] Pillow required for webp: python -m pip install pillow", file=sys.stderr)
        return None
    out = path.with_suffix(".webp")
    try:
        with Image.open(path) as img:
            img.save(out, "WEBP", method=4)
    except Exception as exc:
        print(f"[to_webp] failed {path.name}: {exc}", file=sys.stderr)
        return None
    path.unlink()
    print(f"[to_webp] {path.name} -> {out.name}")
    return out


def convert_dir_media(directory: Path) -> list[Path]:
    """Convert every raster under ``directory`` (recursive) to WebP."""
    converted: list[Path] = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in RASTER_SUFFIXES:
            result = convert_to_webp(path)
            if result:
                converted.append(result)
    return converted


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        target = Path(arg)
        if target.is_dir():
            convert_dir_media(target)
        elif target.is_file():
            convert_to_webp(target)
        else:
            print(f"[to_webp] not found: {target}", file=sys.stderr)
