"""Valida research/sources.json y genera research.md y fact-check.md.

Cruza las afirmaciones con el guion: avisa de cifras sin fuente y bloquea el uso
de afirmaciones pendientes o rechazadas. No consulta la web ni juzga si una fuente
dice la verdad: eso es trabajo de la investigación.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.paths import read_json, write_json, write_versioned
from common.project import Project
from common.validation import require_valid

KINDS = {"confirmed_fact": "Hecho confirmado", "independent_test": "Prueba independiente",
         "manufacturer_claim": "Declaración del fabricante", "rumor": "Rumor", "leak": "Filtración",
         "estimate": "Estimación", "opinion": "Opinión"}
CONFIDENCE = {"high": "alta", "medium": "media", "low": "baja"}
BENCHMARK_FIELDS = ("resolution", "application", "settings", "cpu", "driver", "upscaling",
                    "frame_generation", "power", "methodology")


def check(sources: dict, script: dict | None) -> list[tuple[str, str, str]]:
    """Devuelve (severidad, referencia, problema)."""
    issues, claims = [], {}
    for claim in sources["claims"]:
        name = claim["id"]
        if name in claims:
            issues.append(("ERROR", name, "identificador de afirmación repetido"))
        claims[name] = claim
        if claim["status"] == "verified" and not claim["sources"]:
            issues.append(("ERROR", name, "marcada como verificada sin ninguna fuente"))
        if claim["kind"] in ("rumor", "leak") and claim["confidence"] == "high":
            issues.append(("WARNING", name, "un rumor o filtración no debería tener confianza alta"))
        if claim["kind"] == "confirmed_fact" and len({s["url"] for s in claim["sources"]}) == 1 \
                and claim["sources"][0].get("tier") in ("tech_media", "secondary"):
            issues.append(("WARNING", name, "hecho apoyado en una sola fuente no primaria"))
        if "benchmark" in claim:
            missing = [f for f in BENCHMARK_FIELDS if not claim["benchmark"].get(f)]
            if missing:
                issues.append(("WARNING", name, "benchmark sin: " + ", ".join(missing) + " (usa 'no publicado' si aplica)"))
    for beat in (script or {}).get("beats", []):
        used = beat.get("claims", [])
        for name in used:
            if name not in claims:
                issues.append(("ERROR", beat["id"], f"cita la afirmación inexistente {name}"))
            elif claims[name]["status"] != "verified":
                issues.append(("ERROR", beat["id"], f"usa {name}, que está {claims[name]['status']}"))
            elif claims[name]["kind"] in ("rumor", "leak", "estimate", "manufacturer_claim") and not re.search(
                    r"según|rumor|filtra|estima|asegura|afirma|dice|promete|podría|supuest", beat["narration"], re.I):
                issues.append(("WARNING", beat["id"], f"{name} es '{KINDS[claims[name]['kind']]}' y la narración no lo aclara"))
        text = f"{beat['narration']} {beat.get('on_screen_text', '')}"
        if re.search(r"\d", text) and not used:
            issues.append(("WARNING", beat["id"], "contiene cifras sin afirmación asociada"))
    return issues


def render_research(data: dict) -> str:
    lines = [f"# Investigación — {data['topic']}", ""]
    if data.get("is_template"):
        lines += ["> **PLANTILLA.** No contiene investigación real.", ""]
    if data.get("web_access") is False:
        lines += ["> Elaborado **sin acceso web**: nada de lo actual está verificado.", ""]
    if data.get("notes"):
        lines += [data["notes"], ""]
    for claim in data["claims"]:
        lines += [f"## {claim['id']} — {claim['claim']}", "",
                  f"- **Tipo:** {KINDS[claim['kind']]} · **Confianza:** {CONFIDENCE[claim['confidence']]} · **Estado:** {claim['status']}"]
        for key, label in (("context", "Contexto"), ("limitations", "Limitaciones")):
            if claim.get(key):
                lines.append(f"- **{label}:** {claim[key]}")
        if claim.get("benchmark"):
            lines.append("- **Prueba:** " + "; ".join(f"{k}: {v}" for k, v in claim["benchmark"].items()))
        for source in claim["sources"]:
            lines.append(f"- [{source['title']}]({source['url']}) — {source.get('publisher', 's/e')}, "
                         f"publicado: {source.get('published') or 'sin fecha'}, consultado: {source['accessed']}")
        lines.append("")
    return "\n".join(lines)


def render_check(data: dict, script: dict | None, issues: list) -> str:
    usage: dict[str, list[str]] = {}
    for beat in (script or {}).get("beats", []):
        for name in beat.get("claims", []):
            usage.setdefault(name, []).append(f"{beat['id']} ({beat['scene']})")
    lines = [f"# Verificación de datos — {data['topic']}", "",
             "| ID | Afirmación | Tipo | Confianza | Estado | Fuentes | Uso en el video |", "|---|---|---|---|---|---|---|"]
    for c in data["claims"]:
        lines.append(f"| {c['id']} | {c['claim']} | {KINDS[c['kind']]} | {CONFIDENCE[c['confidence']]} | {c['status']} | "
                     f"{len(c['sources'])} | {', '.join(usage.get(c['id'], [])) or '—'} |")
    lines += ["", "## Problemas", ""]
    lines += [f"- **{severity}** · {ref}: {text}" for severity, ref, text in issues] or ["Ninguno."]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    args = parser.parse_args()
    project = Project.open(args.project, args.root)
    folder = project.path / "research"
    data = read_json(folder / "sources.json")
    require_valid(data, "sources", "sources.json")
    script_path = project.path / "scripts" / "script.json"
    script = read_json(script_path) if script_path.is_file() else None
    if script:
        for claim in data["claims"]:
            claim["beats"] = [b["id"] for b in script["beats"] if claim["id"] in b.get("claims", [])]
        write_json(folder / "sources.json", data)
    issues = check(data, script)
    write_versioned(folder / "research.md", render_research(data))
    write_versioned(folder / "fact-check.md", render_check(data, script, issues))
    errors = [i for i in issues if i[0] == "ERROR"]
    template = data.get("is_template", False)
    state = "NEEDS_REVIEW" if errors or template else "COMPLETED"
    note = "Plantilla sin investigar" if template else f"{len(errors)} errores" if errors else ""
    project.set_stage("research", state, note=note,
                      outputs=[folder / "sources.json", folder / "research.md", folder / "fact-check.md"])
    for severity, ref, text in issues:
        print(f"{severity:<8}{ref}: {text}")
    print(f"{len(data['claims'])} afirmaciones, {len(errors)} errores. Estado: {state}")
    return 1 if errors else 0


if __name__ == "__main__":
    main_guard(main)
