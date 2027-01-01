"""Iluminación de estudio escalada al tamaño del sujeto."""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

from materials import hex_to_linear

# nombre: (acimut, elevación, distancia, tamaño, potencia, clave de intensidad, temperatura)
PRESETS = {
    "studio_rim": [("Principal", -38, 42, 3.4, 2.4, 190, "key", "temperature_key"), ("Relleno", 55, 18, 4.0, 3.4, 130, "fill", "temperature_key"),
                   ("Contorno_izq", -142, 28, 3.2, 1.4, 90, "rim", "temperature_rim"), ("Contorno_der", 138, 36, 3.2, 1.6, 75, "rim", "temperature_rim")],
    "soft_day": [("Principal", -42, 52, 4.0, 3.6, 95, "key", "temperature_key"), ("Relleno", 50, 30, 4.2, 4.4, 55, "fill", "temperature_key"),
                 ("Contorno", 160, 45, 3.6, 2.4, 45, "rim", "temperature_rim")],
    "clear_technical": [("Principal", -32, 48, 3.8, 2.8, 78, "key", "temperature_key"), ("Relleno", 48, 26, 4.0, 3.6, 48, "fill", "temperature_key"),
                        ("Cenital", 0, 86, 3.6, 3.0, 40, "fill", "temperature_key"), ("Contorno", 150, 34, 3.4, 1.8, 50, "rim", "temperature_rim")],
    # Contraste alto: principal lateral, relleno azul muy bajo, dos contornos y un acento de color desde abajo
    "cinematic": [("Principal", -48, 46, 3.6, 1.9, 150, "key", "temperature_key"), ("Relleno", 62, 12, 4.2, 3.8, 70, "fill", "temperature_fill"),
                  ("Contorno_izq", -152, 34, 3.2, 1.2, 120, "rim", "temperature_rim"), ("Contorno_der", 142, 30, 3.2, 1.4, 110, "rim", "temperature_rim"),
                  ("Acento", 118, -6, 3.0, 1.6, 60, "accent", "temperature_accent")],
    # Cálida y lateral, para la cocina: la ventana a la izquierda y el azul de la noche detrás
    "warm_kitchen": [("Principal", -40, 50, 3.6, 2.2, 150, "key", "temperature_key"), ("Relleno", 50, 20, 4.2, 4.0, 80, "fill", "temperature_fill"),
                     ("Cenital", 8, 82, 3.2, 1.8, 60, "key", "temperature_key"), ("Contorno", 158, 38, 3.2, 1.6, 110, "rim", "temperature_rim")],
}


def direction(azimuth: float, elevation: float) -> Vector:
    """Acimut 0 = frente (-Y), positivo hacia +X. Elevación positiva hacia arriba."""
    a, e = math.radians(azimuth), math.radians(elevation)
    return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))


def add_lights(scene, style: dict, center: Vector, radius: float, override: dict | None = None, subjects=None) -> list:
    """Luces de área: posición y potencia crecen con el radio del sujeto (ley del cuadrado)."""
    settings = {**style["lighting"], **(override or {})}
    if settings["preset"] not in PRESETS:
        raise ValueError(f"Iluminación desconocida: {settings['preset']}. Disponibles: {', '.join(PRESETS)}")
    settings = {"accent": 0.6, "temperature_fill": "#8FB6FF", "temperature_accent": "#287DFF", **settings}
    lights = []
    for name, azimuth, elevation, distance, size, power, level, tint in PRESETS[settings["preset"]]:
        data = bpy.data.lights.new(f"Luz_{name}", "AREA")
        data.shape, data.size = "DISK", size * radius
        data.energy = power * settings[level] * radius ** 2
        data.color = hex_to_linear(settings[tint])[:3]
        obj = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(obj)
        offset = direction(azimuth, elevation) * distance * radius
        obj.location = center + offset
        obj.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
        if level in ("rim", "accent"):
            # Los contornos iluminan solo los sujetos: en el suelo se verían como discos quemados.
            # EEVEE respeta la vinculación de luz desde 4.3; en 4.2 basta con bajar el brillo especular.
            if subjects and bpy.app.version >= (4, 3, 0):
                obj.light_linking.receiver_collection = subjects
            else:
                data.specular_factor = 0.25
        lights.append(obj)
    return lights


def backdrop_color(nodes, links, style: dict):
    """Color del fondo: plano o con un degradado radial fijo al encuadre. Lo comparten mundo y suelo."""
    palette, background = style["palette"], style["background"]
    if not background.get("gradient"):
        return None
    coords, shift, length, ramp = (nodes.new(n) for n in ("ShaderNodeTexCoord", "ShaderNodeVectorMath", "ShaderNodeVectorMath", "ShaderNodeValToRGB"))
    x, y = background.get("glow_center", (0.5, 0.56))
    shift.operation, length.operation = "MULTIPLY_ADD", "LENGTH"
    # La coordenada vertical cuenta menos: el halo es un óvalo alto, como el cuadro
    shift.inputs[1].default_value, shift.inputs[2].default_value = (1.5, 1.15, 0), (-1.5 * x, -1.15 * y, 0)
    low, high = hex_to_linear(palette["background"]), hex_to_linear(palette.get("background2", palette["floor"]))
    lift = background.get("gradient", 1.0)
    center = [*(a + (b - a) * 2.6 * lift for a, b in zip(low[:3], high[:3])), 1]
    stops = ramp.color_ramp.elements
    ramp.color_ramp.interpolation = "EASE"
    stops[0].position, stops[0].color = 0.0, center
    stops[1].position, stops[1].color = 0.85, [*(c * 1.05 for c in low[:3]), 1]
    links.new(coords.outputs["Window"], shift.inputs[0])
    links.new(shift.outputs[0], length.inputs[0])
    links.new(length.outputs["Value"], ramp.inputs["Fac"])
    return ramp.outputs["Color"]


def setup_world(scene, style: dict) -> None:
    """Fondo plano para la cámara y paneles suaves que solo ven los reflejos."""
    world = bpy.data.worlds.new("Mundo")
    scene.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    settings, palette = style["lighting"], style["palette"]
    base = hex_to_linear(palette["background"])
    path, mix, out = (nodes.new(n) for n in ("ShaderNodeLightPath", "ShaderNodeMixShader", "ShaderNodeOutputWorld"))
    visible, ambient = nodes.new("ShaderNodeBackground"), nodes.new("ShaderNodeBackground")
    visible.inputs["Color"].default_value = base
    backdrop = backdrop_color(nodes, links, style)
    if backdrop:
        links.new(backdrop, visible.inputs["Color"])
    coords, separate, ramp = (nodes.new(n) for n in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeValToRGB"))
    # Degradado vertical con dos bandas claras, como cajas de luz de estudio
    gray = lambda value: (base[0] * 0.5 + value, base[1] * 0.5 + value, base[2] * 0.5 + value * 1.06, 1)
    boxes = settings["softboxes"]
    stops = [(0.0, gray(0.015)), (0.48, gray(0.05)), (0.60, gray(0.10)), (0.66, gray(0.62 * boxes)), (0.76, gray(0.62 * boxes)), (0.82, gray(0.12)), (1.0, gray(0.34 * boxes))]
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = stops[0]
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = stops[-1]
    for position, color in stops[1:-1]:
        ramp.color_ramp.elements.new(position).color = color
    remap = nodes.new("ShaderNodeMapRange")
    remap.inputs["From Min"].default_value = -1.0
    links.new(coords.outputs["Generated"], separate.inputs[0])
    links.new(separate.outputs["Z"], remap.inputs["Value"])
    links.new(remap.outputs["Result"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], ambient.inputs["Color"])
    ambient.inputs["Strength"].default_value = settings["world"]
    links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    links.new(ambient.outputs[0], mix.inputs[1])
    links.new(visible.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])


def add_floor(scene, style: dict, center: Vector, radius: float, height: float):
    """Suelo que se funde con el fondo por distancia, sin horizonte visible."""
    kind = style["background"]["type"]
    if kind in ("flat", "gradient"):
        return None
    extent = radius * 40
    mesh = bpy.data.meshes.new("Suelo")
    mesh.from_pydata([(-extent, -extent, 0), (extent, -extent, 0), (extent, extent, 0), (-extent, extent, 0)], [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("Suelo", mesh)
    floor["ts_environment"] = True
    scene.collection.objects.link(floor)
    floor.location = (center.x, center.y, height - 0.002 * radius)
    material = bpy.data.materials.new("TS_suelo")
    material.use_nodes = True
    mesh.materials.append(material)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    output = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    floor_color = hex_to_linear(style["palette"]["floor"])
    shader.inputs["Base Color"].default_value = floor_color
    shader.inputs["Roughness"].default_value = 0.34 if style["background"]["reflective"] else 0.9
    shader.inputs["Specular IOR Level"].default_value = 0.4 if style["background"]["reflective"] else 0.1
    backdrop, mix, coords, length, falloff = (nodes.new(n) for n in (
        "ShaderNodeEmission", "ShaderNodeMixShader", "ShaderNodeTexCoord", "ShaderNodeVectorMath", "ShaderNodeMapRange"))
    backdrop.inputs["Color"].default_value = hex_to_linear(style["palette"]["background"])
    gradient = backdrop_color(nodes, links, style)
    if gradient:
        links.new(gradient, backdrop.inputs["Color"])
    length.operation = "LENGTH"
    falloff.interpolation_type = "SMOOTHERSTEP"
    falloff.inputs["From Min"].default_value = radius * 1.0
    falloff.inputs["From Max"].default_value = radius * 5.5
    links.new(coords.outputs["Object"], length.inputs[0])
    links.new(length.outputs["Value"], falloff.inputs["Value"])
    links.new(falloff.outputs["Result"], mix.inputs[0])
    if kind == "grid_floor":
        grid = nodes.new("ShaderNodeTexBrick")
        grid.offset, grid.squash = 0.0, 1.0
        line = [min(1, c * 2.6 + 0.02) for c in floor_color[:3]] + [1]
        for name in ("Color1", "Color2"):
            grid.inputs[name].default_value = floor_color
        grid.inputs["Mortar"].default_value = line
        grid.inputs["Scale"].default_value = 1.0
        grid.inputs["Mortar Size"].default_value = radius * 0.006
        grid.inputs["Brick Width"].default_value = grid.inputs["Row Height"].default_value = radius * 0.5
        links.new(coords.outputs["Object"], grid.inputs["Vector"])
        links.new(grid.outputs["Color"], shader.inputs["Base Color"])
    links.new(shader.outputs[0], mix.inputs[1])
    links.new(backdrop.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])
    return floor
