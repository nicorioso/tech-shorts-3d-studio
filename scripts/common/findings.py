"""Formato común de los hallazgos de QA."""
from __future__ import annotations

from pathlib import Path

from .paths import write_json
from .validation import require_valid

ORDER = ("BLOCKER", "ERROR", "WARNING", "NOT_CHECKED", "INFO")


def finding(severity: str, problem: str, *, timecode: str = "", scene: str = "", check: str = "", evidence: str = "", solution: str = "", status: str = "open") -> dict:
    return {"severity": severity, "timecode": timecode, "scene": scene, "check": check, "problem": problem, "evidence": evidence, "solution": solution, "status": status}


def save(path: Path, kind: str, findings: list[dict], *, metrics: dict | None = None, target_sha256: str = "") -> dict:
    """Valida y guarda un informe parcial."""
    data = {"schema_version": 1, "kind": kind, "target_sha256": target_sha256, "metrics": metrics or {}, "findings": findings}
    require_valid(data, "qa-findings")
    write_json(path, data)
    return data
