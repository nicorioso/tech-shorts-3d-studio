"""Adaptadores de Qwen3-TTS, Chatterbox, Piper y Kokoro."""
from __future__ import annotations

from voice.engines.base import VOICE_DIR, WorkerEngine, spoken_text


class Qwen3(WorkerEngine):
    """Qwen3-TTS. Con 'design' inventa la voz a partir de una descripción e interpreta instrucciones.

    Con 'reference' fija el timbre de una muestra ya diseñada: más constante, pero sin instrucciones.
    No tiene controles numéricos de velocidad, tono ni énfasis.
    """

    name, license, environment, worker, samples = "qwen3", "Apache-2.0 (código y pesos)", "qwen", "qwen3_worker.py", True
    native = frozenset({"instruct"})

    def item(self, take, profile):
        sampling = {k: v for k, v in profile.get("sampling", {}).items()}
        text = spoken_text(take)
        # 12,5 códigos por segundo: el tope evita tomas desbocadas sin cortar las lentas
        sampling.setdefault("max_new_tokens", max(80, int(len(text.split()) * 12.5)))
        if profile.get("reference"):
            wav = VOICE_DIR / "profiles" / profile["reference"]["wav"]
            return {"text": text, "reference_wav": str(wav), "reference_text": profile["reference"]["text"], **sampling}
        direction = take["segments"][0]["instruct"] if len(take["segments"]) == 1 and profile.get("direct_by_intent") else ""
        return {"text": text, "instruct": " ".join(filter(None, (profile["design"]["instruct"], direction))), **sampling}


class Chatterbox(WorkerEngine):
    """Chatterbox latinoamericano. 'exaggeration' es su único control expresivo; lleva marca de agua."""

    name, license, environment, worker, samples = "chatterbox", "MIT (código y pesos); sin mantenimiento desde agosto de 2026", "chatterbox", "chatterbox_worker.py", True
    native = frozenset()

    def item(self, take, profile):
        energy = sum(s["energy"] for s in take["segments"]) / len(take["segments"])
        controls = {"exaggeration": round(0.25 + 0.5 * energy, 2), "cfg_weight": 0.4, **profile.get("sampling", {})}
        return {"text": spoken_text(take), "reference_wav": str(VOICE_DIR / "profiles" / profile["reference"]["wav"]), **controls}


class Piper(WorkerEngine):
    """Piper: muy rápido; solo controla la velocidad global de la toma."""

    name, license, environment, worker, samples = "piper", "GPL-3.0 (programa); cada voz tiene la suya", "lab", "onnx_worker.py", False
    native = frozenset()

    def item(self, take, profile):
        return {"text": spoken_text(take), "speed": 1.0, **profile.get("sampling", {})}


class Kokoro(Piper):
    """Kokoro-82M: rápido; soporte limitado fuera del inglés según su documentación."""

    name, license = "kokoro", "Apache-2.0 (pesos), MIT (kokoro-onnx)"
