"""Inspección, generadores, GLB, animaciones, cámaras e importación. Requiere Blender."""
import json
import struct
import unittest
import zlib
from concurrent.futures import ThreadPoolExecutor

from support import SCRIPTS, TempCase, needs_blender, script

from blender_run import create_model, inspect
from common.config import load_profile, load_style
from common.generator_info import generator_info, generator_names, part_exists
from common.blender_runner import run_blender
from common.paths import StudioError, read_json, sha256_file, write_json

CUBE = """mtllib cubo.mtl
v -1 -1 -1\nv 1 -1 -1\nv 1 1 -1\nv -1 1 -1\nv -1 -1 1\nv 1 -1 1\nv 1 1 1\nv -1 1 1
usemtl base
f 1 4 3 2\nf 5 6 7 8\nf 1 2 6 5\nf 2 3 7 6\nf 3 4 8 7\nf 4 1 5 8
"""


def glb_with_missing_texture(path):
    """glTF con una textura externa inexistente."""
    data = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    (path.parent / "tri.bin").write_bytes(data)
    write_json(path, {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "triangulo"}],
                      "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}], "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
                      "textures": [{"source": 0}], "images": [{"uri": "no_existe.png"}], "buffers": [{"uri": "tri.bin", "byteLength": 36}], "bufferViews": [{"buffer": 0, "byteLength": 36}],
                      "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]}]})
    return path


@needs_blender
class Inspection(TempCase):
    def test_valid_model_is_not_modified(self):
        (self.folder / "cubo.mtl").write_text("newmtl base\nKd 0.5 0.5 0.5\n", encoding="utf-8")
        model = self.folder / "cubo.obj"
        model.write_text(CUBE, encoding="utf-8")
        before = sha256_file(model)
        report = inspect(model, self.folder / "ok")
        self.assertIn(report["status"], ("APROBADO", "APROBADO_CON_ADVERTENCIAS"))
        self.assertEqual(sha256_file(model), before)
        self.assertTrue((self.folder / "ok" / "model-report.md").is_file())

    def test_corrupt_model_is_not_verifiable(self):
        model = self.folder / "roto.glb"
        model.write_bytes(b"glTF" + b"\0" * 40)
        self.assertEqual(inspect(model, self.folder / "roto")["status"], "NO_VERIFICABLE")

    def test_missing_file_and_format(self):
        with self.assertRaisesRegex(StudioError, "No existe"):
            inspect(self.folder / "nada.glb", self.folder / "x")
        other = self.folder / "nota.txt"
        other.write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(StudioError, "no admitido"):
            inspect(other, self.folder / "x")

    def test_missing_texture_is_reported(self):
        report = inspect(glb_with_missing_texture(self.folder / "textura.gltf"), self.folder / "textura")
        text = json.dumps(report, ensure_ascii=False).lower()
        self.assertTrue("textura" in text and report["status"] in ("CORREGIR", "NO_VERIFICABLE"), report["status"])


@needs_blender
class Generators(TempCase):
    def test_model_round_trip_and_overwrite_protection(self):
        result = create_model("ram", self.folder, name="modulo", params={"chips": 4, "length": 74}, preview=True)
        self.assertTrue(result["roundtrip"]["ok"], result["roundtrip"]["differences"])
        self.assertEqual(result["status"], "APROBADO")
        self.assertAlmostEqual(result["info"]["dimensions_mm"][0], 74, delta=1)
        for suffix in (".blend", ".glb"):
            self.assertTrue((result["folder"] / f"modulo{suffix}").is_file())
        with self.assertRaisesRegex(StudioError, "Ya existe"):
            create_model("ram", self.folder, name="modulo")

    def test_bar_chart_round_trip(self):
        values = [{"label": "A", "value": 8}, {"label": "B", "value": 16}]
        result = create_model("bar_chart", self.folder, name="barras", params={"values": values}, preview=False)
        self.assertTrue(result["roundtrip"]["ok"], result["roundtrip"]["differences"])


@needs_blender
class Scenes(TempCase):
    """Cada animación y cada cámara se construyen y renderizan un fotograma."""

    def build(self, name, assets, camera, animations, files=None):
        profile = {**load_profile("draft"), "width": 90, "height": 160, "samples": 2}
        scene = {"id": name, "objective": "x", "assets": assets, "camera": camera, "animations": animations, "blender_range": [1, 30], "notes": "allow_overlap"}
        folder = self.folder / name
        job = write_json(folder / "job.json", {"scene": scene, "style": load_style("low-poly-studio"), "profile": profile, "fps": 30, "seed": 0, "engine": "auto", "files": files or {}, "frames": [15], "frames_dir": str(folder / "f"), "report": str(folder / "r.json"), "blend": str(folder / "s.blend")})
        run_blender("render_scene.py", ["--job", job], timeout=180, expect=folder / "r.json")
        self.assertTrue((folder / "f" / "frame_0015.png").is_file())
        return read_json(folder / "r.json")

    def test_every_animation_and_camera_move(self):
        ram = {"id": "a", "generator": "ram", "params": {"chips": 2, "contacts": 20}}
        cpu = {"id": "b", "generator": "cpu", "params": {"contacts": 8}, "position_mm": [0, 0, 80]}
        fan = {"id": "a", "generator": "fan"}
        bars = {"id": "a", "generator": "bar_chart", "params": {"values": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]}}
        still = {"moves": []}
        one = lambda kind, target="a", **params: {"type": kind, "target": target, "params": params}
        two = lambda kind, **params: {"type": kind, "targets": ["a", "b"], "params": params}
        jobs = {
            "giros": ([ram], {"moves": [{"type": "orbit"}, {"type": "dolly_in"}]}, [one("spin", "a/chips", degrees=10), one("highlight", "a/chips")]),
            "mesa": ([ram], {"moves": [{"type": "pan"}, {"type": "tilt"}]}, [one("turntable")]),
            "explota": ([ram], {"moves": [{"type": "detail", "target": "a/chips", "from": 0.5}]}, [one("explode")]),
            "arma": ([ram], {"moves": [{"type": "truck"}, {"type": "dolly_out"}]}, [one("assemble"), one("label", text="RAM")]),
            "aspas": ([fan], still, [one("fan_spin", spin_up=0.3), one("airflow", seconds=0.5, count=4)]),
            "datos": ([ram, cpu], {"moves": [{"type": "transition", "target": "b"}]}, [two("data_flow", count=4, seconds=0.5)]),
            "compara": ([ram, {**cpu, "position_mm": [0, 0, 0]}], still, [two("side_by_side")]),
            "separa": ([ram, cpu], {"moves": [{"type": "follow", "target": "b"}]}, [two("separate"), one("move", "b", offset_mm=[5, 0, 0])]),
            "barras": ([bars], {"moves": [{"type": "static"}]}, [one("bar_chart")]),
            "aparece": ([ram], still, [one("reveal")]),
            "datos_ram": ([ram], {"moves": [{"type": "roll", "degrees": 8}]}, [one("fill_slots", "a/chips", name="d", slots=[[-10, 0, 8], [10, 0, 8]], kinds=["cube"]), one("clear_slots", "a", name="d"), one("power")]),
            "calor": ([ram], {"moves": [{"type": "rack_focus", "target": "a/chips"}]}, [one("heat"), one("wipe", "a/chips"), one("swing", degrees=5), {"type": "light_level", "params": {"from": 1, "to": 0.4}}, {"type": "spot", "target": "a", "params": {}}]),
            "energia": ([ram, {"id": "c", "generator": "cable", "position_mm": [0, 0, 60]}], still, [one("draw_path", "c", along="c"), one("trails", "c", along="c", count=2), one("hide", "a/chips")]),
        }
        kinds = {a["type"] for _, _, anims in jobs.values() for a in anims}
        self.assertEqual(len(kinds), 25, "falta cubrir alguna animación")
        with ThreadPoolExecutor(4) as pool:
            reports = list(pool.map(lambda item: self.build(item[0], *item[1]), jobs.items()))
        for report in reports:
            self.assertFalse([w for w in report["warnings"] if "fuera de cuadro" in w or "sin geometría" in w], report["scene"])

    def test_framing_leaves_room_for_titles_labels_and_edges(self):
        stack = [{"id": "a", "generator": "ram", "params": {"chips": 2, "contacts": 20}}, {"id": "b", "generator": "cpu", "params": {"contacts": 8}, "position_mm": [0, 0, 90], "rotation_deg": [90, 0, 0]}]
        label = {"type": "label", "target": "b", "params": {"text": "CPU", "size_mm": 14, "offset_mm": [0, 0, 40]}}
        samples = self.build("encuadre", stack, {"moves": [{"type": "dolly_in", "factor": 0.7}]}, [label])["framing"]
        self.assertLessEqual(max(s["y"][1] for s in samples), 0.78)
        self.assertGreaterEqual(min(s["y"][0] for s in samples), 0.31)
        wide = self.build("ancho", stack[:1], {"moves": [{"type": "dolly_in", "factor": 0.7}]}, [])["framing"]
        self.assertTrue(all(s["x"][0] >= 0 and s["x"][1] <= 1 for s in wide), wide)

    def test_imports_blend_glb_and_obj_at_the_same_scale(self):
        made = create_model("cpu", self.folder, name="chip", params={"contacts": 8}, preview=False)
        cube = self.folder / "cubo.obj"
        cube.write_text("\n".join(f"v {x * .02} {y * .02} {z * .02}" for x, y, z in ((-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))) + "\nf 1 4 3 2\nf 5 6 7 8\nf 1 2 6 5\nf 2 3 7 6\nf 3 4 8 7\nf 4 1 5 8\n", encoding="utf-8")
        files = {"blend": made["folder"] / "chip.blend", "glb": made["folder"] / "chip.glb", "obj": cube}
        with ThreadPoolExecutor(3) as pool:
            distance = dict(zip(files, pool.map(lambda kind: self.build(f"importa_{kind}", [{"id": "m", "file": "x"}], {"azimuth": 0, "elevation": 45, "moves": []}, [], {"m": str(files[kind])})["distance_range"][0], files)))
        self.assertAlmostEqual(distance["blend"], distance["glb"], delta=distance["blend"] * 0.03)
        self.assertTrue(0.6 < distance["obj"] / distance["blend"] < 1.8, distance)


class Catalogue(unittest.TestCase):
    def test_ten_hardware_generators_with_limits(self):
        names = set(generator_names())
        self.assertTrue({"gpu", "cpu", "ram", "motherboard", "cooler", "fan", "case", "ssd", "psu", "setup"} <= names)
        for name in names:
            info = generator_info(name)
            self.assertTrue(set(info["LIMITS"]) <= set(info["DEFAULTS"]), name)

    def test_part_names_are_checked_without_blender(self):
        self.assertTrue(part_exists("gpu", "fan_*"))
        self.assertFalse(part_exists("gpu", "die"))

    def test_unknown_parameter_is_rejected_before_launching(self):
        script("blender_run.py", "model", "gpu", "--set", "alas=3", code=1)


if __name__ == "__main__":
    unittest.main()
