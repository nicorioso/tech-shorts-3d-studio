"""Diferencias de API entre Blender 4.2 LTS y 5.x, y argumentos tras '--'.

Comprobado en 4.2.21 y 5.1.2. Notas oficiales: EEVEE pasó de BLENDER_EEVEE_NEXT a
BLENDER_EEVEE en 5.0; las acciones por capas guardan las curvas en channelbags.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
for folder in (SCRIPTS, SCRIPTS / "blender"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import bpy  # noqa: E402


def script_args(parser: argparse.ArgumentParser) -> argparse.Namespace:
    """Analiza solo los argumentos posteriores a '--'."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return parser.parse_args(argv)


def setup_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def eevee_id() -> str:
    engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    # En segundo plano la lista puede no incluir motores externos, pero EEVEE siempre está.
    return "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"


def iter_fcurves(datablock):
    """Curvas del datablock, tanto en acciones clásicas como por capas."""
    data = getattr(datablock, "animation_data", None)
    action = data.action if data else None
    if not action:
        return []
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    slot = data.action_slot
    found = []
    for layer in action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(slot) if slot else None
            if bag:
                found += list(bag.fcurves)
    return found


def action_fcurves(action):
    """Todas las curvas de una acción, sin depender de un slot concreto."""
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    return [c for layer in action.layers for strip in layer.strips for bag in strip.channelbags for c in bag.fcurves]


def set_enum(owner, name: str, *values: str) -> str | None:
    """Asigna el primer valor admitido por esta versión."""
    for value in values:
        try:
            setattr(owner, name, value)
            return value
        except TypeError:
            continue
    return None


def set_png(scene) -> None:
    settings = scene.render.image_settings
    if hasattr(settings, "media_type"):
        settings.media_type = "IMAGE"  # Blender 5.0+: antes de file_format
    settings.file_format = "PNG"
    settings.color_mode = "RGB"
    settings.color_depth = "8"
    settings.compression = 15


def reset_scene(name: str = "Escena"):
    """Archivo vacío con una escena nueva: no quedan el cubo, la luz ni la cámara iniciales."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = name
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.1  # 1 unidad de Blender = 100 mm reales
    scene.unit_settings.length_unit = "MILLIMETERS"
    return scene
