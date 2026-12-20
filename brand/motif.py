"""Heatmap-tile motif built from real single-cell data.

Source: the reduced 10x Genomics PBMC 68k matrix that ships with scanpy
(scanpy.datasets.pbmc68k_reduced). Rows are marker genes grouped by cell
type, columns are cells in cell-type order. A tile is pale-lime where the
gene is above its mean in that cell and violet where it is below. Values in
.X are already scaled per gene (mean 0), so the sign is the comparison.

Brand rules applied here:
- 9 px square tiles on a 12 px pitch, square corners
- opacity 0.16 to 0.76, stronger values more opaque
- tiles thin out toward the text and never sit behind it
- output is deterministic (fixed seed)
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

PALE_LIME = "#D2F898"
VIOLET = "#7B61FF"
CHARCOAL = "#2F2F2F"
TILE = 9
PITCH = 12
OPACITY_MIN = 0.16
OPACITY_MAX = 0.76
Z_CLIP = 2.5
Z_FLOOR = 0.2  # values this close to the mean are left out, so the grid stays airy
SEED = 68

CELL_TYPE_ORDER = [
    "CD34+",
    "CD14+ Monocyte",
    "Dendritic",
    "CD19+ B",
    "CD56+ NK",
    "CD8+ Cytotoxic T",
    "CD8+/CD45RA+ Naive Cytotoxic",
    "CD4+/CD25 T Reg",
    "CD4+/CD45RO+ Memory",
    "CD4+/CD45RA+/CD25- Naive T",
]


@dataclass(frozen=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    def distance(self, x: float, y: float) -> float:
        dx = max(self.x0 - x, 0.0, x - self.x1)
        dy = max(self.y0 - y, 0.0, y - self.y1)
        return float(np.hypot(dx, dy))

    def contains(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


@lru_cache(maxsize=1)
def expression_matrix(genes_per_type: int = 3) -> np.ndarray:
    """Marker genes (rows) by cells (columns), scaled values."""
    import scanpy as sc

    adata = sc.datasets.pbmc68k_reduced()
    sc.tl.rank_genes_groups(adata, "bulk_labels", method="t-test", use_raw=False)
    names = adata.uns["rank_genes_groups"]["names"]

    genes: list[str] = []
    for cell_type in CELL_TYPE_ORDER:
        added = 0
        for gene in names[cell_type]:
            if gene in genes:
                continue
            genes.append(gene)
            added += 1
            if added == genes_per_type:
                break

    order = np.concatenate(
        [np.where(adata.obs["bulk_labels"].to_numpy() == t)[0] for t in CELL_TYPE_ORDER]
    )
    gene_idx = [adata.var_names.get_loc(g) for g in genes]
    matrix = np.asarray(adata.X[np.ix_(order, gene_idx)]).T
    return matrix


def _opacity(z: float) -> float:
    strength = min(abs(z), Z_CLIP) / Z_CLIP
    return round(OPACITY_MIN + (OPACITY_MAX - OPACITY_MIN) * strength, 2)


def tiles(
    width: int,
    height: int,
    keep: "callable[[float, float], float]",
    seed: int = SEED,
    origin: tuple[int, int] = (0, 0),
) -> list[tuple[int, int, str, float]]:
    """Return (x, y, color, opacity) for each kept tile.

    keep(x, y) gives the probability (0 to 1) that the tile centred at x, y
    is drawn. Tiles may bleed off the right and bottom edges.
    """
    matrix = expression_matrix()
    n_genes, n_cells = matrix.shape
    rng = np.random.default_rng(seed)
    cols = width // PITCH + 1
    rows = height // PITCH + 1
    cell_step = max(1, n_cells // cols)
    out = []
    for r in range(rows):
        for c in range(cols):
            x = origin[0] + c * PITCH
            y = origin[1] + r * PITCH
            roll = rng.random()
            p = keep(x + TILE / 2, y + TILE / 2)
            if p <= 0 or roll > p:
                continue
            z = float(matrix[r % n_genes, (c * cell_step) % n_cells])
            if abs(z) < Z_FLOOR:
                continue
            color = PALE_LIME if z > 0 else VIOLET
            out.append((x, y, color, _opacity(z)))
    return out


def svg(width: int, height: int, tile_list, background: str | None = None) -> str:
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" shape-rendering="crispEdges">'
    ]
    if background:
        parts.append(f'<rect width="{width}" height="{height}" fill="{background}"/>')
    for x, y, color, opacity in tile_list:
        parts.append(
            f'<rect x="{x}" y="{y}" width="{TILE}" height="{TILE}" fill="{color}" fill-opacity="{opacity}"/>'
        )
    parts.append("</svg>\n")
    return "".join(parts)


def keep_away_from(text: Rect, width: int, gap: float = 28, fade: float = 220,
                   left_limit: float = 0.0, blocked: tuple[Rect, ...] = ()):
    """Density rises with distance from the text block and toward the right edge."""

    def keep(x: float, y: float) -> float:
        if x < left_limit or any(b.contains(x, y) for b in blocked):
            return 0.0
        d = text.distance(x, y) - gap
        if d <= 0:
            return 0.0
        near_text = min(1.0, d / fade)
        toward_right = 0.35 + 0.65 * (x / width)
        return near_text * toward_right

    return keep


def hero_motif(width: int = 600, height: int = 320) -> str:
    """Motif for the site hero. It sits right of the text column, so it
    starts empty at its left edge and fills toward the right."""

    def keep(x: float, y: float) -> float:
        ramp = min(1.0, max(0.0, (x - 24) / 260))
        return 0.85 * ramp

    return svg(width, height, tiles(width, height, keep))


def favicon_svg(size: int = 36) -> str:
    """Three by three tiles on charcoal, taken from the strongest block in the data."""
    matrix = expression_matrix()
    best, best_score = (0, 0), -1.0
    for r in range(matrix.shape[0] - 2):
        for c in range(0, matrix.shape[1] - 2, 3):
            block = matrix[r : r + 3, c : c + 3]
            score = float(np.abs(block).sum())
            has_both = (block > 0).any() and (block < 0).any()
            if has_both and score > best_score:
                best, best_score = (r, c), score
    r0, c0 = best
    tile_list = []
    for r in range(3):
        for c in range(3):
            z = float(matrix[r0 + r, c0 + c])
            color = PALE_LIME if z > 0 else VIOLET
            # The favicon is tiny, so it uses the top of the brand opacity range.
            tile_list.append((2 + c * PITCH, 2 + r * PITCH, color, OPACITY_MAX if abs(z) > 0.5 else 0.46))
    return svg(size, size, tile_list, background=CHARCOAL)
