"""Materiales reutilizables gobernados por el estilo visual."""
from __future__ import annotations

import bpy


def hex_to_linear(value: str) -> tuple[float, float, float, float]:
    """'#RRGGBB' (sRGB) a lineal, que es lo que esperan los nodos."""
    text = value.lstrip("#")
    if len(text) != 6:
        raise ValueError(f"Color inválido: {value!r}; usa #RRGGBB")
    channels = [int(text[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return (*linear, 1.0)


# Colores con significado: un estilo puede cambiarlos, pero ninguno está obligado a definirlos
MEANING = {"data": "#35D9FF", "tech": "#287DFF", "heat": "#FF9138", "hot": "#FF4949"}


def palette_color(style: dict, name: str) -> tuple[float, float, float, float]:
    """Acepta un nombre de la paleta, un color con significado o #RRGGBB."""
    return hex_to_linear(style["palette"].get(name) or MEANING.get(name, name))


# rol: (clave de paleta o color, metallic, roughness, extras)
ROLES = {
    "pcb": ("pcb", 0.0, 0.42, {"coat": 0.35}),
    "pcb_trace": ("pcb", 0.35, 0.35, {"lighten": 0.09}),
    "gold": ("#E8B04A", 1.0, 0.24, {}),
    "copper": ("#D0744A", 1.0, 0.26, {}),
    "metal": ("metal", 1.0, 0.32, {"grain": True}),
    "aluminium": ("#C9CED6", 1.0, 0.38, {"grain": True}),
    "nickel": ("#D9D6CF", 1.0, 0.2, {}),
    "metal_dark": ("primary", 0.5, 0.36, {"grain": True}),
    "plastic": ("plastic", 0.0, 0.46, {}),
    "plastic_light": ("secondary", 0.0, 0.5, {}),
    "plastic_accent": ("accent", 0.0, 0.42, {}),
    "rubber": ("#101114", 0.0, 0.85, {}),
    "chip": ("#15171B", 0.0, 0.5, {}),
    "silicon": ("#5D6B8C", 0.9, 0.13, {}),
    "solder": ("#B9BEC6", 1.0, 0.35, {}),
    "glass": ("#DCE9F2", 0.0, 0.05, {"glass": True}),
    "label": ("#F2F4F7", 0.0, 0.6, {}),
    "desk": ("secondary", 0.0, 0.55, {"darken": 0.45}),
    "emissive": ("accent", 0.0, 0.4, {"emit": 0.6}),
    "emissive2": ("accent2", 0.0, 0.4, {"emit": 0.6}),
    "accent_soft": ("accent", 0.0, 0.45, {"emit": 0.16}),
    "ink": ("#0A1626", 0.0, 0.5, {}),
    "paper": ("#F3EEDF", 0.0, 0.8, {}),
    "steel": ("#B9C0CA", 1.0, 0.27, {"grain": True}),
    "wood": ("#8A5A35", 0.0, 0.55, {"wood": True}),
    "ceramic": ("#F2F4F7", 0.0, 0.16, {"coat": 0.5}),
    "cloth": ("#EEF1F6", 0.0, 0.88, {}),
    "skin": ("#D9A27C", 0.0, 0.6, {}),
    "matte": ("secondary", 0.0, 0.55, {}),
    "food": ("#D8442F", 0.0, 0.38, {"coat": 0.25}),
    "screen_lit": ("accent", 0.0, 0.6, {"emit": 0.28}),
    "screen": ("background", 0.0, 0.12, {"emit": 0.25}),
}


class MaterialLibrary:
    """Crea cada material una sola vez por combinación de rol y color."""

    def __init__(self, style: dict, *, procedural: bool = True):
        self.style, self.procedural = style, procedural
        self.cache: dict[tuple, bpy.types.Material] = {}

    def color(self, key: str) -> tuple:
        return palette_color(self.style, key)

    def get(self, role: str, color: str | None = None) -> bpy.types.Material:
        if role not in ROLES:
            raise ValueError(f"Material desconocido: {role}. Disponibles: {', '.join(ROLES)}")
        key = (role, color)
        if key not in self.cache:
            self.cache[key] = self._build(role, color)
        return self.cache[key]

    def _build(self, role: str, color: str | None):
        base, metallic, roughness, extra = ROLES[role]
        settings = self.style["materials"]
        rgba = list(self.color(color or base))
        if "lighten" in extra:
            rgba[:3] = [min(1, c + extra["lighten"]) for c in rgba[:3]]
        if "darken" in extra:
            rgba[:3] = [c * extra["darken"] for c in rgba[:3]]
        material = bpy.data.materials.new(f"TS_{role}" + (f"_{color.lstrip('#')}" if color else ""))
        material.use_nodes = True
        material.diffuse_color = rgba
        material["ts_role"] = role
        nodes, links = material.node_tree.nodes, material.node_tree.links
        shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        put = lambda name, value: setattr(shader.inputs[name], "default_value", value)
        put("Base Color", rgba)
        put("Metallic", metallic * settings["metallic_scale"])
        put("Roughness", min(1.0, roughness * settings["roughness_scale"]))
        if extra.get("coat"):
            put("Coat Weight", extra["coat"])
            put("Coat Roughness", 0.2)
        if extra.get("emit"):
            put("Emission Color", rgba)
            put("Emission Strength", extra["emit"] * settings["emission_strength"])
        if extra.get("glass"):
            put("Transmission Weight", 1.0)
            put("IOR", 1.45)
            put("Alpha", 0.18)
            if hasattr(material, "surface_render_method"):
                material.surface_render_method = "BLENDED"
        if extra.get("wood"):
            coords, mapping, noise, ramp = (nodes.new(n) for n in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeTexNoise", "ShaderNodeValToRGB"))
            mapping.inputs["Scale"].default_value = (0.7, 9.0, 9.0)
            noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 2.2, 4.0
            ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.35, 0.68
            ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = [*(c * 0.55 for c in rgba[:3]), 1], [*(min(1, c * 1.25) for c in rgba[:3]), 1]
            links.new(coords.outputs["Object"], mapping.inputs["Vector"])
            links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
            links.new(noise.outputs["Fac" if "Fac" in noise.outputs else 0], ramp.inputs["Fac"])
            links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
        if extra.get("grain") and settings["bump"] and self.procedural:
            # Microrrelieve cepillado. glTF no exporta nodos procedurales: se pierde al exportar.
            coords = nodes.new("ShaderNodeTexCoord")
            mapping = nodes.new("ShaderNodeMapping")
            noise = nodes.new("ShaderNodeTexNoise")
            bump = nodes.new("ShaderNodeBump")
            mapping.inputs["Scale"].default_value = (2.0, 60.0, 60.0)
            noise.inputs["Scale"].default_value = 6.0
            noise.inputs["Detail"].default_value = 3.0
            bump.inputs["Strength"].default_value = settings["bump"] * 0.3
            bump.inputs["Distance"].default_value = 0.01
            links.new(coords.outputs["Object"], mapping.inputs["Vector"])
            links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
            links.new(noise.outputs["Fac" if "Fac" in noise.outputs else 0], bump.inputs["Height"])
            links.new(bump.outputs["Normal"], shader.inputs["Normal"])
        return material

    def data(self) -> bpy.types.Material:
        """Superficie con volumen y brillo propio; su color viene de Object.color, animable por objeto."""
        key = ("data", None)
        if key not in self.cache:
            material = bpy.data.materials.new("TS_data")
            material.use_nodes = True
            nodes, links = material.node_tree.nodes, material.node_tree.links
            shader, info = next(n for n in nodes if n.type == "BSDF_PRINCIPLED"), nodes.new("ShaderNodeObjectInfo")
            shader.inputs["Roughness"].default_value = 0.3
            shader.inputs["Emission Strength"].default_value = self.style["materials"].get("data_glow", 0.55)
            links.new(info.outputs["Color"], shader.inputs["Base Color"])
            links.new(info.outputs["Color"], shader.inputs["Emission Color"])
            self.cache[key] = material
        return self.cache[key]

    def flow(self) -> bpy.types.Material:
        """Emisión cuyo color viene de Object.color, animable por objeto."""
        key = ("flow", None)
        if key not in self.cache:
            material = bpy.data.materials.new("TS_flow")
            material.use_nodes = True
            nodes, links = material.node_tree.nodes, material.node_tree.links
            nodes.clear()
            info, emission = nodes.new("ShaderNodeObjectInfo"), nodes.new("ShaderNodeEmission")
            output = nodes.new("ShaderNodeOutputMaterial")
            emission.inputs["Strength"].default_value = self.style["materials"]["emission_strength"] * 0.6
            links.new(info.outputs["Color"], emission.inputs["Color"])
            links.new(emission.outputs[0], output.inputs["Surface"])
            self.cache[key] = material
        return self.cache[key]
