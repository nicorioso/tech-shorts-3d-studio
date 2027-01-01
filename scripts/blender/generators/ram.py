"""Módulo de memoria RAM. Largo en X, alto en Z, caras en ±Y, contactos abajo."""
from __future__ import annotations

from geometry import box, boxes, chip, contacts, part, plate, text, traces
from .base import make_root, merge_params

LABEL = "Memoria RAM"
VIEW = {"azimuth": 24, "elevation": 12}
DEFAULTS = {"length": 133.35, "height": 34, "chips": 8, "double_sided": True, "heatspreader": True, "rgb": True,
            "notch": 0.53, "label": "RAM", "contacts": 72, "chip_labels": True}
LIMITS = {"length": (60, 140), "height": (25, 60), "chips": (1, 10), "notch": (0.2, 0.8), "contacts": (20, 160)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    length, height = p["length"], p["height"]
    root = make_root(ctx, name, "ram", p)
    half, low = length / 2, -height / 2
    notch = -half + length * p["notch"]
    outline = [(half, height / 2), (-half, height / 2), (-half, low + 10), (-half + 1.6, low + 9), (-half + 1.6, low + 6.5), (-half, low + 5.5), (-half, low),
               (notch - 1.2, low), (notch - 1.2, low + 3.6), (notch + 1.2, low + 3.6), (notch + 1.2, low), (half, low), (half, low + 5.5),
               (half - 1.6, low + 6.5), (half - 1.6, low + 9), (half, low + 10)]
    board = part(ctx, "pcb", root)
    plate(ctx, "ram_pcb", outline, 1.27, (0, 0, 0), ctx.mat("pcb", "pcb"), board, facing="Y", bevel=0.08)
    layer = traces(ctx, "ram_traces", length * 0.92, height * 0.55, 45, (0, -0.68, 3), board, line=0.3)
    if layer:
        layer.rotation_euler[0] = 1.5707963
    count = max(10, int(p["contacts"] * ctx.level["density"]))
    items = []
    for i in range(count):
        x = -half + 3 + (length - 6) * (i + 0.5) / count
        if abs(x - notch) > 2.2:
            items += [((x, y, low + 2.1), ((length - 6) / count * 0.62, 0.1, 3.6)) for y in (-0.67, 0.67)]
    edge = part(ctx, "contacts", root)
    boxes(ctx, "ram_contacts", items, ctx.mat("gold"), edge)
    memory = part(ctx, "chips", root, (0, 0, 0), (0, 0, 0))
    spacing = length * 0.92 / p["chips"]
    size = (min(11, spacing * 0.8), min(13, height * 0.38), 1.1)
    for side, sign in (("front", -1), ("back", 1)):
        if sign > 0 and not p["double_sided"]:
            continue
        for i in range(p["chips"]):
            x = -length * 0.46 + spacing * (i + 0.5)
            item = chip(ctx, f"ram_chip_{side}_{i + 1}", size, (x, sign * 0.64, 2.5), memory, facing="Y", label="DRAM" if ctx.detail != "low" and p["chip_labels"] else None)
            if sign > 0:
                item.rotation_euler = (1.5707963, 0, 3.1415927)
    if p["heatspreader"]:
        top = height / 2 + 5
        cover = [(half - 1, low + 8), (half - 1, top - 5), (half - 8, top), (length * 0.16, top), (length * 0.13, top - 3), (-length * 0.13, top - 3),
                 (-length * 0.16, top), (-half + 8, top), (-half + 1, top - 5), (-half + 1, low + 8)]
        for side, sign in (("front", -1), ("back", 1)):
            shell = part(ctx, f"heatspreader_{side}", root, (0, sign * 2.9, 0), (0, sign * 32, 0))
            plate(ctx, f"ram_spreader_{side}", cover, 1.5, (0, 0, 0), ctx.mat("metal_dark", "heatspreader"), shell, facing="Y", bevel=0.35)
            boxes(ctx, f"ram_lines_{side}", [((x * length * 0.36 + k * 3.2, sign * 0.85, 3), (1.1, 0.4, height * 0.45)) for x in (-1, 1) for k in range(-2, 3)],
                  ctx.mat("aluminium"), shell)
            if p["label"]:
                label = text(ctx, f"ram_label_{side}", p["label"], 12, (0, sign * 0.85, 2.5), ctx.mat("label"), shell, facing="Y", depth=0.25)
                if sign > 0:
                    label.rotation_euler[2] = 3.1415927
    if p["rgb"]:
        light = part(ctx, "light", root, (0, 0, height / 2 + 2.6), (0, 0, 22))
        box(ctx, "ram_light", (length * 0.93, 3.6, 5.5), (0, 0, 1.2), ctx.mat("emissive", "light"), light, bevel=1.2)
    return root
