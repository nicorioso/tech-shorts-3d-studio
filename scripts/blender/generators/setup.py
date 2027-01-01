"""Monitor y escritorio básico. El usuario mira desde -Y."""
from __future__ import annotations

from geometry import box, boxes, cylinder, part, plate, rounded_outline, text, tube
from . import case as case_model, world_view
from .base import make_root, merge_params, nest

LABEL = "Monitor y escritorio"
VIEW = {"azimuth": 22, "elevation": 12}
DEFAULTS = {"desk_width": 1000, "desk_depth": 560, "monitor_width": 610, "monitor_ratio": 1.7778, "keyboard": True, "mouse": True, "tower": False,
            "screen": "bars", "screen_text": "", "legs": False, "desk": True, "world_stages": "all"}
LIMITS = {"desk_width": (500, 2200), "desk_depth": (350, 1000), "monitor_width": (300, 1300), "monitor_ratio": (0.5, 3.6)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    if p["screen"] not in ("bars", "text", "off", "world"):
        raise ValueError("screen debe ser 'bars', 'text', 'world' u 'off'")
    root = make_root(ctx, name, "setup", p)
    w, d = p["desk_width"], p["desk_depth"]
    desk = part(ctx, "desk", root)
    if p["desk"]:
        box(ctx, "setup_desk", (w, d, 24), (0, 0, -12), ctx.mat("desk", "desk"), desk, bevel=4)
    if p["legs"]:
        for x in (-1, 1):
            for y in (-1, 1):
                box(ctx, "setup_leg", (45, 45, 700), (x * (w / 2 - 50), y * (d / 2 - 50), -374), ctx.mat("metal_dark"), desk, bevel=3)
    mw = p["monitor_width"]
    mh = mw / p["monitor_ratio"]
    lift = 95 + mh / 2
    monitor = part(ctx, "monitor", root, (0, d * 0.2, lift), (0, 0, 60))
    box(ctx, "setup_monitor_body", (mw + 12, 16, mh + 12), (0, 0, 0), ctx.mat("plastic", "monitor"), monitor, bevel=3)
    box(ctx, "setup_monitor_back", (mw * 0.5, 30, mh * 0.5), (0, 20, 0), ctx.mat("plastic", "monitor"), monitor, bevel=8)
    screen = part(ctx, "screen", monitor, (0, -8.2, 0))
    box(ctx, "setup_screen", (mw, 0.8, mh), (0, 0, 0), ctx.mat("screen", "screen"), screen, bevel=0)
    if p["screen"] == "bars":
        heights = (0.3, 0.44, 0.38, 0.6, 0.72)
        for i, value in enumerate(heights):
            box(ctx, f"setup_bar_{i + 1}", (mw * 0.09, 0.8, mh * value), ((i - 2) * mw * 0.15, -0.8, -mh * 0.38 + mh * value / 2),
                ctx.mat("emissive2" if i == 4 else "emissive"), screen, bevel=0)
    elif p["screen"] == "text":
        content = p["screen_text"] or "PC"
        text(ctx, "setup_screen_text", content, min(mh * 0.4, mw / max(3, len(content)) * 1.3), (0, -0.8, 0), ctx.mat("emissive"), screen, facing="Y", depth=0.4)
    elif p["screen"] == "world":
        # El relieve sale hacia el espectador, como si la pantalla fuera una ventana
        depth = mw * 0.16
        nest(world_view.build(ctx, {"width": round(mw), "height": round(mh), "depth": round(depth), "stages": p["world_stages"]}, f"{name}.world"), screen, "world", (0, -depth / 2 - 0.6, 0))
    stand = part(ctx, "stand", root, (0, d * 0.2 + 24, 0))
    box(ctx, "setup_neck", (46, 16, lift), (0, 14, lift / 2), ctx.mat("metal"), stand, bevel=3)
    plate(ctx, "setup_base", rounded_outline(mw * 0.4, 170, 20), 8, (0, 0, 4), ctx.mat("metal"), stand, bevel=1.5)
    if p["keyboard"]:
        keys = part(ctx, "keyboard", root, (-w * 0.04, -d * 0.24, 0), (0, -40, 30))
        box(ctx, "setup_keyboard", (360, 130, 16), (0, 0, 9), ctx.mat("plastic", "keyboard"), keys, bevel=4)
        rows = [((-162 + c * 23.2, 46 - r * 23, 20), (19.5, 19.5, 7)) for r in range(5) for c in range(15) if not (r == 4 and 3 < c < 9)]
        boxes(ctx, "setup_keys", rows + [((-23, -46, 20), (113, 19.5, 7))], ctx.mat("plastic_light", "keys"), keys)
        box(ctx, "setup_key_light", (350, 122, 1.2), (0, 0, 17.2), ctx.mat("emissive", "light"), keys, bevel=0)
    if p["mouse"]:
        mouse = part(ctx, "mouse", root, (w * 0.27, -d * 0.24, 0), (40, -40, 30))
        box(ctx, "setup_mouse", (62, 116, 34), (0, 0, 18), ctx.mat("plastic", "mouse"), mouse, bevel=15)
        cylinder(ctx, "setup_wheel", 9, 7, (0, 32, 31), ctx.mat("emissive"), mouse, axis="X", bevel=1)
    if p["tower"]:
        ctx.colors = {}
        nest(case_model.build(ctx, {"populated": False}, f"{name}.tower"), root, "tower", (w / 2 - 130, d * 0.05, 242), (0, 0, -90), (120, 0, 0))
    return root
