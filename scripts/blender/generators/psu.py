"""Fuente de alimentación: ancho X, fondo Y, alto Z. Ventilador arriba, conectores al frente (-Y)."""
from __future__ import annotations

from geometry import box, boxes, capacitors, cylinder, fins, grille, part, plate, ring, rounded_outline, screws, text, tube
from .base import make_root, merge_params
from .fan import add_fan

LABEL = "Fuente de alimentación"
VIEW = {"azimuth": 32, "elevation": 32}
DEFAULTS = {"width": 150, "depth": 140, "height": 86, "modular": True, "connectors": 6, "cables": 0, "label": "PSU", "fan_size": 120, "internals": True}
LIMITS = {"width": (100, 180), "depth": (100, 220), "height": (60, 110), "connectors": (1, 10), "cables": (0, 6), "fan_size": (80, 140)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    w, d, h = p["width"], p["depth"], p["height"]
    root = make_root(ctx, name, "psu", p)
    shell = ctx.mat("metal_dark", "case")
    body = part(ctx, "body", root)
    box(ctx, "psu_bottom", (w, d, 1.6), (0, 0, -h / 2 + 0.8), shell, body, bevel=0.3)
    for x in (-1, 1):
        box(ctx, "psu_side", (1.6, d, h - 2), (x * (w / 2 - 0.8), 0, 0), shell, body, bevel=0.3)
    box(ctx, "psu_back", (w - 3.4, 1.6, h - 2), (0, d / 2 - 0.8, 0), shell, body, bevel=0.3)
    box(ctx, "psu_front", (w - 3.4, 1.6, h - 2), (0, -d / 2 + 0.8, 0), shell, body, bevel=0.3)
    box(ctx, "psu_inlet", (28, 3, 22), (-w * 0.28, d / 2 + 0.6, 0), ctx.mat("rubber"), body, bevel=0.6)
    box(ctx, "psu_switch", (14, 3, 20), (-w * 0.06, d / 2 + 0.6, 0), ctx.mat("plastic_accent"), body, bevel=0.8)
    if p["label"]:
        text(ctx, "psu_label", p["label"], 24, (w * 0.0, -d / 2 - 0.2, h * 0.24), ctx.mat("label"), body, facing="Y", depth=0.3)
    size = min(p["fan_size"], w * 0.9, d * 0.9)
    top = part(ctx, "top", root, (0, 0, h / 2 - 0.8), (0, 0, 85))
    plate(ctx, "psu_top", rounded_outline(w, d, 2), 1.6, (0, 0, 0), shell, top, [(0, 0, size * 0.47)])
    for factor in (0.14, 0.26, 0.38, 0.47):
        ring(ctx, "psu_guard", size * factor + 0.8, size * factor - 0.8, 1.4, (0, 0, 0.8), ctx.mat("nickel"), top)
    for angle in (45, 135):
        box(ctx, "psu_guard_bar", (size * 0.94, 1.6, 1.4), (0, 0, 0.2), ctx.mat("nickel"), top, bevel=0.2, rotation=(0, 0, angle))
    screws(ctx, "psu_screw", [(x * w * 0.46, y * d * 0.46, 1.4) for x in (-1, 1) for y in (-1, 1)], 2.6, top)
    fan = part(ctx, "fan", root, (0, 0, h / 2 - 15), (0, 0, 45))
    holder = part(ctx, "fan_mount", fan)
    holder.rotation_euler[0] = -1.5707963  # el frente del ventilador (-Y) pasa a mirar a +Z
    add_fan(ctx, root, "psu_fan", size, 20, rgb=False, axis_part=holder)
    if p["internals"]:
        inner = part(ctx, "internals", root, (0, 0, -h / 2 + 2), (0, 0, 8))
        box(ctx, "psu_board", (w * 0.9, d * 0.88, 1.6), (0, 0, 1.5), ctx.mat("pcb"), inner, bevel=0.1)
        box(ctx, "psu_transformer", (38, 34, 30), (8, 6, 17), ctx.mat("plastic_accent"), inner, bevel=1.5)
        box(ctx, "psu_core", (26, 42, 24), (8, 6, 15), ctx.mat("rubber"), inner, bevel=1)
        cylinder(ctx, "psu_bulk_cap", 15, 36, (-w * 0.3, d * 0.2, 20), ctx.mat("plastic"), inner, bevel=1.5)
        capacitors(ctx, "psu_cap", [(w * 0.3, y, 11) for y in range(-40, 41, 16)], 5, 18, inner)
        for x in (-w * 0.12, w * 0.2):
            fins(ctx, "psu_heatsink", (4, d * 0.6, 34), 5, 2, (x - 4, -8, 19), ctx.mat("aluminium"), inner, axis="Y")
    if p["modular"]:
        sockets = part(ctx, "connectors", root, (0, -d / 2 - 0.5, 0), (0, -30, 0))
        columns = (p["connectors"] + 1) // 2
        for i in range(p["connectors"]):
            row, column = divmod(i, columns)
            x = (column - (columns - 1) / 2) * w * 0.84 / columns
            z = -h * 0.08 - row * h * 0.24
            box(ctx, f"psu_socket_{i + 1}", (w * 0.7 / columns, 3, 12), (x, 0, z), ctx.mat("rubber"), sockets, bevel=0.5)
            boxes(ctx, f"psu_pins_{i + 1}", [((x + (k - 1.5) * w * 0.14 / columns, -1.6, z + s * 2.6), (w * 0.08 / columns, 0.4, 3.2)) for k in range(4) for s in (-1, 1)], ctx.mat("gold"), sockets)
    for i in range(p["cables"]):
        x = (i - (p["cables"] - 1) / 2) * 16
        cable = part(ctx, f"cable_{i + 1}", root, (x, -d / 2, -h * 0.1), (0, -50, 0))
        tube(ctx, "psu_cable", [(0, 0, 0), (0, -30, -2), (x * 0.3, -70, -h * 0.3), (x * 0.5, -120, -h * 0.36)], 3.5, ctx.mat("rubber"), cable)
    return root
