"""QA determinista de línea de tiempo, escenas y subtítulos."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_thresholds
from common.findings import finding, save
from common.paths import read_json
from common.project import Project
from common.timecode import short_time
from common.timeline import active_file, check_timeline, load_timeline, scene_spans


def contrast(first: str, second: str) -> float:
    """Razón de contraste WCAG entre dos colores #RRGGBB."""
    def luminance(value):
        channels = [int(value.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    a, b = sorted((luminance(first), luminance(second)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def check_scenes(scenes: dict, timeline: dict) -> list[dict]:
    spans, found = scene_spans(timeline), []
    groups: dict[str, list[dict]] = {}
    for scene in scenes["scenes"]:
        groups.setdefault(scene.get("part_of", scene["id"]), []).append(scene)
    for name, shots in groups.items():
        for before, after in zip(shots, shots[1:]):
            if before["end_frame"] != after["start_frame"]:
                found.append(finding("ERROR", "Hay un hueco o solape entre planos de la misma escena", scene=after["id"], check="scenes", evidence=f"{before['end_frame']} y {after['start_frame']}"))
    for scene in scenes["scenes"]:
        name = scene.get("part_of", scene["id"])
        span = spans.get(name)
        if span and len(groups[name]) > 1:
            # Los planos de una escena se reparten su intervalo: solo cuentan los extremos
            shots = groups[name]
            span = {"start_frame": span["start_frame"] if scene is shots[0] else scene["start_frame"], "end_frame": span["end_frame"] if scene is shots[-1] else scene["end_frame"]}
        if span is None:
            found.append(finding("ERROR", "Escena sin beats en la línea de tiempo", scene=scene["id"], check="scenes"))
        elif (scene["start_frame"], scene["end_frame"]) != (span["start_frame"], span["end_frame"]):
            found.append(finding("ERROR", "La escena no coincide con sus beats", scene=scene["id"], check="scenes", evidence=f"escena [{scene['start_frame']}, {scene['end_frame']}) y beats [{span['start_frame']}, {span['end_frame']})", solution="Ejecuta produce.py con la etapa voice para recalcular"))
        elif scene["blender_range"] != [1, scene["end_frame"] - scene["start_frame"] + scene["handle_frames"]]:
            found.append(finding("ERROR", "El rango de Blender no corresponde a la duración más la cola", scene=scene["id"], check="scenes", evidence=str(scene["blender_range"])))
    if scenes["total_frames"] != timeline["total_frames"]:
        found.append(finding("ERROR", "El total de fotogramas de las escenas difiere de la línea de tiempo", check="scenes"))
    return found


def check_captions(captions: dict, config: dict) -> list[dict]:
    limits, found, previous = load_thresholds()["captions"], [], None
    for item in captions["captions"]:
        label = {"timecode": short_time(item["start"]), "check": "captions", "evidence": item["text"].replace("\n", " / ")}
        length = item["end"] - item["start"]
        if item["start"] < 0 or item["end"] > captions["duration"] + 0.02:
            found.append(finding("ERROR", "Subtítulo fuera de la duración del video", **label))
        if length <= 0:
            found.append(finding("ERROR", "Subtítulo con duración nula o negativa", **label))
            continue
        if previous and item["start"] < previous["end"] - 0.001:
            found.append(finding("ERROR", "Subtítulos solapados", **label))
        if length < limits["min_seconds"]:
            found.append(finding("WARNING", f"Permanece solo {length:.2f} s", solution="Une el bloque con el contiguo o añade pausa", **label))
        speed = len(item["text"].replace("\n", " ")) / length
        if speed > limits["max_cps"]:
            found.append(finding("WARNING", f"Velocidad de lectura de {speed:.0f} caracteres por segundo", solution="Acorta la frase o reduce el ritmo", **label))
        if item["lines"] > config["subtitles"]["max_lines"]:
            found.append(finding("WARNING", f"{item['lines']} líneas visibles", **label))
        previous = item
    for name in ("text", "highlight"):
        ratio = contrast(captions["colors"][name], captions["colors"]["outline"])
        if ratio < limits["min_contrast"]:
            found.append(finding("WARNING", f"Contraste bajo entre {name} y contorno: {ratio:.1f}:1", check="captions"))
    if captions["timing_status"] != "measured":
        found.append(finding("WARNING", "Tiempos de subtítulos estimados, no medidos sobre el audio", check="captions", solution="Genera o graba la narración y repite las etapas voice y subtitles"))
    return found


def validate(project: Project) -> list[dict]:
    """Ejecuta todas las comprobaciones y guarda reports/qa-timeline.json."""
    timeline = load_timeline(active_file(project.path, "timeline.json"))
    found = [finding(i["severity"], i["problem"], scene=i["beat"], check="timeline") for i in check_timeline(timeline)]
    try:
        found += check_scenes(read_json(active_file(project.path, "scenes.json")), timeline)
    except Exception as exc:  # se informa como hallazgo: el resto del QA debe continuar
        found.append(finding("ERROR", f"No se pudieron comprobar las escenas: {exc}", check="scenes"))
    captions = project.path / "subtitles" / "captions.json"
    if captions.is_file():
        found += check_captions(read_json(captions), project.config)
    else:
        found.append(finding("NOT_CHECKED", "No hay subtítulos generados", check="captions"))
    save(project.path / "reports" / "qa-timeline.json", "timeline", found, metrics={"frames": timeline["total_frames"], "timing_status": timeline["timing_status"]})
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("--root")
    args = parser.parse_args()
    found = validate(Project.open(args.project, args.root))
    for item in found:
        print(f"{item['severity']:<12}{item['timecode'] or item['scene']}: {item['problem']} {item['evidence']}")
    return 1 if any(f["severity"] in ("ERROR", "BLOCKER") for f in found) else 0


if __name__ == "__main__":
    main_guard(main)
