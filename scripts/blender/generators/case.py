"""Gabinete de torre con cristal hacia -Y: fondo en X (frontal en +X), ancho en Y, alto en Z."""
from __future__ import annotations

from geometry import box, grille, part, plate, rounded_outline, screws, tube
from . import cooler as cooler_model, gpu as gpu_model, motherboard as board_model, psu as psu_model
from .base import make_root, merge_params, nest
from .fan import add_fan

LABEL = "Gabinete"
VIEW = {"azimuth": 30, "elevation": 12}
DEFAULTS = {"width": 220, "height": 460, "depth": 440, "front_fans": 3, "rear_fan": True, "glass": True, "populated": True, "cooler": True, "rgb": True}
LIMITS = {"width": (180, 320), "height": (380, 620), "depth": (360, 620), "front_fans": (0, 3)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    colors = dict(ctx.colors)
    w, h, d = p["width"], p["height"], p["depth"]
    root = make_root(ctx, name, "case", p)
    shell = ctx.mat("metal_dark", "case")
    frame = part(ctx, "chassis", root)
    box(ctx, "case_bottom", (d, w, 3), (0, 0, -h / 2 + 1.5), shell, frame, bevel=1)
    box(ctx, "case_back_panel", (d - 6, 2, h - 6), (0, w / 2 - 1, 0), shell, frame, bevel=0.5)
    for x in (-d / 2 + 8, d / 2 - 8):
        box(ctx, "case_pillar", (10, 10, h - 6), (x, -w / 2 + 6, 0), shell, frame, bevel=1.5)
    box(ctx, "case_shroud", (d - 30, w - 22, 3), (-4, 2, -h / 2 + 104), ctx.mat("plastic", "shroud"), frame, bevel=0.6)
    box(ctx, "case_shroud_face", (d - 30, 2, 98), (-4, -w / 2 + 14, -h / 2 + 54), ctx.mat("plastic", "shroud"), frame, bevel=0.6)
    for x in (-d * 0.36, d * 0.36):
        box(ctx, "case_foot", (46, w * 0.84, 12), (x, 0, -h / 2 - 6), ctx.mat("rubber"), frame, bevel=3)
    rear = part(ctx, "rear", root, (-d / 2 + 1, 0, 0), (-70, 0, 0))
    grille(ctx, "case_rear_mesh", w * 0.8, h * 0.9, 1.6, 9, (0, 0, 0), shell, rear).rotation_euler = (1.5707963, 0, 1.5707963)
    front = part(ctx, "front", root, (d / 2 - 1, 0, 0), (110, 0, 0))
    mesh = grille(ctx, "case_front_mesh", w * 0.9, h * 0.95, 1.4, 6, (2, 0, 0), ctx.mat("plastic", "front"), front)
    mesh.rotation_euler = (1.5707963, 0, 1.5707963)
    for y in (-1, 1):
        box(ctx, "case_front_edge", (8, 8, h - 4), (0, y * (w / 2 - 5), 0), shell, front, bevel=1.5)
    if p["rgb"]:
        box(ctx, "case_front_light", (2, 2, h * 0.86), (5, -w / 2 + 5, 0), ctx.mat("emissive", "light"), front, bevel=0.5)
    top = part(ctx, "top", root, (0, 0, h / 2 - 1), (0, 0, 90))
    grille(ctx, "case_top_mesh", d * 0.84, w * 0.7, 1.4, 7, (0, 0, 0), ctx.mat("plastic"), top)
    for y in (-1, 1):
        box(ctx, "case_top_edge", (d, w * 0.13, 4), (0, y * w * 0.43, 0), shell, top, bevel=1)
    if p["glass"]:
        pane = part(ctx, "glass", root, (0, -w / 2 - 2, 0), (0, -150, 0))
        box(ctx, "case_glass", (d - 8, 3, h - 8), (0, 0, 0), ctx.mat("glass"), pane, bevel=0.5)
        # Marco y tirador: hacen visible el panel cuando se retira
        rim = [((0, 0, s * (h / 2 - 9)), (d - 6, 4.4, 9)) for s in (-1, 1)] + [((s * (d / 2 - 9), 0, 0), (9, 4.4, h - 6)) for s in (-1, 1)]
        for index, (center, size) in enumerate(rim):
            box(ctx, f"case_glass_rim_{index}", size, center, ctx.mat("metal"), pane, bevel=1)
        screws(ctx, "case_glass_screw", [(x * (d / 2 - 9), -2.6, z * (h / 2 - 9)) for x in (-1, 1) for z in (-1, 1)], 4, pane, axis="Y")
    for i in range(p["front_fans"]):
        z = (i - (p["front_fans"] - 1) / 2) * 124 + 32
        holder = part(ctx, f"front_fan_{i + 1}", root, (d / 2 - 22, 0, z), (70, 0, 0))
        mount = part(ctx, f"front_mount_{i + 1}", holder)
        mount.rotation_euler[2] = -1.5707963  # el frente mira hacia el interior (-X)
        add_fan(ctx, root, f"front_{i + 1}", 120, 25, rgb=p["rgb"], axis_part=mount)
    if p["rear_fan"]:
        holder = part(ctx, "rear_fan", root, (-d / 2 + 18, 0, h * 0.28), (-45, 0, 0))
        mount = part(ctx, "rear_mount", holder)
        mount.rotation_euler[2] = 1.5707963
        add_fan(ctx, root, "rear", 120, 25, rgb=p["rgb"], axis_part=mount)
    if p["populated"]:
        ctx.colors = {}
        board_z = h / 2 - 180
        board_x = -d / 2 + 152
        # La placa (XY, +Z) queda vertical con los componentes hacia el cristal (-Y)
        nest(board_model.build(ctx, {"ram_installed": 2, "rgb": p["rgb"], "cpu_installed": not p["cooler"], "ssd_installed": not p["cooler"]}, f"{name}.board"), root, "motherboard",
             (board_x, w / 2 - 10, board_z), (90, 0, 0), (0, -25, 0))
        socket = (board_x - 244 * 0.06, board_z + 305 * 0.22)
        depth_left = w - 24
        height = min(150, depth_left - 22)
        if p["cooler"]:
            nest(cooler_model.build(ctx, {"height": height, "width": 110, "fan_size": 100, "rgb": p["rgb"]}, f"{name}.cooler"), root, "cooler",
                 (socket[0], w / 2 - 17 - height / 2, socket[1]), (90, 0, 90), (0, -75, 20))
        nest(gpu_model.build(ctx, {"length": 270, "height": 112, "thickness": 46, "rgb": p["rgb"]}, f"{name}.gpu"), root, "gpu",
             (-d / 2 + 142, w / 2 - 20 - 62, board_z - 305 * 0.12 - 26), (90, 0, 0), (0, -95, -20))
        nest(psu_model.build(ctx, {"width": 150, "depth": 140, "internals": False}, f"{name}.psu"), root, "psu",
             (-d / 2 + 76, 0, -h / 2 + 48), (0, 0, 90), (-40, -70, 0))
        cables = part(ctx, "cables", root)
        tube(ctx, "case_cable_atx", [(board_x + 112, w / 2 - 20, board_z + 25), (board_x + 140, w / 2 - 34, board_z + 15), (board_x + 150, w / 2 - 12, board_z - 20)], 7, ctx.mat("rubber"), cables)
        tube(ctx, "case_cable_gpu", [(-d / 2 + 223, w / 2 - 130, board_z - 62), (-d / 2 + 250, w / 2 - 152, board_z - 78), (-d / 2 + 262, w / 2 - 120, -h / 2 + 106)], 4, ctx.mat("rubber"), cables)
        ctx.colors = colors
    return root
