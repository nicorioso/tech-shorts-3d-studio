"""Biblioteca de animaciones. Cada función recibe (ctx, objetivos, f0, f1, params, curva).

Las visualizaciones de flujo de aire y de datos son conceptuales: ilustran una
dirección, no resuelven ninguna ecuación física.
"""
from __future__ import annotations

import fnmatch
import math

import bpy
from mathutils import Vector

from compat import iter_fcurves
from easing import KEYFRAME, ease
from effects import EFFECTS, LATE_EFFECTS, LIGHT_EFFECTS
from geometry import MM, box, descendants, empty, text, v, world_bounds
from materials import palette_color


class TargetError(ValueError):
    """El objetivo de una animación o cámara no existe en la escena."""


def find_targets(roots: dict, target: str) -> list:
    """'gpu1' -> raíz; 'gpu1/fan_*' -> partes cuyo nombre coincide."""
    asset, _, pattern = target.partition("/")
    if asset not in roots:
        raise TargetError(f"Recurso inexistente: '{asset}'. Disponibles: {', '.join(roots)}")
    if not pattern:
        return [roots[asset]]
    parts = [o for o in descendants(roots[asset]) if "ts_part" in o]
    found = [o for o in parts if fnmatch.fnmatch(o["ts_part"], pattern)]
    if not found:
        raise TargetError(f"'{asset}' no tiene partes '{pattern}'. Partes: {', '.join(sorted({o['ts_part'] for o in parts}))}")
    return found


def key(owner, path: str, frames: dict[int, object], curve: str = "ease_in_out_cubic") -> None:
    """Inserta valores y fija la interpolación solo de los fotogramas insertados."""
    for frame, value in sorted(frames.items()):
        setattr(owner, path, value)
        owner.keyframe_insert(path, frame=frame)
    mode, easing = KEYFRAME[curve]
    for fcurve in iter_fcurves(owner.id_data):
        if fcurve.data_path.split(".")[-1] == path:
            for point in fcurve.keyframe_points:
                if round(point.co.x) in frames:
                    point.interpolation, point.easing = mode, easing


def _windows(count: int, f0: int, f1: int, stagger: float) -> list[tuple[int, int]]:
    """Reparte un intervalo entre elementos con retardo progresivo."""
    total = f1 - f0
    delay = min(stagger, 0.7 / max(1, count - 1)) if count > 1 else 0
    length = total * (1 - delay * (count - 1))
    starts = [f0 + total * delay * i for i in range(count)]
    return [(round(s), max(round(s) + 1, round(s + length))) for s in starts]


def spin(ctx, targets, f0, f1, params, curve):
    """Rotación continua; por defecto una vuelta completa sobre Z."""
    axis = "XYZ".index(params.get("axis", "Z"))
    for obj in targets:
        start = obj.rotation_euler.copy()
        end = start.copy()
        end[axis] += math.radians(params.get("degrees", 360))
        key(obj, "rotation_euler", {f0: start, f1: end}, params.get("ease", curve))


def turntable(ctx, targets, f0, f1, params, curve):
    """Giro de exposición a velocidad constante, apto para bucle."""
    spin(ctx, targets, f0, f1, {"degrees": params.get("degrees", 360), "ease": "linear"}, curve)


def fan_spin(ctx, targets, f0, f1, params, curve):
    """Gira todo rotor bajo los objetivos sobre su propio eje.

    Limita el giro por fotograma a menos de medio paso de aspa: por encima se
    percibe parado o en sentido inverso (efecto estroboscópico).
    """
    fps = ctx.scene.render.fps
    rotors = {o for target in targets for o in descendants(target) if "ts_spin_axis" in o}
    if not rotors:
        raise TargetError("fan_spin: el objetivo no contiene rotores")
    step = math.radians(min(params.get("degrees_per_frame", params.get("rpm", 75) * 6 / fps), 26))
    for rotor in rotors:
        axis = "XYZ".index(rotor["ts_spin_axis"])
        start, ramp = rotor.rotation_euler.copy(), round(params.get("spin_up", 0) * fps)
        end = start.copy()
        end[axis] += step * (f1 - f0 - ramp / 2)
        if ramp and f0 + ramp < f1:
            middle = start.copy()
            middle[axis] += step * ramp / 2
            key(rotor, "rotation_euler", {f0: start, f0 + ramp: middle}, "ease_in_cubic")
            key(rotor, "rotation_euler", {f0 + ramp: middle, f1: end}, "linear")
        else:
            key(rotor, "rotation_euler", {f0: start, f1: end}, "linear")


def _explodable(targets) -> list:
    found = [o for t in targets for o in descendants(t) if "ts_explode" in o and Vector(o["ts_explode"]).length > 0]
    if not found:
        raise TargetError("El objetivo no define desplazamientos de vista explotada")
    return sorted(found, key=lambda o: -Vector(o["ts_explode"]).length)


def explode(ctx, targets, f0, f1, params, curve, reverse=False):
    """Separa los componentes según 'ts_explode'; 'hold' mantiene y 'return' recompone."""
    factor = params.get("distance", ctx.style["animation"]["explode_distance"])
    parts = _explodable(targets)
    if params.get("parts"):
        parts = [o for o in parts if any(fnmatch.fnmatch(o["ts_part"], p) for p in params["parts"])]
    order = parts[::-1] if reverse else parts
    for obj, (a, b) in zip(order, _windows(len(parts), f0, f1, params.get("stagger", ctx.style["animation"]["stagger"]))):
        rest = obj.location.copy()
        away = rest + Vector(obj["ts_explode"]) * factor
        if params.get("return") and not reverse:
            span = b - a
            key(obj, "location", {a: rest, a + round(span * 0.35): away, a + round(span * 0.65): away, b: rest}, curve)
        else:
            key(obj, "location", {a: away, b: rest} if reverse else {a: rest, b: away}, curve)


def assemble(ctx, targets, f0, f1, params, curve):
    """Ensamblaje progresivo: lo contrario de la vista explotada."""
    explode(ctx, targets, f0, f1, params, curve, reverse=True)


def separate(ctx, targets, f0, f1, params, curve):
    """Aleja varios objetivos entre sí a lo largo de un eje."""
    axis, distance = Vector(params.get("axis", (1, 0, 0))).normalized(), params.get("distance_mm", 80) * MM
    for index, obj in enumerate(targets):
        rest = obj.location.copy()
        key(obj, "location", {f0: rest, f1: rest + axis * distance * (index - (len(targets) - 1) / 2)}, curve)


def side_by_side(ctx, targets, f0, f1, params, curve):
    """Comparativa: los sujetos pasan del centro a su posición. 'axis' Z apila (útil en vertical)."""
    axis = "XYZ".index(params.get("axis", "Z"))
    sizes = [world_bounds(descendants(t)) for t in targets]
    spans = [(b[1] - b[0])[axis] for b in sizes]
    gap = params.get("gap_mm", 40) * MM
    total = sum(spans) + gap * (len(targets) - 1)
    cursor = total / 2
    sign = -1 if axis == 2 else 1
    for obj, span in zip(targets, spans):
        end = obj.location.copy()
        end[axis] = (cursor - span / 2) * (-sign)
        cursor -= span + gap
        key(obj, "location", {f0: obj.location.copy(), f1: end}, curve)


def move(ctx, targets, f0, f1, params, curve):
    """Desplazamiento en mm desde donde está la pieza. 'from_offset_mm' entra desde fuera, 'arc_mm' curva el recorrido,
    'to' lleva hasta otra pieza y 'rotate_deg' gira a la vez."""
    for obj in targets:
        rest = obj.location.copy()
        if params.get("rotate_deg"):
            turn = obj.rotation_euler.copy()
            goal = [a + math.radians(b) for a, b in zip(turn, params["rotate_deg"])]
            key(obj, "rotation_euler", {f0: turn, f1: goal}, curve)
        if params.get("arc_mm") or params.get("to"):
            start = rest + v(params.get("from_offset_mm", (0, 0, 0)))
            end = rest + v(params.get("offset_mm", (0, 0, 0)))
            if params.get("to"):
                low, high = world_bounds(descendants(find_targets(ctx.roots, params["to"])[0]))
                place = (low + high) / 2
                end = (obj.parent.matrix_world.inverted() @ place if obj.parent else place) + v(params.get("offset_mm", (0, 0, 0)))
            arc = v(params.get("arc_mm", (0, 0, 0)))
            steps = max(4, min(12, f1 - f0))
            key(obj, "location", {f0 + round((f1 - f0) * i / steps): start.lerp(end, t := ease(curve, i / steps)) + arc * math.sin(math.pi * t) for i in range(steps + 1)}, "linear")
            continue
        key(obj, "location", {f0: rest + v(params.get("from_offset_mm", (0, 0, 0))), f1: rest + v(params.get("offset_mm", (0, 0, 0)))}, curve)


def reveal(ctx, targets, f0, f1, params, curve):
    """Aparición por escala y elevación, escalonada si hay varios objetivos."""
    rise = params.get("rise_mm", 12) * MM
    for obj, (a, b) in zip(targets, _windows(len(targets), f0, f1, params.get("stagger", 0.15))):
        scale, rest = obj.scale.copy(), obj.location.copy()
        key(obj, "scale", {a: scale * 0.001, b: scale}, params.get("ease", "ease_out_back"))
        key(obj, "location", {a: rest - Vector((0, 0, rise)), b: rest}, "ease_out_cubic")
        for item in descendants(obj):
            if item.type == "MESH":
                # Oculta hasta que empieza: a escala casi nula aún dejaría un punto visible
                key_visibility(item, a)


def key_visibility(obj, appears: int) -> None:
    if appears <= 1:
        return
    for frame, hidden in ((1, True), (appears, False)):
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=frame)


def highlight(ctx, targets, f0, f1, params, curve):
    """Ilumina piezas con emisión pulsante, sobre copias del material para no afectar al resto."""
    color = palette_color(ctx.style, params.get("color", "accent"))
    strength = params.get("strength", 0.7)
    fade = max(1, round((f1 - f0) * 0.2))
    hold = params.get("hold")
    if params.get("fade") is not None:
        fade = max(1, min((f1 - f0) // 2, round(params["fade"] * ctx.scene.render.fps)))
    copies: dict = {}
    for target in targets:
        for obj in descendants(target):
            if obj.type != "MESH":
                continue
            for slot in obj.material_slots:
                source = slot.material
                if not source or not source.use_nodes or source.get("ts_role", "").startswith("emissive"):
                    continue
                if source.name not in copies:
                    clone = source.copy()
                    if clone.node_tree.animation_data and clone.node_tree.animation_data.action:
                        clone.node_tree.animation_data.action = clone.node_tree.animation_data.action.copy()
                    shader = next((n for n in clone.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
                    if shader is None:
                        continue
                    shader.inputs["Emission Color"].default_value = color
                    keys = {f0: 0.0, f0 + fade: strength}
                    pulses = params.get("pulses", 2)
                    span = (f1 - fade) - (f0 + fade)
                    for i in range(1, pulses * 2):
                        keys[f0 + fade + round(span * i / (pulses * 2))] = strength * (0.45 if i % 2 else 1)
                    keys[f1 - fade] = strength
                    keys[f1] = strength if hold else 0.0
                    key(shader.inputs["Emission Strength"], "default_value", keys, "ease_in_out_sine")
                    copies[source.name] = clone
                # Vínculo por objeto: la malla puede estar compartida con piezas sin resaltar
                slot.link = "OBJECT"
                slot.material = copies[source.name]


def _flow_item(ctx, name, size, color, round_shape=False):
    from geometry import cylinder
    obj = cylinder(ctx.build, name, size[0] / 2, size[1], material=ctx.build.materials.flow(), axis="Y", bevel=size[0] * 0.2, segments=8) if round_shape \
        else box(ctx.build, name, size, material=ctx.build.materials.flow(), bevel=min(size) * 0.2)
    obj.color = color
    obj.visible_shadow = False
    obj["ts_effect"] = True
    return obj


def _follow_path(obj, points: list[Vector], f0: int, f1: int, scene_end: int) -> None:
    """Recorre una polilínea a velocidad constante apareciendo y desapareciendo en los extremos."""
    lengths = [(b - a).length for a, b in zip(points, points[1:])]
    total, run = sum(lengths) or 1, 0.0
    frames = {f0: points[0]}
    for point, length in zip(points[1:], lengths):
        run += length
        frames[max(max(frames) + 1, round(f0 + (f1 - f0) * run / total))] = point
    last = max(frames)
    key(obj, "location", frames, "linear")
    edge = max(1, (last - f0) // 6)
    key(obj, "scale", {f0: (0.01,) * 3, f0 + edge: (1,) * 3, last - edge: (1,) * 3, last: (0.01,) * 3}, "ease_in_out_sine")
    for frame, hidden in ((min(1, f0 - 1), True), (f0, False), (last, True)):
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=frame)


def airflow(ctx, targets, f0, f1, params, curve):
    """Estelas que cruzan el objetivo. Conceptual: indica sentido del aire, no caudal real."""
    bounds = world_bounds([o for t in targets for o in descendants(t)])
    low, high = bounds
    center = (low + high) / 2 + v(params.get("offset_mm", (0, 0, 0)))
    heading = Vector(params.get("direction", (0, 1, 0))).normalized()
    side = heading.cross(Vector((0, 0, 1)))
    side = Vector((1, 0, 0)) if side.length < 0.01 else side.normalized()
    up = side.cross(heading).normalized()
    extent = high - low
    width, height = (params.get(k, 0) * MM or abs(extent.dot(axis)) * 0.7 for k, axis in (("width_mm", side), ("height_mm", up)))
    reach = params.get("length_mm", 0) * MM or max(abs(extent.dot(heading)) * 1.6, extent.length * 0.7)
    cool, hot = (palette_color(ctx.style, c) for c in (params.get("color_in", "accent"), params.get("color_out", "accent2")))
    count, rng = params.get("count", 26), ctx.build.rng
    streak = extent.length * 0.05 / MM
    period = max(6, round(params.get("seconds", 1.1) * ctx.scene.render.fps))
    rotation = heading.to_track_quat("Y", "Z").to_euler()
    made = 0
    for index in range(count):
        x, z = rng.uniform(-0.5, 0.5) * width, rng.uniform(-0.5, 0.5) * height
        phase = rng.random() * period
        trips = max(1, math.ceil((f1 - f0 - phase) / (period * 1.15)))
        for trip in range(trips):
            start = round(f0 + phase + trip * period * 1.15)
            if start + period > f1:
                break
            obj = _flow_item(ctx, f"Aire_{index}_{trip}", (streak * 0.13, streak), cool, True)
            obj.rotation_euler = rotation
            origin = center + side * x + up * z - heading * reach / 2
            spread = 1 + params.get("spread", 0.25)
            path = [origin, center + side * x + up * z, center + side * x * spread + up * z * spread + heading * reach / 2]
            _follow_path(obj, path, start, start + period, f1)
            key(obj, "color", {start: cool, start + period // 2: cool, start + period: hot if params.get("heats", True) else cool}, "linear")
            made += 1
    if not made:
        raise ValueError("airflow: el intervalo es más corto que un recorrido; amplía from/to o reduce seconds")


def data_flow(ctx, targets, f0, f1, params, curve):
    """Paquetes de luz entre dos objetivos. Conceptual: no representa ancho de banda ni latencia."""
    if len(targets) != 2:
        raise TargetError("data_flow necesita exactamente dos 'targets'")
    ends = []
    for target in targets:
        low, high = world_bounds(descendants(target))
        ends.append((low + high) / 2)
    lift = v(params.get("arc_mm", (0, -30, 0)))
    offset = v(params.get("offset_mm", (0, 0, 0)))
    size = params.get("size_mm", 0) or max(2.5, (ends[1] - ends[0]).length / MM * 0.065)
    period = max(6, round(params.get("seconds", 0.9) * ctx.scene.render.fps))
    count = params.get("count", 14)
    colors = [palette_color(ctx.style, c) for c in (params.get("color", "accent"), params.get("color_back", "accent2"))]
    spread = params.get("lane_mm", size * 3) * MM
    span = f1 - f0 - period
    if span < 0:
        raise ValueError("data_flow: el intervalo es más corto que un recorrido; amplía from/to o reduce seconds")
    for index in range(count):
        back = params.get("bidirectional", False) and index % 2 == 1
        a, b = (ends[1], ends[0]) if back else ends
        lane = ((index // 2 if params.get("bidirectional") else index) % 3 - 1) * spread
        across = (b - a).cross(lift if lift.length else Vector((0, 0, 1)))
        across = across.normalized() * lane if across.length > 1e-6 else Vector((0, 0, lane))
        start = f0 + round(span * index / max(1, count - 1))
        obj = _flow_item(ctx, f"Dato_{index}", (size,) * 3, colors[1 if back else 0])
        bend = lift * (1.25 if back else 1.0)
        path = []
        for step in range(13):
            t = step / 12
            path.append(a.lerp(b, t) + bend * math.sin(math.pi * t) + across + offset)
        _follow_path(obj, path, start, start + period, f1)


def bar_chart(ctx, targets, f0, f1, params, curve):
    """Las barras crecen desde la base. Sin stagger conservan la proporción en todo momento."""
    for target in targets:
        bars = sorted((o for o in descendants(target) if "ts_bar" in o), key=lambda o: o["ts_part"])
        values = sorted((o for o in descendants(target) if "ts_bar_value" in o), key=lambda o: o["ts_part"])
        if not bars:
            raise TargetError("bar_chart: el objetivo no es un gráfico de barras")
        for bar, value, (a, b) in zip(bars, values, _windows(len(bars), f0, f1, params.get("stagger", 0))):
            key(bar, "scale", {a: (1, 1, 0.001), b: (1, 1, 1)}, "ease_out_cubic")
            rest = value.location.copy()
            key(value, "location", {a: rest - v((0, 0, value["ts_bar_value"])), b: rest}, "ease_out_cubic")
            key(value, "scale", {a: (0.001,) * 3, a + max(1, (b - a) // 2): (1,) * 3}, "ease_out_cubic")


def label(ctx, targets, f0, f1, params, curve):
    """Etiqueta 3D con línea guía, siempre orientada a la cámara."""
    if not params.get("text"):
        raise ValueError("label necesita params.text")
    low, high = world_bounds([o for t in targets for o in descendants(t)])
    anchor = (low + high) / 2 + v(params.get("anchor_mm", (0, 0, 0)))
    size = params.get("size_mm", 0) or ctx.radius / MM * 0.12
    offset = v(params["offset_mm"]) if "offset_mm" in params else Vector((0, 0, (high - low).z / 2 + ctx.radius * 0.22))
    place = anchor + offset
    holder = empty(ctx.build, f"Etiqueta_{params['text'][:16]}")
    holder.location = place
    holder["ts_effect"] = True
    material = ctx.build.materials.get("emissive", params.get("color"))
    words = text(ctx.build, "Etiqueta_texto", params["text"], size, (0, 0, 0), ctx.build.materials.get("label"), holder, depth=size * 0.04)
    words["ts_effect"] = True
    constraint = holder.constraints.new("COPY_ROTATION")
    constraint.target = ctx.scene.camera
    gap = offset.normalized() * size * MM * 0.8
    middle, span = anchor.lerp(place - gap, 0.5), (place - gap - anchor)
    if span.length > size * MM * 0.3:
        line = box(ctx.build, "Etiqueta_linea", (size * 0.07, size * 0.07, span.length / MM), material=material, bevel=0)
        line.location, line.rotation_euler = middle, span.to_track_quat("Z", "Y").to_euler()
        line["ts_effect"] = True
        _pop(line, f0, f1, params)
    _pop(holder, f0, f1, params)


def _pop(obj, f0, f1, params):
    grow = max(2, round((f1 - f0) * 0.15))
    frames = {f0: (0.001,) * 3, f0 + grow: (1,) * 3}
    if not params.get("hold", True):
        frames.update({f1 - grow: (1,) * 3, f1: (0.001,) * 3})
    key(obj, "scale", frames, "ease_out_cubic")
    for item in descendants(obj):
        if item.type == "MESH":
            key_visibility(item, f0)


LIBRARY = {f.__name__: f for f in (spin, turntable, explode, assemble, separate, fan_spin, highlight, reveal, move,
                                   side_by_side, airflow, data_flow, bar_chart, label, *EFFECTS)}
# Se aplican al final: necesitan la posición de las piezas ya animadas o la cámara.
LATE = {"airflow", "data_flow", "label"} | LATE_EFFECTS
# Actúan sobre las luces de la escena, que se crean al final.
LIGHTS = LIGHT_EFFECTS


def apply(ctx, roots: dict, spec: dict, frames: int) -> None:
    """Aplica una animación descrita en scenes.json; 'from' y 'to' son fracciones de la escena."""
    names = spec.get("targets") or ([spec["target"]] if spec.get("target") else list(roots))
    targets = [o for name in names for o in find_targets(roots, name)]
    f0 = 1 + round(spec.get("from", 0) * (frames - 1))
    f1 = max(f0 + 1, 1 + round(spec.get("to", 1) * (frames - 1)))
    curve = spec.get("ease", ctx.style["animation"]["ease"])
    ease(curve, 0)  # valida el nombre
    LIBRARY[spec["type"]](ctx, targets, f0, f1, spec.get("params", {}), curve)
