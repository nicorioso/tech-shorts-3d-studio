"""Render mínimo para comprobar que un motor funciona en este equipo. Lo usa doctor.py."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compat import eevee_id, reset_scene, script_args, set_png, setup_output  # noqa: E402

import bpy  # noqa: E402

from common.paths import write_json  # noqa: E402
from scene_builder import enable_gpu  # noqa: E402


def main() -> None:
    setup_output()
    parser = argparse.ArgumentParser(prog="gpu_probe.py", description=__doc__)
    parser.add_argument("--engine", choices=("eevee", "cycles"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = script_args(parser)
    scene = reset_scene("prueba")
    bpy.ops.mesh.primitive_monkey_add()
    bpy.ops.object.light_add(type="SUN", rotation=(0.8, 0, 0.4))
    bpy.context.object.data.energy = 4
    bpy.ops.object.camera_add(location=(0, -5, 0), rotation=(1.5708, 0, 0))
    scene.camera = bpy.context.object
    scene.render.resolution_x, scene.render.resolution_y = 180, 320
    device, name = "GPU", ""
    if args.engine == "cycles":
        scene.render.engine = "CYCLES"
        device = enable_gpu() or "CPU"
        scene.cycles.device, scene.cycles.samples = device, 32
        preferences = bpy.context.preferences.addons["cycles"].preferences
        name = ", ".join(d.name for d in preferences.devices if d.use) if device == "GPU" else "procesador"
    else:
        scene.render.engine = eevee_id()
        name = "motor en segundo plano"
    set_png(scene)
    image = args.output.with_suffix(".png")
    scene.render.filepath = str(image)
    begin = time.monotonic()
    bpy.ops.render.render(write_still=True)
    seconds = round(time.monotonic() - begin, 2)
    pixels = list(bpy.data.images.load(str(image)).pixels)
    light = pixels[0::4]
    write_json(args.output, {"device": device, "name": name, "seconds": seconds, "pixels_ok": max(light) - min(light) > 0.1})
    print("TS_OK")


main()
