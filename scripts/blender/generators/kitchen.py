"""Cocina completa a escala de maqueta. Cada zona ocupa el lugar que su pieza tiene en la PC vista por el cristal.

cook = CPU, table = RAM, pantry = SSD, pass = GPU, panel = fuente, hood = ventiladores, floor = placa base.
"""
from __future__ import annotations

from geometry import box, boxes, cylinder, part, plate, rounded_outline, tube
from . import chef, dish, extractor, pantry, work_table
from .base import make_root, merge_params, nest

LABEL = "Cocina"
VIEW = {"azimuth": 24, "elevation": 20}
DEFAULTS = {"walls": True, "lamps": True}
LIMITS = {}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    root, mat = make_root(ctx, name, "kitchen", p), ctx.materials.get
    w, d, h = 560, 330, 330
    floor = part(ctx, "floor", root)
    box(ctx, "piso_base", (w, d, 12), (0, 0, -6.4), mat("matte", "#122742"), floor, bevel=3)
    size = 46
    tiles = [[], []]
    for i in range(int(w // size)):
        for j in range(int(d // size)):
            tiles[(i + j) % 2].append(((-w / 2 + size * (i + 0.5) + (w % size) / 2, -d / 2 + size * (j + 0.5) + (d % size) / 2, 0.2), (size - 1.6, size - 1.6, 1.2)))
    boxes(ctx, "piso_claro", tiles[0], mat("ceramic", "#3B5578"), floor)
    boxes(ctx, "piso_oscuro", tiles[1], mat("ceramic", "#1B3252"), floor)
    if p["walls"]:
        wall = part(ctx, "walls", root, (0, 0, 0), (0, 60, 0))
        box(ctx, "pared", (w, 8, h), (0, d / 2 + 4, h / 2), mat("matte", "#1D3757"), wall, bevel=2)
        rows = [((-w / 2 + 20 + c * 27 + 13.5 * (r % 2), d / 2 - 0.6, 96 + r * 14), (25, 1.4, 12)) for r in range(8) for c in range(20) if -w / 2 + 20 + c * 27 + 13.5 * (r % 2) < w / 2 - 14]
        boxes(ctx, "azulejos", rows, mat("ceramic", "#2B4B73"), wall)
        box(ctx, "repisa", (150, 26, 5), (150, d / 2 - 14, 232), ctx.mat("wood"), wall, bevel=1)
        for i, color in enumerate(("accent", "#E0503C", "#4CA64F", "accent2")):
            cylinder(ctx, "especia", 9, 24, (100 + i * 32, d / 2 - 14, 247), mat("food", color), wall, bevel=2)
        tube(ctx, "barra", [(40, d / 2 - 12, 196), (236, d / 2 - 12, 196)], 2, ctx.mat("nickel"), wall, smooth_path=False)
        for i, length in enumerate((40, 48, 36, 44)):
            x = 62 + i * 50
            cylinder(ctx, "utensilio", 1.8, length, (x, d / 2 - 15, 194 - length / 2), ctx.mat("nickel"), wall, bevel=0.4)
            cylinder(ctx, "utensilio_cabeza", 11 - i % 2 * 3, 3, (x, d / 2 - 15, 190 - length), ctx.mat("nickel"), wall, axis="Y", bevel=1)
    nest(extractor.build(ctx, {"width": 150, "height": 290, "depth": 84}, f"{name}.extractor"), root, "hood", (-60, d / 2 - 46, 0), explode=(0, 0, 120))
    nest(pantry.build(ctx, {"width": 130, "height": 230, "depth": 60}, f"{name}.pantry"), root, "pantry", (-208, d / 2 - 36, 0), explode=(-120, 0, 0))
    nest(chef.build(ctx, {"height": 176}, f"{name}.chef"), root, "cook", (-52, 10, 0), explode=(0, 0, 160))
    nest(work_table.build(ctx, {"width": 190, "depth": 92, "height": 78}, f"{name}.table"), root, "table", (142, 6, 0), explode=(130, 0, 0))
    counter = part(ctx, "pass", root, (36, -112, 0), (0, -120, 0))
    box(ctx, "barra_cuerpo", (190, 50, 54), (0, 0, 27), mat("matte", "accent2"), counter, bevel=3)
    box(ctx, "barra_tapa", (204, 62, 7), (0, 0, 57), ctx.mat("wood"), counter, bevel=2)
    box(ctx, "barra_luz", (180, 1.4, 2.4), (0, -26, 50), ctx.mat("emissive"), counter, bevel=0.4)
    nest(dish.build(ctx, {"radius": 27}, f"{name}.dish"), root, "dish", (36, -114, 60.5), explode=(0, -120, 40))
    panel = part(ctx, "panel", root, (-212, -92, 0), (-120, 0, 0))
    box(ctx, "tablero", (76, 34, 104), (0, 0, 52), ctx.mat("steel"), panel, bevel=3)
    box(ctx, "tablero_puerta", (64, 2, 88), (0, -17.6, 52), mat("matte", "#26344C"), panel, bevel=1.5)
    plate(ctx, "rayo", [(4, 22), (-14, -3), (-2, -3), (-7, -24), (14, 4), (2, 4), (11, 22)], 2.4, (0, -19.6, 56), ctx.mat("emissive"), panel, facing="Y", bevel=0.3)
    if p["lamps"]:
        lamps = part(ctx, "lamps", root)
        for x in (-10, 120):
            cylinder(ctx, "lampara_cable", 1, 70, (x, -30, 296), ctx.mat("rubber"), lamps, bevel=0)
            cylinder(ctx, "lampara", 24, 20, (x, -30, 254), mat("matte", "accent"), lamps, radius2=8, bevel=1)
            cylinder(ctx, "lampara_luz", 20, 1.4, (x, -30, 243.4), ctx.mat("emissive"), lamps, bevel=0)
    return root
