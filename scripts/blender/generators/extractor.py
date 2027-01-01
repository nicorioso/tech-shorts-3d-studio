"""Campana extractora con cocina debajo: el calor sube y sale por el ventilador. Frente a -Y."""
from __future__ import annotations

from geometry import MM, _finish, box, boxes, cylinder, part, ring
from props import pot
from .base import make_root, merge_params
from .fan import add_fan

LABEL = "Cocina con extractor"
VIEW = {"azimuth": 24, "elevation": 12}
DEFAULTS = {"width": 150, "height": 260, "depth": 80, "stove": True}
LIMITS = {"width": (60, 400), "height": (100, 600), "depth": (40, 200)}


def build(ctx, params, name):
    import bpy
    p = merge_params(DEFAULTS, LIMITS, params)
    w, h, d = p["width"], p["height"], p["depth"]
    root = make_root(ctx, name, "extractor", p)
    steel = ctx.mat("steel")
    if p["stove"]:
        stove, top = part(ctx, "stove", root), h * 0.36
        box(ctx, "cocina_cuerpo", (w, d, top), (0, 0, top / 2), steel, stove, bevel=2)
        box(ctx, "cocina_horno", (w * 0.72, 2, top * 0.5), (0, -d / 2 - 0.6, top * 0.42), ctx.mat("chip"), stove, bevel=1.5)
        box(ctx, "cocina_luz", (w * 0.5, 1, top * 0.06), (0, -d / 2 - 1.8, top * 0.42), ctx.mat("emissive"), stove, bevel=0.4)
        box(ctx, "cocina_tirador", (w * 0.66, 3, 3), (0, -d / 2 - 5, top * 0.72), ctx.mat("nickel"), stove, bevel=1)
        for i in range(4):
            cylinder(ctx, "cocina_perilla", w * 0.025, 4, ((i - 1.5) * w * 0.17, -d / 2 - 2, top * 0.88), ctx.materials.get("matte", "accent"), stove, axis="Y", bevel=0.6)
        box(ctx, "cocina_plancha", (w * 0.94, d * 0.9, 2), (0, 0, top + 1), ctx.mat("chip"), stove, bevel=0.6)
        for x in (-0.23, 0.23):
            ring(ctx, "cocina_fuego", w * 0.13, w * 0.1, 1.4, (x * w, 0, top + 2.4), ctx.materials.get("emissive", "heat"), stove)
        kettle = part(ctx, "pot", root, (-w * 0.23, 0, top + 3), (0, 0, 30))
        pot(ctx, w * 0.15, h * 0.13, kettle)
    back = part(ctx, "back", root)
    box(ctx, "campana_respaldo", (w * 0.96, 4, h * 0.5), (0, d / 2 + 2, h * 0.58), steel, back, bevel=1)
    hood = part(ctx, "hood", root, (0, 0, h * 0.72), (0, 0, 40))
    bottom, upper = (w * 1.02 / 2, d * 1.02 / 2), (w * 0.34 / 2, d * 0.5 / 2)
    rise = h * 0.14
    verts = [(sx * bx * MM, sy * by * MM, z * MM) for (bx, by), z in ((bottom, 0), (upper, rise)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh = bpy.data.meshes.new("campana_cono")
    mesh.from_pydata(verts, [], [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7), (3, 2, 1, 0)])
    _finish(ctx, mesh, "campana_cono", steel, hood, (0, 0, 0), smooth=False)
    box(ctx, "campana_faldon", (w * 1.04, d * 1.04, h * 0.045), (0, 0, -h * 0.02), steel, hood, bevel=1)
    box(ctx, "campana_luz", (w * 0.8, d * 0.1, 1.2), (0, -d * 0.3, -h * 0.043), ctx.mat("emissive"), hood, bevel=0.3)
    size = min(w * 0.44, d * 0.95)
    box(ctx, "campana_ducto", (size * 0.8, size * 0.7, h * 0.16), (0, size * 0.1, rise + h * 0.06), steel, hood, bevel=1)
    holder = part(ctx, "fan", root, (0, -size * 0.36, h * 0.72 + rise + h * 0.03), (0, -40, 0))
    add_fan(ctx, root, "hood", size, size * 0.2, rgb=True, axis_part=holder)
    return root
