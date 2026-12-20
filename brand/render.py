"""Render the LinkedIn banner, X header, link card, hero motif and favicons.

Run from the repo root:
    uv venv .venv-brand && uv pip install --python .venv-brand/bin/python scanpy playwright
    .venv-brand/bin/python -m playwright install chromium
    .venv-brand/bin/python brand/render.py

Outputs:
    brand/out/linkedin-banner.png      1584 x 396, and @2x master
    brand/out/x-header.png             1500 x 500, and @2x master
    brand/out/*-motif.svg              the motif layer of each piece
    images/og-card.png                 1200 x 630 link preview card
    assets/img/motif-hero.svg          site hero motif
    favicon.svg, favicon.ico, apple-touch-icon.png
"""

from __future__ import annotations

import io
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageCms
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import motif  # noqa: E402
from motif import Rect  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "brand" / "out"
TEMPLATE = (ROOT / "brand" / "templates" / "banner.html").read_text()

HEADLINE_RANGE = (72, 88)
MIN_TEXT = 32


@dataclass
class Piece:
    name: str
    width: int
    height: int
    left: int
    safe: Rect                     # text must stay inside this box
    photo: Rect | None = None      # profile photo zone, kept solid charcoal
    sizes: tuple[int, int, int] = (72, 44, 36)
    notes: list[str] = field(default_factory=list)


PIECES = [
    Piece(
        "linkedin-banner", 1584, 396, left=460,
        # Phones trim the edges, so the text keeps 40 px clear of every edge.
        safe=Rect(40, 40, 1544, 356),
        photo=Rect(0, 160, 420, 396),
    ),
    Piece(
        "x-header", 1500, 500, left=430,
        safe=Rect(150, 50, 1350, 450),
        photo=Rect(0, 250, 400, 500),
    ),
    Piece("og-card", 1200, 630, left=80, safe=Rect(60, 60, 1140, 570)),
]


def page_html(piece: Piece, top: int, motif_svg: str) -> str:
    headline, subline, cta = piece.sizes
    html = TEMPLATE
    for key, value in {
        "W": piece.width, "H": piece.height, "LEFT": piece.left, "TOP": top,
        "HEADLINE": headline, "SUBLINE": subline, "CTA": cta, "MOTIF": motif_svg,
    }.items():
        html = html.replace("{{" + key + "}}", str(value))
    return html


def measure(page, piece: Piece, top: int) -> Rect:
    page.set_content(page_html(piece, top, ""), wait_until="networkidle")
    page.evaluate("document.fonts.ready.then(() => true)")
    box = page.evaluate(
        "(() => { const r = document.getElementById('block').getBoundingClientRect();"
        " const fams = [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family);"
        " return {x0: r.left, y0: r.top, x1: r.right, y1: r.bottom, fonts: fams}; })()"
    )
    loaded = set(box.pop("fonts"))
    if not {"Inter", "JetBrains Mono"} <= loaded:
        raise SystemExit(f"{piece.name}: brand fonts did not load ({sorted(loaded)})")
    return Rect(**box)


def fit(page, piece: Piece) -> Rect:
    """Pick the largest headline size in range that keeps the block inside the
    safe area, then center the block vertically."""
    headline, subline, cta = piece.sizes
    for size in range(HEADLINE_RANGE[0], MIN_TEXT - 1, -2):
        piece.sizes = (size, min(subline, size), min(cta, size))
        box = measure(page, piece, 0)
        if box.x1 <= piece.safe.x1:
            break
    if piece.sizes[0] < HEADLINE_RANGE[0]:
        piece.notes.append(
            f"headline set at {piece.sizes[0]} px, below the guideline's 72-88 px range, "
            f"because 72 px from x={piece.left} runs past the safe area edge at x={int(piece.safe.x1)}"
        )
    height = box.y1 - box.y0
    top = round((piece.height - height) / 2)
    return measure(page, piece, top), top


def check(piece: Piece, box: Rect) -> None:
    s = piece.safe
    problems = []
    if box.x0 < s.x0 or box.y0 < s.y0 or box.x1 > s.x1 or box.y1 > s.y1:
        problems.append(f"text block {box} is outside the safe area {s}")
    if piece.photo and not (box.x0 >= piece.photo.x1 or box.y1 <= piece.photo.y0):
        problems.append(f"text block {box} overlaps the profile photo zone {piece.photo}")
    if min(piece.sizes) < MIN_TEXT:
        problems.append(f"text smaller than {MIN_TEXT} px: {piece.sizes}")
    if problems:
        raise SystemExit(f"{piece.name}: " + "; ".join(problems))


def save_png(raw: bytes, path: Path) -> None:
    """Flat, opaque sRGB PNG."""
    image = Image.open(io.BytesIO(raw)).convert("RGB")
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", icc_profile=icc, optimize=True)


def render_piece(browser, piece: Piece) -> None:
    page = browser.new_page(viewport={"width": piece.width, "height": piece.height})
    box, top = fit(page, piece)
    check(piece, box)
    page.close()

    blocked = (piece.photo,) if piece.photo else ()
    keep = motif.keep_away_from(box, piece.width, left_limit=piece.left, blocked=blocked)
    motif_svg = motif.svg(piece.width, piece.height, motif.tiles(piece.width, piece.height, keep))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{piece.name}-motif.svg").write_text(motif_svg)

    for scale, suffix in ((1, ""), (2, "@2x")):
        page = browser.new_page(
            viewport={"width": piece.width, "height": piece.height}, device_scale_factor=scale
        )
        page.set_content(page_html(piece, top, motif_svg), wait_until="networkidle")
        page.evaluate("document.fonts.ready.then(() => true)")
        raw = page.screenshot(type="png", omit_background=False)
        page.close()
        target = OUT / f"{piece.name}{suffix}.png"
        if piece.name == "og-card" and scale == 1:
            target = ROOT / "images" / "og-card.png"
        save_png(raw, target)

    print(f"{piece.name}: {piece.width}x{piece.height}, headline {piece.sizes[0]} px, "
          f"text block x {box.x0:.0f}-{box.x1:.0f}, y {box.y0:.0f}-{box.y1:.0f}")
    for note in piece.notes:
        print(f"  NOTE {note}")


def render_favicons(browser) -> None:
    fav = motif.favicon_svg()
    (ROOT / "favicon.svg").write_text(fav)
    pngs = {}
    for size in (32, 180):
        page = browser.new_page(viewport={"width": size, "height": size})
        page.set_content(
            f'<html><body style="margin:0"><img src="data:image/svg+xml;utf8,{fav.replace("#", "%23")}" '
            f'width="{size}" height="{size}" style="display:block"></body></html>'
        )
        pngs[size] = page.screenshot(type="png")
        page.close()
    save_png(pngs[180], ROOT / "apple-touch-icon.png")
    Image.open(io.BytesIO(pngs[32])).convert("RGB").save(ROOT / "favicon.ico", sizes=[(32, 32)])
    print("favicons: favicon.svg, favicon.ico (32), apple-touch-icon.png (180)")


def main() -> None:
    hero = ROOT / "assets" / "img" / "motif-hero.svg"
    hero.parent.mkdir(parents=True, exist_ok=True)
    hero.write_text(motif.hero_motif())
    print("hero motif: assets/img/motif-hero.svg")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for piece in PIECES:
            render_piece(browser, piece)
        render_favicons(browser)
        browser.close()


if __name__ == "__main__":
    main()
