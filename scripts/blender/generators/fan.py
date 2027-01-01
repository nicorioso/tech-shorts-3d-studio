"""Ventilador: marco, aro de luz y rotor independiente con pivote en el eje."""
from __future__ import annotations

import math

import bpy

from geometry import MM, _finish, box, cylinder, part, plate, ring, rounded_outline, screws, text
from .base import make_root, merge_params

LABEL = "Ventilador"
VIEW = {"azimuth": 28, "elevation": 12}
DEFAULTS = {"size": 120, "thickness": 25, "blades": 9, "twist": 38, "rgb": True, "frame": True, "label": ""}
LIMITS = {"size": (30, 250), "thickness": (8, 60), "blades": (3, 19), "twist": (10, 70)}


def rotor(ctx, name, radius, depth, blades, parent, twist=38, label="", hub_ratio=0.3):
    """Aspas con torsión y curvatura, cerradas, alrededor del eje Y. Miran a -Y."""
    hub = radius * hub_ratio
    rows, cols = (4, 5) if ctx.detail == "low" else (7, 9)
    thickness, verts, faces = 1.1, [], []
    span = 2 * math.pi / blades * 0.82
    for blade in range(blades):
        base = len(verts)
        for side in (-1, 1):
            for r in range(rows):
                t = r / (rows - 1)
                rad = hub * 0.94 + (radius - hub * 0.94) * t
                pitch = math.radians(twist * (1 - 0.45 * t))
                for c in range(cols):
                    s = c / (cols - 1) - 0.5
                    angle = 2 * math.pi * blade / blades + span * s + 0.42 * t
                    y = math.sin(pitch) * s * depth * 1.15 + math.cos(math.pi * s) * depth * 0.09
                    verts.append((rad * math.cos(angle) * MM, (y + side * thickness / 2) * MM, rad * math.sin(angle) * MM))
        at = lambda side, r, c: base + side * rows * cols + r * cols + c
        for r in range(rows - 1):
            for c in range(cols - 1):
                faces.append((at(0, r, c), at(0, r, c + 1), at(0, r + 1, c + 1), at(0, r + 1, c)))
                faces.append((at(1, r, c), at(1, r + 1, c), at(1, r + 1, c + 1), at(1, r, c + 1)))
        rim = [(0, c) for c in range(cols)] + [(r, cols - 1) for r in range(1, rows)] + \
              [(rows - 1, c) for c in range(cols - 2, -1, -1)] + [(r, 0) for r in range(rows - 2, 0, -1)]
        for (r1, c1), (r2, c2) in zip(rim, rim[1:] + rim[:1]):
            faces.append((at(0, r1, c1), at(1, r1, c1), at(1, r2, c2), at(0, r2, c2)))
    mesh = bpy.data.meshes.new(f"{name}_blades")
    mesh.from_pydata(verts, [], [face[::-1] for face in faces])
    _finish(ctx, mesh, f"{name}_blades", ctx.mat("plastic_light" if ctx.flat else "metal_dark", "blades"), parent, (0, 0, 0))
    cylinder(ctx, f"{name}_hub", hub, depth * 0.72, (0, 0, 0), ctx.mat("plastic", "hub"), parent, axis="Y", bevel=1.2)
    cylinder(ctx, f"{name}_cap", hub * 0.72, 0.6, (0, -depth * 0.37, 0), ctx.mat("aluminium", "cap"), parent, axis="Y", bevel=0.15)
    if label:
        text(ctx, f"{name}_logo", label, hub * 0.5, (0, -depth * 0.37 - 0.4, 0), ctx.mat("plastic"), parent, facing="Y", depth=0.1)


def add_fan(ctx, root, name, size, thickness, location=(0, 0, 0), explode=(0, 0, 0), *, blades=9, twist=38,
            rgb=True, frame=True, label="", axis_part=None):
    """Ventilador completo dentro de otro modelo. Devuelve el pivote del rotor."""
    holder = axis_part or part(ctx, f"{name}_body", root, location, explode)
    radius = size * 0.46
    if frame:
        outline = rounded_outline(size, size, size * 0.09)
        for y in (-thickness / 2 + 1.5, thickness / 2 - 1.5):
            plate(ctx, f"{name}_frame", outline, 3, (0, y, 0), ctx.mat("plastic", "frame"), holder, [(0, 0, radius)], facing="Y")
        ring(ctx, f"{name}_duct", radius + 1.8, radius, thickness - 3, (0, 0, 0), ctx.mat("plastic", "frame"), holder, axis="Y")
        offset = size * 0.44
        screws(ctx, f"{name}_screw", [(x, -thickness / 2 - 0.3, z) for x in (-offset, offset) for z in (-offset, offset)],
               size * 0.02, holder, axis="Y")
        for angle in (30, 150, 270):
            strut = box(ctx, f"{name}_strut", (radius, 1.6, 4), (radius * 0.5 * math.cos(math.radians(angle)), thickness * 0.4,
                        radius * 0.5 * math.sin(math.radians(angle))), ctx.mat("plastic", "frame"), holder, bevel=0.3)
            strut.rotation_euler[1] = -math.radians(angle)
    if rgb:
        ring(ctx, f"{name}_light", radius + 1.2, radius - 0.8, 1.2, (0, -thickness / 2 - 0.1, 0), ctx.mat("emissive", "light"), holder, axis="Y")
    hub = part(ctx, f"{name}_rotor", holder, (0, 0, 0), (0, 0, 0), spin="Y")
    hub["ts_part"] = f"{name}_rotor"
    rotor(ctx, f"{name}", radius * 0.95, thickness * 0.66, blades, hub, twist, label)
    return hub


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    root = make_root(ctx, name, "fan", p)
    holder = part(ctx, "frame", root)
    hub = add_fan(ctx, root, "fan", p["size"], p["thickness"], blades=p["blades"], twist=p["twist"], rgb=p["rgb"],
                  frame=p["frame"], label=p["label"], axis_part=holder)
    hub["ts_explode"] = [0, -p["size"] * 0.5 * MM, 0]
    return root
