"""Alimentos y recipientes simplificados, compartidos por los modelos de la cocina."""
from __future__ import annotations

from geometry import ball, box, boxes, cylinder, empty, lathe, plate, tube

FOODS = ("tomato", "carrot", "cheese", "egg", "lettuce", "bread", "onion", "pepper")


def food(ctx, kind: str, size: float, parent, location=(0, 0, 0)):
    """Ingrediente apoyado en su base. 'size' es su ancho aproximado en mm."""
    root, s, mat = empty(ctx, kind, parent, location), size, ctx.materials.get
    if kind == "tomato":
        ball(ctx, "tomate", (s * 0.5, s * 0.5, s * 0.42), (0, 0, s * 0.42), mat("food", "#E23B2A"), root)
        for i in range(5):
            box(ctx, "hoja", (s * 0.3, s * 0.09, s * 0.03), (0, 0, s * 0.83), mat("matte", "#3F9B46"), root, bevel=s * 0.01, rotation=(0, 12, i * 72))
        cylinder(ctx, "tallo", s * 0.035, s * 0.12, (0, 0, s * 0.89), mat("matte", "#3F9B46"), root, bevel=0, segments=10)
    elif kind == "carrot":
        body = lathe(ctx, "zanahoria", [(0, -s * 0.62), (s * 0.07, -s * 0.56), (s * 0.17, s * 0.3), (s * 0.14, s * 0.42), (0, s * 0.44)], (0, 0, s * 0.17), mat("food", "#F0802A"), root)
        body.rotation_euler = (1.5707963, 0, 0.6)
        for i in (-1, 0, 1):
            leaf = ball(ctx, "hoja", (s * 0.05, s * 0.2, s * 0.05), (s * 0.3 + i * s * 0.04, -s * 0.46 - abs(i) * s * 0.02, s * 0.2), mat("matte", "#4CA64F"), root)
            leaf.rotation_euler[2] = 0.6 + i * 0.35
    elif kind == "cheese":
        plate(ctx, "queso", [(s * 0.5, -s * 0.3), (s * 0.34, s * 0.3), (-s * 0.5, -s * 0.06)], s * 0.42, (0, 0, s * 0.21), mat("food", "#FFC83D"), root, [(s * 0.24, -s * 0.08, s * 0.07), (0, 0, s * 0.05)], bevel=s * 0.02)
    elif kind == "egg":
        for x in (-0.22, 0.24):
            ball(ctx, "huevo", (s * 0.2, s * 0.2, s * 0.26), (x * s, x * s * 0.4, s * 0.25), mat("ceramic", "#F3DFC4"), root)
    elif kind == "lettuce":
        for i, (x, y, z, r) in enumerate([(0, 0, 0.3, 0.3), (0.2, 0.1, 0.24, 0.24), (-0.2, 0.06, 0.25, 0.25), (0.04, -0.2, 0.22, 0.22), (-0.05, 0.22, 0.24, 0.23)]):
            ball(ctx, "lechuga", (s * r, s * r, s * r * 0.9), (s * x, s * y, s * z), mat("matte", "#63B84A" if i % 2 else "#4DA23F"), root)
    elif kind == "bread":
        ball(ctx, "pan", (s * 0.6, s * 0.26, s * 0.24), (0, 0, s * 0.2), mat("matte", "#C98643"), root)
        for x in (-0.28, 0, 0.28):
            box(ctx, "corte", (s * 0.05, s * 0.3, s * 0.03), (x * s, 0, s * (0.43 - abs(x) * 0.12)), mat("matte", "#EBC68C"), root, bevel=s * 0.012, rotation=(0, 0, 28))
    elif kind == "onion":
        lathe(ctx, "cebolla", [(0, 0), (s * 0.24, s * 0.05), (s * 0.4, s * 0.3), (s * 0.28, s * 0.58), (s * 0.06, s * 0.72), (0, s * 0.92)], (0, 0, 0), mat("food", "#B04C7C"), root)
    elif kind == "pepper":
        for x, y in ((-0.14, -0.1), (0.14, -0.1), (0, 0.14)):
            ball(ctx, "pimiento", (s * 0.24, s * 0.24, s * 0.42), (x * s, y * s, s * 0.42), mat("food", "#3FA34D"), root)
        cylinder(ctx, "tallo", s * 0.05, s * 0.2, (0, 0, s * 0.88), mat("matte", "#2F7A39"), root, bevel=s * 0.01, segments=10)
    else:
        raise ValueError(f"Alimento desconocido: {kind}. Disponibles: {', '.join(FOODS)}")
    return root


def jar(ctx, kind: str, width: float, height: float, parent, location=(0, 0, 0), color="#D8442F"):
    """Conserva apoyada en su base: 'can' lata, 'jar' frasco, 'box' caja o 'bottle' botella."""
    root, w, h, mat = empty(ctx, kind, parent, location), width / 2, height, ctx.materials.get
    if kind == "can":
        cylinder(ctx, "lata", w, h, (0, 0, h / 2), ctx.mat("steel"), root, bevel=w * 0.06)
        cylinder(ctx, "etiqueta", w * 1.015, h * 0.72, (0, 0, h / 2), mat("matte", color), root, bevel=0)
        box(ctx, "sello", (w * 0.8, w * 0.1, h * 0.3), (0, -w * 1.0, h / 2), mat("paper"), root, bevel=w * 0.03)
    elif kind == "jar":
        lathe(ctx, "frasco", [(0, 0), (w * 0.9, 0), (w, h * 0.06), (w, h * 0.68), (w * 0.72, h * 0.8), (w * 0.72, h * 0.82), (0, h * 0.82)], (0, 0, 0), mat("food", color), root)
        cylinder(ctx, "tapa", w * 0.8, h * 0.16, (0, 0, h * 0.9), mat("matte", "accent"), root, bevel=w * 0.06)
        box(ctx, "sello", (w * 1.0, w * 0.1, h * 0.3), (0, -w * 0.97, h * 0.38), mat("paper"), root, bevel=w * 0.03)
    elif kind == "box":
        box(ctx, "caja", (w * 2, w * 1.3, h), (0, 0, h / 2), mat("matte", color), root, bevel=w * 0.05)
        box(ctx, "sello", (w * 1.4, w * 0.06, h * 0.34), (0, -w * 0.66, h * 0.58), mat("paper"), root, bevel=0)
    elif kind == "bottle":
        lathe(ctx, "botella", [(0, 0), (w * 0.6, 0), (w * 0.64, h * 0.04), (w * 0.64, h * 0.56), (w * 0.24, h * 0.74), (w * 0.22, h * 0.94), (0, h * 0.94)], (0, 0, 0), mat("food", color), root)
        cylinder(ctx, "tapon", w * 0.27, h * 0.1, (0, 0, h * 0.96), mat("matte", "accent"), root, bevel=w * 0.04)
        box(ctx, "sello", (w * 0.72, w * 0.1, h * 0.26), (0, -w * 0.6, h * 0.3), mat("paper"), root, bevel=w * 0.03)
    return root


def pot(ctx, radius: float, height: float, parent, location=(0, 0, 0)):
    """Olla con asas y vapor no incluido."""
    root, r, h = empty(ctx, "olla", parent, location), radius, height
    lathe(ctx, "olla_cuerpo", [(0, 0), (r * 0.94, 0), (r, h * 0.06), (r, h), (r * 1.05, h), (r * 1.05, h * 0.95)], (0, 0, 0), ctx.mat("steel"), root)
    cylinder(ctx, "caldo", r * 0.95, h * 0.04, (0, 0, h * 0.9), ctx.materials.get("food", "heat"), root, bevel=0)
    for side in (-1, 1):
        tube(ctx, "asa", [(side * r, -r * 0.3, h * 0.72), (side * r * 1.28, -r * 0.2, h * 0.74), (side * r * 1.28, r * 0.2, h * 0.74), (side * r, r * 0.3, h * 0.72)], r * 0.07, ctx.mat("rubber"), root)
    return root
