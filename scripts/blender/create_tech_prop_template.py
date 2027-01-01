"""Crea un componente procedural: .blend editable, .glb, vista previa y datos del recurso.

Se ejecuta dentro de Blender; normalmente lo lanza blender_run.py model.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compat import reset_scene, script_args, setup_output  # noqa: E402

import bpy  # noqa: E402

from common.config import load_profile, load_style  # noqa: E402
from common.paths import read_json, write_json  # noqa: E402
from export_model import GLTF_LOSSES, describe, export_glb  # noqa: E402
from generators import NAMES, build, module  # noqa: E402
from generators.base import DISCLAIMER  # noqa: E402
from geometry import BuildContext, descendants  # noqa: E402
from scene_builder import build_scene  # noqa: E402


def capabilities(root) -> list[str]:
    """Animaciones de la biblioteca que admite el modelo."""
    parts = descendants(root)
    found = ["spin", "turntable", "reveal", "highlight", "move", "label"]
    if any("ts_explode" in o and any(o["ts_explode"]) for o in parts):
        found += ["explode", "assemble"]
    if any("ts_spin_axis" in o for o in parts):
        found += ["fan_spin", "airflow"]
    if any("ts_bar" in o for o in parts):
        found.append("bar_chart")
    return found


def main() -> None:
    setup_output()
    parser = argparse.ArgumentParser(prog="create_tech_prop_template.py", description=__doc__)
    parser.add_argument("--generator", choices=NAMES, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Carpeta de salida")
    parser.add_argument("--name", required=True)
    parser.add_argument("--params", type=Path, help="JSON con parámetros del generador")
    parser.add_argument("--style", default="tech-cinematic")
    parser.add_argument("--detail", default="high", choices=("low", "medium", "high"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--no-preview", action="store_true")
    args = script_args(parser)
    params = read_json(args.params) if args.params else {}
    style = load_style(args.style)
    scene = reset_scene(args.name)
    collection = bpy.data.collections.new(args.name)
    scene.collection.children.link(collection)
    root = build(args.generator, BuildContext(style, args.detail, args.seed, collection), params, args.name)
    bpy.context.view_layer.update()
    info = describe(root)
    args.output.mkdir(parents=True, exist_ok=True)
    blend, glb = (args.output / f"{args.name}{suffix}" for suffix in (".blend", ".glb"))
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
    export_glb(root, glb)
    info.update(generator=args.generator, label=module(args.generator).LABEL, params=params, style=args.style, detail=args.detail, seed=args.seed,
                animation_capabilities=capabilities(root), disclaimer=DISCLAIMER, gltf_losses=GLTF_LOSSES, blender=bpy.app.version_string)
    write_json(args.output / f"{args.name}.info.json", info)
    if not args.no_preview:
        profile = {**load_profile("preview"), "detail": args.detail}
        spec = {"id": args.name, "blender_range": [1, 1], "camera": {"moves": []},
                "assets": [{"id": args.name, "generator": args.generator, "params": params}]}
        build_scene(spec, style, profile, 30, seed=args.seed)
        bpy.context.scene.render.filepath = str(args.output / f"{args.name}.png")
        bpy.ops.render.render(write_still=True)
    print("TS_OK")


main()
