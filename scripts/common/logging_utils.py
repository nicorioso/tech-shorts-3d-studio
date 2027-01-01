"""Registro JSONL y ejecución segura de procesos externos."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import time
from pathlib import Path
from typing import Sequence

from .paths import StudioError


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def log_event(log_dir: Path | None, event: str, **fields) -> None:
    """Añade una línea JSON a studio.jsonl; sin carpeta no hace nada."""
    if log_dir is None:
        return
    log_dir.mkdir(parents=True, exist_ok=True)
    entry = {"time": now_iso(), "event": event, **fields}
    with open(log_dir / "studio.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def run(cmd: Sequence[str | Path], *, timeout: float, log_dir: Path | None = None,
        check: bool = True, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Ejecuta una lista de argumentos (nunca shell=True), con límite de tiempo y registro."""
    args = [str(part) for part in cmd]
    started = time.monotonic()
    try:
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout, cwd=cwd, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise StudioError(f"BLOQUEADO: no se encontró el ejecutable: {args[0]}") from None
    except subprocess.TimeoutExpired:
        log_event(log_dir, "command_timeout", cmd=args, timeout=timeout)
        raise StudioError(f"Tiempo agotado ({timeout:.0f} s): {Path(args[0]).name}") from None
    log_event(log_dir, "command", cmd=args, returncode=result.returncode,
              seconds=round(time.monotonic() - started, 2),
              stderr_tail=result.stderr[-1500:] if result.returncode else "")
    if check and result.returncode:
        tail = (result.stderr.strip() or result.stdout.strip())[-1800:]
        raise StudioError(f"{Path(args[0]).name} terminó con código {result.returncode}:\n{tail}")
    return result
