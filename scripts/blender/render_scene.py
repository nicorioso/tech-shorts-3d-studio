"""Construye, guarda y renderiza una escena. Lo lanza produce.py con un archivo de trabajo.

Trabajo (JSON): scene, style, profile, fps, seed, engine, files, blend, frames_dir, report,
frames (lista a renderizar; null = pendientes) y build_only.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compat import script_args, setup_output  # noqa: E402

import bpy  # noqa: E402

from common.frames import frame_name, pending_frames, runs  # noqa: E402
from common.paths import read_json, write_json  # noqa: E402
from scene_builder import build_scene  # noqa: E402


def preflight(scene, profile: dict, frames: int) -> list[str]:
    """Comprobaciones previas al render."""
    problems = []
    if scene.camera is None:
        problems.append("no hay cámara activa")
    if (scene.frame_start, scene.frame_end) != (1, frames):
        problems.append(f"rango {scene.frame_start}-{scene.frame_end}, se esperaba 1-{frames}")
    if (scene.render.resolution_x, scene.render.resolution_y) != (profile["width"], profile["height"]):
        problems.append("la resolución no coincide con el perfil")
    for image in bpy.data.images:
        if image.source == "FILE" and not image.packed_file and not Path(bpy.path.abspath(image.filepath)).is_file():
            problems.append(f"textura ausente: {image.filepath}")
    return problems


def main() -> None:
    setup_output()
    parser = argparse.ArgumentParser(prog="render_scene.py", description=__doc__)
    parser.add_argument("--job", type=Path, required=True)
    job = read_json(script_args(parser).job)
    started = time.monotonic()
    report = build_scene(job["scene"], job["style"], job["profile"], job["fps"], seed=job.get("seed", 0),
                         engine=job.get("engine", "auto"), files=job.get("files"))
    report["build_seconds"] = round(time.monotonic() - started, 2)
    scene = bpy.context.scene
    problems = preflight(scene, job["profile"], report["frames"])
    if problems:
        raise RuntimeError("Comprobación previa fallida: " + "; ".join(problems))
    if job.get("blend"):
        target = Path(job["blend"])
        target.parent.mkdir(parents=True, exist_ok=True)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True)
    times = []
    if not job.get("build_only"):
        folder = Path(job["frames_dir"])
        folder.mkdir(parents=True, exist_ok=True)
        size = (job["profile"]["width"], job["profile"]["height"])
        todo = job.get("frames") or pending_frames(folder, report["frames"], size)
        scene.render.use_persistent_data = True
        for first, last in runs(todo):
            # El render por rangos reutiliza la preparación del motor entre fotogramas
            scene.frame_start, scene.frame_end = first, last
            scene.render.filepath = str(folder / "frame_")
            begin = time.monotonic()
            bpy.ops.render.render(animation=True)
            times.append([first, last, round(time.monotonic() - begin, 3)])
        missing = [f for f in todo if not (folder / frame_name(f)).is_file()]
        if missing:
            raise RuntimeError(f"Blender no escribió los fotogramas {missing[:10]}")
        report["rendered"] = len(todo)
    report["timings"] = times
    write_json(job["report"], report)
    print("TS_OK")


main()
