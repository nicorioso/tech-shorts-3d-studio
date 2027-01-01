"""Tarjeta gráfica. Largo en X, alto en Z, grosor en Y; los ventiladores miran a -Y."""
from __future__ import annotations

from geometry import box, boxes, capacitors, chip, contacts, fins, part, plate, rounded_outline, screws, text, traces, tube
from .base import make_root, merge_params
from .fan import rotor
from geometry import ring

LABEL = "Tarjeta gráfica"
VIEW = {"azimuth": 26, "elevation": 14}
DEFAULTS = {"length": 290, "height": 120, "thickness": 50, "fans": 3, "vram_chips": 8, "heatpipes": 4,
            "rgb": True, "backplate": True, "label": "GPU", "ports": 4, "fan_blades": 11}
LIMITS = {"length": (150, 360), "height": (90, 160), "thickness": (30, 80), "fans": (1, 3), "vram_chips": (1, 12),
          "heatpipes": (0, 8), "ports": (1, 5), "fan_blades": (5, 15)}


def build(ctx, params, name):
    p = merge_params(DEFAULTS, LIMITS, params)
    length, height, thick = p["length"], p["height"], p["thickness"]
    root = make_root(ctx, name, "gpu", p)
    front, back = -thick / 2, thick / 2

    # Cubierta con aberturas reales para los ventiladores
    shroud = part(ctx, "shroud", root, (0, front + 3, 0), (0, -75, 0))
    radius = min(height * 0.43, length / p["fans"] * 0.46)
    centers = [(-length / 2 + length * (i + 0.5) / p["fans"]) for i in range(p["fans"])]
    plate(ctx, "gpu_shroud", rounded_outline(length, height, 9), 5, (0, 0, 0), ctx.mat("metal_dark", "shroud"), shroud,
          [(x, 0, radius) for x in centers], facing="Y", bevel=1.2)
    for side in (-1, 1):
        box(ctx, "gpu_rail", (length * 0.97, thick * 0.42, 3), (0, thick * 0.21, side * (height / 2 - 2.5)), ctx.mat("plastic", "shroud_side"), shroud, bevel=1)
    for x in centers:
        ring(ctx, "gpu_fan_rim", radius + 2.2, radius - 0.3, 2, (x, -2.6, 0), ctx.mat("aluminium", "rim"), shroud, axis="Y")
    for a, b in zip(centers, centers[1:]):
        for side in (-1, 1):
            box(ctx, "gpu_accent", (length * 0.05, 1.2, 2), ((a + b) / 2, -2.9, side * height * 0.37), ctx.mat("emissive2" if side > 0 else "aluminium"), shroud,
                bevel=0.3, rotation=(0, side * 35, 0))
    if p["rgb"]:
        box(ctx, "gpu_light", (length * 0.5, 3, 1.4), (length * 0.05, thick * 0.1, height / 2 - 0.4), ctx.mat("emissive", "light"), shroud, bevel=0.4)
    if p["label"]:
        # Texto sobre el canto superior, legible desde arriba y desde el frente elevado
        text(ctx, "gpu_label", p["label"], 13, (-length * 0.36, thick * 0.2, height / 2 - 0.9), ctx.mat("label"), shroud, depth=0.4)

    for index, x in enumerate(centers, 1):
        hub = part(ctx, f"fan_{index}", root, (x, front + 8, 0), (0, -120, 0), spin="Y")
        rotor(ctx, f"gpu_fan{index}", radius * 0.95, 10, p["fan_blades"], hub)

    # Disipador
    depth = thick - 24
    sink = part(ctx, "heatsink", root, (0, front + 14 + depth / 2, 0), (0, -35, 0))
    fins(ctx, "gpu_fins", (length * 0.93, depth, height * 0.84), 2.4, 0.5, material=ctx.mat("aluminium", "fins"), parent=sink)
    for i in range(p["heatpipes"]):
        z = height * 0.3 * (1 - 2 * (i + 0.5) / p["heatpipes"])
        tube(ctx, "gpu_heatpipe", [(-length * 0.47, 0, z * 1.15), (-length * 0.2, depth * 0.3, z * 0.7), (0, depth * 0.42, z * 0.55),
                                   (length * 0.2, depth * 0.3, z * 0.7), (length * 0.47, 0, z * 1.15)], 2.8, ctx.mat("copper"), sink)
    box(ctx, "gpu_coldplate", (48, 3, 48), (-length * 0.06, depth / 2 + 0.5, 0), ctx.mat("copper"), sink, bevel=0.4)

    # PCB y componentes (caras hacia -Y)
    board = part(ctx, "pcb", root, (0, back - 6, 0), (0, 15, 0))
    pcb_length = length * 0.9
    plate(ctx, "gpu_pcb", rounded_outline(pcb_length, height * 0.9, 3), 1.6, (-length * 0.03, 0, 0), ctx.mat("pcb", "pcb"), board,
          [(sx * pcb_length * 0.47 - length * 0.03, sz * height * 0.4, 1.6) for sx in (-1, 1) for sz in (-1, 1)], facing="Y", bevel=0.1)
    layer = traces(ctx, "gpu_traces", pcb_length * 0.94, height * 0.82, 90, (-length * 0.03, -0.84, 0), board)
    if layer:
        layer.rotation_euler[0] = 1.5707963
    cx = -length * 0.06
    die = part(ctx, "gpu_chip", board, (cx, -0.8, 0), (0, -8, 0))
    chip(ctx, "gpu_package", (42, 42, 2), (0, 0, 0), die, facing="Y", die=True, label="GPU")
    memory = part(ctx, "vram", board, (cx, -0.8, 0), (0, -4, 0))
    slots = [(-36, z) for z in (26, 9, -9, -26)] + [(36, z) for z in (26, 9, -9, -26)] + [(x, 36) for x in (-10, 10)] + [(x, -36) for x in (-10, 10)]
    for index, (x, z) in enumerate(slots[:p["vram_chips"]], 1):
        chip(ctx, f"gpu_vram_{index}", (14, 12, 1.1), (x, 0, z), memory, facing="Y", label="VRAM" if ctx.detail != "low" else None)
    power = part(ctx, "vrm", board, (length * 0.27, -0.8, 0))
    boxes(ctx, "gpu_chokes", [((x, -2.5, z), (8, 5, 8)) for x in (0, 22) for z in range(-34, 40, 12)], ctx.mat("metal_dark"), power)
    boxes(ctx, "gpu_mosfets", [((11, -0.6, z), (5, 1.2, 6)) for z in range(-34, 40, 12)], ctx.mat("chip"), power)
    for cap in capacitors(ctx, "gpu_cap", [(34, -3, z) for z in range(-30, 36, 12)], 2.8, 6, power):
        cap.rotation_euler[0] = 1.5707963
    box(ctx, "gpu_power_socket", (24, 11, 12), (length * 0.3, -3, height * 0.43), ctx.mat("plastic"), board, bevel=0.5)
    edge = -height * 0.45 - 4
    box(ctx, "gpu_edge", (88, 1.6, 9), (-length * 0.2, 0, edge), ctx.mat("pcb", "pcb"), board, bevel=0.1)
    for y in (-0.86, 0.86):
        contacts(ctx, "gpu_gold", 42, 84, (1.3, 0.12, 7), (-length * 0.2, y, edge - 0.5), board)

    if p["backplate"]:
        cover = part(ctx, "backplate", root, (0, back - 1, 0), (0, 60, 0))
        plate(ctx, "gpu_backplate", rounded_outline(length * 0.97, height * 0.93, 7), 1.8, (0, 0, 0), ctx.mat("metal_dark", "backplate"), cover,
              [(length * 0.33, z, 3.2) for z in (-30, -18, -6, 6, 18, 30)], facing="Y")
        for screw in screws(ctx, "gpu_back_screw", [(x, 1.5, z) for x in (-length * 0.43, -length * 0.16, length * 0.12) for z in (-height * 0.38, height * 0.38)], 2.4, cover, axis="Y"):
            screw.rotation_euler = (0, 0, 3.1415927)
    bracket = part(ctx, "bracket", root, (-length / 2 - 1.5, 0, 0), (-35, 0, 0))
    box(ctx, "gpu_bracket", (1.4, thick * 0.84, height * 1.02), (0, 1, 2), ctx.mat("nickel"), bracket, bevel=0.3)
    # Lengüetas que unen el soporte con la placa
    reach = length * 0.03
    boxes(ctx, "gpu_tabs", [((reach / 2, back - 6, sz * height * 0.34), (reach, 1.4, 9)) for sz in (-1, 1)], ctx.mat("nickel"), bracket)
    boxes(ctx, "gpu_ports", [((-0.9, thick * 0.12, height * 0.33 - i * height * 0.17), (1.2, 7, 16)) for i in range(p["ports"])], ctx.mat("rubber"), bracket)
    return root
