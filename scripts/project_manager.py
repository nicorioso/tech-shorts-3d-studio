"""Crea, consulta y reanuda proyectos de video.

Ejemplos:
  project_manager.py create "Cómo funciona la RAM" --duration 45 --style technical-explainer
  project_manager.py create --from ram-explainer     # copia un ejemplo listo para producir
  project_manager.py resume memoria-ram
  project_manager.py stage memoria-ram research COMPLETED --output research/sources.json
  project_manager.py authorize memoria-ram render:final --detail "aprobado en chat"
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from common.cli import main_guard, root_anywhere
from common.config import deep_merge
from common.paths import SKILL_DIR, StudioError, read_json
from common.project import STAGES, STATES, Project


def parse_assignment(text: str) -> dict:
    """'audio.target_lufs=-16' -> {'audio': {'target_lufs': -16}}"""
    key, separator, raw = text.partition("=")
    if not separator or not key:
        raise StudioError(f"Se esperaba clave=valor: {text}")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw
    for part in reversed(key.split(".")):
        value = {part: value}
    return value


EXAMPLE_FILES = {"sources.json": "research", "script.json": "scripts", "scenes_draft.json": "storyboard", "publishing.json": "publishing"}


def example_folder(name: str) -> tuple[Path, dict]:
    """Localiza un ejemplo por nombre o ruta y lee su brief.json."""
    folder = next((f for f in (SKILL_DIR / "examples" / name, Path(name)) if (f / "brief.json").is_file()), None)
    if folder is None:
        raise StudioError(f"No existe el ejemplo '{name}'. Disponibles: {', '.join(sorted(p.parent.name for p in (SKILL_DIR / 'examples').glob('*/brief.json')))}")
    return folder, read_json(folder / "brief.json")


def build_override(args) -> dict:
    config = read_json(args.config) if args.config else {}
    if args.source:
        config = deep_merge(example_folder(args.source)[1].get("config", {}), config)
    video = {k: v for k, v in (("duration_seconds", args.duration), ("fps", args.fps)) if v}
    if video:
        config = deep_merge(config, {"video": video})
    if args.style:
        config["style"] = args.style
    for item in args.set or []:
        config = deep_merge(config, parse_assignment(item))
    return config


def describe(project: Project) -> str:
    icons = {"COMPLETED": "✔", "SKIPPED": "–", "FAILED": "✘", "BLOCKED": "■", "NEEDS_REVIEW": "!",
             "RUNNING": "…", "PENDING": "·"}
    lines = [f"{project.slug} — {project.manifest['topic']}",
             f"Estado: {project.manifest['state']} · {project.path}"]
    for name in STAGES:
        entry = project.manifest["stages"][name]
        note = f"  ({entry['note']})" if entry.get("note") else ""
        lines.append(f"  {icons[entry['state']]} {name:<11}{entry['state']}{note}")
    scopes = ", ".join(a["scope"] for a in project.manifest["authorizations"]) or "ninguna"
    lines.append(f"Autorizaciones: {scopes}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("topic", nargs="?")
    create.add_argument("--from", dest="source", metavar="EJEMPLO", help="Carpeta de examples/ o ruta con el mismo formato")
    create.add_argument("--slug")
    create.add_argument("--duration", type=float)
    create.add_argument("--fps", type=int)
    create.add_argument("--style")
    create.add_argument("--series")
    create.add_argument("--mode", default="full")
    create.add_argument("--config", type=Path, help="JSON con valores que reemplazan defaults.json")
    create.add_argument("--set", action="append", metavar="CLAVE=VALOR")
    create.add_argument("--dry-run", action="store_true")
    for name in ("status", "resume"):
        item = sub.add_parser(name)
        item.add_argument("project")
        item.add_argument("--json", action="store_true")
    version = sub.add_parser("version", help="Crea versions/vNN: producción independiente que conserva el original")
    version.add_argument("project")
    version.add_argument("--set", action="append", default=[], metavar="CLAVE=VALOR")
    sub.add_parser("list")
    stage = sub.add_parser("stage")
    stage.add_argument("project")
    stage.add_argument("stage", choices=STAGES)
    stage.add_argument("state", choices=STATES)
    stage.add_argument("--input", action="append", default=[], help="Ruta relativa al proyecto")
    stage.add_argument("--output", action="append", default=[])
    stage.add_argument("--note", default="")
    auth = sub.add_parser("authorize")
    auth.add_argument("project")
    auth.add_argument("scope", help="render:final, render:cinematic, tts:<servicio>…")
    auth.add_argument("--detail", required=True, help="Dónde y cómo autorizó el usuario")
    config = sub.add_parser("config")
    config.add_argument("project")
    config.add_argument("--set", action="append", required=True, metavar="CLAVE=VALOR")
    root_anywhere(parser, sub)
    args = parser.parse_args()

    if args.command == "create":
        folder, brief = example_folder(args.source) if args.source else (None, {})
        topic = args.topic or brief.get("topic")
        if not topic:
            raise StudioError("Indica un tema o --from EJEMPLO")
        result = Project.create(topic, slug=args.slug or brief.get("slug"), root=args.root, config=build_override(args),
                                mode=args.mode, series=args.series, dry_run=args.dry_run)
        for name, target in EXAMPLE_FILES.items():
            if folder and not args.dry_run and (folder / name).is_file():
                shutil.copy2(folder / name, result.path / target / name)
        if folder and not args.dry_run:
            result.set_stage("brief", "COMPLETED", outputs=[result.path / "brief.md"], note=f"Ejemplo {folder.name}")
        print(f"[dry-run] Se crearía {result}" if args.dry_run else f"Creado: {result.path}")
        return 0
    if args.command == "list":
        for project in Project.all(args.root):
            print(f"{project.slug:<40}{project.manifest['state']:<14}siguiente: {project.next_stage() or '—'}")
        return 0
    project = Project.open(args.project, args.root)
    if args.command == "version":
        override: dict = {}
        for item in args.set:
            override = deep_merge(override, parse_assignment(item))
        made = project.new_version(override)
        print(f"Creado: {made.path}\nÁbrelo como {args.project.partition('@')[0]}@{made.path.name}")
        return 0
    if args.command == "stage":
        project.set_stage(args.stage, args.state, note=args.note,
                          inputs=[project.path / p for p in args.input],
                          outputs=[project.path / p for p in args.output])
    elif args.command == "authorize":
        project.authorize(args.scope, args.detail)
    elif args.command == "config":
        merged = project.info["config"]
        for item in args.set:
            merged = deep_merge(merged, parse_assignment(item))
        project.update_config(merged)
    problems = project.verify_stages() if args.command == "resume" else []
    if getattr(args, "json", False):
        print(json.dumps({"path": str(project.path), "next": project.next_stage(), "problems": problems,
                          "manifest": project.manifest}, ensure_ascii=False, indent=2))
        return 0
    print(describe(project))
    for problem in problems:
        print(f"  ! {problem}")
    if args.command == "resume":
        print(f"Siguiente etapa: {project.next_stage() or 'ninguna, proyecto completo'}")
    return 0


if __name__ == "__main__":
    main_guard(main)
