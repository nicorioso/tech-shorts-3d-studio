"""Gráfico de barras 3D. Los valores deben venir de una fuente o marcarse como ilustrativos."""
from __future__ import annotations

from geometry import box, part, text
from .base import make_root, merge_params

LABEL = "Gráfico de barras"
VIEW = {"azimuth": 12, "elevation": 8}
DEFAULTS = {"values": [], "max_height": 150, "bar_width": 34, "gap": 20, "unit": "", "title": "", "data_source": "", "decimals": 0, "decimal_mark": "."}
LIMITS = {"max_height": (30, 400), "bar_width": (8, 120), "gap": (2, 120), "decimals": (0, 3)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    values = p["values"]
    if not values or any(not isinstance(i, dict) or "label" not in i or i.get("value", -1) < 0 for i in values):
        raise ValueError("values debe ser una lista de {'label', 'value' >= 0, 'color'?}")
    root = make_root(ctx, name, "bar_chart", p)
    root["ts_illustrative"] = not p["data_source"]
    peak = max(i["value"] for i in values) or 1
    step = p["bar_width"] + p["gap"]
    total = step * len(values) - p["gap"]
    bottom = -p["max_height"] / 2
    base = part(ctx, "base", root, (0, 0, bottom))
    box(ctx, "chart_base", (total + 24, p["bar_width"] + 16, 3), (0, 0, -1.5), ctx.mat("metal_dark"), base, bevel=1)
    for index, item in enumerate(values, 1):
        x = -total / 2 + p["bar_width"] / 2 + (index - 1) * step
        height = max(0.5, p["max_height"] * item["value"] / peak)
        bar = part(ctx, f"bar_{index}", root, (x, 0, bottom))  # pivote en la base: crece hacia arriba
        bar["ts_bar"] = height
        material = ctx.materials.get("accent_soft" if index == len(values) else "metal", item.get("color"))
        box(ctx, f"chart_bar_{index}", (p["bar_width"], p["bar_width"], height), (0, 0, height / 2), material, bar, bevel=1)
        value = part(ctx, f"value_{index}", root, (x, 0, bottom + height + 11))
        value["ts_bar_value"] = height
        shown = f"{item['value']:.{int(p['decimals'])}f}".replace(".", p["decimal_mark"]) + (f" {p['unit'].strip()}" if p["unit"] else "")
        text(ctx, f"chart_value_{index}", shown, 11, (0, 0, 0), ctx.mat("label"), value, facing="Y", depth=0.8)
        text(ctx, f"chart_label_{index}", item["label"], min(9, p["bar_width"] * 1.5 / max(3, len(item["label"]))), (x, -p["bar_width"] / 2 - 8.5, -9), ctx.mat("label"), base, facing="Y", depth=0.6)
    if p["title"]:
        text(ctx, "chart_title", p["title"], min(14, total * 1.5 / len(p["title"])), (0, 0, p["max_height"] + 34), ctx.mat("label"), base, facing="Y", depth=0.8)
    if not p["data_source"]:
        text(ctx, "chart_note", "ilustrativo", 7, (0, -p["bar_width"] / 2 - 8.5, -19), ctx.mat("label"), base, facing="Y", depth=0.4)
    return root
