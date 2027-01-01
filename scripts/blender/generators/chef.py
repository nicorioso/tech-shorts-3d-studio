"""Cocinero estilizado y original, de pie sobre Z=0 y mirando a -Y. Brazos con pivote en el hombro."""
from __future__ import annotations

import math

from geometry import ball, box, boxes, cylinder, lathe, part, tube
from .base import make_root, merge_params
from .data_item import make

LABEL = "Cocinero"
VIEW = {"azimuth": 18, "elevation": 10}
DEFAULTS = {"height": 180, "tool": "spoon", "card": True}
LIMITS = {"height": (60, 400)}


def _arm(ctx, root, name, side, k, bend):
    """Brazo en dos tramos; en reposo, la mano queda delante del pecho."""
    arm = part(ctx, name, root, (side * 31 * k, 0, 108 * k), (side * 40 * k, 0, 0))
    elbow, hand = (side * 13 * k, -6 * k, -27 * k), (side * bend[0] * k, bend[1] * k, bend[2] * k)
    tube(ctx, f"{name}_manga", [(0, 0, 0), elbow, tuple(e + (h - e) * 0.72 for e, h in zip(elbow, hand))], 8.6 * k, ctx.mat("cloth"), arm)
    ball(ctx, f"{name}_hombro", 11 * k, (0, 0, -1 * k), ctx.mat("cloth"), arm)
    ball(ctx, f"{name}_puno", 9.4 * k, tuple(e + (h - e) * 0.74 for e, h in zip(elbow, hand)), ctx.materials.get("matte", "accent2"), arm)
    ball(ctx, f"{name}_mano", 8.6 * k, hand, ctx.mat("skin"), arm)
    return arm, hand


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    root, k = make_root(ctx, name, "chef", p), p["height"] / 200
    mat = ctx.materials.get
    body = part(ctx, "body", root)
    for side in (-1, 1):
        lathe(ctx, "chef_pierna", [(0, 0), (12 * k, 0), (13 * k, 34 * k), (14 * k, 52 * k), (0, 52 * k)], (side * 14 * k, 0, 6 * k), mat("matte", "#26344C"), body)
        ball(ctx, "chef_zapato", (13 * k, 20 * k, 8 * k), (side * 14 * k, -6 * k, 7 * k), ctx.mat("rubber"), body)
    lathe(ctx, "chef_chaqueta", [(0, 46 * k), (33 * k, 46 * k), (36 * k, 50 * k), (34 * k, 74 * k), (33 * k, 98 * k), (27 * k, 112 * k), (14 * k, 120 * k), (0, 120 * k)], (0, 0, 0), ctx.mat("cloth"), body)
    lathe(ctx, "chef_delantal", [(37.5 * k, 32 * k), (38 * k, 50 * k), (35.6 * k, 74 * k), (35.2 * k, 80 * k)], (0, 0, 0), mat("matte", "accent2"), body, span=(-165, -15), thickness=2.2 * k)
    lathe(ctx, "chef_cinta", [(35.8 * k, 74 * k), (36.4 * k, 77 * k), (35.8 * k, 80 * k)], (0, 0, 0), mat("matte", "accent2"), body, thickness=2 * k)
    for side in (-1, 1):
        for z in (88, 97, 106):
            angle = math.radians(-90 + side * 13)
            radius = (34.0 if z < 100 else 31.6) * k
            ball(ctx, "chef_boton", 2.1 * k, (radius * math.cos(angle), radius * math.sin(angle), z * k), mat("matte", "accent"), body)
    lathe(ctx, "chef_panuelo", [(13 * k, 114 * k), (19 * k, 117 * k), (18 * k, 122 * k), (12 * k, 124 * k)], (0, 0, 0), mat("matte", "accent"), body)
    for side in (-1, 1):
        knot = ball(ctx, "chef_nudo", (7 * k, 3 * k, 4 * k), (side * 5 * k, -18 * k, 115 * k), mat("matte", "accent"), body)
        knot.rotation_euler[1] = side * 0.6

    head = part(ctx, "head", root, (0, 0, 124 * k), (0, 0, 40 * k))
    skin = ctx.mat("skin")
    ball(ctx, "chef_cabeza", (23 * k, 22 * k, 23 * k), (0, 0, 20 * k), skin, head)
    ball(ctx, "chef_nariz", (4.6 * k, 5 * k, 4.2 * k), (0, -22 * k, 17 * k), mat("skin", "#CC8F68"), head)
    for side in (-1, 1):
        ball(ctx, "chef_oreja", (4 * k, 5 * k, 6 * k), (side * 23 * k, 0, 19 * k), skin, head)
        ball(ctx, "chef_ojo", (2.7 * k, 1.8 * k, 3.7 * k), (side * 8.2 * k, -20.4 * k, 23 * k), ctx.mat("ink"), head)
        ball(ctx, "chef_brillo", 0.9 * k, (side * 8.2 * k + 1.1 * k, -22.2 * k, 24.6 * k), mat("label"), head)
        brow = box(ctx, "chef_ceja", (8 * k, 2 * k, 1.9 * k), (side * 8.6 * k, -20.4 * k, 30 * k), mat("matte", "#4A2F22"), head, bevel=0.8 * k)
        brow.rotation_euler[1] = side * 0.14
        ball(ctx, "chef_mejilla", (3.6 * k, 1.6 * k, 2.6 * k), (side * 14.5 * k, -17 * k, 14 * k), mat("skin", "#E08E72"), head)
    tube(ctx, "chef_sonrisa", [(-7 * k, -20.2 * k, 11.6 * k), (0, -22 * k, 8.4 * k), (7 * k, -20.2 * k, 11.6 * k)], 1.1 * k, mat("matte", "#7A3B30"), head)
    hat = part(ctx, "hat", head, (0, 1 * k, 33 * k), (0, 0, 30 * k))
    cylinder(ctx, "chef_gorro_banda", 21.5 * k, 17 * k, (0, 0, 7 * k), ctx.mat("cloth"), hat, bevel=1.5 * k)
    ball(ctx, "chef_gorro_copa", (25 * k, 25 * k, 15 * k), (0, 0, 24 * k), ctx.mat("cloth"), hat)
    for i in range(7):
        angle = 2 * math.pi * i / 7
        ball(ctx, "chef_gorro_pliegue", (13.5 * k, 13.5 * k, 13 * k), (17 * k * math.cos(angle), 17 * k * math.sin(angle), 23 * k), ctx.mat("cloth"), hat)

    left, hand = _arm(ctx, root, "arm_left", -1, k, (12, -36, -22))
    if p["card"]:
        card = part(ctx, "card", left, (hand[0] + 3 * k, hand[1] - 6 * k, hand[2] + 20 * k))
        card.rotation_euler = (math.radians(78), 0, math.radians(8))
        make(ctx, "recipe", 40 * k, f"{name}.receta").parent = card
    right, hand = _arm(ctx, root, "arm_right", 1, k, (10, -36, -18))
    tool = part(ctx, "tool", right, hand)
    tool.rotation_euler = (math.radians(-28), 0, 0)
    if p["tool"] == "spoon":
        cylinder(ctx, "chef_mango", 2 * k, 52 * k, (0, 0, 16 * k), ctx.mat("wood"), tool, bevel=0.5 * k)
        ball(ctx, "chef_cuchara", (8 * k, 3.4 * k, 11 * k), (0, 0, 48 * k), ctx.mat("wood"), tool)
    elif p["tool"] == "tray":
        cylinder(ctx, "chef_bandeja", 34 * k, 2.4 * k, (0, -8 * k, 11 * k), ctx.mat("steel"), tool, bevel=0.8 * k)
    return root
