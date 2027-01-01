"""Procesador apoyado en XY con el disipador térmico integrado (IHS) hacia +Z."""
from __future__ import annotations

from geometry import box, boxes, cylinder, part, plate, rounded_outline, text
from .base import make_root, merge_params

LABEL = "Procesador"
VIEW = {"azimuth": 32, "elevation": 42}
DEFAULTS = {"width": 40, "depth": 40, "dies": 2, "contacts": 22, "label": "CPU", "sublabel": "", "lid": True, "cells": True}
LIMITS = {"width": (25, 80), "depth": (25, 80), "dies": (1, 9), "contacts": (6, 48)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    w, d = p["width"], p["depth"]
    root = make_root(ctx, name, "cpu", p)
    base = part(ctx, "substrate", root, (0, 0, 0), (0, 0, 0))
    plate(ctx, "cpu_substrate", rounded_outline(w, d, 1.2), 1.3, (0, 0, 0), ctx.mat("pcb", "substrate"), base, bevel=0.12)
    box(ctx, "cpu_marker", (1.8, 1.8, 0.1), (-w * 0.46, -d * 0.46, 0.7), ctx.mat("gold"), base, bevel=0, rotation=(0, 0, 45))
    count = max(6, int(p["contacts"] * ctx.level["density"]))
    pads = [((-w * 0.45 + w * 0.9 * i / (count - 1), -d * 0.45 + d * 0.9 * j / (count - 1), 0), (w * 0.5 / count, d * 0.5 / count, 0.14))
            for i in range(count) for j in range(count) if not (abs(i - (count - 1) / 2) < count * 0.14 and abs(j - (count - 1) / 2) < count * 0.14)]
    lower = part(ctx, "contacts", root, (0, 0, -0.72), (0, 0, -14))
    boxes(ctx, "cpu_contacts", pads, ctx.mat("gold"), lower)
    smd = [((x * w * 0.43, y * d / 9, 0.95), (0.9, 1.8, 0.7)) for x in (-1, 1) for y in range(-3, 4)]
    boxes(ctx, "cpu_smd", smd, ctx.mat("solder"), base)
    dies = part(ctx, "dies", root, (0, 0, 0.65), (0, 0, 13))
    total = p["dies"]
    if total == 1:
        layout = [(0, 0, w * 0.32, d * 0.42)]
    else:
        # Un die de E/S grande al fondo y los de cómputo delante
        columns = min(4, total - 1)
        layout = [(0, d * 0.13, w * 0.42, d * 0.2)]
        for i in range(total - 1):
            row, column = divmod(i, columns)
            layout.append(((column - (min(columns, total - 1) - 1) / 2) * w * 0.68 / columns, -d * (0.12 + 0.15 * row), w * 0.58 / columns, d * 0.13))
    for index, (x, y, sx, sy) in enumerate(layout, 1):
        box(ctx, f"cpu_die_{index}", (sx, sy, 0.8), (x, y, 0.4), ctx.mat("silicon"), dies, bevel=0.08)
        if p["cells"]:
            # Bloques funcionales: dan escala y lectura al silicio en un plano macro
            nx, ny = max(2, round(sx / 2.6)), max(2, round(sy / 2.4))
            tone = lambda i, j: (i * 7 + j * 5 + index) % 3
            for shade, color in enumerate(("#3E5B8C", "#6F8FC4", "#2C4470")):
                cells = [((x - sx / 2 + sx * (i + 0.5) / nx, y - sy / 2 + sy * (j + 0.5) / ny, 0.83), (sx / nx * 0.8, sy / ny * 0.76, 0.08)) for i in range(nx) for j in range(ny) if tone(i, j) == shade]
                if cells:
                    boxes(ctx, f"cpu_celdas_{index}_{shade}", cells, ctx.materials.get("silicon", color), dies)
    if p["lid"]:
        lid = part(ctx, "lid", root, (0, 0, 1.4), (0, 0, 32))
        plate(ctx, "cpu_lid_base", rounded_outline(w * 0.86, d * 0.86, 2.4), 1.2, (0, 0, 0.5), ctx.mat("nickel", "lid"), lid, bevel=0.25)
        plate(ctx, "cpu_lid_top", rounded_outline(w * 0.74, d * 0.74, 2), 1.3, (0, 0, 1.6), ctx.mat("nickel", "lid"), lid, bevel=0.3)
        if p["label"]:
            text(ctx, "cpu_label", p["label"], w * 0.2, (0, d * 0.06, 2.28), ctx.mat("chip"), lid, depth=0.08)
        if p["sublabel"]:
            text(ctx, "cpu_sublabel", p["sublabel"], w * 0.08, (0, -d * 0.14, 2.28), ctx.mat("chip"), lid, depth=0.08)
        cylinder(ctx, "cpu_dot", 0.7, 0.06, (-w * 0.3, -d * 0.3, 2.28), ctx.mat("chip"), lid, bevel=0, segments=20)
    return root
