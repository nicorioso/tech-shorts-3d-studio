"""Ejecuta las etapas de producción (voice → qa) con caché, reanudación y autorizaciones.

  produce.py mi-video                         # todo en borrador
  produce.py mi-video --profile preview --stages scenes,render,edit
  produce.py mi-video --profile final --estimate   # mide unos fotogramas y calcula el coste
  produce.py mi-video --scene esc02           # solo esa escena

Un fotograma válido nunca se vuelve a renderizar: la carpeta lleva el hash de todo lo que lo afecta.
Los perfiles final y cinematic exigen: project_manager.py authorize <proyecto> render:<perfil> --detail "…"
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from asset_catalog import Catalog
from common.blender_runner import run_blender
from common.cli import AuthorizationRequired, main_guard
from common.config import load_profile, load_style
from common.ffmpeg import probe
from common.frames import pending_frames, png_size, frame_name
from common.logging_utils import run
from common.paths import SCRIPTS_DIR, StudioError, find_blender, read_json, require_tool, sha256_data, sha256_file, sha256_files, write_json
from common.project import Project
from common.timeline import active_file, build_timeline, retime_scenes
from media import assemble_video, export_video, generate_subtitles, mix_audio, synthesize_voice
from qa import generate_report

# Herramientas que no intervienen en la imagen: cambiarlas no invalida fotogramas
NOT_RENDERING = {"gpu_probe", "export_model", "create_tech_prop_template", "verify_model_blender"}
ORDER = ("voice", "scenes", "render", "audio", "subtitles", "edit", "qa")


def stage_voice(project: Project, args) -> None:
    """Narración y línea de tiempo activa en editing/."""
    script, draft = (read_json(project.path / p) for p in ("scripts/script.json", "storyboard/scenes_draft.json"))
    draft.setdefault("style", project.config["style"])
    draft["project"] = project.slug
    result = synthesize_voice.synthesize(project, args.voice_engine, args.voice, args.recording)
    timeline = build_timeline(script, project.config, project.slug, result)
    scenes = retime_scenes(draft, timeline)
    editing = project.path / "editing"
    outputs = [write_json(editing / "timeline.json", timeline), write_json(editing / "scenes.json", scenes)]
    if result:
        outputs += [project.path / "audio" / "voice.json", *(project.path / b["file"] for b in result["beats"].values())]
    note = {"measured": "", "aligned_estimate": "Alineación estimada de una toma única", "estimated": "Sin voz: tiempos estimados"}[timeline["timing_status"]]
    project.set_stage("voice", "COMPLETED", inputs=[project.path / "scripts/script.json", project.path / "storyboard/scenes_draft.json"], outputs=outputs, note=note)
    print(f"voice: {timeline['duration']:.2f} s, tiempos {timeline['timing_status']}" + (f", {result['engine']} a {result['words_per_minute']} ppm" if result else ""))
    target = project.config["video"]["duration_seconds"]
    if abs(timeline["duration"] - target) > max(1.5, target * 0.08):
        project.warn("voice", f"La duración real es {timeline['duration']:.1f} s y se pidieron {target:.0f} s: ajusta el guion o voice.rate")
        print(f"  ! Duración {timeline['duration']:.1f} s frente a {target:.0f} s pedidos")


def asset_files(project: Project, scene: dict, root: str | None) -> dict[str, str]:
    """Rutas de los modelos externos; los del catálogo se copian al proyecto."""
    files = {}
    for asset in scene["assets"]:
        if asset.get("catalog_id"):
            files[asset["id"]] = str(Catalog(root).use(asset["catalog_id"], project))
        elif asset.get("file"):
            path = Path(asset["file"])
            path = path if path.is_absolute() else project.path / path
            if not path.is_file():
                raise StudioError(f"{scene['id']}: no existe el modelo {path}")
            files[asset["id"]] = str(path)
    return files


def scene_job(project: Project, scene: dict, default_style: str, profile: dict, fps: int, args) -> dict:
    """Trabajo para Blender y clave de caché de sus fotogramas."""
    style = load_style(scene.get("style", default_style), scene.get("style_override"))
    files = asset_files(project, scene, args.root)
    # Solo cuenta lo que cambia la imagen: textos, criterios o beats no invalidan el render
    visible = {k: scene[k] for k in ("id", "assets", "camera", "animations", "lighting", "blender_range", "notes") if k in scene}
    look = {k: v for k, v in style.items() if k not in ("subtitles", "titles", "typography", "label")}
    settings = {k: v for k, v in profile.items() if k not in ("crf", "encoder_preset", "output", "requires_authorization", "name")}
    code = sha256_files([*(p for p in (SCRIPTS_DIR / "blender").glob("*.py") if p.stem not in NOT_RENDERING), *(SCRIPTS_DIR / "blender" / "generators").glob("*.py")])
    key = sha256_data([visible, look, settings, fps, args.seed, args.engine, code, {k: sha256_file(f) for k, f in files.items()}, str(find_blender())])[:12]
    folder = project.path / "renders" / profile["name"] / scene["id"] / key
    return {"scene": scene, "style": style, "profile": profile, "fps": fps, "seed": args.seed, "engine": args.engine, "files": files, "key": key, "frames_dir": str(folder), "report": str(folder / "scene.json"),
            "blend": str(project.path / "blender" / f"{scene['id']}_{profile['name']}.blend")}


def launch(project: Project, job: dict, timeout: float) -> dict:
    folder = Path(job["frames_dir"])
    folder.mkdir(parents=True, exist_ok=True)
    job_file = write_json(folder / "job.json", job)
    run_blender("render_scene.py", ["--job", job_file], timeout=timeout, log_dir=project.log_dir, expect=Path(job["report"]))
    return read_json(job["report"])


def load_jobs(project: Project, profile: dict, args) -> tuple[dict, list[dict]]:
    scenes = read_json(active_file(project.path, "scenes.json"))
    chosen = [s for s in scenes["scenes"] if not args.scene or s["id"] in args.scene.split(",")]
    if not chosen:
        raise StudioError(f"No existe la escena {args.scene}. Disponibles: {', '.join(s['id'] for s in scenes['scenes'])}")
    return scenes, [scene_job(project, s, scenes["style"], profile, scenes["fps"], args) for s in chosen]


def parallel(project: Project, jobs: list[dict], count: int, timeout: float, label: str) -> list[dict]:
    """Lanza Blender por escena. Un fallo no cancela las demás: se informa al final."""
    def work(job):
        started = time.monotonic()
        try:
            report = launch(project, job, timeout)
            print(f"  {job['scene']['id']}: {label}, {time.monotonic() - started:.1f} s", flush=True)
            return report
        except StudioError as exc:
            return {"error": str(exc), "scene": job["scene"]["id"]}
    with ThreadPoolExecutor(max_workers=max(1, count)) as pool:
        reports = list(pool.map(work, jobs))
    failed = [r for r in reports if "error" in r]
    if failed:
        raise StudioError("\n".join(f"{r['scene']}: {r['error']}" for r in failed))
    return reports


def stage_scenes(project: Project, args) -> None:
    """Construye y guarda los .blend editables y avisa de problemas de encuadre."""
    profile = load_profile(args.profile)
    _, jobs = load_jobs(project, profile, args)
    reports = parallel(project, [{**j, "build_only": True} for j in jobs], args.jobs, project.config["timeouts"]["blender_build"], "construida")
    for report in reports:
        for warning in report["warnings"]:
            print(f"  ! {report['scene']}: {warning}")
    project.manifest["tool_versions"]["blender"] = reports[0]["blender"]
    project.set_stage("models", "COMPLETED", note="Construidos dentro de cada escena")
    project.set_stage("scenes", "COMPLETED", inputs=[active_file(project.path, "scenes.json")], outputs=[Path(j["blend"]) for j in jobs])


def estimate(project: Project, args) -> dict:
    """Renderiza tres fotogramas por escena y extrapola tiempo y disco, con margen."""
    profile = load_profile(args.profile)
    _, jobs = load_jobs(project, profile, args)
    low = high = size = 0.0
    frames_total = 0
    for job in jobs:
        count, folder = job["scene"]["blender_range"][1], Path(job["frames_dir"])
        sample = sorted({1, (count + 1) // 2, count})
        todo = [f for f in sample if png_size(folder / frame_name(f)) != (profile["width"], profile["height"])] or sample[:1]
        report = launch(project, {**job, "frames": todo, "blend": None}, 1800)
        # El primer fotograma incluye compilar materiales; los siguientes dan el ritmo real
        times = [t[2] / (t[1] - t[0] + 1) for t in report["timings"]]
        steady = sorted(times[1:] or times)
        pending = len(pending_frames(folder, count, (profile["width"], profile["height"])))
        low += report["build_seconds"] + times[0] + pending * steady[0] * 0.8
        high += report["build_seconds"] + times[0] + pending * steady[-1] * 1.5
        size += count * sum((folder / frame_name(f)).stat().st_size for f in sample) / len(sample)
        frames_total += pending
    free = shutil.disk_usage(project.path).free
    result = {"profile": args.profile, "pending_frames": frames_total, "minutes_low": round(low / 60, 1), "minutes_high": round(high / 60, 1), "disk_mb": round(size / 1e6), "free_disk_mb": round(free / 1e6), "enough_disk": free > size * 1.5}
    write_json(project.path / "reports" / f"estimate-{args.profile}.json", result)
    print(f"Estimación {args.profile}: {frames_total} fotogramas pendientes, entre {result['minutes_low']} y {result['minutes_high']} min con un proceso; {result['disk_mb']} MB de {result['free_disk_mb']} MB libres.")
    print("Margen de incertidumbre: se extrapola de tres fotogramas por escena; los efectos, la carga del equipo y el detalle cambian el resultado.")
    return result


def stage_render(project: Project, args) -> None:
    profile = load_profile(args.profile)
    scope = f"render:{args.profile}"
    if profile["requires_authorization"] and not project.is_authorized(scope):
        project.set_stage("render", "BLOCKED", note=f"Falta autorización {scope}")
        raise AuthorizationRequired(f"el perfil '{args.profile}' es costoso. Ejecuta --estimate, muestra el coste al usuario y, si acepta, registra: project_manager.py authorize {project.slug} {scope} --detail \"…\"")
    project.set_stage("render", "RUNNING")
    _, jobs = load_jobs(project, profile, args)
    size = (profile["width"], profile["height"])
    todo = [j for j in jobs if pending_frames(Path(j["frames_dir"]), j["scene"]["blender_range"][1], size)]
    for job in jobs:
        if job not in todo:
            print(f"  {job['scene']['id']}: reutilizada")
    try:
        parallel(project, todo, args.jobs, project.config["timeouts"]["blender_render"], "renderizada")
    except StudioError as exc:
        project.set_stage("render", "FAILED", note=str(exc)[:500])
        raise
    index_file = project.path / "renders" / args.profile / "index.json"
    index = read_json(index_file) if index_file.is_file() else {}
    for job in jobs:
        report = read_json(job["report"])
        index[job["scene"]["id"]] = {"key": job["key"], "folder": project.rel(Path(job["frames_dir"])), "frames": job["scene"]["blender_range"][1], "engine": report["engine"], "warnings": report["warnings"], "framing": report["framing"]}
    write_json(index_file, index)
    blends = [Path(j["blend"]) for j in load_jobs(project, profile, argparse.Namespace(**{**vars(args), "scene": None}))[1]]
    if all(b.is_file() for b in blends):
        # El render guarda de nuevo los .blend: se registran para que 'resume' no los dé por modificados
        project.set_stage("scenes", "COMPLETED", inputs=[active_file(project.path, "scenes.json")], outputs=blends)
    project.set_stage("render", "COMPLETED", inputs=[active_file(project.path, "scenes.json")], outputs=[index_file], note=f"Perfil {args.profile}")


def stage_audio(project: Project, args) -> None:
    result = mix_audio.mix(project, args.music)
    if result is None:
        project.set_stage("audio", "SKIPPED", note="Sin voz, música ni efectos")
        print("audio: sin pistas")
        return
    project.set_stage("audio", "COMPLETED", inputs=[active_file(project.path, "timeline.json")], outputs=[project.path / "audio" / n for n in ("mix.wav", "mix.json")])
    if args.alt_music:
        mix_audio.mix(project, args.alt_music, "mix-alt")
    print(f"audio: {result['integrated_lufs']} LUFS, pico {result['true_peak_dbtp']} dBTP")


def stage_subtitles(project: Project, args) -> None:
    result = generate_subtitles.generate(project, args.captions)
    project.set_stage("subtitles", "COMPLETED", inputs=[active_file(project.path, "timeline.json")], outputs=[project.path / "subtitles" / f"captions.{s}" for s in ("srt", "ass", "json")], note="" if result["timing_status"] == "measured" else f"Tiempos {result['timing_status']}")
    print(f"subtitles: {len(result['captions'])} bloques, {result['timing_status']}")


def stage_edit(project: Project, args) -> None:
    profile, config = load_profile(args.profile), project.config
    scenes = read_json(active_file(project.path, "scenes.json"))
    index = project.path / "renders" / args.profile / "index.json"
    if not index.is_file():
        raise StudioError(f"No hay render '{args.profile}'; ejecuta la etapa render")
    silent = project.path / "editing" / f"video_{args.profile}.mp4"
    assemble_video.assemble(scenes, assemble_video.frame_folders(project, scenes, args.profile), silent, size=(profile["width"], profile["height"]), log_dir=project.log_dir)
    mix = project.path / "audio" / "mix.wav"
    ass = project.path / "subtitles" / "captions.ass"
    burn = config["subtitles"]["burn_in"] and not args.no_burn and ass.is_file()
    timeline = read_json(active_file(project.path, "timeline.json"))
    suffix = args.profile + ("" if timeline["timing_status"] == "measured" else "-provisional")
    target = project.path / profile["output"] / f"{project.slug}-{suffix}.mp4"
    use_mix = project.manifest["stages"]["audio"]["state"] == "COMPLETED" and mix.is_file()
    final = export_video.export(silent, target, audio=mix if use_mix else None, ass=ass if burn else None, encoder=config["encode"]["encoder"], crf=profile["crf"], preset=profile["encoder_preset"], audio_bitrate=config["audio"]["aac_bitrate"], sample_rate=config["audio"]["sample_rate"],
                                metadata={"title": project.manifest["topic"]}, log_dir=project.log_dir)
    if args.alt_music and (project.path / "audio" / "mix-alt.wav").is_file():
        other = target.with_name(f"{target.stem}-{Path(args.alt_music).stem}.mp4")
        other = export_video.export(silent, other, audio=project.path / "audio" / "mix-alt.wav", ass=ass if burn else None, encoder=config["encode"]["encoder"], crf=profile["crf"], preset=profile["encoder_preset"], audio_bitrate=config["audio"]["aac_bitrate"], sample_rate=config["audio"]["sample_rate"],
                                    metadata={"title": project.manifest["topic"]}, log_dir=project.log_dir)
        print(f"edit: {other} (música alternativa)")
    project.set_stage("edit", "COMPLETED", inputs=[index] + ([mix] if use_mix else []) + ([ass] if burn else []), outputs=[silent, final], note=f"Perfil {args.profile}")
    print(f"edit: {final} ({probe(final)['bytes'] / 1e6:.1f} MB)")


def stage_qa(project: Project, args) -> None:
    video = project.path / project.manifest["stages"]["edit"]["outputs"][-1]["path"]
    result = generate_report.generate(project, video, args.profile, new_cycle=args.new_cycle)
    print(f"qa: {result['status']} {result['counts']}")
    for f in result["findings"]:
        if f["severity"] in ("BLOCKER", "ERROR", "WARNING"):
            print(f"  {f['severity']:<8}{f['timecode'] or f['scene']}: {f['problem']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    parser.add_argument("--profile", help="draft, preview, final o cinematic")
    parser.add_argument("--stages", default=",".join(ORDER), help="Lista separada por comas")
    parser.add_argument("--scene", help="Limita scenes y render a estas escenas")
    parser.add_argument("--estimate", action="store_true", help="Solo mide y estima el render")
    parser.add_argument("--jobs", type=int, help="Procesos de Blender simultáneos")
    parser.add_argument("--engine", choices=("auto", "eevee", "cycles"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--voice-engine", default="auto", choices=("auto", "studio", "windows", "piper", "espeak-ng", "files", "none"))
    parser.add_argument("--voice")
    parser.add_argument("--recording", type=Path)
    parser.add_argument("--alt-music", help="Además, una segunda mezcla y un segundo MP4 con esta música (por ejemplo 'original')")
    parser.add_argument("--music", help="Archivo, 'library', 'original', 'ambient' o 'none'")
    parser.add_argument("--captions", choices=("full", "dynamic", "semantic"))
    parser.add_argument("--no-burn", action="store_true", help="No integrar los subtítulos")
    parser.add_argument("--new-cycle", action="store_true", help="Cuenta como ciclo de corrección de QA")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    project = Project.open(args.project, args.root)
    render = project.config["render"]
    args.profile, args.jobs, args.engine = args.profile or render["profile"], args.jobs or render["jobs"], args.engine or render["engine"]
    stages = args.stages.split(",")
    unknown = set(stages) - set(ORDER)
    if unknown:
        raise StudioError(f"Etapas desconocidas: {', '.join(sorted(unknown))}. Disponibles: {', '.join(ORDER)}")
    if args.dry_run:
        print(f"[dry-run] {project.slug}: {' → '.join(s for s in ORDER if s in stages)} con perfil {args.profile}")
        if "render" in stages and (project.path / "editing" / "scenes.json").is_file():
            profile = load_profile(args.profile)
            for job in load_jobs(project, profile, args)[1]:
                count = job["scene"]["blender_range"][1]
                print(f"  {job['scene']['id']}: {len(pending_frames(Path(job['frames_dir']), count, (profile['width'], profile['height'])))} de {count} fotogramas pendientes")
        return 0
    if not project.manifest["tool_versions"].get("ffmpeg"):
        project.manifest["tool_versions"].update(python=sys.version.split()[0], ffmpeg=run([require_tool("ffmpeg"), "-version"], timeout=30).stdout.split()[2])
        project.save()
    if args.estimate:
        estimate(project, args)
        return 0
    for name in ORDER:
        if name not in stages:
            continue
        try:
            globals()[f"stage_{name}"](project, args)
        except AuthorizationRequired:
            raise
        except StudioError as exc:
            if project.manifest["stages"][name]["state"] not in ("FAILED", "BLOCKED"):
                project.set_stage(name, "BLOCKED" if str(exc).startswith("BLOQUEADO") else "FAILED", note=str(exc)[:500])
            raise
    return 0


if __name__ == "__main__":
    main_guard(main)
