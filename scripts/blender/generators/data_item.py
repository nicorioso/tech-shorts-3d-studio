"""Iconos 3D de información: bloque, instrucción, archivo, foto, música, video y receta. Planos en XY, miran a +Z."""
from __future__ import annotations

from geometry import MM, _curve_to_mesh, box, boxes, cylinder, empty, part, plate, rounded_outline
from materials import palette_color
from .base import make_root, merge_params

LABEL = "Icono de información"
VIEW = {"azimuth": 0, "elevation": 70}
KINDS = ("cube", "instruction", "file", "photo", "music", "video", "recipe")
DEFAULTS = {"kind": "file", "size": 40, "color": "data"}
LIMITS = {"size": (2, 400)}


def _sheet(ctx, name, points, thickness, z, material, parent):
    return plate(ctx, name, points, thickness, (0, 0, z), material, parent, bevel=thickness * 0.25)


def make(ctx, kind: str, size: float, name: str, color=None):
    """Icono con color propio por objeto. Devuelve su raíz."""
    if kind not in KINDS:
        raise ValueError(f"Icono desconocido: {kind}. Disponibles: {', '.join(KINDS)}")
    root, s = empty(ctx, name), size
    body, ink = ctx.materials.data(), ctx.mat("ink")
    made = []
    if kind == "cube":
        made.append(box(ctx, "dato", (s, s, s * 0.55), (0, 0, 0), body, root, bevel=s * 0.14))
    elif kind == "instruction":
        made.append(box(ctx, "dato", (s * 1.25, s * 0.8, s * 0.16), (0, 0, 0), body, root, bevel=s * 0.07))
        boxes(ctx, "trazos", [((-s * 0.42, s * y, s * 0.085), (s * 0.12, s * 0.09, s * 0.03)) for y in (-0.2, 0, 0.2)] + [((s * 0.1, s * 0.2, s * 0.085), (s * 0.66, s * 0.09, s * 0.03)), ((0, 0, s * 0.085), (s * 0.46, s * 0.09, s * 0.03)), ((s * 0.06, -s * 0.2, s * 0.085), (s * 0.58, s * 0.09, s * 0.03))], ink, root)
    elif kind == "recipe":
        made.append(box(ctx, "hoja", (s * 0.8, s * 1.1, s * 0.04), (0, 0, 0), ctx.mat("paper"), root, bevel=s * 0.02))
        boxes(ctx, "trazos", [((0, s * 0.38, s * 0.024), (s * 0.5, s * 0.1, s * 0.01))] + [((s * (0.04 if i % 2 else 0), s * (0.16 - i * 0.16), s * 0.024), (s * (0.5 if i % 2 else 0.58), s * 0.045, s * 0.01)) for i in range(4)], ink, root)
        box(ctx, "marca", (s * 0.16, s * 0.12, s * 0.07), (0, s * 0.53, s * 0.02), ctx.materials.get("matte", "accent"), root, bevel=s * 0.02)
    elif kind == "file":
        w, h, fold = s * 0.4, s * 0.5, s * 0.24
        made.append(_sheet(ctx, "dato", [(w, h - fold), (w - fold, h), (-w, h), (-w, -h), (w, -h)], s * 0.14, 0, body, root))
        boxes(ctx, "trazos", [((-s * 0.02, s * y, s * 0.075), (s * 0.5, s * 0.07, s * 0.03)) for y in (0.06, -0.12, -0.3)] + [((-s * 0.15, s * 0.26, s * 0.075), (s * 0.24, s * 0.07, s * 0.03))], ink, root)
    elif kind == "photo":
        made.append(box(ctx, "dato", (s, s * 0.8, s * 0.14), (0, 0, 0), body, root, bevel=s * 0.06))
        box(ctx, "fondo", (s * 0.84, s * 0.64, s * 0.03), (0, 0, s * 0.065), ink, root, bevel=0)
        made.append(_sheet(ctx, "montes", [(s * 0.38, -s * 0.26), (s * 0.18, s * 0.06), (s * 0.06, -s * 0.08), (-s * 0.14, s * 0.18), (-s * 0.38, -s * 0.26)], s * 0.04, s * 0.095, body, root))
        made.append(cylinder(ctx, "sol", s * 0.08, s * 0.04, (s * 0.24, s * 0.18, s * 0.095), body, root, bevel=0, segments=16))
    elif kind == "video":
        made.append(box(ctx, "dato", (s, s * 0.76, s * 0.14), (0, 0, 0), body, root, bevel=s * 0.07))
        _sheet(ctx, "play", [(s * 0.2, 0), (-s * 0.13, s * 0.2), (-s * 0.13, -s * 0.2)], s * 0.04, s * 0.085, ink, root)
    elif kind == "music":
        for x in (-0.22, 0.26):
            made.append(cylinder(ctx, "nota", s * 0.17, s * 0.14, (s * x, -s * 0.32, 0), body, root, bevel=s * 0.03, segments=20))
            made.append(box(ctx, "plica", (s * 0.08, s * 0.7, s * 0.14), (s * (x + 0.13), s * 0.03, 0), body, root, bevel=s * 0.02))
        made.append(box(ctx, "barra", (s * 0.56, s * 0.16, s * 0.14), (s * 0.15, s * 0.36, 0), body, root, bevel=s * 0.02))
    for obj in made:
        obj.color = color or palette_color(ctx.style, "data")
    return root


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    root = make_root(ctx, name, "data_item", p)
    holder = part(ctx, "icon", root)
    make(ctx, p["kind"], p["size"], f"{name}.icono", palette_color(ctx.style, p["color"])).parent = holder
    return root
