"""Información de los generadores leída de su código, sin Blender."""
from __future__ import annotations

import ast
import fnmatch
from pathlib import Path

from .paths import SCRIPTS_DIR, StudioError

FOLDER = SCRIPTS_DIR / "blender" / "generators"


def generator_names() -> list[str]:
    return sorted(p.stem for p in FOLDER.glob("*.py") if p.stem not in ("__init__", "base"))


def _source(name: str) -> ast.Module:
    if name not in generator_names():
        raise StudioError(f"Generador desconocido: {name}. Disponibles: {', '.join(generator_names())}")
    return ast.parse((FOLDER / f"{name}.py").read_text(encoding="utf-8"))


def generator_info(name: str) -> dict:
    """DEFAULTS, LIMITS y LABEL."""
    values = {}
    for node in _source(name).body:
        if isinstance(node, ast.Assign) and node.targets[0].id in ("DEFAULTS", "LIMITS", "LABEL"):
            values[node.targets[0].id] = ast.literal_eval(node.value)
    return values


def part_patterns(name: str) -> tuple[list[str], bool]:
    """Nombres de piezas (con * en lo variable) y si la lista es completa.

    Es incompleta cuando el generador incluye otros modelos, como un gabinete.
    """
    found, complete = set(), True
    for node in ast.walk(_source(name)):
        if not isinstance(node, ast.Call):
            continue
        called = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        if called == "part" and len(node.args) > 1:
            label = node.args[1]
            if isinstance(label, ast.Constant):
                found.add(label.value)
            elif isinstance(label, ast.JoinedStr):
                found.add("".join(v.value if isinstance(v, ast.Constant) else "*" for v in label.values))
            else:
                complete = False
        elif called in ("build", "nest", "add_fan"):
            complete = False
    return sorted(found), complete


def part_exists(name: str, pattern: str) -> bool:
    """False solo si es seguro que ninguna pieza coincide."""
    known, complete = part_patterns(name)
    return not complete or any(fnmatch.fnmatch(pattern, k) or fnmatch.fnmatch(k.replace("*", "1"), pattern) for k in known)
