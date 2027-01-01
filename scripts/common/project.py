"""Manifiesto de producción: etapas, autorizaciones, hashes y reanudación."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Iterable

from .config import deep_merge, load_config
from .logging_utils import log_event, now_iso
from .paths import (PROJECT_DIRS, StudioError, ensure_inside, output_root, project_dir,
                    read_json, sha256_file, slugify, write_json, write_text)
from .validation import load_schema, require_valid, validate

STAGES = ("brief", "research", "script", "storyboard", "voice", "models", "scenes", "render",
          "audio", "subtitles", "edit", "qa", "publish")
STATES = ("PENDING", "RUNNING", "COMPLETED", "FAILED", "BLOCKED", "NEEDS_REVIEW", "SKIPPED")
DONE = {"COMPLETED", "SKIPPED"}
# Dependencias directas: si una etapa cambia, las que dependen de ella se revisan.
DEPENDS = {
    "script": ("research",), "storyboard": ("script",), "voice": ("script",), "models": ("storyboard",),
    "scenes": ("storyboard", "voice", "models"), "render": ("scenes",), "audio": ("voice",),
    "subtitles": ("voice",), "edit": ("render", "audio", "subtitles"), "qa": ("edit",), "publish": ("script",),
}


def summarize(text: str, limit: int = 300) -> str:
    """Una línea: de un rastreo de Python solo interesa el error final."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        cause = next((line for line in reversed(lines) if re.match(r"[\w.]+(Error|Exception)\b", line)), "")
        lines = [lines[0].rstrip(":"), cause] if cause else lines[:2]
    return " · ".join(filter(None, lines))[:limit]


class Project:
    """Proyecto en disco. Toda modificación del manifiesto es atómica."""

    def __init__(self, path: Path):
        self.path = Path(path).resolve()
        self.manifest = read_json(self.path / "manifest.json")
        self.info = read_json(self.path / "project.json")
        require_valid(self.manifest, "manifest", str(self.path / "manifest.json"))
        require_valid(self.info, "project", str(self.path / "project.json"))
        for name, stage in self.manifest["stages"].items():
            errors = validate(stage, load_schema("manifest")["$defs"]["stage"], where=f"stages.{name}")
            if name not in STAGES or errors:
                raise StudioError(f"Etapa inválida en el manifiesto: {name} {errors}")

    # --- creación y apertura -------------------------------------------------
    @classmethod
    def create(cls, topic: str, *, slug: str | None = None, root: str | None = None,
               config: dict | None = None, mode: str = "full", series: str | None = None,
               dry_run: bool = False) -> "Project | Path":
        """Crea la estructura. Falla si la carpeta ya existe: nunca sobrescribe."""
        name = slugify(slug or topic)
        load_config(config)  # valida antes de tocar el disco
        target = ensure_inside(output_root(root) / name, output_root(root))
        if target.exists():
            raise StudioError(f"Ya existe {target}. Usa 'resume {name}' o indica otro --slug.")
        if dry_run:
            return target
        for folder in PROJECT_DIRS:
            (target / folder).mkdir(parents=True, exist_ok=True)
        now = now_iso()
        write_json(target / "project.json", {
            "schema_version": 1, "slug": name, "topic": topic.strip(), "created_at": now,
            "mode": mode, "series": series, "config": config or {}, "notes": ""})
        write_json(target / "manifest.json", {
            "schema_version": 1, "project_id": name, "topic": topic.strip(),
            "config": load_config(config), "state": "PENDING",
            "stages": {stage: {"state": "PENDING", "updated_at": None} for stage in STAGES},
            "authorizations": [], "tool_versions": {}, "assets_used": [], "errors": [],
            "warnings": [], "qa_cycles": 0, "created_at": now, "updated_at": now})
        effective = load_config(config)
        write_text(target / "brief.md", (
            f"# Brief — {topic.strip()}\n\n"
            f"- Duración: {effective['video']['duration_seconds']} s a {effective['video']['fps']} FPS\n"
            f"- Formato: {effective['video']['width']}×{effective['video']['height']} (9:16)\n"
            f"- Estilo: {effective['style']}\n- Idioma: {effective['language']}\n"
            f"- Plataformas: {', '.join(effective['platforms'])}\n\n"
            "## Pregunta central\n\n## Público\n\n## Promesa de valor\n\n## Decisiones y supuestos\n"))
        project = cls(target)
        project.log("project_created", topic=topic)
        return project

    def new_version(self, config: dict | None = None) -> "Project":
        """Crea versions/vNN con copia de lo editorial y la voz. El original no se toca."""
        home = self.path.parents[1] if self.path.parent.name == "versions" else self.path
        number = 2
        while (home / "versions" / f"v{number:02d}").exists():
            number += 1
        name, target = f"v{number:02d}", home / "versions" / f"v{number:02d}"
        for folder in PROJECT_DIRS:
            (target / folder).mkdir(parents=True, exist_ok=True)
        for item in ("brief.md", "research", "scripts", "storyboard", "audio", "publishing/publishing.json"):
            source = self.path / item
            if source.is_dir():
                shutil.copytree(source, target / item, dirs_exist_ok=True, ignore=shutil.ignore_patterns("mix*"))
            elif source.is_file():
                shutil.copyfile(source, target / item)
        now, merged = now_iso(), deep_merge(self.info["config"], config or {})
        slug = f"{read_json(home / 'manifest.json')['project_id']}-{name}"
        write_json(target / "project.json", {**self.info, "slug": slug, "created_at": now, "config": merged, "notes": f"Versión {name} a partir de {self.slug}"})
        write_json(target / "manifest.json", {**self.manifest, "project_id": slug, "config": load_config(merged), "state": "PENDING", "stages": {s: {"state": "PENDING", "updated_at": None} for s in STAGES},
                                              "authorizations": [], "errors": [], "warnings": [], "qa_cycles": 0, "created_at": now, "updated_at": now})
        project = type(self)(target)
        project.log("version_created", source=self.slug)
        return project

    @classmethod
    def open(cls, slug_or_path: str, root: str | None = None) -> "Project":
        return cls(project_dir(slug_or_path, root))

    @classmethod
    def all(cls, root: str | None = None) -> list["Project"]:
        found = [cls(p.parent) for p in output_root(root).glob("*/manifest.json")]
        return sorted(found, key=lambda p: p.manifest["updated_at"], reverse=True)

    # --- datos ----------------------------------------------------------------
    @property
    def slug(self) -> str:
        return self.manifest["project_id"]

    @property
    def config(self) -> dict:
        return load_config(self.info["config"])

    @property
    def log_dir(self) -> Path:
        return self.path / "logs"

    def log(self, event: str, **fields) -> None:
        log_event(self.log_dir, event, **fields)

    def rel(self, path: Path) -> str:
        return ensure_inside(Path(path), self.path).relative_to(self.path).as_posix()

    def save(self) -> None:
        states = [s["state"] for s in self.manifest["stages"].values()]
        if all(s in DONE for s in states):
            overall = "COMPLETED"
        else:
            overall = next((s for s in ("FAILED", "BLOCKED", "NEEDS_REVIEW", "RUNNING") if s in states),
                           "RUNNING" if any(s in DONE for s in states) else "PENDING")
        self.manifest.update(state=overall, updated_at=now_iso(), config=self.config)
        require_valid(self.manifest, "manifest")
        write_json(self.path / "manifest.json", self.manifest)

    def update_config(self, config: dict) -> None:
        load_config(config)
        self.info["config"] = config
        write_json(self.path / "project.json", self.info)
        self.save()

    # --- etapas ---------------------------------------------------------------
    def _refs(self, paths: Iterable[Path]) -> list[dict]:
        refs = []
        for path in paths:
            if not Path(path).is_file():
                raise StudioError(f"No se puede registrar un archivo inexistente: {path}")
            refs.append({"path": self.rel(path), "sha256": sha256_file(path)})
        return refs

    def set_stage(self, stage: str, state: str, *, inputs: Iterable[Path] = (),
                  outputs: Iterable[Path] = (), note: str = "") -> None:
        if stage not in STAGES or state not in STATES:
            raise StudioError(f"Etapa o estado desconocido: {stage} {state}")
        note = summarize(note)
        entry = {"state": state, "updated_at": now_iso()}
        refs_in, refs_out = self._refs(inputs), self._refs(outputs)
        if refs_in:
            entry["inputs"] = refs_in
        if refs_out:
            entry["outputs"] = refs_out
        if note:
            entry["note"] = note
        previous = self.manifest["stages"][stage]
        changed = state == "COMPLETED" and refs_out != previous.get("outputs", [])
        self.manifest["stages"][stage] = entry
        if state == "FAILED":
            self.manifest["errors"].append({"stage": stage, "time": now_iso(), "message": note})
        if changed and previous.get("outputs"):
            self._mark_dependents(stage)
        self.save()
        self.log("stage", stage=stage, state=state, note=note)

    def _mark_dependents(self, stage: str) -> None:
        for name, needs in DEPENDS.items():
            entry = self.manifest["stages"][name]
            if stage in needs and entry["state"] == "COMPLETED":
                entry["state"] = "NEEDS_REVIEW"
                entry["note"] = f"Cambió la etapa '{stage}'"
                self._mark_dependents(name)

    def verify_stages(self) -> list[str]:
        """Comprueba entradas y salidas de lo completado; degrada lo que ya no es válido."""
        problems = []
        for name, entry in self.manifest["stages"].items():
            if entry["state"] == "RUNNING":
                entry["state"], entry["note"] = "PENDING", "Interrumpida: se reintentará"
                problems.append(f"{name}: quedó interrumpida")
            if entry["state"] != "COMPLETED":
                continue
            for kind in ("inputs", "outputs"):
                for ref in entry.get(kind, []):
                    path = self.path / ref["path"]
                    label = "entrada" if kind == "inputs" else "salida"
                    if not path.is_file():
                        reason = f"falta la {label} {ref['path']}"
                    elif sha256_file(path) != ref["sha256"]:
                        reason = f"cambió la {label} {ref['path']}"
                    else:
                        continue
                    problems.append(f"{name}: {reason}")
                    entry["state"], entry["note"] = "NEEDS_REVIEW", reason
                    self._mark_dependents(name)
        self.save()
        return problems

    def next_stage(self) -> str | None:
        return next((s for s in STAGES if self.manifest["stages"][s]["state"] not in DONE), None)

    # --- autorizaciones -------------------------------------------------------
    def authorize(self, scope: str, detail: str = "") -> None:
        self.manifest["authorizations"].append({"scope": scope, "detail": detail, "granted_at": now_iso()})
        self.save()
        self.log("authorized", scope=scope, detail=detail)

    def is_authorized(self, scope: str) -> bool:
        return any(a["scope"] in (scope, scope.split(":")[0] + ":*") for a in self.manifest["authorizations"])

    def warn(self, stage: str, message: str) -> None:
        item = {"stage": stage, "message": message}
        if item not in [{k: w.get(k) for k in item} for w in self.manifest["warnings"]]:
            self.manifest["warnings"].append({**item, "time": now_iso()})
            self.save()
