"""Convierte storyboard/scenes_draft.json en scenes.json, storyboard.md, shot-list.md y asset-list.json.

El borrador usa el formato de scenes.json sin tiempos: los calcula desde la línea de tiempo.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_style
from common.generator_info import generator_names, part_exists
from common.paths import StudioError, read_json, write_json, write_versioned
from common.project import Project
from common.timecode import short_time
from common.timeline import load_timeline, retime_scenes

NEEDS_TARGET = {"spin", "turntable", "explode", "assemble", "fan_spin", "highlight", "reveal", "move", "label"}


def check_scenes(scenes: dict) -> list[str]:
    """Referencias rotas dentro del storyboard."""
    problems, known = [], set(generator_names())
    for scene in scenes["scenes"]:
        name, ids = scene["id"], {a["id"] for a in scene["assets"]}
        if scene.get("style"):
            load_style(scene["style"])
        for asset in scene["assets"]:
            kinds = [k for k in ("generator", "file", "catalog_id") if asset.get(k)]
            if len(kinds) != 1:
                problems.append(f"{name}/{asset['id']}: indica exactamente uno de generator, file o catalog_id")
            if asset.get("generator") and asset["generator"] not in known:
                problems.append(f"{name}/{asset['id']}: generador desconocido {asset['generator']} ({', '.join(sorted(known))})")
        targets = [(m.get("target"), m["type"]) for m in scene["camera"]["moves"]]
        for anim in scene.get("animations", []):
            if anim["type"] in NEEDS_TARGET and not (anim.get("target") or anim.get("targets")):
                problems.append(f"{name}: la animación {anim['type']} necesita 'target'")
            targets += [(t, anim["type"]) for t in [anim.get("target"), *anim.get("targets", [])]]
        models = {a["id"]: a.get("generator") for a in scene["assets"]}
        for target, kind in targets:
            asset, _, pattern = (target or "").partition("/")
            if pattern and models.get(asset) in known and not part_exists(models[asset], pattern):
                problems.append(f"{name}: {kind} apunta a '{target}', pero {models[asset]} no tiene esa pieza (mira blender_run.py generators {models[asset]})")
            if target and target.split("/")[0] not in ids:
                problems.append(f"{name}: {kind} apunta a '{target}', que no es un recurso de la escena")
        for item in scene["camera"]["moves"] + scene.get("animations", []):
            if not 0 <= item.get("from", 0) < item.get("to", 1) <= 1:
                problems.append(f"{name}: {item['type']} usa un intervalo inválido (fracciones de 0 a 1)")
    return problems


def advise(scenes: dict) -> list[str]:
    """Avisos que no impiden producir."""
    first = scenes["scenes"][0]
    hidden = {t.split("/")[0] for a in first.get("animations", []) if a["type"] == "reveal" and a.get("from", 0) < 0.05 for t in [a.get("target"), *a.get("targets", [])] if t}
    if hidden >= {a["id"] for a in first["assets"]}:
        return [f"{first['id']}: el primer fotograma queda vacío porque todo entra con 'reveal'; deja algo visible desde el inicio"]
    return []


def asset_source(asset: dict) -> str:
    return asset.get("generator") and f"procedural:{asset['generator']}" or asset.get("file") or f"catálogo:{asset.get('catalog_id')}"


def render_storyboard(scenes: dict) -> str:
    fps = scenes["fps"]
    lines = [f"# Storyboard — {scenes.get('project', '')}", "", f"Estilo: {scenes['style']} · {scenes['total_frames']} fotogramas a {fps} FPS", ""]
    for s in scenes["scenes"]:
        camera = s["camera"]
        moves = ", ".join(m["type"] + (f"→{m['target']}" if m.get("target") else "") for m in camera["moves"]) or "fija"
        lines += [f"## {s['id']} — {s['objective']}", "",
                  f"- **Tiempo:** {short_time(s['start_frame'] / fps)}–{short_time(s['end_frame'] / fps)} · línea [{s['start_frame']}, {s['end_frame']}) · Blender {s['blender_range'][0]}–{s['blender_range'][1]} (cola: {s['handle_frames']})",
                  f"- **Beats:** {', '.join(s['beats'])}",
                  "- **Recursos:** " + (", ".join(f"{a['id']} ({asset_source(a)}) en {a.get('position_mm', [0, 0, 0])} mm" for a in s["assets"]) or "ninguno"),
                  f"- **Cámara:** {camera.get('lens', 'focal del estilo')} · {moves}",
                  f"- **Iluminación:** {s.get('lighting') or 'según el estilo'}", f"- **Materiales:** {s.get('materials') or 'según el estilo'}",
                  "- **Animación:** " + (", ".join(a["type"] + (f"→{a['target']}" if a.get("target") else "") for a in s.get("animations", [])) or "solo cámara"),
                  f"- **Transición:** {s.get('transition_out', {}).get('type', 'cut')}",
                  f"- **Texto:** {' / '.join(s.get('on_screen_text', [])) or '—'}", f"- **SFX:** {', '.join(s.get('sfx', [])) or '—'}",
                  f"- **Dependencias:** {', '.join(s.get('dependencies', [])) or '—'}"]
        if s.get("conceptual"):
            lines.append("- **Visualización conceptual:** no es una simulación física.")
        lines += ["- **Criterios de aceptación:**", *[f"  - [ ] {c}" for c in s["acceptance"]], ""]
    return "\n".join(lines)


def render_shots(scenes: dict) -> str:
    lines = ["# Lista de planos", "", "| Escena | Duración | Focal | Movimiento | Sujeto | Transición |", "|---|---|---|---|---|---|"]
    for s in scenes["scenes"]:
        camera = s["camera"]
        lines.append(f"| {s['id']} | {(s['end_frame'] - s['start_frame']) / scenes['fps']:.2f} s | {camera.get('lens', 'estilo')} | "
                     f"{' + '.join(m['type'] for m in camera['moves']) or 'fija'} | {camera.get('target') or ', '.join(a['id'] for a in s['assets']) or '—'} | "
                     f"{s.get('transition_out', {}).get('type', 'cut')} |")
    return "\n".join(lines) + "\n"


def asset_list(scenes: dict) -> dict:
    found: dict[str, dict] = {}
    for scene in scenes["scenes"]:
        for asset in scene["assets"]:
            key = f"{asset_source(asset)}|{sorted(asset.get('params', {}).items())}"
            entry = found.setdefault(key, {"source": asset_source(asset), "params": asset.get("params", {}), "used_in": []})
            entry["used_in"].append(f"{scene['id']}/{asset['id']}")
    return {"schema_version": 1, "assets": list(found.values())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    args = parser.parse_args()
    project = Project.open(args.project, args.root)
    folder = project.path / "storyboard"
    draft = read_json(folder / "scenes_draft.json")
    draft.setdefault("style", project.config["style"])
    draft["project"] = project.slug
    load_style(draft["style"])
    timeline_path = project.path / "scripts" / "timeline.json"
    scenes = retime_scenes(draft, load_timeline(timeline_path))
    problems = check_scenes(scenes)
    if problems:
        raise StudioError("Storyboard con problemas:\n  - " + "\n  - ".join(problems))
    write_json(folder / "scenes.json", scenes)
    write_versioned(folder / "storyboard.md", render_storyboard(scenes))
    write_versioned(folder / "shot-list.md", render_shots(scenes))
    write_json(folder / "asset-list.json", asset_list(scenes))
    project.set_stage("storyboard", "COMPLETED", inputs=[folder / "scenes_draft.json", timeline_path],
                      outputs=[folder / n for n in ("scenes.json", "storyboard.md", "shot-list.md", "asset-list.json")])
    print(f"{len(scenes['scenes'])} escenas, {scenes['total_frames']} fotogramas")
    for warning in advise(scenes):
        print(f"  ! {warning}")
    return 0


if __name__ == "__main__":
    main_guard(main)
