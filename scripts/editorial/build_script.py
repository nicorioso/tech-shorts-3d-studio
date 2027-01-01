"""Convierte scripts/script.json en script.md, narration.txt, hooks.md y timeline.json.

También evalúa el guion con reglas editoriales y señala posibles puntos de abandono.
Con --budget solo calcula las palabras disponibles.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_config, load_thresholds
from common.paths import read_json, write_json, write_text, write_versioned
from common.project import Project
from common.timecode import short_time
from common.timeline import build_timeline, count_words, word_budget
from common.validation import require_valid

HOOKS = {"curiosity": "Curiosidad", "verifiable_fact": "Dato verificable", "debate": "Pregunta o postura debatible"}
SECTIONS = {"hook": "Gancho", "problem": "Problema", "development": "Desarrollo", "reveal": "Revelación",
            "payoff": "Recompensa", "close": "Cierre", "cta": "CTA"}
FILLER = (r"\bhola\b", r"\bbienvenid", r"\ben este video\b", r"\bhoy (te )?(voy|vamos) a\b", r"\bsin más preámbulos\b",
          r"\bno vas a creer\b", r"\bte va a volar la cabeza\b", r"\bquédate hasta el final\b",
          r"\bdale like y suscríbete\b", r"\bcomo todos sabemos\b", r"\ben la actualidad\b")


def evaluate(script: dict, timeline: dict, target: float) -> tuple[list[str], list[str]]:
    """Devuelve (observaciones, posibles puntos de abandono)."""
    limits = load_thresholds()["script"]
    notes, drops = [], []
    beats = timeline["beats"]
    first = beats[0]
    if first.get("section") != "hook":
        notes.append("El primer beat no es el gancho.")
    speaking = next((b for b in beats if b["narration"].strip()), None)
    if speaking and speaking["start"] > limits["hook_max_start_seconds"]:
        notes.append("La narración empieza después de los primeros dos segundos.")
    hook_words = count_words(first["narration"])
    if hook_words > limits["hook_max_words"]:
        notes.append(f"Gancho de {hook_words} palabras; conviene {limits['hook_max_words']} o menos.")
    present = {b.get("section") for b in beats}
    for name in ("hook", "problem", "development", "reveal", "payoff", "close"):
        if name not in present:
            notes.append(f"Falta la sección: {SECTIONS[name]}.")
    missing = set(HOOKS) - {h["type"] for h in script["hooks"]}
    if missing:
        notes.append("Faltan variantes de gancho: " + ", ".join(HOOKS[m] for m in sorted(missing)) + ".")
    for hook in script["hooks"]:
        if hook["type"] == "verifiable_fact" and not hook.get("claims"):
            notes.append("El gancho con dato verificable no cita ninguna afirmación.")
    for beat in beats:
        text = beat["narration"]
        for pattern in FILLER:
            if re.search(pattern, text, re.I):
                notes.append(f"{beat['id']}: frase de relleno ({re.search(pattern, text, re.I).group(0)}).")
        for sentence in re.split(r"[.!?…]+", text):
            if count_words(sentence) > limits["max_sentence_words"]:
                notes.append(f"{beat['id']}: frase de {count_words(sentence)} palabras; divídela.")
        if beat["duration"] > limits["max_static_seconds"]:
            drops.append(f"{short_time(beat['start'])} ({beat['id']}): {beat['duration']:.1f} s sin cambio de beat.")
    for previous, beat in zip(beats, beats[1:]):
        shared = set(re.findall(r"\w{5,}", previous["narration"].lower())) & set(re.findall(r"\w{5,}", beat["narration"].lower()))
        own = set(re.findall(r"\w{5,}", beat["narration"].lower()))
        if own and len(shared) / len(own) > 0.5:
            drops.append(f"{short_time(beat['start'])} ({beat['id']}): repite ideas del beat anterior.")
    payoff = next((b for b in beats if b.get("section") in ("reveal", "payoff")), None)
    if payoff and payoff["start"] > 0.8 * timeline["duration"]:
        drops.append(f"{short_time(payoff['start'])}: la revelación llega en el último 20 %.")
    if abs(timeline["duration"] - target) > max(1.0, target * 0.05):
        notes.append(f"Duración {timeline['duration']:.1f} s frente a {target:.0f} s pedidos.")
    return notes, drops


def cell(value: str) -> str:
    return (value or "—").replace("|", "\\|").replace("\n", " ")


def render_script(script: dict, timeline: dict, config: dict, notes: list, drops: list) -> str:
    target = config["video"]["duration_seconds"]
    pauses = sum(b.get("pause_after", 0) for b in timeline["beats"]) + config["voice"]["tail_seconds"] \
        + config["voice"]["beat_gap_seconds"] * sum(bool(b["narration"]) for b in timeline["beats"])
    words = sum(count_words(b["narration"]) for b in timeline["beats"])
    status = {"estimated": "ESTIMADOS", "aligned_estimate": "ALINEACIÓN ESTIMADA", "measured": "MEDIDOS"}[timeline["timing_status"]]
    lines = [f"# {script['title']}", "", f"- Duración: {timeline['duration']:.2f} s ({timeline['total_frames']} fotogramas a {timeline['fps']} FPS)",
             f"- Tiempos: **{status}**",
             f"- Palabras: {words} de {word_budget(target, config['voice']['wpm'], pauses)} disponibles a {config['voice']['wpm']} ppm", "",
             "## Tabla de beats", "",
             "| ID | Inicio | Fin | Duración | Voz en off | Acción visual | Cámara | Animación 3D | Texto en pantalla | SFX | Música | Fuente |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for b in timeline["beats"]:
        sfx = ", ".join(s["name"] for s in b.get("sfx", []))
        lines.append("| " + " | ".join([b["id"], short_time(b["start"]), short_time(b["end"]), f"{b['duration']:.2f}",
                     cell(b["narration"]), cell(b.get("visual", "")), cell(b.get("camera", "")), cell(b.get("animation", "")),
                     cell(b.get("on_screen_text", "")), cell(sfx), cell(b.get("music", "")), cell(", ".join(b.get("claims", [])))]) + " |")
    lines += ["", "## Narración por secciones", ""]
    lines += [f"- **{SECTIONS[b['section']]}** ({b['id']}): {b['narration'] or '[sin voz]'}" for b in timeline["beats"] if b.get("section")]
    for key, title in (("direction", "Indicaciones de dirección"), ("edit_notes", "Indicaciones de edición")):
        rows = [f"- {b['id']}: {b[key]}" for b in timeline["beats"] if b.get(key)]
        if rows:
            lines += ["", f"## {title}", "", *rows]
    lines += ["", "## Evaluación editorial", "", *([f"- {n}" for n in notes + script.get("editorial_notes", [])] or ["Sin observaciones."]),
              "", "### Posibles puntos de abandono", "", *([f"- {d}" for d in drops] or ["Ninguno detectado por las reglas."]),
              "", "_Reglas heurísticas: no miden retención real._", ""]
    return "\n".join(lines)


def render_hooks(script: dict) -> str:
    lines = ["# Variantes de gancho", ""]
    for hook in script["hooks"]:
        mark = " ← elegido" if hook["text"] == script.get("selected_hook") else ""
        lines += [f"## {HOOKS[hook['type']]}{mark}", "", hook["text"], ""]
        if hook.get("reason"):
            lines += [f"_{hook['reason']}_", ""]
        if hook.get("claims"):
            lines += ["Fuente: " + ", ".join(hook["claims"]), ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", nargs="?")
    parser.add_argument("--root")
    parser.add_argument("--budget", type=float, metavar="SEGUNDOS", help="Solo muestra el presupuesto de palabras")
    args = parser.parse_args()
    if args.budget:
        voice = load_config()["voice"]
        for wpm in (voice["wpm_min"], voice["wpm"], voice["wpm_max"]):
            print(f"{wpm} ppm: {word_budget(args.budget, wpm, voice['tail_seconds'] + 1.5)} palabras")
        return 0
    if not args.project:
        parser.error("indica un proyecto o --budget")
    project = Project.open(args.project, args.root)
    folder, config = project.path / "scripts", project.config
    script = read_json(folder / "script.json")
    require_valid(script, "script", "script.json")
    timeline = build_timeline(script, config, project.slug)
    notes, drops = evaluate(script, timeline, config["video"]["duration_seconds"])
    write_versioned(folder / "script.md", render_script(script, timeline, config, notes, drops))
    write_versioned(folder / "hooks.md", render_hooks(script))
    write_text(folder / "narration.txt", "\n".join(b["narration"] for b in script["beats"] if b["narration"].strip()) + "\n")
    write_json(folder / "timeline.json", timeline)
    sources = project.path / "research" / "sources.json"
    project.set_stage("script", "COMPLETED", inputs=[folder / "script.json"],
                      outputs=[folder / n for n in ("script.md", "hooks.md", "narration.txt", "timeline.json")],
                      note="" if sources.is_file() else "Sin research/sources.json")
    print(f"{timeline['duration']:.2f} s, {len(timeline['beats'])} beats, tiempos {timeline['timing_status']}")
    for item in notes + drops:
        print(f"  ! {item}")
    return 0


if __name__ == "__main__":
    main_guard(main)
