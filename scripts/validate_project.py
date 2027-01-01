"""Valida la coherencia de un proyecto (o de la propia skill con --skill). Solo lee."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

from common.cli import main_guard
from common.config import load_config, load_profile, load_safe_zone, load_style
from common.paths import CONFIG_DIR, SCHEMAS_DIR, SKILL_DIR, StudioError, read_json
from common.project import Project
from common.timeline import check_timeline
from common.validation import load_schema, validate

FILES = {"research/sources.json": "sources", "scripts/script.json": "script", "scripts/timeline.json": "timeline", "editing/timeline.json": "timeline", "storyboard/scenes.json": "scenes", "editing/scenes.json": "scenes",
         "publishing/publishing.json": "publishing", "reports/visual-review.json": "qa-findings"}


def check_project(project: Project) -> list[str]:
    """Esquemas, tiempos, referencias del manifiesto y archivos ausentes."""
    problems = []
    for name, schema in FILES.items():
        path = project.path / name
        if path.is_file():
            try:
                data = read_json(path)
            except StudioError as exc:
                problems.append(str(exc))
                continue
            problems += [f"{name}: {e}" for e in validate(data, load_schema(schema))]
            if schema == "timeline" and not problems:
                problems += [f"{name}: {i['beat']} {i['problem']}" for i in check_timeline(data) if i["severity"] == "ERROR"]
    for stage, entry in project.manifest["stages"].items():
        for ref in entry.get("outputs", []):
            if entry["state"] == "COMPLETED" and not (project.path / ref["path"]).is_file():
                problems.append(f"{stage}: falta la salida {ref['path']}")
    return problems


def frontmatter(text: str) -> dict[str, str]:
    """Campos de primer nivel del YAML inicial de SKILL.md."""
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not match:
        raise StudioError("SKILL.md no empieza con frontmatter")
    fields, current = {}, None
    for line in match[1].splitlines():
        found = re.match(r"^([a-z_-]+):\s*(.*)$", line)
        if found:
            current = found[1]
            fields[current] = "" if found[2] in (">-", ">", "|", "|-") else found[2].strip("\"'")
        elif current and line.startswith(" "):
            fields[current] = f"{fields[current]} {line.strip()}".strip()
    return fields


def check_skill() -> list[str]:
    """Estructura, enlaces, configuración, esquemas y sintaxis de la skill."""
    problems = []
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    fields = frontmatter(text)
    name = fields.get("name", "")
    if name != SKILL_DIR.name or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
        problems.append(f"name '{name}' inválido o distinto de la carpeta")
    if not 1 <= len(fields.get("description", "")) <= 1024:
        problems.append(f"description de {len(fields.get('description', ''))} caracteres (1–1024)")
    if len(text.splitlines()) > 500:
        problems.append("SKILL.md supera 500 líneas")
    for page in [SKILL_DIR / "SKILL.md", SKILL_DIR / "README.md", *(SKILL_DIR / "references").glob("*.md")]:
        body = page.read_text(encoding="utf-8")
        for link in re.findall(r"\]\((?!https?://|#)([^)#\s]+)", body):
            if not (page.parent / link).exists():
                problems.append(f"{page.name}: enlace roto {link}")
        for script in set(re.findall(r"(?<!voice/)scripts/([\w/]+\.py)", body)):
            if not (SKILL_DIR / "scripts" / script).is_file():
                problems.append(f"{page.name}: menciona scripts/{script}, que no existe")
    for path in [*SCHEMAS_DIR.glob("*.json"), *CONFIG_DIR.rglob("*.json"), *(SKILL_DIR / "examples").rglob("*.json"), *(SKILL_DIR / "templates").glob("*.json"), *(SKILL_DIR / "tests").rglob("*.json"), *(SKILL_DIR / "voice").rglob("*.json")]:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            problems.append(f"{path.relative_to(SKILL_DIR)}: JSON inválido ({exc})")
    load_config()
    for style in (CONFIG_DIR / "styles").glob("*.json"):
        load_style(style.stem)
    for profile in read_json(CONFIG_DIR / "render-profiles.json")["profiles"]:
        load_profile(profile)
    for zone in read_json(CONFIG_DIR / "safe-zones.json")["zones"]:
        load_safe_zone(zone)
    for path in [*(SKILL_DIR / "scripts").rglob("*.py"), *(SKILL_DIR / "voice").rglob("*.py")]:
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source, str(path))):
            where = f"{path.relative_to(SKILL_DIR)}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                problems.append(f"{where}: except sin tipo")
            if isinstance(node, ast.keyword) and node.arg == "shell" and getattr(node.value, "value", False) is True:
                problems.append(f"{where}: shell=True")
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                problems.append(f"{where}: {node.name} está vacía")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?")
    parser.add_argument("--root")
    parser.add_argument("--skill", action="store_true", help="Valida la instalación de la skill")
    args = parser.parse_args()
    if not args.project and not args.skill:
        parser.error("indica un proyecto o --skill")
    problems = (check_skill() if args.skill else []) + (check_project(Project.open(args.project, args.root)) if args.project else [])
    print("\n".join(f"  ✘ {p}" for p in problems) or "Sin problemas.")
    return 1 if problems else 0


if __name__ == "__main__":
    main_guard(main)
