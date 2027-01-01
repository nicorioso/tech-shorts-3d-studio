"""Mesa de trabajo con ingredientes sueltos; tablero en Z = height."""
from __future__ import annotations

from geometry import box, boxes, cylinder, lathe, part, plate, rounded_outline
from props import FOODS, food
from .base import make_root, merge_params

LABEL = "Mesa de trabajo"
VIEW = {"azimuth": 24, "elevation": 26}
DEFAULTS = {"width": 240, "depth": 110, "height": 90, "items": 8, "board": True}
LIMITS = {"width": (60, 600), "depth": (40, 300), "height": (10, 300), "items": (0, 8)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    w, d, h = p["width"], p["depth"], p["height"]
    root = make_root(ctx, name, "work_table", p)
    top = part(ctx, "top", root, (0, 0, h))
    thick = min(10, h * 0.2)
    box(ctx, "mesa_tablero", (w, d, thick), (0, 0, -thick / 2), ctx.mat("wood"), top, bevel=2)
    box(ctx, "mesa_canto", (w * 0.985, d * 0.96, thick * 0.5), (0, 0, -thick * 1.2), ctx.mat("steel"), top, bevel=1)
    if h > 30:
        frame = part(ctx, "legs", root)
        for x in (-1, 1):
            for y in (-1, 1):
                box(ctx, "mesa_pata", (8, 8, h - thick), (x * (w / 2 - 12), y * (d / 2 - 12), (h - thick) / 2), ctx.mat("steel"), frame, bevel=1.2)
        box(ctx, "mesa_repisa", (w - 26, d - 26, 3), (0, 0, h * 0.26), ctx.mat("steel"), frame, bevel=0.8)
    unit = min(w / 7.2, d / 3.0)
    if p["board"]:
        tools = part(ctx, "board", root, (w * 0.04, -d * 0.14, h), (0, 0, 20))
        plate(ctx, "mesa_tabla", rounded_outline(w * 0.3, d * 0.5, 6), 4, (0, 0, 2), ctx.materials.get("wood", "#C79A63"), tools, [(w * 0.12, d * 0.18, 2.4)])
        blade = part(ctx, "knife", tools, (w * 0.05, -d * 0.03, 5.4))
        plate(ctx, "cuchillo_hoja", [(w * 0.02, d * 0.04), (-w * 0.12, d * 0.035), (-w * 0.13, d * 0.01), (-w * 0.1, -d * 0.025), (w * 0.02, -d * 0.025)], 1.2, (0, 0, 0), ctx.mat("nickel"), blade, bevel=0.2)
        box(ctx, "cuchillo_mango", (w * 0.07, d * 0.06, 4.4), (w * 0.055, d * 0.008, 0.6), ctx.mat("rubber"), blade, bevel=1.4)
    places = [(-0.4, -0.2), (-0.24, 0.18), (0.38, -0.22), (0.26, 0.24), (-0.4, 0.26), (0.06, 0.3), (-0.22, -0.3), (0.43, 0.14)]
    for index in range(p["items"]):
        x, y = places[index]
        item = part(ctx, f"item_{index + 1}", root, (x * w, y * d, h), (0, 0, 40))
        food(ctx, FOODS[index % len(FOODS)], unit, item)
    return root
