"""Unidad SSD M.2 apoyada en XY con los chips hacia +Z y el conector en -X."""
from __future__ import annotations

from geometry import boxes, box, chip, cylinder, fins, part, plate, screws, text, traces
from .base import make_root, merge_params

LABEL = "SSD M.2"
VIEW = {"azimuth": 30, "elevation": 38}
DEFAULTS = {"length": 80, "width": 22, "nand": 2, "dram": True, "heatsink": False, "sticker": False, "label": "NVMe", "screw": True, "chip_labels": True}
LIMITS = {"length": (30, 110), "width": (22, 25), "nand": (1, 4)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    length, width = p["length"], p["width"]
    root = make_root(ctx, name, "ssd", p)
    half, side = length / 2, width / 2
    board = part(ctx, "pcb", root)
    # Muesca tipo M cerca del borde y media luna para el tornillo
    outline = [(half, side), (-half, side), (-half, 6.2), (-half + 4, 6.2), (-half + 4, 5), (-half, 5), (-half, -side), (half, -side), (half, -2.8),
               (half - 2, -2), (half - 2.8, 0), (half - 2, 2), (half, 2.8)]
    plate(ctx, "ssd_pcb", outline, 0.9, (0, 0, 0), ctx.mat("pcb", "pcb"), board, bevel=0.06)
    traces(ctx, "ssd_traces", length * 0.9, width * 0.85, 30, (0, 0, 0.48), board, line=0.2)
    pins = [((-half + 1.9, y * 0.5, z), (3.2, 0.3, 0.08)) for y in range(-20, 21) for z in (-0.47, 0.47) if not 9 < y < 13]
    boxes(ctx, "ssd_contacts", pins, ctx.mat("gold"), board)
    boxes(ctx, "ssd_smd", [((-half + 7 + i * 1.6, s * side * 0.82, 0.7), (0.9, 0.5, 0.5)) for i in range(8) for s in (-1, 1)], ctx.mat("solder"), board)
    if p["screw"]:
        post = part(ctx, "screw", root, (half + 0.2, 0, 0), (0, 0, 22))
        cylinder(ctx, "ssd_separador", 2.9, 2.4, (0, 0, -1.7), ctx.mat("copper"), post, bevel=0.3, segments=24)
        screws(ctx, "ssd_tornillo", [(0, 0, 1.1)], 3.0, post)
    control = part(ctx, "controller", root, (-length * 0.27, 0, 0.45), (0, 0, 14))
    chip(ctx, "ssd_controller", (11, 11, 1.1), (0, 0, 0), control, label="CTRL" if p["chip_labels"] else None)
    if p["dram"]:
        cache = part(ctx, "dram", root, (-length * 0.1, 0, 0.45), (0, 0, 14))
        chip(ctx, "ssd_dram", (7.5, 11, 1), (0, 0, 0), cache, label="DRAM" if p["chip_labels"] else None)
    flash = part(ctx, "nand", root, (0, 0, 0.45), (0, 0, 14))
    first, last = 0.02, 0.45
    step = length * (last - first) / p["nand"]
    for i in range(p["nand"]):
        chip(ctx, f"ssd_nand_{i + 1}", (min(14, step * 0.86), 15, 1.2), (length * first + step * (i + 0.5), 0, 0), flash, label="NAND" if p["chip_labels"] else None)
    if p["sticker"]:
        cover = part(ctx, "sticker", root, (length * 0.06, 0, 1.75), (0, 0, 26))
        box(ctx, "ssd_sticker", (length * 0.76, width * 0.9, 0.12), (0, 0, 0), ctx.mat("plastic", "sticker"), cover, bevel=0)
        text(ctx, "ssd_label", p["label"], 7, (0, 0, 0.1), ctx.mat("label"), cover, depth=0.05)
    if p["heatsink"]:
        sink = part(ctx, "heatsink", root, (length * 0.04, 0, 1.9), (0, 0, 34))
        box(ctx, "ssd_heatsink", (length * 0.86, width, 1.6), (0, 0, 0.8), ctx.mat("metal_dark", "heatsink"), sink, bevel=0.3)
        fins(ctx, "ssd_fins", (length * 0.84, width * 0.92, 4.5), 2.2, 1.0, (0, 0, 3.8), ctx.mat("metal_dark", "heatsink"), sink)
    return root
