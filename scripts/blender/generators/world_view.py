"""Paisaje en relieve para mostrar cómo se construye una imagen: malla, superficies, materiales y luz.

Cada etapa es una pieza ('wire', 'clay', 'color', 'light') con la misma geometría, lista para revelarse en orden.
"""
from __future__ import annotations

import math

import bpy

from geometry import MM, _finish, ball, box, boxes, cylinder, empty, lathe, part, plate
from .base import make_root, merge_params

LABEL = "Paisaje por etapas"
VIEW = {"azimuth": 0, "elevation": 8}
DEFAULTS = {"width": 600, "height": 336, "depth": 120, "stages": "all"}
LIMITS = {"width": (60, 1200), "height": (40, 800), "depth": (10, 400)}


def _ridge(x, seed, scale):
    return scale * (0.5 + 0.28 * math.sin(x * 2.1 + seed) + 0.16 * math.sin(x * 5.3 + seed * 2.7) + 0.08 * math.sin(x * 11.0 + seed * 1.3))


def _terrain(ctx, name, w, h, d, material, parent):
    """Colinas: una rejilla de bajo poligonaje que sube hacia el fondo, con base cerrada."""
    nx, ny = 26, 8
    verts, faces = [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x, t = -w / 2 + w * i / nx, j / ny
            bump = 0.07 * math.sin(i * 0.9 + j * 1.4) + 0.05 * math.sin(i * 0.43 - j * 0.8)
            z = -h / 2 + h * (0.2 + 0.2 * t + bump * (0.5 + t))
            verts.append((x * MM, (-d / 2 + d * 0.62 * t) * MM, z * MM))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    base = len(verts)
    verts += [((-w / 2 + w * i / nx) * MM, -d / 2 * MM, -h / 2 * MM) for i in range(nx + 1)]
    faces += [(base + i, base + i + 1, i + 1, i) for i in range(nx)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    return _finish(ctx, mesh, name, material, parent, (0, 0, 0), smooth=False)


def _mountain(ctx, name, w, h, y, seed, top, material, parent, snow=None):
    points = [(-w / 2 + w * i / 22, -h / 2 + _ridge(i / 22 * 6, seed, top) ) for i in range(23)]
    return plate(ctx, name, [(w / 2, -h / 2), *reversed(points), (-w / 2, -h / 2)], 5, (0, y, 0), material, parent, facing="Y", bevel=0)


def _tree(ctx, x, y, z, s, trunk, leaf, parent):
    cylinder(ctx, "tronco", s * 0.07, s * 0.34, (x, y, z + s * 0.15), trunk, parent, bevel=0, segments=8)
    for i, (r, low) in enumerate(((0.34, 0.26), (0.27, 0.5), (0.18, 0.74))):
        cylinder(ctx, "copa", s * r, s * 0.38, (x, y, z + s * (low + 0.19)), leaf, parent, radius2=s * 0.02, bevel=0, segments=9)


def _house(ctx, x, y, z, s, wall, roof, door, window, parent):
    box(ctx, "casa", (s, s * 0.7, s * 0.62), (x, y, z + s * 0.31), wall, parent, bevel=s * 0.015)
    gable = plate(ctx, "techo", [(s * 0.62, 0), (0, s * 0.46), (-s * 0.62, 0)], s * 0.82, (x, y, z + s * 0.6), roof, parent, facing="Y", bevel=s * 0.01)
    box(ctx, "chimenea", (s * 0.12, s * 0.12, s * 0.34), (x + s * 0.3, y, z + s * 0.94), wall, parent, bevel=s * 0.01)
    box(ctx, "puerta", (s * 0.2, s * 0.03, s * 0.36), (x - s * 0.2, y - s * 0.36, z + s * 0.18), door, parent, bevel=s * 0.01)
    box(ctx, "ventana", (s * 0.24, s * 0.03, s * 0.2), (x + s * 0.2, y - s * 0.36, z + s * 0.36), window, parent, bevel=s * 0.01)


def _landscape(ctx, parent, w, h, d, m):
    """Toda la geometría con el diccionario de materiales de una etapa."""
    if m.get("sky"):
        box(ctx, "cielo", (w, 2, h), (0, d / 2 - 2, 0), m["sky"], parent, bevel=0)
    _mountain(ctx, "montes_lejos", w, h, d * 0.36, 1.2, h * 0.86, m["far"], parent)
    _mountain(ctx, "montes_cerca", w, h, d * 0.25, 4.1, h * 0.68, m["near"], parent)
    _terrain(ctx, "colinas", w, h, d, m["grass"], parent)
    for x, t, s in ((-0.4, 0.3, 0.3), (-0.3, 0.62, 0.24), (-0.2, 0.2, 0.34), (0.32, 0.66, 0.24), (0.42, 0.3, 0.33), (0.1, 0.8, 0.18), (-0.07, 0.72, 0.2)):
        _tree(ctx, x * w, -d / 2 + d * 0.62 * t, -h / 2 + h * (0.2 + 0.2 * t) - h * 0.01, h * s, m["trunk"], m["leaf"], parent)
    _house(ctx, w * 0.17, -d * 0.2, -h * 0.25, h * 0.27, m["wall"], m["roof"], m["door"], m["window"], parent)


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    w, h, d = p["width"], p["height"], p["depth"]
    root, mat = make_root(ctx, name, "world_view", p), ctx.materials.get
    # Cada etapa va 0,6 mm por delante: dos superficies a la misma profundidad se anulan y salen negras
    stages = ("wire", "clay", "color", "light") if p["stages"] == "all" else tuple(p["stages"].split(","))
    same = lambda material: {k: material for k in ("far", "near", "grass", "trunk", "leaf", "wall", "roof", "door", "window")}
    if "wire" in stages:
        wire = part(ctx, "wire", root)
        _landscape(ctx, wire, w, h, d, same(mat("emissive", "data")))
        for obj in wire.children_recursive:
            if obj.type == "MESH":
                modifier = obj.modifiers.new("Malla", "WIREFRAME")
                modifier.thickness = h * 0.0055 * MM
                obj.visible_shadow = False
    if "clay" in stages:
        _landscape(ctx, part(ctx, "clay", root, (0, -0.6, 0)), w, h, d, {**same(mat("matte", "#8FA3BF")), "sky": mat("matte", "#22344F")})
    colors = {"far": "#5E7FA8", "near": "#3F6690", "grass": "#5FA845", "trunk": "#7A4E2D", "leaf": "#2E8B57", "wall": "#F0E2C8", "roof": "#D8503A", "door": "#7A4E2D", "window": "#FFC83D"}
    if "color" in stages:
        _landscape(ctx, part(ctx, "color", root, (0, -1.2, 0)), w, h, d, {**{k: mat("matte", c) for k, c in colors.items()}, "sky": mat("matte", "#6DB4E8")})
    # 'again' repite la imagen terminada: sirve para apagarla y volver a mostrarla en el mismo plano
    for stage in [s for s in stages if s in ("light", "again")]:
        lit = part(ctx, stage, root, (0, -1.8, 0))
        warm = {"far": "#8A7FB8", "near": "#5A6BA8", "grass": "#79C24B", "trunk": "#8A5A35", "leaf": "#37A566", "wall": "#FFE9C4", "roof": "#F0603F", "door": "#8A5A35"}
        _landscape(ctx, lit, w, h, d, {**{k: mat("screen_lit", c) for k, c in warm.items()}, "window": mat("emissive", "accent"), "sky": mat("screen_lit", "#FFB56B")})
        for i, (z, tone) in enumerate(((0.42, "#5B7BD0"), (0.27, "#9C86C8"), (0.13, "#E39A8C"))):
            box(ctx, "cielo_banda", (w, 1, h * 0.17), (0, d / 2 - 4.5 - i * 0.2, h * z), mat("screen_lit", tone), lit, bevel=0)
        cylinder(ctx, "sol", h * 0.1, 2, (-w * 0.2, d / 2 - 8, h * 0.2), mat("emissive", "#FFE08A"), lit, axis="Y", bevel=0)
        for x, z, s in ((0.26, 0.34, 0.1), (-0.36, 0.38, 0.07)):
            for dx, r in ((-0.9, 0.7), (0, 1.0), (0.9, 0.65)):
                ball(ctx, "nube", (h * s * r, 4, h * s * r * 0.6), (x * w + dx * h * s, d / 2 - 12, z * h), mat("screen_lit", "#FFFFFF"), lit)
    # Una etapa que aún no se revela es transparente, pero su sombra dejaría en negro a la anterior
    for obj in root.children_recursive:
        if obj.type == "MESH":
            obj.visible_shadow = False
    return root
