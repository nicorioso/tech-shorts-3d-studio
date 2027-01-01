"""Plato servido con campana que se levanta (pieza 'cloche')."""
from __future__ import annotations

import math

from geometry import ball, box, cylinder, lathe, part
from .base import make_root, merge_params

LABEL = "Plato servido"
VIEW = {"azimuth": 20, "elevation": 22}
DEFAULTS = {"radius": 50, "cloche": True}
LIMITS = {"radius": (10, 200)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    r = p["radius"]
    root = make_root(ctx, name, "dish", p)
    mat = ctx.materials.get
    base = part(ctx, "plate", root)
    lathe(ctx, "plato", [(0, 0), (r * 0.55, 0), (r * 0.6, r * 0.03), (r * 0.98, r * 0.14), (r, r * 0.17), (r * 0.97, r * 0.18), (r * 0.62, r * 0.08), (0, r * 0.07)], (0, 0, 0), mat("matte", "#FFF6E6"), base)
    lathe(ctx, "plato_filo", [(r * 0.985, r * 0.165), (r * 1.005, r * 0.175), (r * 0.985, r * 0.187), (r * 0.96, r * 0.182)], (0, 0, 0), mat("matte", "accent2"), base, ring=True)
    meal, z, b = part(ctx, "meal", root, (0, 0, r * 0.07), (0, 0, 30)), 0.0, r * 0.46
    lathe(ctx, "pan_base", [(0, 0), (b * 0.94, 0), (b, b * 0.1), (b * 0.97, b * 0.24), (0, b * 0.26)], (0, 0, 0), mat("matte", "#D2934D"), meal)
    for i in range(11):
        angle = 2 * math.pi * i / 11
        ball(ctx, "lechuga", (b * 0.3, b * 0.3, b * 0.08), (b * 0.86 * math.cos(angle), b * 0.86 * math.sin(angle), b * (0.3 + 0.03 * (i % 2))), mat("matte", "#63B84A"), meal)
    cylinder(ctx, "carne", b * 1.02, b * 0.24, (0, 0, b * 0.46), mat("matte", "#6B3A22"), meal, bevel=b * 0.08)
    box(ctx, "queso", (b * 1.6, b * 1.6, b * 0.07), (0, 0, b * 0.61), mat("food", "#FFC83D"), meal, bevel=b * 0.02, rotation=(0, 0, 32))
    cylinder(ctx, "tomate", b * 0.9, b * 0.12, (0, 0, b * 0.71), mat("food", "#E23B2A"), meal, bevel=b * 0.04)
    lathe(ctx, "pan_tapa", [(0, b * 0.77), (b * 0.98, b * 0.77), (b * 1.02, b * 0.86), (b * 0.9, b * 1.14), (b * 0.56, b * 1.34), (0, b * 1.42)], (0, 0, 0), mat("matte", "#D2934D"), meal)
    for i in range(18):
        angle, ratio = i * 2.4, 0.2 + 0.55 * (i / 18)
        seed = ball(ctx, "sesamo", (b * 0.045, b * 0.03, b * 0.02), (b * ratio * math.cos(angle), b * ratio * math.sin(angle), b * (1.43 - 0.42 * ratio ** 2.3)), mat("matte", "#F6E3B8"), meal)
        seed.rotation_euler[2] = angle
    for i in range(7):
        box(ctx, "papa", (r * 0.07, r * 0.36, r * 0.07), (r * 0.62 + (i % 3) * r * 0.05, -r * 0.16 + i * r * 0.07, r * (0.1 + 0.05 * (i % 2))), mat("food", "#F6C24A"), meal, bevel=r * 0.012, rotation=(4, 0, -35 + i * 19))
    if p["cloche"]:
        cover = part(ctx, "cloche", root, (0, 0, r * 0.15), (0, 0, 90))
        lathe(ctx, "campana", [(r * 0.9, 0), (r * 0.9, r * 0.05), (r * 0.86, r * 0.3), (r * 0.7, r * 0.58), (r * 0.4, r * 0.78), (r * 0.02, r * 0.85)], (0, 0, 0), ctx.mat("nickel"), cover, thickness=r * 0.02)
        lathe(ctx, "campana_borde", [(r * 0.89, 0), (r * 0.95, r * 0.015), (r * 0.95, r * 0.045), (r * 0.89, r * 0.06)], (0, 0, 0), mat("matte", "accent"), cover)
        cylinder(ctx, "campana_cuello", r * 0.04, r * 0.12, (0, 0, r * 0.88), ctx.mat("nickel"), cover, bevel=0.4)
        ball(ctx, "campana_perilla", r * 0.085, (0, 0, r * 0.98), mat("matte", "accent"), cover)
    return root
