"""Operaciones 3D desde Python normal: cada una lanza Blender en un proceso aparte.

  blender_run.py inspect ./modelo.glb --output informes/
  blender_run.py model gpu --style tech-cinematic --set fans=2 --set colors.shroud=#FFFFFF
  blender_run.py generators [nombre]
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from asset_catalog import Catalog
from common.blender_runner import run_blender
from common.cli import main_guard, root_anywhere
from common.config import deep_merge, load_config, load_style
from common.generator_info import generator_info, generator_names, part_patterns
from common.model_report import render_markdown, unverifiable
from common.paths import StudioError, output_root, read_json, slugify, write_json, write_text
from common.project import Project
from project_manager import parse_assignment

INSPECTABLE = {".blend", ".glb", ".gltf", ".obj"}


def inspect(path: Path, output: Path, profile: str = "final", config: Path | None = None, log_dir: Path | None = None) -> dict:
    """Inspecciona un modelo; si Blender no puede abrirlo devuelve NO_VERIFICABLE."""
    path = path.resolve()
    if not path.is_file():
        raise StudioError(f"No existe el modelo: {path}")
    if path.suffix.lower() not in INSPECTABLE:
        raise StudioError(f"Formato no admitido: {path.suffix}. Usa {', '.join(sorted(INSPECTABLE))}")
    output.mkdir(parents=True, exist_ok=True)
    target = output / "model-report.json"
    args = ["--input", path, "--output", output, "--profile", profile] + (["--config", config.resolve()] if config else [])
    stamp = target.stat().st_mtime_ns if target.exists() else None
    try:
        run_blender("verify_model_blender.py", args, timeout=load_config()["timeouts"]["blender_inspect"], log_dir=log_dir)
        fresh = target.exists() and target.stat().st_mtime_ns != stamp
        reason = "" if fresh else "Blender terminó sin informe"
    except StudioError as exc:
        if str(exc).startswith("BLOQUEADO"):
            raise
        fresh, reason = False, str(exc)
    if not fresh:
        report = unverifiable(path, profile, reason)
        write_json(target, report)
        write_text(output / "model-report.md", render_markdown(report))
    return read_json(target)


def create_model(generator: str, output: Path, *, name: str | None = None, params: dict | None = None, style: str = "tech-cinematic", detail: str = "high",
                 seed: int = 0, preview: bool = True, log_dir: Path | None = None) -> dict:
    """Genera .blend y .glb, los reimporta para comprobarlos e inspecciona el .blend."""
    info = generator_info(generator)
    unknown = set(params or {}) - set(info["DEFAULTS"]) - {"colors"}
    if unknown:
        raise StudioError(f"Parámetros desconocidos para {generator}: {sorted(unknown)}. Admitidos: {', '.join(info['DEFAULTS'])}, colors")
    load_style(style)
    name = slugify(name or f"{generator}-{style}")
    output = output / name
    if (output / f"{name}.blend").exists():
        raise StudioError(f"Ya existe {output / (name + '.blend')}; usa otro --name para no sobrescribirlo")
    timeouts = load_config()["timeouts"]
    with tempfile.TemporaryDirectory(prefix="ts_") as temp:
        params_file = write_json(Path(temp) / "params.json", params or {})
        args = ["--generator", generator, "--output", output, "--name", name, "--params", params_file, "--style", style, "--detail", detail, "--seed", seed]
        run_blender("create_tech_prop_template.py", args + ([] if preview else ["--no-preview"]), timeout=timeouts["blender_build"], log_dir=log_dir, expect=output / f"{name}.info.json")
        check = Path(temp) / "roundtrip.json"
        run_blender("export_model.py", ["--verify", output / f"{name}.glb", "--expected", output / f"{name}.info.json", "--report", check], timeout=timeouts["blender_inspect"], log_dir=log_dir, expect=check)
        roundtrip = read_json(check)
    result = read_json(output / f"{name}.info.json")
    result["glb_roundtrip"] = {k: roundtrip[k] for k in ("ok", "differences")}
    write_json(output / f"{name}.info.json", result)
    report = inspect(output / f"{name}.blend", output, log_dir=log_dir)
    return {"name": name, "folder": output, "info": result, "status": report["status"], "roundtrip": roundtrip}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    look = sub.add_parser("inspect")
    look.add_argument("model", type=Path)
    look.add_argument("--output", type=Path, help="Carpeta del informe (por defecto output/_inspections/<modelo>)")
    look.add_argument("--project")
    look.add_argument("--profile", default="final", choices=("draft", "preview", "final", "cinematic"))
    look.add_argument("--config", type=Path)
    make = sub.add_parser("model")
    make.add_argument("generator")
    make.add_argument("--name")
    make.add_argument("--set", action="append", default=[], metavar="PARÁMETRO=VALOR")
    make.add_argument("--params", type=Path, help="JSON con parámetros")
    make.add_argument("--style", default="tech-cinematic")
    make.add_argument("--detail", default="high", choices=("low", "medium", "high"))
    make.add_argument("--seed", type=int, default=0)
    make.add_argument("--output", type=Path)
    make.add_argument("--project")
    make.add_argument("--no-preview", action="store_true")
    make.add_argument("--catalog", action="store_true", help="Registrar en la biblioteca reutilizable")
    show = sub.add_parser("generators")
    show.add_argument("name", nargs="?")
    root_anywhere(parser, sub)
    args = parser.parse_args()
    if args.command == "generators":
        for name in [args.name] if args.name else generator_names():
            info = generator_info(name)
            parts, complete = part_patterns(name)
            print(f"{name} — {info['LABEL']}")
            print(f"    piezas: {', '.join(parts)}" + ("" if complete else " (y las de los modelos que incluye)"))
            for key, value in info["DEFAULTS"].items():
                print(f"    {key} = {json.dumps(value, ensure_ascii=False)}" + (f"  ({info['LIMITS'][key][0]}–{info['LIMITS'][key][1]})" if key in info["LIMITS"] else ""))
        return 0
    project = Project.open(args.project, args.root) if args.project else None
    log_dir = project.log_dir if project else None
    if args.command == "inspect":
        output = args.output or ((project.path / "reports" if project else output_root(args.root) / "_inspections") / slugify(args.model.name))
        report = inspect(args.model, output, args.profile, args.config, log_dir)
        print(f"{report['status']} — {output / 'model-report.md'}")
        for f in report["findings"]:
            if f["severity"] in ("ERROR", "WARNING"):
                print(f"  {f['severity']:<8}{f['object']}: {f['description']} {f['evidence']}")
        return 0 if report["status"].startswith("APROBADO") else 1
    params = read_json(args.params) if args.params else {}
    for item in args.set:
        params = deep_merge(params, parse_assignment(item))
    recipe = {"generator": args.generator, "params": params, "detail": args.detail, "seed": args.seed, "style": args.style}
    catalog = Catalog(args.root)
    existing = catalog.find_generated(recipe)
    if existing:
        print(f"Ya existe en el catálogo con la misma receta: {existing['id']} ({catalog.path(existing)})")
        return 0
    output = args.output or (project.path / "assets" / "models" if project else output_root(args.root) / "_models")
    result = create_model(args.generator, output, name=args.name, params=params, style=args.style, detail=args.detail, seed=args.seed, preview=not args.no_preview, log_dir=log_dir)
    folder, name = result["folder"], result["name"]
    print(f"{result['status']} — {folder}")
    print(f"  {result['info']['triangles']} triángulos, {result['info']['dimensions_mm']} mm")
    print("  GLB reimportado: " + ("conforme" if result["roundtrip"]["ok"] else "; ".join(result["roundtrip"]["differences"])))
    print(f"  {result['info']['disclaimer']}")
    if args.catalog:
        companions = [p for p in folder.iterdir() if p.suffix != ".blend"]
        asset, _ = catalog.add(folder / f"{name}.blend", name=name, category=args.generator, origin="Generador procedural de la skill", license="Propia (generado localmente)", info=result["info"], validation=result["status"], companions=companions, tags=[args.style])
        print(f"  Catálogo: {asset['id']}")
    return 0 if result["roundtrip"]["ok"] and result["status"].startswith("APROBADO") else 1


if __name__ == "__main__":
    main_guard(main)
