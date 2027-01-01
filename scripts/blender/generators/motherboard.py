"""Placa base simplificada apoyada en XY, componentes hacia +Z."""
from __future__ import annotations

from geometry import box, boxes, capacitors, cylinder, fins, part, plate, rounded_outline, screws, text, traces
from . import cpu as cpu_model, ram as ram_model, ssd as ssd_model
from .base import make_root, merge_params, nest

LABEL = "Placa base"
VIEW = {"azimuth": 26, "elevation": 48}
DEFAULTS = {"width": 244, "depth": 305, "ram_slots": 4, "pcie_slots": 3, "ram_installed": 0, "cpu_installed": False, "ssd_installed": False, "rgb": True}
LIMITS = {"width": (170, 305), "depth": (170, 330), "ram_slots": (1, 8), "pcie_slots": (1, 5), "ram_installed": (0, 8)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    if p["ram_installed"] > p["ram_slots"]:
        raise ValueError("ram_installed no puede superar ram_slots")
    colors = dict(ctx.colors)
    w, d = p["width"], p["depth"]
    root = make_root(ctx, name, "motherboard", p)
    board = part(ctx, "pcb", root)
    holes = [(x * (w / 2 - 7), y * (d / 2 - 8), 2) for x in (-1, 1) for y in (-1, 0, 1)]
    plate(ctx, "mb_pcb", rounded_outline(w, d, 3), 1.6, (0, 0, 0), ctx.mat("pcb", "pcb"), board, holes, bevel=0.1)
    traces(ctx, "mb_traces", w * 0.95, d * 0.95, 260, (0, 0, 0.84), board, line=0.6)
    screws(ctx, "mb_screw", [(x, y, 1.6) for x, y, _ in holes], 3, board)

    sx, sy = -w * 0.06, d * 0.22
    socket = part(ctx, "socket", root, (sx, sy, 0.8), (0, 0, 25))
    plate(ctx, "mb_socket_frame", rounded_outline(56, 56, 3), 4, (0, 0, 2), ctx.mat("nickel"), socket, [], bevel=0.5)
    box(ctx, "mb_socket", (43, 43, 2.4), (0, 0, 4), ctx.mat("plastic_light"), socket, bevel=0.3)
    grid = 9 if ctx.detail == "low" else 18
    boxes(ctx, "mb_socket_pins", [((-18 + 36 * i / (grid - 1), -18 + 36 * j / (grid - 1), 5.25), (0.9, 0.9, 0.2)) for i in range(grid) for j in range(grid)], ctx.mat("gold"), socket)
    box(ctx, "mb_lever", (1.6, 58, 1.6), (31, 0, 3), ctx.mat("nickel"), socket, bevel=0.4)
    if p["cpu_installed"]:
        ctx.colors = {}
        nest(cpu_model.build(ctx, {}, f"{name}.cpu"), root, "cpu", (sx, sy, 7.2), explode=(0, 0, 60))
        ctx.colors = colors

    slots = part(ctx, "ram_slots", root, (w * 0.28, sy, 0.8), (0, 0, 20))
    pitch = min(9.5, w * 0.16 / p["ram_slots"])
    for i in range(p["ram_slots"]):
        x = (i - (p["ram_slots"] - 1) / 2) * pitch
        box(ctx, f"mb_dimm_{i + 1}", (5.5, 140, 7), (x, 0, 3.5), ctx.mat("plastic" if i % 2 else "metal_dark"), slots, bevel=0.5)
        box(ctx, f"mb_dimm_gap_{i + 1}", (1.6, 133, 0.3), (x, 0, 7.05), ctx.mat("gold"), slots, bevel=0)
        for end in (-1, 1):
            box(ctx, "mb_latch", (5, 4, 11), (x, end * 71, 5.5), ctx.mat("plastic_light"), slots, bevel=0.6)
    for i in range(p["ram_installed"]):
        ctx.colors = {}
        x = w * 0.28 + (i - (p["ram_slots"] - 1) / 2) * pitch
        module = ram_model.build(ctx, {"rgb": p["rgb"], "heatspreader": pitch >= 8}, f"{name}.ram{i + 1}")
        nest(module, root, f"ram_{i + 1}", (x, sy, 23), (0, 0, 90), (0, 0, 70))
        ctx.colors = colors

    expansion = part(ctx, "pcie", root, (-w * 0.1, -d * 0.12, 0.8), (0, 0, 20))
    for i in range(p["pcie_slots"]):
        y = -i * min(41, d * 0.34 / p["pcie_slots"])
        long = i % 2 == 0
        size = 89 if long else 39
        box(ctx, f"mb_pcie_{i + 1}", (size, 7.5, 9), (0 if long else -25, y, 4.5), ctx.mat("nickel" if i == 0 else "plastic"), expansion, bevel=0.6)
        box(ctx, f"mb_pcie_gap_{i + 1}", (size - 6, 2, 0.3), (0 if long else -25, y, 9.1), ctx.mat("rubber"), expansion, bevel=0)

    m2 = part(ctx, "m2", root, (-w * 0.1, d * 0.0, 0.8), (0, 0, 28))
    if p["ssd_installed"]:
        nest(ssd_model.build(ctx, {}, f"{name}.ssd"), root, "ssd", (-w * 0.1, 0, 4), explode=(0, 0, 45))
        box(ctx, "mb_m2_socket", (6, 23, 4), (-42, 0, 2), ctx.mat("plastic"), m2, bevel=0.3)
    else:
        box(ctx, "mb_m2_cover", (92, 24, 6), (0, 0, 4), ctx.mat("metal_dark", "heatsink"), m2, bevel=1)
    cooling = part(ctx, "heatsinks", root, (0, 0, 0.8), (0, 0, 35))
    fins(ctx, "mb_vrm_left", (20, 88, 26), 6, 3.4, (sx - 48, sy + 4, 14), ctx.mat("metal_dark", "heatsink"), cooling, axis="Y")
    fins(ctx, "mb_vrm_top", (80, 18, 24), 6, 3.4, (sx, sy + 46, 13), ctx.mat("metal_dark", "heatsink"), cooling)
    box(ctx, "mb_chipset", (54, 54, 9), (w * 0.24, -d * 0.24, 5), ctx.mat("metal_dark", "heatsink"), cooling, bevel=2)
    if p["rgb"]:
        box(ctx, "mb_chipset_light", (38, 2, 0.8), (w * 0.24, -d * 0.24, 9.7), ctx.mat("emissive", "light"), cooling, bevel=0.2, rotation=(0, 0, 35))
    ports = part(ctx, "io", root, (-w / 2 + 12, d * 0.28, 0.8), (-20, 0, 20))
    box(ctx, "mb_io_cover", (30, 110, 36), (4, 0, 18), ctx.mat("plastic", "io_cover"), ports, bevel=3)
    boxes(ctx, "mb_io_ports", [((-11.6, -45 + i * 15, 10 + 14 * (i % 2)), (1.4, 12, 8)) for i in range(7)], ctx.mat("nickel"), ports)
    box(ctx, "mb_atx24", (8, 52, 11), (w / 2 - 7, d * 0.08, 6), ctx.mat("plastic"), board, bevel=0.6)
    box(ctx, "mb_eps", (20, 9, 11), (-w * 0.26, d / 2 - 8, 6), ctx.mat("plastic"), board, bevel=0.6)
    boxes(ctx, "mb_sata", [((w / 2 - 6, -d * 0.16 - i * 17, 5), (12, 14, 8)) for i in range(4)], ctx.mat("rubber"), board)
    capacitors(ctx, "mb_cap", [(sx - 30 + i * 9, sy - 38, 5) for i in range(7)] + [(-w * 0.36 + i * 9, -d * 0.45, 5) for i in range(5)], 3.2, 8.5, board)
    cylinder(ctx, "mb_battery", 10, 3.2, (w * 0.05, -d * 0.2, 2.6), ctx.mat("nickel"), board, bevel=0.5)
    text(ctx, "mb_silkscreen", "ATX", 9, (-w * 0.38, -d * 0.38, 0.9), ctx.mat("label"), board, depth=0.05)
    return root
