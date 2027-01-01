"""Estado global y versión legible del informe de modelos. Funciona sin Blender."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from .paths import sha256_file

SECURITY_NOTE = ("La autoejecución de scripts estuvo desactivada y el modelo se abrió en un proceso aparte. Eso no equivale a un entorno aislado: "
                 "un fallo del propio importador podría explotarse. Abre archivos no confiables en una máquina virtual o contenedor.")


def overall_status(findings: list[dict]) -> str:
    severities = {f["severity"] for f in findings}
    if "ERROR" in severities:
        return "CORREGIR"
    return "APROBADO_CON_ADVERTENCIAS" if "WARNING" in severities else "APROBADO"


def unverifiable(path: Path, profile: str, reason: str) -> dict:
    """Informe para archivos que Blender no pudo abrir."""
    return {"schema_version": 1, "file": {"name": path.name, "sha256": sha256_file(path), "bytes": path.stat().st_size, "format": path.suffix.lower()[1:] or "desconocido"},
            "status": "NO_VERIFICABLE", "profile": profile, "blender_version": None, "summary": {}, "findings": [{
                "id": "FILE-LOAD-001", "severity": "ERROR", "check_type": "deterministic", "object": path.name, "description": "Blender no pudo abrir o analizar el archivo",
                "evidence": reason[-800:], "impact": "No se puede usar ni evaluar", "recommendation": "Volver a exportarlo desde el origen o probar otro formato", "fix_steps": [], "manual_review": True}],
            "security_note": SECURITY_NOTE}


def render_markdown(report: dict) -> str:
    summary = report["summary"]
    counts = Counter(f["severity"] for f in report["findings"])
    lines = [f"# Inspección de modelo — {report['file']['name']}", "", f"**Estado: {report['status']}** · perfil {report['profile']} · Blender {report['blender_version'] or 'no disponible'}", "",
             " · ".join(f"{name}: {counts.get(name, 0)}" for name in ("ERROR", "WARNING", "INFO", "NOT_CHECKED")), ""]
    if summary:
        lines += ["| Métrica | Valor |", "|---|---|", f"| Dimensiones declaradas (mm) | {' × '.join(map(str, summary['dimensions_mm']))} |", f"| Objetos / mallas únicas | {summary['objects']} / {summary['unique_meshes']} |",
                  f"| Vértices / aristas / caras | {summary['vertices']} / {summary['edges']} / {summary['faces']} |", f"| Triángulos (con modificadores) | {summary['triangles']} ({summary['evaluated_triangles']}) |",
                  f"| Materiales / texturas | {summary['materials']} / {summary['textures']} |", f"| Memoria estimada | {summary['estimated_memory_mb']} MB |",
                  f"| Piezas móviles | {len(report['animation']['moving_parts'])} |", f"| Acciones | {len(report['animation']['actions'])} |", ""]
    kinds = {"deterministic": "determinista", "heuristic": "heurística", "manual": "manual"}
    for severity in ("ERROR", "WARNING", "NOT_CHECKED", "INFO"):
        group = [f for f in report["findings"] if f["severity"] == severity]
        if not group:
            continue
        lines += [f"## {severity} ({len(group)})", ""]
        for f in group[:60]:
            lines.append(f"- **{f['id']}** {('`' + f['object'] + '` ') if f['object'] else ''}— {f['description']}. _{kinds[f['check_type']]}_" + (f" Evidencia: {f['evidence']}." if f["evidence"] else ""))
            for label, key in (("Impacto", "impact"), ("Solución", "recommendation")):
                if f[key]:
                    lines.append(f"  - {label}: {f[key]}")
            if f.get("fix_steps"):
                lines.append("  - Pasos (en una copia): " + " → ".join(f["fix_steps"]))
            if f["manual_review"]:
                lines.append("  - Requiere revisión manual")
        if len(group) > 60:
            lines.append(f"- … y {len(group) - 60} más en model-report.json")
        lines.append("")
    return "\n".join(lines + [f"> {report['security_note']}", ""])
