"""Cámara vertical: encuadre calculado y movimientos combinables, horneados por fotograma."""
from __future__ import annotations

import math
from dataclasses import dataclass

import bpy
from mathutils import Matrix, Vector

from animation import find_targets
from compat import iter_fcurves
from easing import ease
from geometry import descendants, world_bounds
from lighting import direction

SENSOR = 36.0
VERTICAL_USE = 0.43  # parte de la altura para el sujeto: deja libres dos líneas de título y dos de subtítulos
EDGE_USE = 0.94  # anchura máxima del sujeto al terminar un acercamiento


def create(scene, style: dict, settings: dict):
    """Cámara con sensor vertical; la focal se refiere a la altura del cuadro."""
    data = bpy.data.cameras.new("Camara")
    camera = bpy.data.objects.new("Camara", data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    data.sensor_fit, data.sensor_height = "VERTICAL", SENSOR
    data.lens = settings.get("lens", style["camera"]["lens"])
    data.shift_y = -settings.get("subject_offset_y", style["camera"]["subject_offset_y"])
    return camera


def _corners(low: Vector, high: Vector) -> list[Vector]:
    return [Vector((x, y, z)) for x in (low.x, high.x) for y in (low.y, high.y) for z in (low.z, high.z)]


def fit_distance(points: list[Vector], center: Vector, azimuth: float, elevation: float, lens: float, aspect: float, margin: float, vertical_use: float = VERTICAL_USE) -> float:
    """Distancia mínima para que todos los puntos entren en el margen, con perspectiva exacta."""
    back = direction(azimuth, elevation)
    right = Vector((math.cos(math.radians(azimuth)), math.sin(math.radians(azimuth)), 0))
    up = back.cross(right)
    tan_v = SENSOR / 2 / lens
    tan_h = tan_v * aspect
    best = 0.0
    for point in points:
        relative = point - center
        toward = relative.dot(back)
        best = max(best, abs(relative.dot(right)) / (tan_h * margin) + toward, abs(relative.dot(up)) / (tan_v * vertical_use) + toward)
    return max(best, 0.05)


@dataclass
class Pose:
    target: Vector
    distance: float
    azimuth: float
    elevation: float
    pan: float = 0.0
    tilt: float = 0.0
    roll: float = 0.0
    focus: float | None = None


def _subject(roots: dict, name: str | None) -> list:
    if name:
        return [o for t in find_targets(roots, name) for o in descendants(t)]
    return [o for root in roots.values() for o in descendants(root)]


def _sampled_fit(scene, objects, frames: list[int], azimuth, elevation, lens, aspect, margin, vertical_use=VERTICAL_USE) -> dict[int, tuple[Vector, float]]:
    """Centro y distancia del sujeto en varios instantes, con las animaciones ya aplicadas."""
    result, sizes = {}, {}
    for frame in frames:
        scene.frame_set(frame)
        bounds = world_bounds(objects, bpy.context.evaluated_depsgraph_get())
        if bounds is None:
            continue
        center = (bounds[0] + bounds[1]) / 2
        sizes[frame] = (bounds[1] - bounds[0]).length
        result[frame] = (center, fit_distance(_corners(*bounds), center, azimuth, elevation, lens, aspect, margin, vertical_use))
    if not result:
        raise ValueError("La cámara no encuentra geometría visible que encuadrar")
    # Un objeto que entra creciendo mide casi cero al principio: no debe arrastrar la cámara hacia él
    biggest = max(sizes.values())
    return {frame: value for frame, value in result.items() if sizes[frame] >= 0.3 * biggest}


def _centers(scene, objects, points: list[int], frames: int) -> list[Vector]:
    """Centro de una pieza en cada fotograma, interpolado entre muestras."""
    found = {}
    for frame in points:
        scene.frame_set(frame)
        bounds = world_bounds(objects, bpy.context.evaluated_depsgraph_get())
        if bounds:
            found[frame] = (bounds[0] + bounds[1]) / 2
    if not found:
        raise ValueError("rack_focus: la pieza enfocada no es visible")
    keys, result = sorted(found), []
    for frame in range(1, frames + 1):
        right = next((k for k in keys if k >= frame), keys[-1])
        left = next((k for k in reversed(keys) if k <= frame), keys[0])
        result.append(found[left].lerp(found[right], 0 if right == left else (frame - left) / (right - left)))
    return result


def _track(samples: dict[int, tuple[Vector, float]], frames: int, steady: bool = False) -> list[tuple[Vector, float]]:
    """Trayectoria suave por fotograma. Ignora cambios pequeños para evitar 'respiración'."""
    keys = sorted(samples)
    distances = [samples[k][1] for k in keys]
    biggest = max(distances)
    if steady:
        # Encuadre único: el del instante en que el sujeto ocupa más
        widest = max(keys, key=lambda k: samples[k][1])
        return [(samples[widest][0].copy(), biggest)] * frames
    steady = biggest / max(min(distances), 1e-6) < 1.22
    span = max((samples[k][0] - samples[keys[0]][0]).length for k in keys) < 0.12 * biggest
    center = sum((samples[k][0] for k in keys), Vector()) / len(keys)
    raw = []
    for frame in range(1, frames + 1):
        right = next((k for k in keys if k >= frame), keys[-1])
        left = next((k for k in reversed(keys) if k <= frame), keys[0])
        t = 0 if right == left else (frame - left) / (right - left)
        t = t * t * (3 - 2 * t)
        raw.append((center if span else samples[left][0].lerp(samples[right][0], t),
                    biggest if steady else samples[left][1] + (samples[right][1] - samples[left][1]) * t))
    window = max(1, frames // 10)
    smooth = []
    for index in range(frames):
        part = raw[max(0, index - window):index + window + 1]
        smooth.append((sum((p[0] for p in part), Vector()) / len(part), sum(p[1] for p in part) / len(part)))
    return smooth


def bake(scene, camera, roots: dict, style: dict, settings: dict, frames: int, view: dict | None = None, extra: list | None = None) -> list[Pose]:
    """Calcula y hornea la cámara en cada fotograma. Devuelve las poses para verificarlas.

    extra: etiquetas que también deben caber en el encuadre general.
    """
    view = view or {}
    base_az = settings.get("azimuth", view.get("azimuth", style["camera"]["azimuth"]))
    base_el = settings.get("elevation", view.get("elevation", style["camera"]["elevation"]))
    margin = settings.get("margin", style["camera"]["margin"])
    lens, aspect = camera.data.lens, scene.render.resolution_x / scene.render.resolution_y
    points = sorted({1 + round((frames - 1) * i / 8) for i in range(9)})
    height = settings.get("vertical_use", style["camera"].get("vertical_use", VERTICAL_USE))
    def track(name, azimuth, elevation, use_margin, moving=False):
        fit = _sampled_fit(scene, _subject(roots, name) + ([] if name else list(extra or [])), range(1, frames + 1) if moving else points, azimuth, elevation, lens, aspect, use_margin, height)
        return _track(fit, frames, settings.get("steady", False))
    current = track(settings.get("target"), base_az, base_el, margin)
    poses = [Pose(t.copy(), d, base_az, base_el, roll=settings.get("roll", 0.0)) for t, d in current]
    for spec in settings.get("moves", []):
        kind = spec["type"]
        curve = spec.get("ease", "ease_in_out_sine" if kind in ("orbit", "truck") else style["animation"]["ease"] if style["animation"]["ease"] != "ease_out_back" else "ease_in_out_cubic")
        f0, f1 = (1 + spec.get(k, d) * (frames - 1) for k, d in (("from", 0), ("to", 1)))
        goal, sharp = None, None
        if kind == "rack_focus":
            sharp = _centers(scene, _subject(roots, spec.get("target")), points, frames)
        if kind in ("detail", "transition", "follow"):
            if not spec.get("target"):
                raise ValueError(f"El movimiento '{kind}' necesita 'target'")
            goal_az, goal_el = spec.get("azimuth", base_az), spec.get("elevation", base_el)
            goal = track(spec["target"], goal_az, goal_el, spec.get("margin", 0.62 if kind == "detail" else margin), moving=kind == "follow")
        room = 1.0
        if kind == "dolly_in" and not settings.get("target"):
            # El acercamiento empieza más lejos en lugar de cortar el sujeto o tapar el título al final
            closest = track(None, base_az, base_el, max(margin, EDGE_USE))
            room = max(1.0, max(c[1] / pose.distance for c, pose in zip(closest, poses)) / spec.get("factor", 0.78))
        for index, pose in enumerate(poses):
            p = ease(curve, (index + 1 - f0) / max(1e-6, f1 - f0))
            if kind == "orbit":
                pose.azimuth += spec.get("degrees", 30) * p
            elif kind in ("dolly_in", "dolly_out"):
                factor = spec.get("factor", 0.78 if kind == "dolly_in" else 1.35)
                if (factor < 1) != (kind == "dolly_in"):
                    raise ValueError(f"{kind}: factor {factor} mueve la cámara en sentido contrario")
                pose.distance *= room * (1 + (factor - 1) * p)
            elif kind == "truck":
                angle = math.radians(pose.azimuth)
                width = 2 * pose.distance * SENSOR / 2 / lens * aspect
                pose.target = pose.target + Vector((math.cos(angle), math.sin(angle), 0)) * spec.get("amount", 0.25) * width * p
            elif kind == "roll":
                pose.roll += spec.get("degrees", 6) * p
            elif sharp:
                # Distancia al plano de la pieza medida en la dirección en que mira la cámara
                back = direction(pose.azimuth, pose.elevation)
                wanted = max(0.01, pose.distance - (sharp[index] - pose.target).dot(back))
                pose.focus = (pose.focus or pose.distance) * (1 - p) + wanted * p
            elif kind == "pan":
                pose.pan += spec.get("degrees", 10) * p
            elif kind == "tilt":
                pose.tilt += spec.get("degrees", 8) * p
            elif goal:
                pose.target = pose.target.lerp(goal[index][0], p)
                pose.distance = pose.distance ** (1 - p) * goal[index][1] ** p
                pose.azimuth += (goal_az - pose.azimuth) * p if "azimuth" in spec else 0
                pose.elevation += (goal_el - pose.elevation) * p if "elevation" in spec else 0
    if settings.get("focus"):
        centers = _centers(scene, _subject(roots, settings["focus"]), points, frames)
        for center, pose in zip(centers, poses):
            pose.focus = pose.focus or max(0.01, pose.distance - (center - pose.target).dot(direction(pose.azimuth, pose.elevation)))
    camera.rotation_mode = "QUATERNION"
    previous = None
    for frame, pose in enumerate(poses, 1):
        back = direction(pose.azimuth, min(88.0, pose.elevation))
        rotation = (-back).to_track_quat("-Z", "Y")
        rotation = Matrix.Rotation(math.radians(-pose.pan), 4, "Z").to_quaternion() @ rotation @ Matrix.Rotation(math.radians(pose.tilt), 4, "X").to_quaternion() @ Matrix.Rotation(math.radians(pose.roll), 4, "Z").to_quaternion()
        if previous and previous.dot(rotation) < 0:
            rotation.negate()
        previous = rotation.copy()
        camera.location = pose.target + back * pose.distance
        camera.rotation_quaternion = rotation
        camera.data.dof.focus_distance = pose.focus or pose.distance
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_quaternion", frame=frame)
        camera.data.dof.keyframe_insert("focus_distance", frame=frame)
    for owner in (camera, camera.data):
        for curve in iter_fcurves(owner):
            for point in curve.keyframe_points:
                point.interpolation = "LINEAR"
    near, far = min(p.distance for p in poses), max(p.distance for p in poses)
    camera.data.clip_start, camera.data.clip_end = near * 0.02, far * 60
    return poses


def configure_lens(camera, style: dict, settings: dict, profile: dict, poses: list[Pose]) -> None:
    """Profundidad de campo proporcional a la distancia: un CPU y un gabinete se desenfocan igual.

    fstop es un control artístico (menor = más desenfoque), no un diafragma físico.
    """
    camera.data.dof.use_dof = profile["depth_of_field"]
    distance = sorted(p.distance for p in poses)[len(poses) // 2]
    fstop = settings.get("fstop", style["camera"]["fstop"])
    camera.data.dof.aperture_fstop = max(0.01, camera.data.lens * 0.001 * fstop / (distance * 0.045))


def framing_report(scene, camera, objects, frames: int) -> dict:
    """Mide en varios fotogramas qué parte del cuadro ocupa el sujeto y si la cámara lo atraviesa."""
    from bpy_extras.object_utils import world_to_camera_view
    samples, warnings = [], []
    for frame in sorted({1, max(1, round(frames * 0.25)), max(1, frames // 2), max(1, round(frames * 0.75)), frames}):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        bounds = world_bounds(objects, graph)
        if not bounds:
            warnings.append(f"fotograma {frame}: sin geometría visible")
            continue
        eye = camera.evaluated_get(graph)
        points = [world_to_camera_view(scene, eye, c) for c in _corners(*bounds)]
        x, y = [p.x for p in points], [p.y for p in points]
        samples.append({"frame": frame, "x": [round(min(x), 3), round(max(x), 3)], "y": [round(min(y), 3), round(max(y), 3)]})
        position = eye.matrix_world.translation
        if all(a <= p <= b for a, p, b in zip(bounds[0], position, bounds[1])):
            hit = any(o.type == "MESH" and (b := world_bounds([o], graph)) and all(l <= p <= h for l, p, h in zip(b[0], position, b[1])) for o in objects)
            warnings.append(f"fotograma {frame}: la cámara está dentro de {'una pieza' if hit else 'la caja envolvente del sujeto'}")
        if max(x) < 0 or min(x) > 1 or max(y) < 0 or min(y) > 1:
            warnings.append(f"fotograma {frame}: el sujeto queda fuera de cuadro")
    return {"samples": samples, "warnings": warnings}
