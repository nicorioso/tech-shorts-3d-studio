"""Despensa abierta con compartimentos; el frente mira a -Y. Cada alimento es una pieza."""
from __future__ import annotations

from geometry import box, part
from props import jar
from .base import make_root, merge_params

LABEL = "Despensa"
VIEW = {"azimuth": 20, "elevation": 12}
DEFAULTS = {"width": 190, "height": 210, "depth": 60, "columns": 3, "rows": 3, "filled": True}
LIMITS = {"width": (60, 500), "height": (60, 600), "depth": (20, 200), "columns": (1, 6), "rows": (1, 6)}
COLORS = ("#E0503C", "accent", "accent2", "#4CA64F", "#F0802A", "#B04C7C", "data")


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    w, h, d, t = p["width"], p["height"], p["depth"], max(3, p["width"] * 0.028)
    root = make_root(ctx, name, "pantry", p)
    shell = part(ctx, "cabinet", root)
    wood, inner = ctx.mat("wood"), ctx.materials.get("wood", "#5F3D26")
    box(ctx, "despensa_fondo", (w, t, h), (0, d / 2 - t / 2, h / 2), inner, shell, bevel=0.6)
    for side in (-1, 1):
        box(ctx, "despensa_lateral", (t, d, h), (side * (w / 2 - t / 2), 0, h / 2), wood, shell, bevel=1)
    for z in (t / 2, h - t / 2):
        box(ctx, "despensa_tapa", (w + 4, d + 3, t), (0, 0, z), wood, shell, bevel=1)
    cell_w, cell_h = (w - 2 * t) / p["columns"], (h - 2 * t) / p["rows"]
    for row in range(1, p["rows"]):
        box(ctx, "despensa_balda", (w - 2 * t, d - t, t * 0.7), (0, 0, t + row * cell_h), wood, shell, bevel=0.5)
    for column in range(1, p["columns"]):
        box(ctx, "despensa_division", (t * 0.5, d - t, h - 2 * t), (-w / 2 + t + column * cell_w, 0, h / 2), inner, shell, bevel=0.4)
    for row in range(p["rows"]):
        light = box(ctx, "despensa_luz", (w - 3 * t, 1.6, 1.4), (0, d * 0.3, t + (row + 1) * cell_h - t * 0.7), ctx.mat("emissive"), shell, bevel=0)
        light.visible_shadow = False
    if p["filled"]:
        kinds, index = ("jar", "can", "box", "bottle"), 0
        for row in range(p["rows"]):
            for column in range(p["columns"]):
                x = -w / 2 + t + (column + 0.5) * cell_w
                z = t + row * cell_h + t * 0.36 * (row > 0)
                item = part(ctx, f"item_{index + 1}", root, (x, -d * 0.06, z), (0, -60, 0))
                kind = kinds[(row * 2 + column) % 4]
                tall = cell_h * (0.74 if kind == "bottle" else 0.6)
                size = min(cell_w * 0.42, d * 0.6)
                for place, factor in ((-0.24, 1.0), (0.24, 0.9)):
                    jar(ctx, kind, size, tall * factor, item, (place * cell_w, 0, 0), COLORS[(index + (place > 0)) % len(COLORS)])
                index += 1
    return root
