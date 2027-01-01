"""Revisa el ritmo visual y sonoro del storyboard antes de renderizar.

Nace de las correcciones del video «¿Qué hay dentro de una PC?»: comprueba que algo pase en el
primer segundo, que no haya esperas largas, que la cámara no se repita y que los rótulos no
repitan la narración. Son avisos de diseño: la decisión final es editorial.

  py qa/retention_check.py <proyecto>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.findings import finding
from common.paths import read_json
from common.project import Project
from common.timeline import active_file, plain

FIRST_ACTION, LONGEST_WAIT = 1.0, 3.0
CONTINUOUS = {"spin", "fan_spin", "turntable", "airflow", "trails", "swing"}


def stimuli(scenes: dict) -> list[float]:
    """Instantes con algo nuevo: cortes, eventos que empiezan, movimientos de cámara con momento propio y rótulos."""
    fps, found = scenes["fps"], []
    for scene in scenes["scenes"]:
        start, length = scene["start_frame"], scene["blender_range"][1] - 1
        found.append(start / fps)
        found += [(start + a.get("from", 0) * length) / fps for a in scene.get("animations", [])]
        found += [(start + m.get("from", 0) * length) / fps for m in scene["camera"]["moves"] if m["type"] != "static"]
        found += [t["start_frame"] / fps for t in scene.get("on_screen", []) if "start_frame" in t]
    return sorted(set(found))


def check(scenes: dict, timeline: dict) -> list[dict]:
    fps, items, found = scenes["fps"], scenes["scenes"], []
    total = scenes["total_frames"] / fps
    first = items[0]
    early = [a for a in first.get("animations", []) if a["type"] not in CONTINUOUS and a.get("from", 0) * (first["blender_range"][1] - 1) / fps < FIRST_ACTION]
    if not early:
        found.append(finding("WARNING", "Nada cambia en el primer segundo", scene=first["id"], check="retention", solution="Empieza con una acción física: abrir, separar, encender"))
    moments = [*stimuli(scenes), total]
    for a, b in zip(moments, moments[1:]):
        if b - a > LONGEST_WAIT:
            found.append(finding("WARNING", "Demasiado tiempo sin un cambio visual", check="retention", evidence=f"{a:.1f}-{b:.1f} s", solution="Añade un evento que explique algo o corta antes"))
    main = lambda s: next((m["type"] for m in s["camera"]["moves"] if m["type"] != "static"), None)
    for a, b, c in zip(items, items[1:], items[2:]):
        if main(a) and main(a) == main(b) == main(c):
            found.append(finding("INFO", f"Tres planos seguidos con el mismo movimiento de cámara ({main(a)})", scene=b["id"], check="retention", solution="Alterna el movimiento principal"))
    spoken = {b["id"]: " ".join(plain(w) for w in b["narration"].split()) for b in timeline["beats"]}
    for scene in items:
        for label in scene.get("on_screen", []):
            text = " ".join(plain(w) for w in label.get("detail", label["text"]).split())
            if len(text.split()) > 3 and any(text in spoken[b] for b in scene["beats"]):
                found.append(finding("INFO", "Un rótulo repite la narración palabra por palabra", scene=scene["id"], check="retention", evidence=label.get("detail", label["text"]), solution="El rótulo nombra o resume; el subtítulo dice"))
    sounds = scenes.get("sound_events", [])
    for a, b, c in zip(sounds, sounds[1:], sounds[2:]):
        if a["name"] == b["name"] == c["name"]:
            found.append(finding("INFO", f"El efecto {a['name']} suena tres veces seguidas", scene=b["scene"], check="retention", solution="Usa variantes de la biblioteca"))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    args = parser.parse_args()
    project = Project.open(args.project, args.root)
    scenes, timeline = (read_json(active_file(project.path, n)) for n in ("scenes.json", "timeline.json"))
    found = check(scenes, timeline)
    for item in found:
        print(f"  {item['severity']:<8}{item.get('scene') or '—'}: {item['problem']} {item.get('evidence') or ''}")
    moments = [*stimuli(scenes), scenes["total_frames"] / scenes["fps"]]
    print(f"{len(moments) - 1} cambios visuales; espera más larga {max(b - a for a, b in zip(moments, moments[1:])):.2f} s; {len(found)} avisos")
    return 0


if __name__ == "__main__":
    main_guard(main)
