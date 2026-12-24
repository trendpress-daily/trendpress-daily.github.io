"""Generate a simple 1200x630 title card for each post (used as og:image on Threads)."""
from __future__ import annotations

import hashlib
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
PALETTES = [((17, 24, 39), (250, 204, 21)), ((12, 74, 110), (125, 211, 252)),
            ((76, 29, 149), (216, 180, 254)), ((6, 78, 59), (110, 231, 183)),
            ((127, 29, 29), (254, 202, 202))]


def _font(size: int):
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)


def make_card(title: str, site_name: str, label: str, out: Path) -> None:
    bg, accent = PALETTES[int(hashlib.md5(title.encode()).hexdigest(), 16) % len(PALETTES)]
    img = Image.new("RGB", (1200, 630), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 24, 630], fill=accent)
    d.text((80, 70), label.upper(), font=_font(32), fill=accent)
    size = 68 if len(title) < 50 else 56
    lines = textwrap.wrap(title, width=28 if size == 68 else 34)[:4]
    y = 150
    for line in lines:
        d.text((80, y), line, font=_font(size), fill=(255, 255, 255))
        y += int(size * 1.25)
    d.text((80, 540), site_name, font=_font(34), fill=(220, 220, 220))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG", optimize=True)


def make_pin(title: str, site_name: str, out: Path) -> None:
    """Tall 1000x1500 image, the 2:3 shape Pinterest shows in full."""
    bg, accent = PALETTES[int(hashlib.md5(title.encode()).hexdigest(), 16) % len(PALETTES)]
    img = Image.new("RGB", (1000, 1500), bg)
    d = ImageDraw.Draw(img)
    # Use the largest size at which the whole title fits.
    for size in (112, 100, 88, 76, 66):
        font, lines = _font(size), []
        for word in title.split():
            if lines and d.textlength(f"{lines[-1]} {word}", font=font) <= 820:
                lines[-1] += f" {word}"
            else:
                lines.append(word)
        if len(lines) * size * 1.25 <= 950 and all(d.textlength(x, font=font) <= 820 for x in lines):
            break
    d.rectangle([90, 130, 250, 146], fill=accent)
    for i, line in enumerate(lines):
        d.text((90, 210 + i * int(size * 1.25)), line, font=font, fill=(255, 255, 255))
    d.rectangle([0, 1330, 1000, 1500], fill=accent)
    d.text((90, 1415), site_name, font=_font(48), fill=bg, anchor="lm")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG", optimize=True)
