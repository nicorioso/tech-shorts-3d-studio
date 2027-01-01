"""Línea de energía que pasa de onda alterna a continua: forma conceptual, sin escala eléctrica."""
from __future__ import annotations

import math

from geometry import part, tube
from .base import make_root, merge_params

LABEL = "Onda de energía"
VIEW = {"azimuth": 0, "elevation": 6}
DEFAULTS = {"ac_length": 160, "dc_length": 160, "amplitude": 22, "cycles": 3, "gap": 0, "radius": 1.6, "color_ac": "data", "color_dc": "accent"}
LIMITS = {"ac_length": (0, 800), "dc_length": (0, 800), "amplitude": (1, 200), "cycles": (1, 12), "gap": (0, 600), "radius": (0.3, 10)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    root = make_root(ctx, name, "energy_wave", p)
    gap = p["gap"] / 2
    if p["ac_length"]:
        steps = p["cycles"] * 14
        points = [(-gap - p["ac_length"] * (1 - i / steps), 0, p["amplitude"] * math.sin(2 * math.pi * p["cycles"] * i / steps)) for i in range(steps + 1)]
        tube(ctx, "onda_alterna", points, p["radius"], ctx.materials.get("emissive", p["color_ac"]), part(ctx, "ac", root), smooth_path=False)
    if p["dc_length"]:
        tube(ctx, "linea_continua", [(gap, 0, 0), (gap + p["dc_length"], 0, 0)], p["radius"], ctx.materials.get("emissive", p["color_dc"]), part(ctx, "dc", root), smooth_path=False)
    return root
