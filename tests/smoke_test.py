"""Prueba de humo de extremo a extremo con recursos sintéticos y baja resolución. Tarda alrededor de un minuto.

  py tests/smoke_test.py [--keep CARPETA]

Cada paso termina en OK, FALLO u OMITIDO (con el motivo). Salida 1 si algo falla.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

from support import FIXTURES, script

from blender_run import create_model
from common.config import load_profile
from common.ffmpeg import probe
from common.paths import StudioError, find_blender, find_tool, read_json, setup_console, sha256_file, write_json
from common.project import Project
from media.extract_frames import extract

SLUG = "humo"


def main() -> int:
    setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep", type=Path, help="Conserva los archivos en esta carpeta nueva")
    args = parser.parse_args()
    if args.keep and args.keep.exists():
        parser.error(f"{args.keep} ya existe")
    root = args.keep or Path(tempfile.mkdtemp(prefix="ts humo ñ "))
    root.mkdir(parents=True, exist_ok=True)
    data, results = {}, []
    blender = None if find_blender() else "Blender no está instalado"
    media = None if find_tool("ffmpeg") and find_tool("ffprobe") else "FFmpeg no está instalado"

    def step(name, action, *missing):
        reason = next((m for m in missing if m), None) or ("falló un paso previo" if any(r[1] == "FALLO" for r in results) else None)
        begin = time.monotonic()
        if reason:
            state, detail = "OMITIDO", reason
        else:
            try:
                state, detail = "OK", str(action() or "")
            except (StudioError, AssertionError, OSError, KeyError, ValueError) as exc:
                state, detail = "FALLO", str(exc)[-600:]
        results.append((name, state, detail, round(time.monotonic() - begin, 1)))
        print(f"{len(results):>2}. [{state}] {name} ({results[-1][3]} s) {detail}", flush=True)

    def create():
        config = {"style": "technical-explainer", "video": {"duration_seconds": 3}, "voice": {"engine": "none"}}
        data["project"] = Project.create("Prueba de humo", slug=SLUG, root=str(root), config=config)
        base = read_json(FIXTURES / "mini_script.json")
        beats = [{**b, "scene": "e1", "narration": t} for b, t in zip(base["beats"], ("¿Qué es esto?", "Memoria RAM.", "Listo."))]
        write_json(data["project"].path / "scripts/script.json", {**base, "beats": beats})
        scene = {"id": "e1", "objective": "RAM girando", "start_frame": 0, "end_frame": 1, "assets": [{"id": "ram", "generator": "ram", "params": {"chips": 4}}],
                 "camera": {"elevation": 12, "moves": []}, "animations": [{"type": "spin", "target": "ram", "params": {"degrees": 40}}], "acceptance": ["La RAM se ve completa"]}
        write_json(data["project"].path / "storyboard/scenes_draft.json", {"schema_version": 1, "fps": 30, "style": "technical-explainer", "scenes": [scene]})
        for name in ("build_script", "build_storyboard"):
            script(f"editorial/{name}.py", SLUG, "--root", root)
        return data["project"].slug

    def model():
        data["model"] = create_model("ram", root / "modelos", name="ram-humo", params={"chips": 4}, preview=False)
        return f"{data['model']['info']['triangles']} triángulos"

    def scenes():
        script("produce.py", SLUG, "--root", root, "--stages", "voice,scenes")
        data["blend"] = next((data["project"].path / "blender").glob("*.blend"))
        return data["blend"].name

    def scene_facts():
        """Comprueba dentro de Blender lo que se pidió: cámara vertical, luces y giro."""
        probe_file, output = root / "comprobar.py", root / "escena.json"
        probe_file.write_text("import bpy,json,sys\ns=bpy.context.scene\nr=next(o for o in s.objects if o.get('ts_generator')=='ram')\ns.frame_set(1);a=r.matrix_world.to_euler().z\ns.frame_set(s.frame_end);b=r.matrix_world.to_euler().z\n"
                              "json.dump({'size':[s.render.resolution_x,s.render.resolution_y],'camera':bool(s.camera),'lights':sum(o.type=='LIGHT' for o in s.objects),'turn':b-a,'frames':s.frame_end},open(sys.argv[-1],'w'))\n", encoding="utf-8")
        from common.logging_utils import run
        run([find_blender(), "--background", "--factory-startup", "--disable-autoexec", data["blend"], "--python-exit-code", "1", "--python", probe_file, "--", output], timeout=120)
        data["facts"] = json.loads(output.read_text())
        return ""

    def camera():
        facts = data["facts"]
        assert facts["camera"] and facts["size"][0] * 16 == facts["size"][1] * 9, facts
        return "×".join(map(str, facts["size"]))

    def lights():
        assert data["facts"]["lights"] >= 2, data["facts"]
        return f"{data['facts']['lights']} luces"

    def rotation():
        assert abs(data["facts"]["turn"] - 0.698) < 0.01, data["facts"]
        return "40° medidos en la escena"

    def inspected():
        before = sha256_file(data["model"]["folder"] / "ram-humo.blend")
        script("blender_run.py", "inspect", data["model"]["folder"] / "ram-humo.blend", "--output", root / "informe")
        assert sha256_file(data["model"]["folder"] / "ram-humo.blend") == before, "la inspección modificó el archivo"
        return read_json(root / "informe/model-report.json")["status"]

    def saved():
        size = data["blend"].stat().st_size
        assert size > 10000
        return f"{size // 1024} KB"

    def exported():
        path = data["model"]["folder"] / "ram-humo.glb"
        assert path.read_bytes()[:4] == b"glTF"
        return f"{path.stat().st_size // 1024} KB"

    def reimported():
        check = data["model"]["roundtrip"]
        assert check["ok"], check["differences"]
        return "dimensiones y piezas conformes"

    def rendered():
        script("produce.py", SLUG, "--root", root, "--stages", "render")
        entry = read_json(data["project"].path / "renders/draft/index.json")["e1"]
        assert len(list((data["project"].path / entry["folder"]).glob("frame_*.png"))) == entry["frames"]
        return f"{entry['frames']} fotogramas a {load_profile('draft')['width']} px"

    def captions():
        script("produce.py", SLUG, "--root", root, "--stages", "audio,subtitles")
        folder = data["project"].path / "subtitles"
        assert "-->" in (folder / "captions.srt").read_text(encoding="utf-8") and "Dialogue:" in (folder / "captions.ass").read_text(encoding="utf-8")
        return "SRT y ASS"

    def assembled():
        script("produce.py", SLUG, "--root", root, "--stages", "edit")
        data["video"] = next((data["project"].path / "previews").glob("*.mp4"))
        return data["video"].name

    def probed():
        info, line = probe(data["video"], count_frames=True), read_json(data["project"].path / "editing/timeline.json")
        assert (info["video"]["codec"], info["video"]["pixel_format"], info["video"]["frames"]) == ("h264", "yuv420p", line["total_frames"]), info
        return f"{info['video']['width']}×{info['video']['height']}, {info['duration']:.2f} s, audio {info['audio']['codec'] if info['audio'] else 'ausente'}"

    def frames():
        return f"{len(extract(data['video'], [0, 30, 60], root / 'fotogramas'))} fotogramas"

    def report():
        script("qa/generate_report.py", SLUG, "--root", root)
        result = read_json(data["project"].path / "reports/qa-report.json")
        assert result["status"] == "PENDIENTE_DE_REVISION_VISUAL", result["counts"]
        resumed = script("project_manager.py", "resume", SLUG, "--root", root).stdout
        assert "cambió" not in resumed, resumed
        return f"{result['status']} {result['counts']}"

    step("Crear proyecto temporal", create)
    step("Generar RAM procedural", model, blender)
    step("Construir la escena", scenes, blender)
    step("Abrir la escena guardada", scene_facts, blender)
    step("Cámara vertical", camera, blender)
    step("Iluminación", lights, blender)
    step("Rotación animada", rotation, blender)
    step("Inspeccionar el modelo", inspected, blender)
    step("Guardar .blend", saved, blender)
    step("Exportar GLB", exported, blender)
    step("Reimportar GLB", reimported, blender)
    step("Renderizar 3 s en baja resolución", rendered, blender)
    step("Subtítulos de prueba", captions, media)
    step("Montar MP4", assembled, blender, media)
    step("Comprobar con ffprobe", probed, blender, media)
    step("Extraer fotogramas", frames, blender, media)
    step("Informe de QA", report, blender, media)
    failed = sum(r[1] == "FALLO" for r in results)
    skipped = sum(r[1] == "OMITIDO" for r in results)
    print(f"\n{len(results) - failed - skipped} correctos, {failed} con fallo, {skipped} omitidos en {sum(r[3] for r in results):.0f} s")
    if args.keep:
        print(f"Archivos en {root}")
    else:
        shutil.rmtree(root, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
