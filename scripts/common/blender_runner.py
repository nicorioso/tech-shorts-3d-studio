"""Lanza Blender en un proceso aparte, sin interfaz y sin autoejecución."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Sequence

from .logging_utils import run
from .paths import SCRIPTS_DIR, StudioError, require_tool


def blender_command(script: str, args: Sequence[str | Path], blend: Path | None = None) -> list[str]:
    """Orden exigido por Blender: opciones, archivo, script y argumentos tras '--'.

    --disable-autoexec va antes del archivo porque Blender procesa los argumentos en orden.
    """
    command = [require_tool("blender"), "--background", "--factory-startup",
               "--disable-autoexec", "--python-exit-code", "1"]
    if blend:
        command.append(str(blend))
    return command + ["--python", str(SCRIPTS_DIR / "blender" / script), "--", *map(str, args)]


def run_blender(script: str, args: Sequence[str | Path], *, timeout: float,
                log_dir: Path | None = None, blend: Path | None = None,
                expect: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """Ejecuta un script de scripts/blender y comprueba que dejó el archivo esperado."""
    result = run(blender_command(script, args, blend), timeout=timeout, log_dir=log_dir, check=False)
    if check and result.returncode:
        text = result.stdout + "\n" + result.stderr
        start = text.rfind("Traceback")
        detail = text[start:] if start >= 0 else text[-1800:]
        raise StudioError(f"Blender falló en {script} (código {result.returncode}):\n{detail.strip()[:3000]}")
    if check and expect and not expect.is_file():
        raise StudioError(f"Blender terminó sin generar {expect}\n{result.stdout[-1500:]}")
    return result
