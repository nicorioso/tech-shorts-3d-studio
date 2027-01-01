"""Puntúa ideas (0-100) y genera ideas.md ordenado. La puntuación es una heurística editorial."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.paths import StudioError, read_json, write_json, write_versioned
from common.validation import require_valid

WEIGHTS = {"hook": 20, "curiosity": 15, "practical_value": 15, "visual_3d": 15, "clarity": 10,
           "interaction": 10, "differentiation": 10, "feasibility": 5}
LABELS = {"hook": "Potencia del gancho", "curiosity": "Curiosidad y tensión", "practical_value": "Valor práctico",
          "visual_3d": "Potencial visual 3D", "clarity": "Claridad", "interaction": "Potencial de interacción",
          "differentiation": "Diferenciación", "feasibility": "Viabilidad"}


def score(idea: dict) -> float:
    """Suma comprobando que ningún criterio supere su máximo."""
    for key, limit in WEIGHTS.items():
        if idea["scores"][key]["points"] > limit:
            raise StudioError(f"{idea['id']}: {key} supera el máximo de {limit}")
    return round(sum(idea["scores"][k]["points"] for k in WEIGHTS), 1)


def render(data: dict) -> str:
    lines = [f"# Ideas — {data.get('topic', '')}", "",
             "> Puntuación editorial heurística. No predice viralidad ni rendimiento.", "",
             "| # | Idea | Pilar | Puntos | Complejidad | Riesgo |", "|---|---|---|---|---|---|"]
    for number, idea in enumerate(data["ideas"], 1):
        lines.append(f"| {number} | {idea['title']} | {idea['pillar']} | {idea['total']} | "
                     f"{idea['complexity']} | {idea['misinformation_risk']} |")
    for number, idea in enumerate(data["ideas"], 1):
        lines += ["", f"## {number}. {idea['title']} — {idea['total']}/100", "",
                  f"- **Pregunta central:** {idea['central_question']}", f"- **Público:** {idea['audience']}",
                  f"- **Promesa:** {idea['promise']}", f"- **Gancho:** {idea['hook']}",
                  f"- **Giro:** {idea['twist']}", f"- **Recompensa:** {idea['payoff']}",
                  f"- **Concepto 3D:** {idea['visual_concept']}",
                  f"- **Recursos:** {', '.join(idea['resources']) or 'ninguno'}",
                  f"- **Vigencia:** {idea['shelf_life']}", "", "| Criterio | Puntos | Motivo |", "|---|---|---|"]
        lines += [f"| {LABELS[k]} | {idea['scores'][k]['points']}/{w} | {idea['scores'][k]['reason']} |"
                  for k, w in WEIGHTS.items()]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ideas", type=Path, help="ideas.json (ver schemas/ideas.schema.json)")
    parser.add_argument("--output", type=Path, help="Por defecto, ideas.md junto al JSON")
    args = parser.parse_args()
    data = read_json(args.ideas)
    for idea in data.get("ideas", []):
        idea.pop("total", None)
    require_valid(data, "ideas", str(args.ideas))
    for idea in data["ideas"]:
        idea["total"] = score(idea)
    data["ideas"].sort(key=lambda idea: -idea["total"])
    output = args.output or args.ideas.with_suffix(".md")
    write_versioned(output, render(data))
    write_json(output.with_name("ideas-ranked.json"), data)
    for idea in data["ideas"]:
        print(f"{idea['total']:>5}  {idea['title']}")
    print(f"Escrito: {output}")
    return 0


if __name__ == "__main__":
    main_guard(main)
