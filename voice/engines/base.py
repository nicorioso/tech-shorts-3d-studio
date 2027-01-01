"""Contrato común de los motores de voz y acceso a sus entornos aislados."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from abc import ABC, abstractmethod
from pathlib import Path

VOICE_DIR = Path(__file__).resolve().parents[1]


class VoiceError(RuntimeError):
    """Fallo explicable al usuario; BLOQUEADO significa que falta instalar algo."""


def home() -> Path:
    """Carpeta con modelos y entornos. Fuera del proyecto para no sincronizar gigabytes."""
    return Path(os.environ.get("TECH_SHORTS_VOICE_HOME") or Path.home() / "tech-shorts-voice")


def env_python(name: str) -> Path:
    folder = home() / "envs" / name
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def lab(script: str, arguments: list, timeout: float = 900) -> None:
    """Ejecuta un script de análisis o procesado con el entorno que tiene numpy y Praat."""
    python = env_python("lab")
    if not python.is_file():
        raise VoiceError(f"BLOQUEADO: falta el entorno de análisis en {python}. Sigue la instalación de voice/README.md")
    execute([python, VOICE_DIR / "scripts" / script, *arguments], timeout)


def execute(command: list, timeout: float) -> str:
    environment = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    try:
        result = subprocess.run([str(c) for c in command], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, env=environment)
    except subprocess.TimeoutExpired as exc:
        raise VoiceError(f"{Path(str(command[1])).name} superó {timeout:.0f} s") from exc
    if result.returncode:
        raise VoiceError(f"{Path(str(command[1])).name} falló: {(result.stderr or result.stdout)[-900:]}")
    return result.stdout


class Engine(ABC):
    """Un motor recibe tomas dirigidas y deja un WAV sin procesar por cada una."""

    name = ""
    license = ""
    # Controles que el motor aplica de verdad: speed, pitch_st, range, emphasis, pauses, level_db, instruct
    native: frozenset = frozenset()
    # True si cada toma es distinta y conviene elegir entre varias
    samples = False

    @abstractmethod
    def missing(self, profile: dict) -> str:
        """Qué falta para poder usarlo; cadena vacía si está listo."""

    @abstractmethod
    def render(self, takes: list[dict], profile: dict, folder: Path, timeout: float) -> dict:
        """takes: [{"id", "segments", "wav", "seed"}]. Devuelve el informe del motor."""


class WorkerEngine(Engine):
    """Modelo neuronal que vive en su propio entorno de Python."""

    environment = ""
    worker = ""

    def model_dir(self, profile: dict) -> Path:
        return home() / "models" / profile["model"]

    def missing(self, profile: dict) -> str:
        for path in (env_python(self.environment), self.model_dir(profile)):
            if not path.exists():
                return f"no existe {path}"
        return ""

    @abstractmethod
    def item(self, take: dict, profile: dict) -> dict:
        """Traduce una toma dirigida a lo que entiende el modelo."""

    def render(self, takes, profile, folder, timeout):
        problem = self.missing(profile)
        if problem:
            raise VoiceError(f"BLOQUEADO: el motor {self.name} no está instalado ({problem}). Sigue voice/README.md")
        job, output = folder / "engine-job.json", folder / "engine-report.json"
        items = [{"id": t["id"], "wav": str(t["wav"]), "seed": t["seed"], "batch": t.get("batch", t["id"]), **self.item(t, profile)} for t in takes]
        job.write_text(json.dumps({"model_dir": str(self.model_dir(profile)), "options": {"engine": self.name, **profile.get("options", {})}, "items": items, "output": str(output)}, ensure_ascii=False, indent=2), encoding="utf-8")
        execute([env_python(self.environment), VOICE_DIR / "engines" / "workers" / self.worker, job], timeout)
        return json.loads(output.read_text(encoding="utf-8"))


def spoken_text(take: dict) -> str:
    return " ".join(s["spoken"] for s in take["segments"])


def registry() -> dict[str, Engine]:
    sys.path.insert(0, str(VOICE_DIR.parent))
    from voice.engines.neural import Chatterbox, Kokoro, Piper, Qwen3
    from voice.engines.windows import WindowsVoice
    return {e.name: e for e in (WindowsVoice(), Qwen3(), Chatterbox(), Piper(), Kokoro())}
