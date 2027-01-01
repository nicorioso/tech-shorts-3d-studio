"""Cable entre puntos dados, con conectores. Guarda su recorrido para que la energía o los datos lo sigan."""
from __future__ import annotations

from mathutils import Vector

from geometry import box, part, tube
from .base import make_root, merge_params

LABEL = "Cable"
VIEW = {"azimuth": 20, "elevation": 20}
DEFAULTS = {"points": [[0, 0, 0], [40, 0, 30], [100, 0, 30], [140, 0, 0]], "radius": 3.0, "strands": 1, "plug_start": 0.0, "plug_end": 0.0, "color": "#14181F"}
LIMITS = {"radius": (0.3, 20), "strands": (1, 6), "plug_start": (0, 60), "plug_end": (0, 60)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    root = make_root(ctx, name, "cable", p)
    points, radius = p["points"], p["radius"]
    line = part(ctx, "line", root)
    across = Vector(points[-1]) - Vector(points[0])
    side = across.cross(Vector((0, 0, 1)))
    side = side.normalized() if side.length > 1e-6 else Vector((1, 0, 0))
    for i in range(p["strands"]):
        shift = side * (i - (p["strands"] - 1) / 2) * radius * 1.9
        strand = tube(ctx, f"cable_{i + 1}", [tuple(Vector(q) + shift) for q in points], radius, ctx.materials.get("rubber", p["color"]), line)
        if i != p["strands"] // 2:
            del strand["ts_path"]  # una sola estela por cable
    for label, end, near, size in (("plug_start", points[0], points[1], p["plug_start"]), ("plug_end", points[-1], points[-2], p["plug_end"])):
        if size:
            plug = part(ctx, label, root, end)
            heading = Vector(near) - Vector(end)
            plug.rotation_euler = heading.to_track_quat("Z", "Y").to_euler()
            box(ctx, f"{label}_cuerpo", (max(size, radius * 2 * p["strands"]), size * 0.6, size * 0.9), (0, 0, size * 0.3), ctx.mat("plastic"), plug, bevel=size * 0.08)
            box(ctx, f"{label}_traba", (size * 0.3, size * 0.12, size * 0.5), (0, -size * 0.34, size * 0.35), ctx.mat("plastic_light"), plug, bevel=size * 0.03)
    return root
