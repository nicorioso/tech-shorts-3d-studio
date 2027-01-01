"""Construye una escena de Blender completa a partir de una entrada de scenes.json."""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import bpy

import animation
import camera as camera_lib
import lighting
from compat import eevee_id, reset_scene, set_enum, set_png
from generators import build as build_model, module as generator_module
from geometry import BuildContext, descendants, empty, v, world_bounds


@dataclass
class SceneContext:
    """Datos que comparten las animaciones."""
    scene: bpy.types.Scene
    style: dict
    build: BuildContext
    radius: float = 1.0
    roots: dict = field(default_factory=dict)
    levels: dict = field(default_factory=dict)


def import_file(ctx: BuildContext, path: Path, name: str):
    """Importa .blend/.glb/.gltf/.obj bajo una raíz. El archivo de origen no se modifica."""
    before = set(bpy.data.objects)
    suffix = path.suffix.lower()
    if suffix == ".blend":
        with bpy.data.libraries.load(str(path), link=False) as (source, target):
            target.objects = list(source.objects)
        loaded = [o for o in target.objects if o and o.type not in {"CAMERA", "LIGHT"}]
        for obj in loaded:
            if not obj.users_collection:
                ctx.collection.objects.link(obj)
    elif suffix in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
        loaded = [o for o in bpy.data.objects if o not in before and o.type not in {"CAMERA", "LIGHT"}]
    elif suffix == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
        loaded = [o for o in bpy.data.objects if o not in before]
    else:
        raise ValueError(f"Formato no admitido: {suffix}")
    root = empty(ctx, name)
    for obj in loaded:
        if obj.parent is None or obj.parent not in loaded:
            obj.parent = root
        if "ts_part" not in obj:
            obj["ts_part"] = obj.name
    if suffix == ".obj":
        root.scale = (10, 10, 10)  # se asumen metros; el importador de glTF ya aplica la unidad de la escena
    return root


def configure_render(scene, style: dict, profile: dict, fps: int, engine: str = "auto") -> str:
    """Resolución, muestras, color y motor. Devuelve el motor elegido."""
    render = scene.render
    render.resolution_x, render.resolution_y, render.resolution_percentage = profile["width"], profile["height"], 100
    render.fps, render.fps_base = fps, 1.0
    set_png(scene)
    wanted = profile["engine"] if engine == "auto" else engine
    if wanted == "cycles":
        render.engine = "CYCLES"
        scene.cycles.samples = profile["cycles_samples"]
        scene.cycles.use_denoising = profile["denoise"]
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.device = enable_gpu() or "CPU"
    else:
        render.engine = eevee_id()
        scene.eevee.taa_render_samples = profile["samples"]
        scene.eevee.use_raytracing = profile["raytracing"]
        scene.eevee.use_shadows = True
        options = scene.eevee.ray_tracing_options
        options.use_denoise = True
        options.trace_max_roughness = 0.4
    render.use_motion_blur = profile["motion_blur"]
    render.motion_blur_shutter = 0.5
    view = {"transform": "AgX", "look": "AgX - Medium High Contrast", "exposure": 0.0, **style.get("view", {})}
    set_enum(scene.view_settings, "view_transform", view["transform"], "Standard")
    set_enum(scene.view_settings, "look", view["look"], "None")
    scene.view_settings.exposure = view["exposure"]
    return render.engine


def enable_gpu() -> str | None:
    """Activa el primer backend de Cycles con GPU. No garantiza que renderice: eso lo prueba doctor.py."""
    addon = bpy.context.preferences.addons.get("cycles")
    if not addon:
        return None
    for backend in ("HIP", "OPTIX", "CUDA", "ONEAPI", "METAL"):
        try:
            addon.preferences.compute_device_type = backend
        except TypeError:
            continue
        addon.preferences.get_devices()
        matching = [d for d in addon.preferences.devices if d.type == backend]
        for device in addon.preferences.devices:
            device.use = device.type == backend
        if matching:
            return "GPU"
    return None


def finish_look(scene, style: dict) -> None:
    """Resplandor suave de lo emisivo y viñeta, en el compositor. Sin 'post' en el estilo no cambia nada."""
    post = style.get("post")
    if not post:
        return
    if hasattr(scene, "compositing_node_group"):
        tree = bpy.data.node_groups.new("TS_acabado", "CompositorNodeTree")
        scene.compositing_node_group = tree
        tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        output = tree.nodes.new("NodeGroupOutput")
    else:
        scene.use_nodes = True
        tree = scene.node_tree
        tree.nodes.clear()
        output = tree.nodes.new("CompositorNodeComposite")
    layers, glare = tree.nodes.new("CompositorNodeRLayers"), tree.nodes.new("CompositorNodeGlare")
    values = {"Strength": post.get("bloom", 0.25), "Threshold": post.get("threshold", 1.0), "Size": post.get("size", 0.45), "Smoothness": 0.3}
    if "Type" in glare.inputs:
        glare.inputs["Type"].default_value = "Bloom"
    else:
        set_enum(glare, "glare_type", "BLOOM", "FOG_GLOW")
        glare.quality = "MEDIUM"
        if "Strength" not in glare.inputs:
            glare.threshold, glare.mix = values["Threshold"], min(0.0, values["Strength"] - 1)
    for name, value in values.items():
        if name in glare.inputs:
            glare.inputs[name].default_value = value
    tree.links.new(layers.outputs["Image"], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], output.inputs[0])


def asset_overlaps(roots: dict) -> list[str]:
    """Cajas envolventes de recursos distintos que se cruzan en el fotograma actual."""
    found = []
    boxes = {name: world_bounds(descendants(root)) for name, root in roots.items()}
    for (a, one), (b, two) in combinations(boxes.items(), 2):
        if one and two and all(one[0][i] < two[1][i] - 1e-4 and two[0][i] < one[1][i] - 1e-4 for i in range(3)):
            found.append(f"{a} y {b} se intersecan (cajas envolventes)")
    return found


def build_scene(spec: dict, style: dict, profile: dict, fps: int, *, seed: int = 0, engine: str = "auto", files: dict | None = None) -> dict:
    """Crea la escena activa y devuelve un informe de construcción."""
    scene = reset_scene(spec["id"])
    frames = spec["blender_range"][1]
    scene.frame_start, scene.frame_end = 1, frames
    used_engine = configure_render(scene, style, profile, fps, engine)
    props = bpy.data.collections.new("Recursos")
    effects = bpy.data.collections.new("Efectos")
    for collection in (props, effects):
        scene.collection.children.link(collection)
    roots, view = {}, {}
    builder = None
    for index, asset in enumerate(spec["assets"]):
        group = bpy.data.collections.new(asset["id"])
        props.children.link(group)
        builder = BuildContext(style, profile["detail"], seed + index, group, builder.materials if builder else None)
        if asset.get("generator"):
            root = build_model(asset["generator"], builder, asset.get("params"), asset["id"])
            view = generator_module(asset["generator"]).VIEW if len(spec["assets"]) == 1 else {}
        else:
            root = import_file(builder, Path((files or {})[asset["id"]]), asset["id"])
        root.location = v(asset.get("position_mm", (0, 0, 0)))
        root.rotation_euler = [a * 0.017453292519943295 for a in asset.get("rotation_deg", (0, 0, 0))]
        root.scale = root.scale * asset.get("scale", 1.0)
        roots[asset["id"]] = root
    if not roots:
        raise ValueError(f"La escena {spec['id']} no tiene recursos 3D")
    bpy.context.view_layer.update()
    warnings = [] if spec.get("notes", "").startswith("allow_overlap") else asset_overlaps(roots)
    models = [o for root in roots.values() for o in descendants(root)]
    ctx = SceneContext(scene, style, BuildContext(style, profile["detail"], seed + 99, effects, builder.materials), roots=roots)
    low, high = world_bounds(models)
    ctx.radius = (high - low).length / 2
    shot = camera_lib.create(scene, style, spec["camera"])
    specs = spec.get("animations", [])
    for item in specs:
        if item["type"] not in animation.LATE | animation.LIGHTS:
            animation.apply(ctx, roots, item, frames)
    def add_late(kinds):
        for item in specs:
            if item["type"] in kinds:
                # Se sitúan según la posición de las piezas al empezar la animación
                scene.frame_set(1 + round(item.get("from", 0) * (frames - 1)))
                bpy.context.view_layer.update()
                animation.apply(ctx, roots, item, frames)

    add_late({"label"})
    labels = [o for o in effects.all_objects if o.name.startswith("Etiqueta_texto")]
    # Un gráfico cuyas barras crecen se lee mejor con la cámara quieta
    settings = {"steady": any(item["type"] == "bar_chart" for item in specs), **spec["camera"]}
    poses = camera_lib.bake(scene, shot, roots, style, settings, frames, view, labels)
    camera_lib.configure_lens(shot, style, spec["camera"], profile, poses)
    add_late(animation.LATE - {"label"})
    lowest = []
    for frame in {1, frames // 2 or 1, frames}:
        scene.frame_set(frame)
        # Las etiquetas también cuentan: una colocada debajo del modelo no debe quedar bajo el suelo
        bounds = world_bounds(models + labels, bpy.context.evaluated_depsgraph_get())
        if bounds:
            lowest.append(bounds[0].z)
    center = (low + high) / 2
    lighting.setup_world(scene, style)
    lighting.add_lights(scene, style, center, ctx.radius, spec.get("lighting"), props)
    lighting.add_floor(scene, style, center, ctx.radius, min(lowest))
    add_late(animation.LIGHTS)
    finish_look(scene, style)
    framing = camera_lib.framing_report(scene, shot, models + labels, frames)
    scene.frame_set(1)
    triangles = sum(len(p.vertices) - 2 for o in models if o.type == "MESH" for p in o.data.polygons)
    return {"scene": spec["id"], "engine": used_engine, "blender": bpy.app.version_string, "frames": frames, "objects": len(models),
            "triangles": triangles, "framing": framing["samples"], "warnings": warnings + framing["warnings"],
            "distance_range": [round(min(p.distance for p in poses), 3), round(max(p.distance for p in poses), 3)]}
