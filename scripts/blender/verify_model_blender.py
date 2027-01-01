"""Inspecciona un modelo 3D sin modificarlo y escribe model-report.json y model-report.md.

  blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
    --python verify_model_blender.py -- --input modelo.glb --output informes --profile final

Admite .blend, .glb, .gltf y .obj. Cada hallazgo indica si es determinista,
heurístico o si exige revisión manual.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compat import action_fcurves, script_args, setup_output  # noqa: E402

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from common.config import deep_merge, load_thresholds  # noqa: E402
from common.model_report import SECURITY_NOTE, overall_status, render_markdown  # noqa: E402
from common.paths import read_json, sha256_file, write_json, write_text  # noqa: E402
from common.validation import require_valid  # noqa: E402

FORMATS = {".blend", ".glb", ".gltf", ".obj"}
COSTLY = {"SUBSURF", "MULTIRES", "REMESH", "BOOLEAN", "OCEAN", "FLUID", "PARTICLE_SYSTEM", "CLOTH", "SOFT_BODY", "NODES", "DISPLACE"}
GLTF_NODES = {"BSDF_PRINCIPLED", "EMISSION", "OUTPUT_MATERIAL", "TEX_IMAGE", "NORMAL_MAP", "UVMAP", "MAPPING", "TEX_COORD", "MIX", "MIX_SHADER",
              "BSDF_TRANSPARENT", "SEPARATE_COLOR", "COMBINE_COLOR", "VALUE", "RGB", "GROUP", "VERTEX_COLOR", "MATH", "REROUTE", "FRAME", "ATTRIBUTE", "LIGHT_PATH"}
MOVING = re.compile(r"fan|rotor|blade|wheel|gear|aspa|ventilador|rueda|helice", re.I)


class Report:
    """Acumula hallazgos con el formato de model-report.schema.json."""

    def __init__(self):
        self.findings: list[dict] = []

    def add(self, code, severity, kind, obj, description, evidence="", impact="", fix="", steps=None, manual=False):
        self.findings.append({"id": f"{code}-{len(self.findings) + 1:03d}", "severity": severity, "check_type": kind, "object": obj,
                              "description": description, "evidence": str(evidence), "impact": impact, "recommendation": fix,
                              "fix_steps": steps or [], "manual_review": manual})


def load(path: Path) -> None:
    """Abre o importa en la sesión actual, con los scripts incrustados desactivados."""
    suffix = path.suffix.lower()
    if suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if suffix == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        bpy.ops.import_scene.gltf(filepath=str(path))


def topology(mesh, weld: bool, area_limit: float, unit: float) -> dict:
    """Métricas de una malla. 'weld' une vértices que glTF duplica por normales o UV."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    if weld and bm.verts:
        size = max((max(v.co[i] for v in bm.verts) - min(v.co[i] for v in bm.verts)) for i in range(3))
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=max(size * 1e-6, 1e-9))
    boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    data = {
        "loose_vertices": sum(1 for v in bm.verts if not v.link_edges), "loose_edges": sum(1 for e in bm.edges if not e.link_faces),
        "boundary_edges": boundary, "non_manifold_edges": sum(1 for e in bm.edges if len(e.link_faces) > 2),
        "degenerate_faces": sum(1 for f in bm.faces if f.calc_area() * unit ** 2 < area_limit),
        "flipped_edges": sum(1 for e in bm.edges if len(e.link_faces) == 2 and not e.is_contiguous),
    }
    closed = bm.faces and not boundary and not data["non_manifold_edges"]
    data["closed"] = bool(closed)
    data["volume_sign"] = (1 if bm.calc_volume(signed=True) >= 0 else -1) if closed else 0
    bm.free()
    return data


def check_geometry(report: Report, limits: dict, weld: bool, unit: float) -> tuple[list[dict], dict]:
    graph = bpy.context.evaluated_depsgraph_get()
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    cache, rows, totals = {}, [], Counter()
    open_meshes = []
    for obj in meshes:
        mesh = obj.data
        if mesh.name not in cache:
            if len(mesh.polygons) > limits["max_topology_faces"]:
                cache[mesh.name] = None
                report.add("GEO-SKIP", "NOT_CHECKED", "deterministic", obj.name, "Malla demasiado grande para el análisis topológico", f"{len(mesh.polygons)} caras", fix="Aumenta max_topology_faces si dispones de memoria")
            else:
                cache[mesh.name] = topology(mesh, weld, limits["degenerate_area_m2"], unit)
                info = cache[mesh.name]
                name = obj.name
                if info["degenerate_faces"]:
                    report.add("GEO-DEG", "WARNING", "deterministic", name, "Caras degeneradas (área casi nula)", f"{info['degenerate_faces']} caras", "Sombreado con artefactos y fallos al exportar", "Disolver degeneradas en una copia", ["Modo edición > Malla > Limpieza > Disolver degeneradas"])
                if info["loose_vertices"] or info["loose_edges"]:
                    report.add("GEO-LOOSE", "WARNING", "deterministic", name, "Elementos sueltos", f"{info['loose_vertices']} vértices, {info['loose_edges']} aristas", "No se renderizan y alteran las dimensiones", "Eliminar elementos sueltos en una copia", ["Modo edición > Malla > Limpieza > Eliminar suelto"])
                if info["non_manifold_edges"]:
                    report.add("GEO-NMF", "WARNING", "deterministic", name, "Aristas compartidas por más de dos caras", f"{info['non_manifold_edges']} aristas", "Normales ambiguas y problemas con booleanas", "Separar las superficies que se tocan", manual=True)
                if info["flipped_edges"]:
                    report.add("GEO-NRM", "WARNING", "deterministic", name, "Caras vecinas con orientación opuesta", f"{info['flipped_edges']} aristas", "Zonas oscuras o invisibles con culling", "Recalcular normales hacia el exterior en una copia", ["Modo edición > seleccionar todo > Mayús+N"])
                elif info["volume_sign"] < 0:
                    report.add("GEO-INV", "WARNING", "deterministic", name, "Malla cerrada con las normales hacia dentro", "volumen con signo negativo", "Sombreado invertido en motores con culling", "Invertir normales", ["Modo edición > Malla > Normales > Invertir"])
                if info["boundary_edges"]:
                    open_meshes.append(name)
        evaluated = obj.evaluated_get(graph)
        final = evaluated.to_mesh()
        final.calc_loop_triangles()
        mesh.calc_loop_triangles()
        row = {"name": obj.name, "mesh": mesh.name, "vertices": len(mesh.vertices), "edges": len(mesh.edges), "faces": len(mesh.polygons), "triangles": len(mesh.loop_triangles),
               "evaluated_triangles": len(final.loop_triangles), "dimensions_mm": [round(d * unit * 1000, 3) for d in obj.dimensions], "modifiers": [m.type for m in obj.modifiers],
               "parent": obj.parent.name if obj.parent else None, "topology": cache[mesh.name]}
        evaluated.to_mesh_clear()
        rows.append(row)
        for key in ("vertices", "edges", "faces", "triangles", "evaluated_triangles"):
            totals[key] += row[key]
    if open_meshes:
        report.add("GEO-OPEN", "INFO", "deterministic", ", ".join(open_meshes[:8]), "Mallas abiertas; puede ser intencional (láminas, calcomanías)", f"{len(open_meshes)} mallas", "Solo importa para impresión 3D, booleanas o refracción", "Ninguna si es intencional", manual=True)
    if not meshes or not totals["faces"]:
        report.add("GEO-EMPTY", "ERROR", "deterministic", "", "El archivo no contiene caras renderizables", f"{len(meshes)} mallas", "No hay nada que mostrar", "Comprueba la exportación de origen")
    return rows, {"mesh_objects": len(meshes), "unique_meshes": len(cache), **totals}


def check_transforms(report: Report, unit: float) -> dict:
    objects = list(bpy.context.scene.objects)
    for obj in objects:
        scale = obj.matrix_world.to_scale()
        local = obj.scale
        if min(abs(c) for c in local) < 1e-6 and obj.type == "MESH":
            report.add("TRF-ZERO", "ERROR", "deterministic", obj.name, "Escala nula en el fotograma actual", tuple(round(c, 6) for c in local), "El objeto desaparece", "Comprobar si es una aparición animada", manual=True)
        elif obj.matrix_world.determinant() < 0 and obj.type == "MESH":
            report.add("TRF-NEG", "WARNING", "deterministic", obj.name, "Escala negativa (reflejo)", tuple(round(c, 4) for c in local), "Puede invertir normales al aplicar o exportar", "Aplicar la escala en una copia y revisar normales", ["Ctrl+A > Escala", "Recalcular normales"])
        elif obj.type == "MESH" and max(scale) / max(min(scale), 1e-9) > 1.01:
            report.add("TRF-NUS", "INFO", "deterministic", obj.name, "Escala no uniforme; puede ser una decisión de estilo", tuple(round(c, 4) for c in scale), "Los biseles posteriores se deforman", "Aplicar escala solo si se va a editar")
    def depth(obj):
        return 0 if obj.parent is None else 1 + depth(obj.parent)
    points = [o.matrix_world @ Vector(c) for o in objects if o.type == "MESH" for c in o.bound_box]
    dims = [round((max(p[i] for p in points) - min(p[i] for p in points)) * unit * 1000, 3) for i in range(3)] if points else [0, 0, 0]
    report.add("TRF-SCALE", "NOT_CHECKED", "manual", "", "Escala física real sin comprobar: no hay referencia dimensional fiable", f"dimensiones declaradas: {dims} mm", "Proporciones incorrectas junto a otros recursos", "Comparar con una medida conocida del producto", manual=True)
    settings = bpy.context.scene.unit_settings
    return {"dimensions_mm": dims, "max_depth": max((depth(o) for o in objects), default=0), "roots": [o.name for o in objects if o.parent is None][:20],
            "units": {"system": settings.system, "scale_length": settings.scale_length}}


def check_materials(report: Report, limits: dict) -> tuple[list[dict], list[dict]]:
    used: dict[str, list[str]] = {}
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or not obj.data.polygons:
            continue
        slots = [s.material for s in obj.material_slots]
        if not any(slots):
            report.add("MAT-NONE", "WARNING", "deterministic", obj.name, "Objeto sin material", "", "Se renderiza con gris por defecto", "Asignar un material")
        elif None in slots:
            report.add("MAT-SLOT", "INFO", "deterministic", obj.name, "Ranura de material vacía", "", "Solo afecta si alguna cara la usa", "Eliminar la ranura")
        for material in filter(None, slots):
            used.setdefault(material.name, []).append(obj.name)
    rows, textured = [], {}
    for name, owners in used.items():
        material = bpy.data.materials[name]
        nodes = material.node_tree.nodes if material.node_tree else []
        kinds = sorted({n.type for n in nodes})
        images = [n.image for n in nodes if n.type == "TEX_IMAGE" and n.image]
        empty = sum(1 for n in nodes if n.type == "TEX_IMAGE" and not n.image)
        if empty:
            report.add("MAT-IMG", "WARNING", "deterministic", name, "Nodo de imagen sin imagen asignada", f"{empty} nodos", "Aparece negro o rosa", "Asignar o eliminar el nodo")
        if images:
            textured[name] = owners
        lost = [k for k in kinds if k not in GLTF_NODES]
        if lost:
            report.add("MAT-GLTF", "INFO", "heuristic", name, "Nodos que glTF no conserva", ", ".join(lost), "El aspecto cambia al exportar", "Hornear a texturas si se necesita en GLB")
        rows.append({"name": name, "objects": len(owners), "node_types": kinds, "images": [i.name for i in images]})
    for name, owners in textured.items():
        for owner in owners:
            if not bpy.data.objects[owner].data.uv_layers:
                report.add("MAT-UV", "WARNING", "deterministic", owner, "Usa texturas de imagen pero no tiene mapa UV", f"material {name}", "La textura no se proyecta bien", "Crear UV o usar coordenadas generadas", ["Modo edición > U > Desplegado inteligente"], manual=True)
    images = []
    for image in bpy.data.images:
        if image.source not in {"FILE", "TILED"} or image.users == 0:
            continue
        path = Path(bpy.path.abspath(image.filepath, library=image.library)) if image.filepath else None
        missing = not image.packed_file and not (path and path.is_file())
        size = list(image.size)
        images.append({"name": image.name, "path": image.filepath, "packed": bool(image.packed_file), "missing": missing, "size": size})
        if missing:
            report.add("TEX-MISS", "ERROR", "deterministic", image.name, "Textura no encontrada", image.filepath, "Se ve rosa o sin detalle", "Restaurar el archivo o corregir la ruta", ["Archivo > Datos externos > Buscar archivos ausentes"])
        elif max(size) > limits["texture_px_warn"]:
            report.add("TEX-BIG", "WARNING", "heuristic", image.name, "Textura muy grande para el perfil", f"{size[0]}×{size[1]}", "Consumo de VRAM", "Usar una copia reducida")
    for library in bpy.data.libraries:
        found = Path(bpy.path.abspath(library.filepath)).is_file()
        report.add("DEP-LIB", "INFO" if found else "ERROR", "deterministic", library.name, "Biblioteca .blend vinculada" + ("" if found else " que no existe"), library.filepath, "El archivo no es autocontenido", "Hacer locales los datos en una copia")
    return rows, images


def check_gltf_files(report: Report, path: Path) -> None:
    """Referencias externas de .gltf y .mtl: el importador puede omitirlas sin avisar."""
    suffix = path.suffix.lower()
    refs: list[tuple[str, Path]] = []
    if suffix == ".gltf":
        data = read_json(path)
        from urllib.parse import unquote
        refs = [(i["uri"], path.parent / unquote(i["uri"])) for key in ("images", "buffers") for i in data.get(key, []) if i.get("uri") and not i["uri"].startswith("data:")]
    elif suffix == ".obj":
        text = path.read_text(encoding="utf-8", errors="replace")
        for library in re.findall(r"^mtllib\s+(.+?)\s*$", text, re.M):
            source = path.parent / library
            refs.append((library, source))
            if source.is_file():
                for line in re.findall(r"^\s*(?:map_\w+|bump|disp|decal|refl)\s+(.+?)\s*$", source.read_text(encoding="utf-8", errors="replace"), re.M):
                    name = line if not line.startswith("-") else line.split()[-1]
                    refs.append((name, source.parent / name))
    known = {f["evidence"] for f in report.findings if f["id"].startswith("TEX-MISS")}
    for name, target in refs:
        if not target.is_file() and not any(Path(k).name == Path(name).name for k in known):
            report.add("TEX-MISS", "ERROR", "deterministic", name, "Archivo externo no encontrado", str(target), "Material o geometría incompletos", "Restaurar el archivo junto al modelo")


def check_animation(report: Report) -> dict:
    scene = bpy.context.scene
    actions = [{"name": a.name, "curves": len(c := action_fcurves(a)), "keyframes": sum(len(f.keyframe_points) for f in c), "range": [round(x, 2) for x in a.frame_range]} for a in bpy.data.actions]
    drivers = [(o.name, d.data_path, d.driver.type) for o in scene.objects if o.animation_data for d in o.animation_data.drivers]
    for name, path, kind in drivers:
        report.add("ANM-DRV", "WARNING" if kind == "SCRIPTED" else "INFO", "deterministic", name, "Driver detectado" + (" con expresión Python; no se ejecutó" if kind == "SCRIPTED" else ""), path, "El movimiento puede depender de código o de otros objetos", "Hornear la animación en una copia si se confía en el origen", manual=kind == "SCRIPTED")
    constraints = [{"object": o.name, "type": c.type, "target": getattr(getattr(c, "target", None), "name", None)} for o in scene.objects for c in o.constraints]
    for item in constraints:
        if item["target"] is None and item["type"] not in {"LIMIT_LOCATION", "LIMIT_ROTATION", "LIMIT_SCALE", "TRANSFORM_CACHE", "ARMATURE"}:
            report.add("ANM-CON", "WARNING", "deterministic", item["object"], "Restricción sin objetivo", item["type"], "No tiene efecto", "Asignar objetivo o eliminarla")
    moving = []
    for obj in scene.objects:
        if "ts_spin_axis" not in obj and not (MOVING.search(obj.name) and obj.type == "MESH" and not obj.name.startswith(tuple(m["name"] for m in moving) or ("\0",))):
            continue
        meshes = [o for o in [obj, *obj.children_recursive] if o.type == "MESH" and o.data.vertices]
        if not meshes:
            continue
        points = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
        center = Vector([(max(p[i] for p in points) + min(p[i] for p in points)) / 2 for i in range(3)])
        size = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3)) or 1
        offset = (obj.matrix_world.translation - center).length / size
        moving.append({"name": obj.name, "pivot_offset_ratio": round(offset, 3)})
        if offset > 0.15 and "ts_spin_axis" in obj:
            report.add("ANM-PIV", "WARNING", "heuristic", obj.name, "El pivote de la pieza giratoria está lejos de su centro", f"{offset:.0%} de su tamaño", "Girará descentrada", "Mover el origen al eje en una copia", ["Objeto > Definir origen > Origen a geometría"], manual=True)
        elif offset > 0.15:
            report.add("ANM-PIV", "INFO", "heuristic", obj.name, "Su nombre sugiere una pieza móvil y el pivote no está en el centro", f"{offset:.0%} de su tamaño", "Solo importa si se va a girar sobre sí misma", "Revisar antes de animar", manual=True)
    return {"armatures": [o.name for o in scene.objects if o.type == "ARMATURE"], "actions": actions, "constraints": constraints, "drivers": len(drivers), "moving_parts": moving[:60]}


def check_performance(report: Report, totals: dict, images: list, limits: dict, memory_warn: float) -> dict:
    triangles, objects = totals["evaluated_triangles"], len(bpy.context.scene.objects)
    materials = len({s.material.name for o in bpy.context.scene.objects if o.type == "MESH" for s in o.material_slots if s.material})
    memory = sum(i["size"][0] * i["size"][1] * 4 * 1.33 for i in images) / 1e6 + triangles * 3 * 40 / 1e6
    for code, value, key, label in (("PRF-TRI", triangles, "triangles_warn", "triángulos evaluados"), ("PRF-MAT", materials, "materials_warn", "materiales"),
                                    ("PRF-TEX", len(images), "textures_warn", "texturas"), ("PRF-OBJ", objects, "objects_warn", "objetos")):
        if value > limits[key]:
            report.add(code, "WARNING", "heuristic", "", f"Muchos {label} para el perfil elegido", f"{value} > {limits[key]}", "Más tiempo de render y memoria; no es un error por sí mismo", "Simplificar solo si el render lo nota")
    if memory > memory_warn:
        report.add("PRF-MEM", "WARNING", "heuristic", "", "Riesgo de consumo alto de memoria gráfica", f"≈{memory:.0f} MB", "Posible fallo en GPU de 8 GB", "Reducir texturas o usar instancias")
    for obj in bpy.context.scene.objects:
        costly = [m.name for m in obj.modifiers if m.type in COSTLY and m.show_render]
        if costly:
            report.add("PRF-MOD", "INFO", "heuristic", obj.name, "Modificadores potencialmente costosos", ", ".join(costly), "Aumentan el tiempo de preparación", "Aplicarlos en una copia si no se editan más")
    return {"estimated_memory_mb": round(memory, 1), "objects": objects, "materials": materials, "textures": len(images), "instanced_objects": totals["mesh_objects"] - totals["unique_meshes"]}


def main() -> None:
    setup_output()
    parser = argparse.ArgumentParser(prog="verify_model_blender.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Carpeta para los informes")
    parser.add_argument("--profile", default="final")
    parser.add_argument("--config", type=Path, help="JSON que reemplaza umbrales de quality-thresholds.json")
    args = script_args(parser)
    path = args.input.resolve()
    if path.suffix.lower() not in FORMATS:
        raise SystemExit(f"Formato no admitido: {path.suffix}")
    thresholds = deep_merge(load_thresholds(), read_json(args.config) if args.config else {})["model"]
    limits = {**thresholds, **thresholds["profiles"][args.profile]}
    before, report = sha256_file(path), Report()
    load(path)
    bpy.context.view_layer.update()
    unit = bpy.context.scene.unit_settings.scale_length if path.suffix.lower() == ".blend" else 1.0
    objects, totals = check_geometry(report, limits, path.suffix.lower() in (".glb", ".gltf"), unit)
    transforms = check_transforms(report, unit)
    materials, images = check_materials(report, limits)
    check_gltf_files(report, path)
    animation = check_animation(report)
    performance = check_performance(report, totals, images, limits, limits["memory_warn_mb"])
    for text in bpy.data.texts:
        if text.name.endswith(".py") or text.use_module:
            report.add("SEC-PY", "WARNING", "deterministic", text.name, "El archivo contiene un script de Python; no se ejecutó", f"autoejecución solicitada: {text.use_module}", "Riesgo si se abre con la autoejecución activada", "Revisar el código o eliminarlo en una copia", manual=True)
    report.add("VIS-MAN", "NOT_CHECKED", "manual", "", "Aspecto visual y fidelidad técnica sin evaluar", "esta inspección no renderiza", "", "Generar una vista previa y revisarla", manual=True)
    after = sha256_file(path)
    if after != before:
        report.add("FILE-MOD", "ERROR", "deterministic", path.name, "El archivo cambió durante la inspección", "hash distinto", "Resultado no fiable", "Repetir la inspección")
    result = {"schema_version": 1, "file": {"name": path.name, "sha256": before, "bytes": path.stat().st_size, "format": path.suffix.lower()[1:], "original_unchanged": after == before},
              "status": overall_status(report.findings), "profile": args.profile, "blender_version": bpy.app.version_string,
              "summary": {**totals, **transforms, **performance}, "objects": objects, "materials": materials, "images": images, "animation": animation,
              "findings": report.findings, "security_note": SECURITY_NOTE}
    require_valid(result, "model-report")
    write_json(args.output / "model-report.json", result)
    write_text(args.output / "model-report.md", render_markdown(result))
    print("TS_OK", result["status"])


main()
