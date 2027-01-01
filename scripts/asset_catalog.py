"""Catálogo local de recursos reutilizables con licencia, hash y versión.

  asset_catalog.py search gpu
  asset_catalog.py add modelo.glb --name "GPU genérica" --category gpu --source "Generador propio" --license "Propia"
  asset_catalog.py use gpu-generica --project mi-video
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from contextlib import contextmanager
from pathlib import Path

from common.cli import main_guard, root_anywhere
from common.logging_utils import now_iso
from common.paths import StudioError, ensure_inside, file_lock, read_json, sha256_file, slugify, work_root, write_json
from common.project import Project
from common.validation import require_valid

UNKNOWN_LICENSES = {"", "desconocida", "unknown", "?", "sin licencia"}


class Catalog:
    """library/catalog.json más una carpeta por recurso."""

    def __init__(self, root: str | None = None):
        custom = os.environ.get("TECH_SHORTS_LIBRARY")
        self.folder = Path(custom).resolve() if custom and root is None else work_root(root) / "library"
        self.file = self.folder / "catalog.json"
        self.reload()

    def reload(self) -> None:
        self.assets = read_json(self.file)["assets"] if self.file.is_file() else []

    @contextmanager
    def locked(self):
        """Exclusión entre procesos: relee, modifica y guarda sin perder altas simultáneas."""
        with file_lock(self.folder / "catalog.lock"):
            self.reload()
            yield

    def save(self) -> None:
        for asset in self.assets:
            require_valid(asset, "asset", asset.get("id", "recurso"))
        write_json(self.file, {"schema_version": 1, "updated_at": now_iso(), "assets": self.assets})

    def get(self, name: str) -> dict:
        found = [a for a in self.assets if a["id"] == name]
        if not found:
            raise StudioError(f"No existe el recurso '{name}' en {self.file}")
        return found[0]

    def path(self, asset: dict) -> Path:
        return ensure_inside(self.folder / asset["path"], self.folder)

    def add(self, source: Path, *, name: str, category: str, origin: str, license: str, info: dict | None = None, validation: str = "SIN_VALIDAR",
            companions: list[Path] = (), tags: list[str] = (), url: str | None = None) -> tuple[dict, bool]:
        """Copia el recurso. Devuelve (registro, es_nuevo); un archivo idéntico no se duplica."""
        if not source.is_file():
            raise StudioError(f"No existe {source}")
        if license.strip().lower() in UNKNOWN_LICENSES:
            raise StudioError("Indica una licencia concreta: un recurso sin licencia conocida no entra al catálogo")
        with self.locked():
            return self._add(source, name, category, origin, license, info, validation, companions, tags, url)

    def _add(self, source, name, category, origin, license, info, validation, companions, tags, url) -> tuple[dict, bool]:
        digest = sha256_file(source)
        same = next((a for a in self.assets if a["sha256"] == digest), None)
        if same:
            return same, False
        base = slugify(name)
        version = 1 + max((a["version"] for a in self.assets if a["id"] == base or a["id"].rsplit("-v", 1)[0] == base), default=0)
        ident = base if version == 1 else f"{base}-v{version}"
        target = self.folder / slugify(category) / ident
        target.mkdir(parents=True, exist_ok=False)
        shutil.copy2(source, target / source.name)
        for extra in companions:
            shutil.copy2(extra, target / extra.name)
        info = info or {}
        asset = {"schema_version": 1, "id": ident, "name": name, "category": category, "version": version, "created_at": now_iso(), "path": (target / source.name).relative_to(self.folder).as_posix(),
                 "format": source.suffix.lower()[1:], "style": info.get("style"), "dimensions_mm": info.get("dimensions_mm"), "geometry": {k: info[k] for k in ("triangles", "meshes") if k in info},
                 "textures": info.get("textures", []), "animation_capabilities": info.get("animation_capabilities", []), "parts": info.get("parts", []), "source": origin, "source_url": url, "license": license,
                 "validation": validation, "sha256": digest, "bytes": source.stat().st_size, "generator": {k: info[k] for k in ("generator", "params", "detail", "seed")} if "generator" in info else None,
                 "disclaimer": info.get("disclaimer", ""), "tags": list(tags), "companions": [e.name for e in companions]}
        self.assets.append(asset)
        self.save()
        return asset, True

    def search(self, query: str = "", *, category: str | None = None, style: str | None = None, animation: str | None = None) -> list[dict]:
        words = query.lower().split()
        def matches(asset):
            text = " ".join([asset["id"], asset["name"], asset["category"], *asset.get("tags", [])]).lower()
            return all(w in text for w in words) and category in (None, asset["category"]) and style in (None, asset["style"]) and (not animation or animation in asset["animation_capabilities"])
        return [a for a in self.assets if matches(a)]

    def find_generated(self, info: dict) -> dict | None:
        """Recurso ya generado con la misma receta."""
        recipe = {k: info[k] for k in ("generator", "params", "detail", "seed")}
        return next((a for a in reversed(self.assets) if a.get("generator") == recipe and a["style"] == info["style"] and self.path(a).is_file()), None)

    def verify(self) -> list[str]:
        problems = []
        for asset in self.assets:
            path = self.path(asset)
            if not path.is_file():
                problems.append(f"{asset['id']}: falta {path}")
            elif sha256_file(path) != asset["sha256"]:
                problems.append(f"{asset['id']}: el archivo cambió desde que se registró")
        return problems

    def use(self, name: str, project: Project) -> Path:
        """Copia de trabajo dentro del proyecto; el original del catálogo no se toca."""
        asset = self.get(name)
        source = self.path(asset)
        if not source.is_file() or sha256_file(source) != asset["sha256"]:
            raise StudioError(f"El recurso {name} falta o fue alterado; ejecuta 'verify'")
        folder = {"wav": "audio", "ttf": "fonts", "otf": "fonts", "png": "textures", "jpg": "textures"}.get(asset["format"], "models")
        target = project.path / "assets" / folder / asset["id"] / source.name
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        used = project.manifest["assets_used"]
        if not any(u["id"] == asset["id"] for u in used):
            used.append({"id": asset["id"], "sha256": asset["sha256"], "license": asset["license"], "source": asset["source"], "path": project.rel(target)})
            project.save()
        return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("file", type=Path)
    for option in ("--name", "--category", "--source", "--license"):
        add.add_argument(option, required=True)
    add.add_argument("--url")
    add.add_argument("--tag", action="append", default=[])
    add.add_argument("--report", type=Path, help="model-report.json de una inspección previa")
    search = sub.add_parser("search")
    search.add_argument("query", nargs="*")
    for option in ("--category", "--style", "--animation"):
        search.add_argument(option)
    show = sub.add_parser("show")
    show.add_argument("id")
    sub.add_parser("verify")
    use = sub.add_parser("use")
    use.add_argument("id")
    use.add_argument("--project", required=True)
    root_anywhere(parser, sub)
    args = parser.parse_args()
    catalog = Catalog(args.root)
    if args.command == "add":
        status, info = "SIN_VALIDAR", {}
        if args.report:
            report = read_json(args.report)
            if report["file"]["sha256"] != sha256_file(args.file):
                raise StudioError("El informe corresponde a otro archivo")
            status, info = report["status"], {"dimensions_mm": report["summary"].get("dimensions_mm"), "triangles": report["summary"].get("triangles", 0)}
        asset, new = catalog.add(args.file, name=args.name, category=args.category, origin=args.source, license=args.license, url=args.url, tags=args.tag, validation=status, info=info)
        print(("Añadido: " if new else "Ya existía con el mismo contenido: ") + asset["id"])
    elif args.command == "search":
        found = catalog.search(" ".join(args.query), category=args.category, style=args.style, animation=args.animation)
        for a in found:
            print(f"{a['id']:<30}{a['format']:<6}{a['style'] or '—':<20}{a['license']:<22}{a['validation']}")
        print(f"{len(found)} recursos en {catalog.folder}")
    elif args.command == "show":
        print(json.dumps(catalog.get(args.id), ensure_ascii=False, indent=2))
    elif args.command == "verify":
        problems = catalog.verify()
        print("\n".join(problems) or f"{len(catalog.assets)} recursos íntegros")
        return 1 if problems else 0
    else:
        print(catalog.use(args.id, Project.open(args.project, args.root)))
    return 0


if __name__ == "__main__":
    main_guard(main)
