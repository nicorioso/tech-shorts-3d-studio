"""Primitivas y piezas reutilizables. Medidas en milímetros; 1 unidad de Blender = 100 mm."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import bmesh
import bpy
from mathutils import Matrix, Vector

from materials import MaterialLibrary

MM = 0.01
DETAIL = {
    "low": {"bevel": 1, "circle": 20, "curve": 3, "density": 0.45},
    "medium": {"bevel": 2, "circle": 40, "curve": 5, "density": 0.75},
    "high": {"bevel": 3, "circle": 72, "curve": 8, "density": 1.0},
}


@dataclass
class BuildContext:
    """Estado compartido al construir un modelo."""
    style: dict
    detail: str = "medium"
    seed: int = 0
    collection: bpy.types.Collection | None = None
    materials: MaterialLibrary | None = None
    colors: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.detail not in DETAIL:
            raise ValueError(f"Nivel de detalle desconocido: {self.detail}")
        self.materials = self.materials or MaterialLibrary(self.style)
        self.collection = self.collection or bpy.context.scene.collection
        self.rng = random.Random(self.seed)

    @property
    def level(self) -> dict:
        return DETAIL[self.detail]

    @property
    def flat(self) -> bool:
        return self.style["materials"]["flat_shading"]

    def mat(self, role: str, slot: str | None = None):
        """Material por rol; 'slot' permite que params.colors lo reemplace."""
        return self.materials.get(role, self.colors.get(slot) if slot else None)


def v(values: Sequence[float]) -> Vector:
    return Vector(values) * MM


def _finish(ctx: BuildContext, mesh, name: str, material, parent, location, smooth=True):
    mesh.validate()
    if material:
        mesh.materials.append(material)
    for polygon in mesh.polygons:
        polygon.use_smooth = smooth and not ctx.flat
    if smooth and not ctx.flat:
        mesh.set_sharp_from_angle(angle=math.radians(32))
    obj = bpy.data.objects.new(name, mesh)
    ctx.collection.objects.link(obj)
    obj.parent = parent
    obj.location = v(location)
    return obj


def _from_bmesh(ctx, bm, name, material, parent, location, smooth=True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return _finish(ctx, mesh, name, material, parent, location, smooth)


def empty(ctx: BuildContext, name: str, parent=None, location=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_size = 0.1
    ctx.collection.objects.link(obj)
    obj.parent = parent
    obj.location = v(location)
    return obj


def part(ctx: BuildContext, name: str, root, location=(0, 0, 0), explode=(0, 0, 0), spin: str | None = None):
    """Componente con pivote propio. 'explode' es su desplazamiento en la vista explotada (mm)."""
    obj = empty(ctx, f"{root.name}.{name}", root, location)
    obj["ts_part"] = name
    obj["ts_explode"] = list(v(explode))
    if spin:
        obj["ts_spin_axis"] = spin
    return obj


def box(ctx, name, size, location=(0, 0, 0), material=None, parent=None, bevel=0.6, rotation=None):
    """Cubo biselado; 'bevel' en mm, limitado para no colapsar piezas finas."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=v(size), verts=bm.verts)
    width = min(bevel, 0.42 * min(size)) * MM
    if width > 1e-5:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=width, segments=ctx.level["bevel"],
                        profile=0.5, affect="EDGES", clamp_overlap=True)
    obj = _from_bmesh(ctx, bm, name, material, parent, location)
    if rotation:
        obj.rotation_euler = [math.radians(a) for a in rotation]
    return obj


def boxes(ctx, name, items: Iterable[tuple[Sequence[float], Sequence[float]]], material=None, parent=None):
    """Muchas cajas rectas en una sola malla: (centro, tamaño). Ideal para aletas, pistas y contactos."""
    verts, faces = [], []
    corners = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    for center, size in items:
        base = len(verts)
        verts += [tuple((c + s * d / 2) * MM for c, s, d in zip(center, signs, size)) for signs in corners]
        faces += [tuple(base + i for i in quad) for quad in quads]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    return _finish(ctx, mesh, name, material, parent, (0, 0, 0), smooth=False)


_AXIS = {"X": Matrix.Rotation(math.radians(90), 4, "Y"), "Y": Matrix.Rotation(math.radians(90), 4, "X"), "Z": Matrix.Identity(4)}


def cylinder(ctx, name, radius, depth, location=(0, 0, 0), material=None, parent=None, axis="Z",
             bevel=0.3, radius2=None, segments=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segments or ctx.level["circle"], radius1=radius * MM,
                          radius2=(radius if radius2 is None else radius2) * MM, depth=depth * MM)
    width = min(bevel, 0.3 * min(radius, depth)) * MM
    if width > 1e-5:
        rims = [e for e in bm.edges if any(len(f.verts) > 4 for f in e.link_faces)]
        bmesh.ops.bevel(bm, geom=rims, offset=width, segments=ctx.level["bevel"], affect="EDGES", clamp_overlap=True)
    bmesh.ops.transform(bm, matrix=_AXIS[axis], verts=bm.verts)
    return _from_bmesh(ctx, bm, name, material, parent, location)


def ring(ctx, name, outer, inner, depth, location=(0, 0, 0), material=None, parent=None, axis="Z"):
    """Anillo cerrado (tubo corto)."""
    count = ctx.level["circle"]
    verts, faces = [], []
    for i in range(count):
        angle = 2 * math.pi * i / count
        for radius, z in ((outer, -depth / 2), (outer, depth / 2), (inner, depth / 2), (inner, -depth / 2)):
            verts.append(_AXIS[axis] @ v((radius * math.cos(angle), radius * math.sin(angle), z)))
    for i in range(count):
        a, b = i * 4, (i + 1) % count * 4
        faces += [(a + k, b + k, b + (k + 1) % 4, a + (k + 1) % 4) for k in range(4)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    return _finish(ctx, mesh, name, material, parent, location)


def lathe(ctx, name, profile, location=(0, 0, 0), material=None, parent=None, span=(0, 360), thickness=0.0, segments=None, ring=False):
    """Sólido de revolución sobre Z desde un perfil [(radio, z)] en mm. 'span' en grados permite una porción (frente = -90). 'ring' cierra el perfil sobre sí mismo (un aro) en vez de tapar sus extremos."""
    count = segments or ctx.level["circle"]
    whole = span[1] - span[0] >= 360
    if thickness:
        profile = list(profile) + [(max(0.0, r - thickness), z) for r, z in reversed(profile)]
    steps = count if whole else max(4, round(count * (span[1] - span[0]) / 360))
    bm = bmesh.new()
    rows = []
    for i in range(steps if whole else steps + 1):
        angle = math.radians(span[0] + (span[1] - span[0]) * i / steps)
        rows.append([bm.verts.new(v((r * math.cos(angle), r * math.sin(angle), z))) for r, z in profile])
    closed = bool(thickness) or ring
    size = len(profile)
    for i in range(steps):
        one, two = rows[i], rows[(i + 1) % len(rows)]
        for k in range(size if closed else size - 1):
            bm.faces.new((one[k], two[k], two[(k + 1) % size], one[(k + 1) % size]))
    if whole and not closed:
        for k in (0, size - 1):
            if profile[k][0] > 1e-6:
                bm.faces.new([row[k] for row in rows])
    elif not whole and closed:
        bm.faces.new(rows[0])
        bm.faces.new(rows[-1])
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    return _from_bmesh(ctx, bm, name, material, parent, location)


def ball(ctx, name, radii, location=(0, 0, 0), material=None, parent=None):
    """Elipsoide; 'radii' es un radio o (x, y, z) en mm."""
    radii = (radii,) * 3 if isinstance(radii, (int, float)) else radii
    bm = bmesh.new()
    half = max(10, ctx.level["circle"] // 2)
    bmesh.ops.create_uvsphere(bm, u_segments=half * 2, v_segments=half, radius=1.0)
    bmesh.ops.scale(bm, vec=v(radii), verts=bm.verts)
    return _from_bmesh(ctx, bm, name, material, parent, location)


def _curve_to_mesh(ctx, curve, name, material, parent, location, matrix=None, smooth=True):
    temp = bpy.data.objects.new(name + "_tmp", curve)
    ctx.collection.objects.link(temp)
    bpy.context.view_layer.update()
    evaluated = temp.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = bpy.data.meshes.new_from_object(evaluated)
    bpy.data.objects.remove(temp)
    bpy.data.curves.remove(curve)
    mesh.name = name
    mesh.materials.clear()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1.5e-6)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges)
    crossed = [e for e in bm.edges if len(e.link_faces) > 2]
    if crossed:  # trazos de letra que se tocan: se separan para no dejar aristas ambiguas
        bmesh.ops.split_edges(bm, edges=crossed)
    if matrix:
        bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    return _finish(ctx, mesh, name, material, parent, location, smooth)


def rounded_outline(width, height, radius, steps=5) -> list[tuple[float, float]]:
    """Contorno de rectángulo redondeado centrado, en mm."""
    radius = min(radius, width / 2 - 0.01, height / 2 - 0.01)
    points = []
    for cx, cy, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(steps + 1):
            angle = math.radians(start + 90 * i / steps)
            points.append((cx * (width / 2 - radius) + radius * math.cos(angle),
                           cy * (height / 2 - radius) + radius * math.sin(angle)))
    return points


def plate(ctx, name, outline, thickness, location=(0, 0, 0), material=None, parent=None, holes=(),
          facing="Z", bevel=0.4):
    """Placa extruida desde un contorno 2D con agujeros (x, y, radio).

    facing 'Y': el contorno queda en XZ y la placa se extruye en profundidad.
    """
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.fill_mode = "2D", "BOTH"
    rim = min(bevel, thickness * 0.3)
    curve.extrude, curve.bevel_depth = (thickness / 2 - rim) * MM, rim * MM
    curve.bevel_resolution = max(0, ctx.level["bevel"] - 1)
    curve.offset = -rim * MM
    count = ctx.level["circle"]
    loops = [list(outline)] + [[(x + r * math.cos(2 * math.pi * i / count), y + r * math.sin(2 * math.pi * i / count))
                                for i in range(count)] for x, y, r in holes]
    for points in loops:
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for point, (x, y) in zip(spline.points, points):
            point.co = (x * MM, y * MM, 0, 1)
        spline.use_cyclic_u = True
    matrix = _AXIS["Y"] if facing == "Y" else None
    return _curve_to_mesh(ctx, curve, name, material, parent, location, matrix)


def tube(ctx, name, points, radius, material=None, parent=None, location=(0, 0, 0), smooth_path=True):
    """Tubo por una lista de puntos en mm: heatpipes y cables."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth, curve.use_fill_caps = "3D", radius * MM, True
    curve.bevel_resolution, curve.resolution_u = ctx.level["curve"], ctx.level["curve"] * 2
    spline = curve.splines.new("BEZIER" if smooth_path else "POLY")
    if smooth_path:
        spline.bezier_points.add(len(points) - 1)
        for bezier, point in zip(spline.bezier_points, points):
            bezier.co = v(point)
            bezier.handle_left_type = bezier.handle_right_type = "AUTO"
    else:
        spline.points.add(len(points) - 1)
        for item, point in zip(spline.points, points):
            item.co = (*v(point), 1)
    obj = _curve_to_mesh(ctx, curve, name, material, parent, location)
    from effects import smooth_path as sample
    # Recorrido guardado en el objeto: las estelas de energía y datos siguen el cable real
    route = [v(p) for p in points]
    obj["ts_path"] = [c for point in (sample(route, 6) if smooth_path else route) for c in point]
    return obj


def text(ctx, name, content, size, location=(0, 0, 0), material=None, parent=None, facing="Z", depth=0.15, align="CENTER"):
    """Texto convertido a malla con la tipografía libre integrada en Blender."""
    curve = bpy.data.curves.new(name, "FONT")
    curve.body, curve.size = content, size * MM
    curve.align_x, curve.align_y = align, "CENTER"
    curve.extrude = depth * MM / 2
    curve.resolution_u = ctx.level["curve"]
    matrix = _AXIS["Y"] if facing == "Y" else None
    return _curve_to_mesh(ctx, curve, name, material, parent, location, matrix, smooth=False)


def instance(ctx, source, name, location, parent=None, rotation=None):
    """Copia que comparte la malla del original (no duplica memoria)."""
    obj = bpy.data.objects.new(name, source.data)
    ctx.collection.objects.link(obj)
    obj.parent = parent
    obj.location = v(location)
    obj.rotation_euler = [math.radians(a) for a in rotation] if rotation else source.rotation_euler
    return obj


def screws(ctx, name, positions, radius=2.0, parent=None, axis="Z", role="nickel"):
    """Tornillos con ranura en cruz; todos comparten malla."""
    made = []
    for index, position in enumerate(positions, 1):
        if made:
            made.append(instance(ctx, made[0], f"{name}_{index}", position, parent))
            continue
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=max(12, ctx.level["circle"] // 3),
                              radius1=radius * MM, radius2=radius * 0.8 * MM, depth=radius * 0.7 * MM)
        for angle in (0, 90):
            slot = bmesh.ops.create_cube(bm, size=1.0)["verts"]
            bmesh.ops.scale(bm, vec=v((radius * 1.1, radius * 0.25, radius * 0.1)), verts=slot)
            bmesh.ops.rotate(bm, matrix=Matrix.Rotation(math.radians(angle), 3, "Z"), verts=slot)
            bmesh.ops.translate(bm, vec=v((0, 0, radius * 0.38)), verts=slot)
        bmesh.ops.transform(bm, matrix=_AXIS[axis], verts=bm.verts)
        made.append(_from_bmesh(ctx, bm, f"{name}_1", ctx.mat(role), parent, position))
    return made


def grille(ctx, name, width, height, thickness=1.2, pitch=6.0, location=(0, 0, 0), material=None, parent=None, facing="Z"):
    """Rejilla de varillas cruzadas en una malla."""
    pitch = pitch / ctx.level["density"]
    items = []
    for count, span, other, horizontal in ((int(width // pitch), width, height, False), (int(height // pitch), height, width, True)):
        for i in range(count + 1):
            offset = -span / 2 + span * i / max(1, count)
            center, size = ((0, offset), (other, thickness)) if horizontal else ((offset, 0), (thickness, other))
            layer = thickness * (0.45 if horizontal else -0.45)
            items.append(((*center, layer), (*size, thickness)) if facing == "Z"
                         else ((center[0], layer, center[1]), (size[0], thickness, size[1])))
    obj = boxes(ctx, name, items, material, parent)
    obj.location = v(location)
    return obj


def fins(ctx, name, size, pitch, thickness=0.5, location=(0, 0, 0), material=None, parent=None, axis="X"):
    """Aletas de disipación repartidas a lo largo de un eje."""
    index = "XYZ".index(axis)
    pitch = pitch / ctx.level["density"]
    count = max(2, int(size[index] // pitch))
    items = []
    for i in range(count):
        center = [0.0, 0.0, 0.0]
        center[index] = -size[index] / 2 + size[index] * (i + 0.5) / count
        dims = list(size)
        dims[index] = thickness
        items.append((center, dims))
    obj = boxes(ctx, name, items, material, parent)
    obj.location = v(location)
    return obj


def contacts(ctx, name, count, width, size, location=(0, 0, 0), parent=None, role="gold", axis="X"):
    """Fila de contactos metálicos (conectores de borde, pines)."""
    items = []
    for i in range(count):
        offset = -width / 2 + width * (i + 0.5) / count
        items.append(((offset, 0, 0) if axis == "X" else (0, offset, 0), size))
    obj = boxes(ctx, name, items, ctx.mat(role), parent)
    obj.location = v(location)
    return obj


def chip(ctx, name, size, location=(0, 0, 0), parent=None, label=None, facing="Z", die=False, role="chip"):
    """Encapsulado con marca de pin 1, texto opcional y die expuesto opcional.

    'size' es (ancho, alto, grosor) en el plano de la placa.
    """
    width, height, thick = size
    group = empty(ctx, name, parent, location)
    if facing == "Y":
        group.rotation_euler = (math.radians(90), 0, 0)
    box(ctx, name + "_body", (width, height, thick), (0, 0, thick / 2), ctx.mat(role), group, bevel=0.25)
    top = thick
    if die:
        box(ctx, name + "_die", (width * 0.52, height * 0.52, 0.8), (0, 0, thick + 0.4), ctx.mat("silicon"), group, bevel=0.1)
        top += 0.8
    if ctx.detail != "low":
        cylinder(ctx, name + "_pin1", min(width, height) * 0.05, 0.06, (-width * 0.4, height * 0.4, thick + 0.03),
                 ctx.mat("solder"), group, bevel=0, segments=16)
    if label:
        text(ctx, name + "_label", label, min(height * 0.3, width / max(2, len(label)) * 1.2), (0, 0, top + 0.05),
             ctx.mat("label"), group, depth=0.06)
    return group


def traces(ctx, name, width, height, count, location=(0, 0, 0), parent=None, line=0.5):
    """Pistas decorativas en ángulo recto sobre una placa horizontal. No representan un circuito real."""
    rng, items = ctx.rng, []
    for _ in range(int(count * ctx.level["density"])):
        x, y = rng.uniform(-width / 2, width / 2), rng.uniform(-height / 2, height / 2)
        for step in range(rng.randint(2, 4)):
            horizontal = step % 2 == 0
            span, limit = (rng.uniform(4, width * 0.18), width / 2) if horizontal else (rng.uniform(4, height * 0.18), height / 2)
            origin = x if horizontal else y
            end = max(-limit, min(limit, origin + rng.choice((-1, 1)) * span))
            length = abs(end - origin)
            if length < 1:
                continue
            middle = (origin + end) / 2
            items.append(((middle, y, 0), (length + line, line, 0.06)) if horizontal else ((x, middle, 0), (line, length + line, 0.06)))
            x, y = (end, y) if horizontal else (x, end)
    if not items:
        return None
    obj = boxes(ctx, name, items, ctx.mat("pcb_trace"), parent)
    obj.location = v(location)
    return obj


def capacitors(ctx, name, positions, radius=2.5, height=6.0, parent=None):
    """Condensadores electrolíticos; comparten malla."""
    made = []
    for index, position in enumerate(positions, 1):
        made.append(instance(ctx, made[0], f"{name}_{index}", position, parent) if made else
                    cylinder(ctx, f"{name}_1", radius, height, position, ctx.mat("nickel"), parent, bevel=0.5,
                             segments=max(16, ctx.level["circle"] // 2)))
    return made


def descendants(obj) -> list:
    return [obj, *obj.children_recursive]


def world_bounds(objects, depsgraph=None) -> tuple[Vector, Vector] | None:
    """Caja envolvente en coordenadas globales de las mallas dadas."""
    low, high = Vector((math.inf,) * 3), Vector((-math.inf,) * 3)
    found = False
    for obj in objects:
        if obj.type not in {"MESH", "CURVE", "FONT"} or obj.hide_render:
            continue
        item = obj.evaluated_get(depsgraph) if depsgraph else obj
        for corner in item.bound_box:
            point = item.matrix_world @ Vector(corner)
            low, high, found = Vector(map(min, low, point)), Vector(map(max, high, point)), True
    return (low, high) if found else None
