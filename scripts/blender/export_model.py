"""Exporta modelos a GLB y comprueba por reimportación que conservan lo esencial.

Uso directo en Blender (proceso aparte): --verify modelo.glb --expected esperado.json --report salida.json
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compat import reset_scene, script_args, setup_output  # noqa: E402

import bpy  # noqa: E402

from geometry import descendants, world_bounds  # noqa: E402

METERS_PER_UNIT = 0.1
GLTF_LOSSES = [
    "Relieve procedural cepillado (nodos de ruido): glTF solo admite texturas.",
    "Curvas de interpolación distintas de lineal, constante o Bézier: se hornean o aproximan.",
    "Restricciones y drivers: no existen en glTF, solo se exporta el movimiento resultante.",
    "Luces de área, mundo y profundidad de campo: no forman parte de la exportación.",
    "Emisión mayor que 1 depende de la extensión KHR_materials_emissive_strength del visor.",
]


def describe(root) -> dict:
    """Atributos que la reimportación debe conservar. Medidas en milímetros."""
    objects = descendants(root)
    low, high = world_bounds(objects)
    meshes = [o for o in objects if o.type == "MESH"]
    return {
        "dimensions_mm": [round(d * 100, 2) for d in (high - low)],
        "triangles": sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons),
        "meshes": len(meshes),
        "parts": sorted({o["ts_part"] for o in objects if "ts_part" in o}),
        "materials": sorted({s.material.name for o in meshes for s in o.material_slots if s.material}),
        "pivots": {o["ts_part"]: [round(c * 100, 2) for c in (o.matrix_world.translation - root.matrix_world.translation)]
                   for o in objects if "ts_spin_axis" in o},
    }


def export_glb(root, path: Path) -> None:
    """Exporta en metros (unidad de glTF) sin dejar cambios en la escena."""
    bpy.ops.object.select_all(action="DESELECT")
    for obj in descendants(root):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = root
    scale = root.scale.copy()
    root.scale = scale * METERS_PER_UNIT
    bpy.context.view_layer.update()  # sin esto el exportador usa la matriz anterior
    try:
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
                                  export_extras=True, export_yup=True, export_cameras=False, export_lights=False)
    finally:
        root.scale = scale
        bpy.context.view_layer.update()


def compare(expected: dict, path: Path) -> dict:
    """Reimporta y compara. Devuelve las diferencias encontradas."""
    reset_scene("Reimportacion")
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    roots = [o for o in bpy.data.objects if "ts_generator" in o and (o.parent is None or "ts_part" not in o)]
    if not roots:
        return {"ok": False, "differences": ["no se conserva el objeto raíz ni sus propiedades"]}
    # El importador ya convierte metros a la unidad de la escena (1/scale_length): no se reescala.
    root = next((o for o in roots if o.parent is None), roots[0])
    actual, differences = describe(root), []
    for axis, a, b in zip("XYZ", expected["dimensions_mm"], actual["dimensions_mm"]):
        if abs(a - b) > max(0.05, a * 0.002):
            differences.append(f"dimensión {axis}: {a} mm → {b} mm")
    for name in ("parts", "materials"):
        lost = sorted(set(expected[name]) - set(actual[name]))
        if lost:
            differences.append(f"{name} perdidos: {', '.join(lost)}")
    if expected["triangles"] != actual["triangles"]:
        # El importador descarta triángulos de área nula; más de un 1 % sí es una pérdida.
        if abs(expected["triangles"] - actual["triangles"]) > expected["triangles"] * 0.01:
            differences.append(f"triángulos: {expected['triangles']} → {actual['triangles']}")
    for name, pivot in expected["pivots"].items():
        other = actual["pivots"].get(name)
        if other is None or any(abs(a - b) > 0.1 for a, b in zip(pivot, other)):
            differences.append(f"pivote de {name}: {pivot} → {other}")
    return {"ok": not differences, "differences": differences, "actual": actual}


def main() -> None:
    from common.paths import read_json, write_json
    setup_output()
    parser = argparse.ArgumentParser(prog="export_model.py")
    parser.add_argument("--verify", type=Path, required=True)
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = script_args(parser)
    write_json(args.report, compare(read_json(args.expected), args.verify))


if __name__ == "__main__":
    main()
