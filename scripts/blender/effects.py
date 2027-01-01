"""Animaciones educativas: recorridos de luz, datos que llenan o vacían piezas, calor, encendido y materialización.

Son conceptuales: muestran una idea (sentido, orden, estado), no miden caudal, temperatura ni ancho de banda.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

from geometry import MM, boxes, cylinder, box, descendants, empty, tube, v, world_bounds
from materials import palette_color


def _color(ctx, name: str):
    return palette_color(ctx.style, name)


def own_material(obj, slot, owner: str):
    """Copia del material exclusiva de 'owner': animarla no afecta a otras piezas que lo comparten."""
    source = slot.material
    if source is None or not source.use_nodes:
        return None
    name = f"{source.get('ts_source', source.name)}|{owner}"[:60]
    clone = bpy.data.materials.get(name)
    if source.name == name:
        return source
    if clone is None:
        clone = source.copy()
        clone.name = name
        clone["ts_source"] = source.get("ts_source", source.name)
        data = clone.node_tree.animation_data
        if data and data.action:
            data.action = data.action.copy()
    slot.link = "OBJECT"
    slot.material = clone
    return clone


def own_materials(targets, tag: str = "") -> list:
    """Materiales propios de cada objetivo, sin repetir."""
    found: dict = {}
    for target in targets:
        for obj in descendants(target):
            if obj.type == "MESH":
                for slot in obj.material_slots:
                    material = own_material(obj, slot, tag + target.name)
                    if material:
                        found[material.name] = material
    return list(found.values())


def _output(material):
    return next(n for n in material.node_tree.nodes if n.type == "OUTPUT_MATERIAL")


def _along(material, axis: Vector, low: float, high: float):
    """Nodo con la posición global proyectada en un eje, de 0 (low) a 1 (high)."""
    nodes, links = material.node_tree.nodes, material.node_tree.links
    where, dot, remap = nodes.new("ShaderNodeNewGeometry"), nodes.new("ShaderNodeVectorMath"), nodes.new("ShaderNodeMapRange")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = axis
    remap.clamp = False
    remap.inputs["From Min"].default_value, remap.inputs["From Max"].default_value = low, high
    links.new(where.outputs["Position"], dot.inputs[0])
    links.new(dot.outputs["Value"], remap.inputs["Value"])
    return remap.outputs["Result"]


def _extent(targets, axis: Vector) -> tuple[float, float]:
    low, high = world_bounds([o for t in targets for o in descendants(t)])
    values = [Vector((x, y, z)).dot(axis) for x in (low.x, high.x) for y in (low.y, high.y) for z in (low.z, high.z)]
    return min(values), max(values)


def wipe(ctx, targets, f0, f1, params, curve):
    """Materializa ('in') o disuelve ('out') una pieza con un frente de luz que la recorre."""
    from animation import key, key_visibility
    axis = Vector(params.get("axis", (0, 0, 1))).normalized()
    low, high = _extent(targets, axis)
    out = params.get("mode", "in") == "out"
    edge = params.get("edge", 0.022) if params.get("glow", 3.0) else 0.0
    for material in own_materials(targets, "w_"):
        nodes, links = material.node_tree.nodes, material.node_tree.links
        output = _output(material)
        source = output.inputs["Surface"].links[0].from_socket
        position = _along(material, axis, low, high)
        front, rim, clear, glow, mix, final = (nodes.new(n) for n in ("ShaderNodeMath", "ShaderNodeMath", "ShaderNodeBsdfTransparent", "ShaderNodeEmission", "ShaderNodeMixShader", "ShaderNodeMixShader"))
        front.operation = rim.operation = "LESS_THAN" if out else "GREATER_THAN"
        glow.inputs["Color"].default_value = _color(ctx, params.get("color", "data"))
        glow.inputs["Strength"].default_value = params.get("glow", 3.0)
        links.new(position, front.inputs[0])
        links.new(position, rim.inputs[0])
        links.new(rim.outputs[0], mix.inputs[0])
        links.new(source, mix.inputs[1])
        links.new(glow.outputs[0], mix.inputs[2])
        links.new(front.outputs[0], final.inputs[0])
        links.new(mix.outputs[0], final.inputs[1])
        links.new(clear.outputs[0], final.inputs[2])
        links.new(final.outputs[0], output.inputs["Surface"])
        start, end = -edge * 1.2, 1 + edge * 1.2
        shift = edge if out else -edge
        key(front.inputs[1], "default_value", {f0: start, f1: end}, curve)
        key(rim.inputs[1], "default_value", {f0: start + shift, f1: end + shift}, curve)
    for target in targets:
        for item in descendants(target):
            if item.type == "MESH":
                if out:
                    if not (item.animation_data and item.animation_data.action):
                        item.hide_render = False
                        item.keyframe_insert("hide_render", frame=min(f0, 1))
                    item.hide_render = True
                    item.keyframe_insert("hide_render", frame=f1)
                else:
                    key_visibility(item, f0)


def heat(ctx, targets, f0, f1, params, curve):
    """Calor que avanza desde la fuente: rojo cerca y naranja lejos. No indica temperaturas."""
    from animation import key
    axis = Vector(params.get("axis", (0, 0, 1))).normalized()
    low, high = _extent(targets, axis)
    reach = params.get("reach", 1.0)
    for material in own_materials(targets, "h_"):
        nodes, links = material.node_tree.nodes, material.node_tree.links
        output = _output(material)
        source = output.inputs["Surface"].links[0].from_socket
        position = _along(material, axis, low, high)
        level, ramp, glow, add, scale = (nodes.new(n) for n in ("ShaderNodeMath", "ShaderNodeValToRGB", "ShaderNodeEmission", "ShaderNodeAddShader", "ShaderNodeMath"))
        level.operation, level.use_clamp, scale.operation = "SUBTRACT", True, "MULTIPLY"
        links.new(position, level.inputs[1])
        stops = ramp.color_ramp.elements
        stops[0].color, stops[1].color = _color(ctx, params.get("color_far", "heat")), _color(ctx, params.get("color", "hot"))
        stops[0].position, stops[1].position = 0.25, 0.85
        links.new(level.outputs[0], ramp.inputs["Fac"])
        links.new(level.outputs[0], scale.inputs[0])
        scale.inputs[1].default_value = params.get("strength", 1.1)
        links.new(ramp.outputs["Color"], glow.inputs["Color"])
        links.new(scale.outputs[0], glow.inputs["Strength"])
        links.new(source, add.inputs[0])
        links.new(glow.outputs[0], add.inputs[1])
        links.new(add.outputs[0], output.inputs["Surface"])
        key(level.inputs[0], "default_value", {f0: 0.0, f1: reach}, curve)


def power(ctx, targets, f0, f1, params, curve):
    """Enciende o apaga las luces y pantallas de un equipo. 'from' y 'to' multiplican su brillo normal."""
    from animation import key
    start, end = params.get("from", 0.0), params.get("to", 1.0)
    for material in own_materials(targets, "p_"):
        if not material.get("ts_role", "").startswith(("emissive", "accent_soft", "screen")):
            continue
        shader = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if shader is None:
            continue
        strength = shader.inputs["Emission Strength"]
        base = material.get("ts_emit")
        frames = {f0: start, f1: end}
        if base is None:
            base = material["ts_emit"] = strength.default_value
            frames[1] = frames.get(1, start)
        if params.get("flicker") and f1 - f0 >= 5:
            third = (f1 - f0) // 4
            frames.update({f0 + third: start + (end - start) * 0.7, f0 + 2 * third: start + (end - start) * 0.25})
        key(strength, "default_value", {f: base * value for f, value in frames.items()}, curve)
        tint = shader.inputs["Base Color"]
        if not tint.is_linked:
            # Apagada, una tira de luz es plástico translúcido gris, no conserva su color encendido
            full = material.get("ts_tint") or list(tint.default_value)
            material["ts_tint"] = list(full)
            gray = sum(full[:3]) / 3 * 0.3
            key(tint, "default_value", {f: [gray + (c - gray) * min(1.0, value) for c in full[:3]] + [1] for f, value in frames.items()}, curve)


def light_level(ctx, targets, f0, f1, params, curve):
    """Atenúa o recupera la luz general: al resaltar una pieza, baja el entorno en vez de subirlo todo."""
    from animation import key
    start, end = params.get("from", 1.0), params.get("to", 0.3)
    scope = params.get("scope", "all")
    holders = [(o.data, "energy") for o in ctx.scene.objects if o.type == "LIGHT" and not o.get("ts_spot")] if scope in ("all", "lights") else []
    if scope in ("all", "world"):
        # El fondo baja menos que las luces: sin él, la escena quedaría en negro
        holders += [(n.inputs["Strength"], "default_value") for n in ctx.scene.world.node_tree.nodes if n.type == "BACKGROUND"]
    for owner, path in holders:
        store = owner if path == "energy" else owner.node
        base = store.get("ts_base") if path == "energy" else ctx.levels.get(owner.node.name)
        frames = {f0: start, f1: end}
        if path != "energy":
            frames = {f: max(value, value * 0.5 + 0.5 * params.get("backdrop", 0.9)) if value < 1 else value for f, value in frames.items()}
        if base is None:
            base = getattr(owner, path)
            if path == "energy":
                store["ts_base"] = base
            else:
                ctx.levels[owner.node.name] = base
            frames[1] = frames.get(1, frames[f0])
        key(owner, path, {f: base * value for f, value in frames.items()}, curve)


def spot(ctx, targets, f0, f1, params, curve):
    """Foco local sobre una pieza."""
    from animation import key
    from lighting import direction
    low, high = world_bounds([o for t in targets for o in descendants(t)])
    center, size = (low + high) / 2, (high - low).length / 2
    data = bpy.data.lights.new("Foco", "SPOT")
    distance = size * params.get("distance", 4.5)
    data.spot_size = min(2.6, 2 * math.atan(size * params.get("width", 1.15) / distance))
    data.spot_blend, data.shadow_soft_size = params.get("blend", 0.7), size * 0.35
    data.color = _color(ctx, params.get("color", "#FFFFFF"))[:3]
    lamp = bpy.data.objects.new("Foco", data)
    lamp["ts_spot"] = True
    ctx.scene.collection.objects.link(lamp)
    offset = direction(params.get("azimuth", -25), params.get("elevation", 55)) * distance
    lamp.location = center + offset
    lamp.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
    energy = params.get("power", 1.0) * 420 * distance ** 2
    fade = max(1, min((f1 - f0) // 2, round(params.get("fade", 0.25) * ctx.scene.render.fps)))
    frames = {f0: 0.0, f0 + fade: energy}
    if not params.get("hold"):
        frames.update({f1 - fade: energy, f1: 0.0})
    data.specular_factor = params.get("specular", 0.25)  # sin discos de luz en cristales y pantallas
    if params.get("constant"):
        data.energy = energy
        return
    key(data, "energy", {1: 0.0, **frames} if f0 > 1 else frames, "ease_in_out_sine")


def swing(ctx, targets, f0, f1, params, curve):
    """Balanceo alrededor del pivote: brazos, tapas, piezas suspendidas."""
    from animation import key
    axis, cycles = "XYZ".index(params.get("axis", "X")), params.get("cycles", 2)
    path = "location" if params.get("offset_mm") else "rotation_euler"
    amount = v(params["offset_mm"]) if path == "location" else math.radians(params.get("degrees", 15))
    for index, obj in enumerate(targets):
        rest = getattr(obj, path).copy()
        frames, steps = {f0: rest.copy()}, max(1, round(cycles * 2))
        for step in range(1, steps + 1):
            value = rest.copy()
            sign = 0 if step == steps else (1 if (step + index * params.get("alternate", 0)) % 2 else -1)
            if path == "location":
                value += amount * sign
            else:
                value[axis] += amount * sign
            frames[round(f0 + (f1 - f0) * step / steps)] = value
        key(obj, path, frames, "ease_in_out_sine")


def hide(ctx, targets, f0, f1, params, curve):
    """Salida por escala, escalonada si hay varios objetivos."""
    from animation import _windows, key
    for obj, (a, b) in zip(targets, _windows(len(targets), f0, f1, params.get("stagger", 0.12))):
        scale = obj.scale.copy()
        key(obj, "scale", {a: scale, b: scale * 0.001}, params.get("ease", "ease_in_cubic"))
        for item in descendants(obj):
            if item.type == "MESH":
                for frame, hidden in ((a, False), (b, True)):
                    item.hide_render = hidden
                    item.keyframe_insert("hide_render", frame=frame)


# --- recorridos ---------------------------------------------------------------

def smooth_path(points: list[Vector], steps: int = 8) -> list[Vector]:
    """Catmull-Rom por los puntos dados."""
    if len(points) < 3:
        return list(points)
    ends = [points[0] * 2 - points[1], *points, points[-1] * 2 - points[-2]]
    result = []
    for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:]):
        for i in range(steps):
            t = i / steps
            result.append(0.5 * ((2 * b) + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3))
    return [*result, points[-1].copy()]


def _center(target) -> Vector:
    bounds = world_bounds(descendants(target))
    # Una pieza que todavía no ha aparecido se sitúa por su pivote
    return (bounds[0] + bounds[1]) / 2 if bounds else target.matrix_world.translation.copy()


def _board_route(start: Vector, end: Vector, lane: float) -> list[Vector]:
    """Pista con esquinas a 45° en el plano XY local."""
    dx, dy = end.x - start.x, end.y - start.y
    cut = min(abs(dx), abs(dy)) * 0.5
    sx, sy = math.copysign(1, dx), math.copysign(1, dy)
    if abs(dx) >= abs(dy):
        middle = start.x + dx * 0.5
        path = [start, Vector((middle - sx * cut, start.y, start.z)), Vector((middle + sx * cut, end.y, end.z)), end] if cut > 1e-4 else [start, end]
        return [p + Vector((0, lane, 0)) for p in path]
    middle = start.y + dy * 0.5
    path = [start, Vector((start.x, middle - sy * cut, start.z)), Vector((end.x, middle + sy * cut, end.z)), end] if cut > 1e-4 else [start, end]
    return [p + Vector((lane, 0, 0)) for p in path]


def resolve_paths(ctx, targets, params) -> list[list[Vector]]:
    """Recorridos en coordenadas globales.

    along: sigue los cables o pistas de los objetivos; paths: puntos en mm, locales al primer objetivo;
    routes: pares de piezas ["placa/socket", "placa/ram_slots"] unidas por una pista sobre 'board' o por un arco.
    """
    from animation import TargetError, find_targets
    result = []
    frame = targets[0].matrix_world if targets and params.get("local", True) else None
    for points in params.get("paths", []):
        line = [v(p) for p in points]
        line = smooth_path(line) if params.get("smooth", True) else line
        result.append([frame @ p if frame else p for p in line])
    if params.get("along"):
        for target in targets:
            for obj in descendants(target):
                if "ts_path" in obj:
                    flat = list(obj["ts_path"])
                    result.append([obj.matrix_world @ Vector(flat[i:i + 3]) for i in range(0, len(flat), 3)])
    board = find_targets(ctx.roots, params["board"])[0] if params.get("board") else None
    lanes, gap = params.get("lanes", 1), params.get("lane_mm", 2.2) * MM
    for a, b in params.get("routes", []):
        start, end = (_center(find_targets(ctx.roots, name)[0]) for name in (a, b))
        for lane in range(lanes):
            shift = (lane - (lanes - 1) / 2) * gap
            if board:
                inverse = board.matrix_world.inverted()
                one, two = inverse @ start, inverse @ end
                one.z = two.z = params.get("lift_mm", 1.4) * MM
                result.append([board.matrix_world @ p for p in _board_route(one, two, shift)])
            else:
                lift = v(params.get("arc_mm", (0, -30, 0)))
                across = (end - start).cross(lift if lift.length else Vector((0, 0, 1)))
                across = across.normalized() * shift if across.length > 1e-6 else Vector((0, 0, shift))
                result.append([start.lerp(end, i / 16) + lift * math.sin(math.pi * i / 16) + across for i in range(17)])
    if not result:
        raise TargetError("No hay recorridos: usa paths, routes o along (piezas con cables)")
    return [list(reversed(p)) for p in result] if params.get("reverse") else result


def _line(ctx, name, points, width, color):
    """Curva luminosa cuya parte visible se anima con bevel_factor."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps = "3D", width * MM / 2, 1, True
    curve.bevel_factor_mapping_start = curve.bevel_factor_mapping_end = "SPLINE"
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for item, point in zip(spline.points, points):
        item.co = (*point, 1)
    obj = bpy.data.objects.new(name, curve)
    ctx.build.collection.objects.link(obj)
    curve.materials.append(ctx.build.materials.flow())
    obj.color = color
    obj.visible_shadow = False
    obj["ts_effect"] = True
    return obj


def _visible(obj, first: int, last: int | None) -> None:
    for frame, hidden in ((min(1, first - 1), True), (first, False), *(((last, True),) if last else ())):
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=frame)


def draw_path(ctx, targets, f0, f1, params, curve):
    """Traza líneas de luz de un extremo a otro: pistas, conexiones, relaciones entre piezas."""
    from animation import _windows, key
    paths = resolve_paths(ctx, targets, params)
    color = _color(ctx, params.get("color", "data"))
    for index, (points, (a, b)) in enumerate(zip(paths, _windows(len(paths), f0, f1, params.get("stagger", 0.06)))):
        obj = _line(ctx, f"Trazo_{index}", points, params.get("width_mm", 1.2), _color(ctx, params["colors"][index % len(params["colors"])]) if params.get("colors") else color)
        key(obj.data, "bevel_factor_end", {a: 0.0, b: 1.0}, curve)
        _visible(obj, a, None)


def trails(ctx, targets, f0, f1, params, curve):
    """Estelas que recorren cables, pistas o corrientes de aire. 'count' estelas por recorrido."""
    from animation import key
    paths, fps = resolve_paths(ctx, targets, params), ctx.scene.render.fps
    period = max(6, round(params.get("seconds", 0.8) * fps))
    share, count = params.get("length", 0.25), params.get("count", 2)
    color = _color(ctx, params.get("color", "data"))
    fade = _color(ctx, params["color_end"]) if params.get("color_end") else None
    rng = ctx.build.rng
    for index, points in enumerate(paths):
        spacing = period * params.get("gap", 1.0) / count
        shift = rng.random() * spacing if params.get("scatter") else 0
        for lane in range(count):
            first = f0 + shift + lane * spacing
            if first + period * 0.4 > f1:
                continue
            obj = _line(ctx, f"Estela_{index}_{lane}", points, params.get("width_mm", 2.2), color)
            start = round(first)
            _visible(obj, start, f1 + 1 if params.get("stop", True) else None)
            turn = round(period * max(1.0, params.get("gap", 1.0)))
            while start < f1:
                end = start + period
                head = start + round(period * (1 - share))
                key(obj.data, "bevel_factor_end", {start: 0.0, max(start + 1, head): 1.0, end: 1.0}, "linear")
                key(obj.data, "bevel_factor_start", {start: 0.0, start + max(1, round(period * share)): 0.0, end: 1.0}, "linear")
                if fade:
                    key(obj, "color", {start: color, start + round(period * 0.35): color, start + round(period * 0.75): fade, end: fade}, "linear")
                start += turn + 1


# --- datos que ocupan y abandonan una pieza -----------------------------------

def _slots(params) -> list[Vector]:
    if params.get("slots"):
        return [v(s) for s in params["slots"]]
    grid = params["grid"]
    nx, ny, nz = grid["count"]
    ox, oy, oz = grid.get("center", (0, 0, 0))
    sx, sy, sz = grid["step"]
    return [v((ox + (i - (nx - 1) / 2) * sx, oy + (j - (ny - 1) / 2) * sy, oz + (k - (nz - 1) / 2) * sz)) for k in range(nz) for j in range(ny) for i in range(nx)]


def fill_slots(ctx, targets, f0, f1, params, curve):
    """Bloques de información que vuelan hasta su casilla y se quedan en ella, pegados a la pieza."""
    from animation import _windows, key
    from generators.data_item import make
    target, slots = targets[0], _slots(params)
    order = list(range(len(slots)))
    if params.get("shuffle"):
        ctx.build.rng.shuffle(order)
    kinds, colors = params.get("kinds", ["cube"]), params.get("colors", ["data"])
    origin = params.get("from_mm")
    count = len(slots)
    flight = max(3, round(params.get("flight", 0.35) * ctx.scene.render.fps))
    arc = v(params.get("arc_mm", (0, 0, 0)))
    for rank, index in enumerate(order):
        slot = slots[index]
        item = make(ctx.build, kinds[index % len(kinds)], params.get("size_mm", 8), f"Dato_{params.get('name', 'datos')}_{index}", _color(ctx, colors[index % len(colors)]))
        item.parent = target
        item.rotation_euler = [math.radians(a) for a in params.get("rotation_deg", (0, 0, 0))]
        item["ts_fill"] = params.get("name", "datos")
        item["ts_order"] = rank
        item["ts_effect"] = True
        item.location = slot
        if params.get("instant"):
            continue
        a = round(f0 + max(0, f1 - f0 - flight) * rank / max(1, count - 1))
        start = v(origin) if origin else slot + v(params.get("offset_mm", (0, 0, 60)))
        if origin and params.get("spread_mm"):
            start += v([ctx.build.rng.uniform(-s, s) for s in params["spread_mm"]])
        frames = {a + round(flight * i / 6): start.lerp(slot, i / 6) + arc * math.sin(math.pi * i / 6) for i in range(7)}
        key(item, "location", frames, "linear")
        key(item, "scale", {a: (0.3,) * 3, a + flight // 2: (1.15,) * 3, a + flight: (1,) * 3}, "ease_out_cubic")
        for mesh in descendants(item):
            if mesh.type == "MESH":
                _visible(mesh, a, None)


def clear_slots(ctx, targets, f0, f1, params, curve):
    """Lo que pasa con esos bloques: 'vanish' se pierden, 'dim' se conservan sin energía, 'glow' se destacan, 'leave' salen."""
    from animation import TargetError, key
    name, mode = params.get("name", "datos"), params.get("mode", "vanish")
    items = sorted((o for o in bpy.data.objects if o.get("ts_fill") == name), key=lambda o: o["ts_order"])
    if params.get("only"):
        items = [o for o in items if o["ts_order"] in params["only"]]
    if not items:
        raise TargetError(f"clear_slots: no hay bloques '{name}'; colócalos antes con fill_slots")
    rng = ctx.build.rng
    for index, item in enumerate(items):
        delay = (f1 - f0) * params.get("stagger", 0.4) * (rng.random() if mode == "vanish" else index / max(1, len(items) - 1))
        a = round(f0 + delay)
        b = max(a + 2, round(a + (f1 - f0) * (1 - params.get("stagger", 0.4))))
        meshes = [o for o in descendants(item) if o.type == "MESH"]
        if mode in ("dim", "glow"):
            level = params.get("level", 0.22 if mode == "dim" else 1.5)
            for mesh in meshes:
                base = Vector(mesh.color)
                key(mesh, "color", {a: base, b: Vector((*[c * level for c in base[:3]], 1))}, "ease_in_out_sine")
            continue
        rest, scale = item.location.copy(), item.scale.copy()
        away = v(params.get("offset_mm", (0, 0, 14))) * (rng.uniform(0.5, 1.3) if mode == "vanish" else 1)
        key(item, "location", {a: rest, b: rest + away}, "ease_in_cubic" if mode == "leave" else "ease_out_cubic")
        key(item, "scale", {a: scale, a + max(1, (b - a) // 3): scale * 1.2, b: scale * 0.001}, "ease_in_out_sine")
        for mesh in meshes:
            for frame, hidden in ((a, False), (b, True)):
                mesh.hide_render = hidden
                mesh.keyframe_insert("hide_render", frame=frame)


EFFECTS = (wipe, heat, power, swing, hide, draw_path, trails, fill_slots, clear_slots, light_level, spot)
# Necesitan las piezas ya colocadas, o las luces ya creadas
LATE_EFFECTS = {"wipe", "heat", "draw_path", "trails", "fill_slots", "clear_slots"}
LIGHT_EFFECTS = {"light_level", "spot"}
