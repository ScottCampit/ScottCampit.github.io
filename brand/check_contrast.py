"""Fail if any text color pairing on the site or banners drops under WCAG AA.

Run from the repo root with any Python 3:
    python3 brand/check_contrast.py

Colors are read from the :root tokens in assets/css/main.css, so a token
change is checked automatically. Also fails if violet is ever used as a text
color, which the brand guideline forbids (3.2:1 on charcoal).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "assets" / "css" / "main.css").read_text()
BANNER = (ROOT / "brand" / "templates" / "banner.html").read_text()

TEXT_MIN = 4.5
FOCUS_MIN = 3.0

# (foreground token, background token, where it is used, minimum)
PAIRS = [
    ("off-white", "charcoal", "body text, headings", TEXT_MIN),
    ("lavender", "charcoal", "secondary text, subline, footer", TEXT_MIN),
    ("pale-lime", "charcoal", "links, hero key word", TEXT_MIN),
    ("charcoal", "pale-lime", "Book a call button, skip link", TEXT_MIN),
    ("charcoal", "off-white", "button hover, essay body text", TEXT_MIN),
    ("off-white", "black", "publication titles on panels", TEXT_MIN),
    ("lavender", "black", "publication venue and authors", TEXT_MIN),
    ("pale-lime", "black", "publication links, first-author label", TEXT_MIN),
    ("off-white", "charcoal", "code blocks inside essays", TEXT_MIN),
    ("electric-yellow", "charcoal", "focus ring on dark pages", FOCUS_MIN),
    ("charcoal", "off-white", "focus ring on essay pages", FOCUS_MIN),
]


def tokens(css: str) -> dict[str, str]:
    root = re.search(r":root\s*{(.*?)}", css, re.S).group(1)
    return {name: value.upper() for name, value in re.findall(r"--([a-z-]+):\s*(#[0-9A-Fa-f]{6})", root)}


def luminance(hex_color: str) -> float:
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def violet_as_text(css: str, palette: dict[str, str]) -> list[str]:
    """Plain `color:` declarations (not decoration, background or outline) that resolve to violet."""
    violet = palette["violet"]
    aliases = {"violet"} | {
        name for name, value in re.findall(r"--([a-z-]+):\s*var\(--([a-z-]+)\)", css) if value == "violet"
    }
    hits = []
    for line in css.splitlines():
        match = re.search(r"(?<![-\w])color:\s*([^;]+);", line)
        if not match:
            continue
        value = match.group(1).strip()
        var = re.fullmatch(r"var\(--([a-z-]+)\)", value)
        if value.upper() == violet or (var and var.group(1) in aliases):
            hits.append(line.strip())
    return hits


def main() -> int:
    palette = tokens(CSS)
    failures = []
    for fg, bg, where, minimum in PAIRS:
        value = ratio(palette[fg], palette[bg])
        status = "ok  " if value >= minimum else "FAIL"
        print(f"{status} {value:5.2f}:1  {fg} on {bg}  ({where}, needs {minimum}:1)")
        if value < minimum:
            failures.append(f"{fg} on {bg}")

    banner_text = set(re.findall(r"(?<![-\w])color:\s*(#[0-9A-Fa-f]{6})", BANNER))
    for color in sorted(banner_text):
        value = ratio(color.upper(), palette["charcoal"])
        status = "ok  " if value >= TEXT_MIN else "FAIL"
        print(f"{status} {value:5.2f}:1  banner text {color} on charcoal (lightest end of the gradient)")
        if value < TEXT_MIN:
            failures.append(f"banner {color}")

    for source, text in (("main.css", CSS), ("banner.html", BANNER)):
        for line in violet_as_text(text, palette):
            failures.append(f"violet used as text in {source}: {line}")
            print(f"FAIL violet used as text in {source}: {line}")

    if failures:
        print(f"\n{len(failures)} problem(s)")
        return 1
    print("\nAll pairings pass. Violet is never text.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
