"""Toma de corriente de pared con enchufe genérico. El frente mira a -Y; el cable sale hacia abajo."""
from __future__ import annotations

from geometry import box, boxes, cylinder, part, plate, ring, rounded_outline, screws, tube
from .base import make_root, merge_params

LABEL = "Enchufe"
VIEW = {"azimuth": 26, "elevation": 12}
DEFAULTS = {"width": 76, "height": 112, "plug": True, "light": True, "lower": False}
LIMITS = {"width": (30, 200), "height": (40, 300)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    w, h = p["width"], p["height"]
    root = make_root(ctx, name, "outlet", p)
    wall = part(ctx, "cover", root)
    plate(ctx, "toma_placa", rounded_outline(w, h, 8), 6, (0, 0, 0), ctx.mat("ceramic"), wall, facing="Y", bevel=1.6)
    screws(ctx, "toma_tornillo", [(0, -3.4, 0)], 2.6, wall, axis="Y")
    for z in (-h * 0.24, h * 0.24):
        plate(ctx, "toma_cara", rounded_outline(w * 0.56, h * 0.33, 12), 3, (0, -3.6, z), ctx.materials.get("ceramic", "#D9DEE6"), wall, facing="Y", bevel=0.6)
        boxes(ctx, "toma_ranuras", [((x * w * 0.11, -5.3, z + h * 0.03), (2.2, 0.6, h * 0.085)) for x in (-1, 1)], ctx.mat("ink"), wall)
        cylinder(ctx, "toma_tierra", w * 0.045, 0.6, (0, -5.3, z - h * 0.085), ctx.mat("ink"), wall, axis="Y", bevel=0)
    if p["light"]:
        box(ctx, "toma_piloto", (w * 0.1, 1.4, 2.6), (0, -3.6, h * 0.45), ctx.mat("emissive"), wall, bevel=0.4)
    if p["plug"]:
        plug = part(ctx, "plug", root, (0, -5, h * (-0.24 if p["lower"] else 0.24)), (0, -60, 0))
        boxes(ctx, "enchufe_patas", [((x * w * 0.11, 2, h * 0.03), (1.6, 12, h * 0.07)) for x in (-1, 1)], ctx.mat("nickel"), plug)
        box(ctx, "enchufe_cuerpo", (w * 0.42, 16, h * 0.26), (0, -9, 0), ctx.mat("plastic"), plug, bevel=4)
        cylinder(ctx, "enchufe_cuello", w * 0.1, 14, (0, -23, 0), ctx.mat("rubber"), plug, axis="Y", bevel=1.5, radius2=w * 0.07)
    return root
