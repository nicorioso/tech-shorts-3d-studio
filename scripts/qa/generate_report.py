"""Reúne el QA automático y el visual en reports/qa-report.json y qa-report.md.

El QA visual lo escribe Claude en reports/visual-review.json tras mirar las hojas de
contacto. Si falta o corresponde a otro video, el informe lo marca como NOT_CHECKED.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_profile, load_safe_zone, load_style
from common.findings import ORDER, finding, save
from common.logging_utils import now_iso
from common.paths import StudioError, read_json, sha256_file, write_json, write_versioned
from common.project import Project
from common.timeline import active_file, load_timeline
from common.validation import require_valid
from qa import contact_sheet, inspect_audio, inspect_video, retention_check, validate_timeline


def planned_fades(scenes: dict) -> list[tuple[float, float]]:
    """Intervalos con negro intencional: transiciones y cierre fade_black."""
    fps, spans, items = scenes["fps"], [], scenes["scenes"]
    for index, scene in enumerate(items):
        transition = scene.get("transition_out", {"type": "cut"})
        if transition["type"] == "fade_black" or (index == len(items) - 1 and transition["type"] != "cut"):
            end, length = scene["end_frame"] / fps, transition.get("seconds", 0.4)
            spans.append((end - length, end + length))
    return spans


def text_overlaps(project: Project, scenes: dict, index: dict) -> list[dict]:
    """Avisa si el sujeto invade la franja del título o de los subtítulos. Usa la caja envolvente."""
    config, found = project.config, []
    zone, style = load_safe_zone(config["safe_zone"]), load_style(config["style"])
    title_end = (zone["top"] + 20 + 2.2 * style["titles"]["size"]) / 1920
    captions_start = 1 - (zone["bottom"] + 20 + 2.3 * style["subtitles"]["size"]) / 1920
    for scene in scenes["scenes"]:
        # En un plano de detalle es intencional que el modelo salga del cuadro
        if scene["camera"].get("target") or any(m["type"] in ("detail", "transition", "follow") for m in scene["camera"]["moves"]):
            continue
        samples = index.get(scene["id"], {}).get("framing", [])
        cut = max((max(-s["x"][0], s["x"][1] - 1) for s in samples), default=0)
        if cut > 0.01 and not any(m["type"] in ("truck", "pan") for m in scene["camera"]["moves"]):
            found.append(finding("WARNING", "El sujeto se corta en los bordes laterales", scene=scene["id"], check="framing", evidence=f"{cut:.0%} de la anchura", solution="Reduce el acercamiento o el margen"))
        for share, name in ((max((title_end - (1 - s["y"][1]) for s in samples), default=0), "del título"), (max(((1 - s["y"][0]) - captions_start for s in samples), default=0), "de los subtítulos")):
            if share > 0.02 and (name != "del título" or (any(scene.get("on_screen_text", [])) or scene.get("on_screen"))):
                found.append(finding("WARNING", f"El sujeto invade la franja {name}", scene=scene["id"], check="framing", evidence=f"{share:.0%} de la altura", solution="Reduce margin, aleja la cámara o acerca los modelos entre sí"))
    return found


def automatic(project: Project, video: Path, profile: dict) -> list[dict]:
    """Ejecuta las comprobaciones sobre el video exportado."""
    timeline, scenes = (read_json(active_file(project.path, n)) for n in ("timeline.json", "scenes.json"))
    load_timeline(active_file(project.path, "timeline.json"))
    digest, reports = sha256_file(video), project.path / "reports"
    has_mix = (project.path / "audio" / "mix.json").is_file()
    info, video_found = inspect_video.inspect(video, size=(profile["width"], profile["height"]), fps=timeline["fps"], frames=timeline["total_frames"], needs_audio=has_mix, fades=planned_fades(scenes), log_dir=project.log_dir)
    save(reports / "qa-video.json", "video", video_found, metrics=info, target_sha256=digest)
    quiet = [(b["start_frame"] / timeline["fps"], b["end_frame"] / timeline["fps"]) for b in timeline["beats"] if b.get("silent")]
    metrics, audio_found = inspect_audio.inspect(video, project.config["audio"], quiet=quiet, log_dir=project.log_dir) if info else ({}, [])
    save(reports / "qa-audio.json", "audio", audio_found, metrics=metrics, target_sha256=digest)
    found = video_found + audio_found + validate_timeline.validate(project)
    index = project.path / "renders" / profile["name"] / "index.json"
    rendered = read_json(index) if index.is_file() else {}
    found += text_overlaps(project, scenes, rendered) + retention_check.check(scenes, timeline)
    for name, entry in rendered.items():
        for warning in entry.get("warnings", []):
            found.append(finding("WARNING", warning, scene=name, check="framing", solution="Ajusta cámara o posiciones en scenes_draft.json"))
    if info:
        contact_sheet.build(video, reports / "contact", scenes=scenes, columns=project.config["qa"]["contact_sheet_columns"], log_dir=project.log_dir)
    return found


def visual(project: Project, digest: str) -> list[dict]:
    path = project.path / "reports" / "visual-review.json"
    if not path.is_file():
        return [finding("NOT_CHECKED", "Revisión visual pendiente", check="visual", solution="Mirar reports/contact/*.png y escribir reports/visual-review.json")]
    data = read_json(path)
    require_valid(data, "qa-findings", "visual-review.json")
    if data.get("target_sha256") != digest:
        return [finding("NOT_CHECKED", "La revisión visual corresponde a otra versión del video", check="visual", solution="Repetirla sobre el video actual")]
    if not data.get("reviewed") or not data.get("frames_reviewed"):
        return [finding("NOT_CHECKED", "La revisión visual no declara los fotogramas mirados", check="visual")]
    return data["findings"]


def render(result: dict) -> str:
    lines = [f"# Informe de calidad — {result['project']}", "", f"**Resultado: {result['status']}** · {result['video']} · perfil {result['profile']} · ciclo {result['cycle']}", "",
             " · ".join(f"{s}: {result['counts'].get(s, 0)}" for s in ORDER), "", "| Severidad | Tiempo | Escena | Problema | Evidencia | Solución | Estado |", "|---|---|---|---|---|---|---|"]
    for f in result["findings"]:
        lines.append("| " + " | ".join((f.get(k) or "—").replace("|", "/").replace("\n", " ") for k in ("severity", "timecode", "scene", "problem", "evidence", "solution", "status")) + " |")
    if not result["findings"]:
        lines.append("| — | — | — | Sin hallazgos | — | — | — |")
    lines += ["", f"- Revisión visual: {'realizada sobre fotogramas' if result['visual_reviewed'] else 'NO realizada'}", "- Audio: medido con FFmpeg; **no se escuchó**.", "- Movimiento: se evalúa por fotogramas sueltos, no por reproducción continua.", ""]
    return "\n".join(lines)


def generate(project: Project, video: Path, profile_name: str, *, new_cycle: bool = False) -> dict:
    """Informe completo. Cada ciclo de corrección cuenta para el máximo configurado."""
    profile, limit = load_profile(profile_name), project.config["qa"]["max_auto_cycles"]
    if new_cycle:
        if project.manifest["qa_cycles"] >= limit:
            project.set_stage("qa", "BLOCKED", note=f"Se agotaron {limit} ciclos de corrección: requiere intervención humana")
            raise StudioError(f"Se alcanzó el máximo de {limit} ciclos automáticos de corrección. Pide una decisión al usuario.")
        project.manifest["qa_cycles"] += 1
    found = automatic(project, video, profile)
    visual_found = visual(project, sha256_file(video))
    found = sorted(found + visual_found, key=lambda f: ORDER.index(f["severity"]))
    active = [f for f in found if f["status"] == "open"]
    severities = {f["severity"] for f in active}
    reviewed = not any(f["check"] == "visual" and f["severity"] == "NOT_CHECKED" for f in visual_found)
    status = "RECHAZADO" if severities & {"BLOCKER", "ERROR"} else "PENDIENTE_DE_REVISION_VISUAL" if not reviewed else "APROBADO_CON_ADVERTENCIAS" if "WARNING" in severities else "APROBADO"
    result = {"schema_version": 1, "project": project.slug, "video": project.rel(video), "video_sha256": sha256_file(video), "profile": profile_name, "created_at": now_iso(), "cycle": project.manifest["qa_cycles"], "status": status,
              "visual_reviewed": reviewed, "counts": dict(Counter(f["severity"] for f in found)), "findings": found}
    reports = project.path / "reports"
    write_json(reports / "qa-report.json", result)
    write_versioned(reports / "qa-report.md", render(result))
    project.set_stage("qa", "COMPLETED" if status.startswith("APROBADO") else "NEEDS_REVIEW", inputs=[video], outputs=[reports / "qa-report.json", reports / "qa-report.md"], note="" if status == "APROBADO" else status)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    parser.add_argument("--video", type=Path, help="Por defecto, la última exportación registrada")
    parser.add_argument("--profile", default="draft")
    parser.add_argument("--new-cycle", action="store_true", help="Cuenta un ciclo de corrección automática")
    args = parser.parse_args()
    project = Project.open(args.project, args.root)
    video = args.video
    if not video:
        outputs = project.manifest["stages"]["edit"].get("outputs", [])
        if not outputs:
            raise StudioError("No hay ninguna exportación registrada; ejecuta la etapa edit")
        video = project.path / outputs[-1]["path"]
    result = generate(project, video.resolve(), args.profile, new_cycle=args.new_cycle)
    print(f"{result['status']} — {project.path / 'reports' / 'qa-report.md'}")
    for f in result["findings"]:
        print(f"  {f['severity']:<12}{f['timecode'] or f['scene']:<12}{f['problem']}")
    return 1 if result["status"] == "RECHAZADO" else 0


if __name__ == "__main__":
    main_guard(main)
