"""Disipador de torre: base de cobre, heatpipes en U, aletas y ventilador frontal (-Y)."""
from __future__ import annotations

from geometry import box, fins, part, screws, text, tube
from .base import make_root, merge_params
from .fan import add_fan

LABEL = "Disipador"
VIEW = {"azimuth": 34, "elevation": 14}
DEFAULTS = {"width": 125, "depth": 50, "height": 155, "heatpipes": 5, "fans": 1, "fan_size": 120, "rgb": True, "fin_pitch": 2.6, "label": ""}
LIMITS = {"width": (70, 170), "depth": (30, 90), "height": (70, 180), "heatpipes": (2, 8), "fans": (0, 2), "fan_size": (60, 150), "fin_pitch": (1.5, 8)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    w, d, h = p["width"], p["depth"], p["height"]
    root = make_root(ctx, name, "cooler", p)
    bottom, stack = -h / 2, h - 42
    base = part(ctx, "base", root, (0, 0, bottom), (0, 0, -45))
    box(ctx, "cooler_contact", (42, 40, 5), (0, 0, 2.5), ctx.mat("copper"), base, bevel=0.5)
    box(ctx, "cooler_block", (46, 42, 9), (0, 0, 10), ctx.mat("aluminium"), base, bevel=1)
    box(ctx, "cooler_bracket", (96, 14, 2.5), (0, 0, 16), ctx.mat("nickel"), base, bevel=0.5)
    screws(ctx, "cooler_screw", [(-42, 0, 18), (42, 0, 18)], 4, base)
    pipes = part(ctx, "heatpipes", root, (0, 0, bottom), (0, 0, 0))
    for i in range(p["heatpipes"]):
        y = (i - (p["heatpipes"] - 1) / 2) * min(8.5, d * 0.8 / p["heatpipes"])
        x = w * (0.26 + 0.14 * (i % 2))
        tube(ctx, "cooler_heatpipe", [(-x, y, h - 4), (-x, y, 52), (-x * 0.86, y, 24), (-14, y, 8.5), (14, y, 8.5), (x * 0.86, y, 24), (x, y, 52), (x, y, h - 4)],
             3, ctx.mat("copper"), pipes)
    sink = part(ctx, "fins", root, (0, 0, bottom + 36 + stack / 2), (0, 0, 35))
    fins(ctx, "cooler_fins", (w, d, stack), p["fin_pitch"], 0.5, material=ctx.mat("aluminium", "fins"), parent=sink, axis="Z")
    top = box(ctx, "cooler_top", (w, d, 2), (0, 0, stack / 2 + 1), ctx.mat("metal_dark", "top"), sink, bevel=0.5)
    top["ts_note"] = "Cubierta decorativa"
    if p["label"]:
        text(ctx, "cooler_label", p["label"], 12, (0, 0, stack / 2 + 2.1), ctx.mat("label"), sink, depth=0.2)
    for index in range(p["fans"]):
        sign = -1 if index == 0 else 1
        add_fan(ctx, root, f"fan_{index + 1}", p["fan_size"], 25, (0, sign * (d / 2 + 14), bottom + 36 + stack / 2), (0, sign * 70, 0), rgb=p["rgb"])
    return root
