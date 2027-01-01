"""Voces OneCore de Windows dirigidas con SSML.

Comprobado midiendo la voz Raul: obedece tono, velocidad, curva melódica y pausas. <emphasis> solo
alarga la frase y 'range' apenas cambia, así que el énfasis se hace con tono y velocidad por palabra.
"""
from __future__ import annotations

import json
import os
import re
from html import escape
from pathlib import Path

from voice.engines.base import Engine, VoiceError, execute


def ssml(segments: list[dict], profile: dict) -> tuple[str, list[int]]:
    """Documento SSML y posición de cada palabra hablada dentro de él."""
    settings = profile.get("direction", {})
    base_rate, base_pitch = settings.get("rate", 1.0), settings.get("pitch_percent", 0.0)
    lift, slow = settings.get("emphasis_pitch_percent", 18), settings.get("emphasis_rate", 0.94)
    text = "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='es-MX'>"
    offsets = []
    for segment in segments:
        rate = base_rate * segment["speed"]
        pitch = base_pitch + 100 * (2 ** (segment["pitch_st"] / 12) - 1)
        # En la pregunta la última palabra sube con una curva; en los remates cae con decisión
        rise = settings.get("question_rise_percent", 90) if segment["question"] else 0
        fall = settings.get("punch_fall_percent", -12) if segment["intent"] == "PUNCHLINE" else 0
        text += "<s>"
        words = segment["spoken"].split()
        visible = segment["text"].split()
        bare = lambda w: re.sub(r"^\W+|\W+$", "", w.lower())
        stressed = {bare(w) for phrase in segment["emphasis"] for w in phrase.split()}
        marked = {k for token, (a, b) in zip(visible, segment["word_map"]) if bare(token) in stressed for k in range(a, b)}
        for k, word in enumerate(words):
            final = k == len(words) - 1
            own_pitch = pitch + (lift * segment["emphasis_strength"] if k in marked else 0) + (fall if final else 0)
            own_rate = rate * (slow if k in marked else 1.0)
            melody = f"contour='(0%,{own_pitch:+.0f}%) (45%,{own_pitch + rise * 0.15:+.0f}%) (100%,{own_pitch + rise:+.0f}%)'" if final and rise else f"pitch='{own_pitch:+.0f}%'"
            text += f"<prosody rate='{own_rate:.2f}' {melody}>"
            offsets.append(len(text))
            text += escape(word, quote=False) + "</prosody> "
        text += "</s>"
    return text + "</speak>", offsets


class WindowsVoice(Engine):
    name, license = "windows", "Incluida en Windows; consulta los términos de Microsoft para uso comercial"
    native = frozenset({"speed", "pitch_st", "emphasis", "pauses"})

    def missing(self, profile):
        return "" if os.name == "nt" else "solo funciona en Windows"

    def render(self, takes, profile, folder, timeout):
        if self.missing(profile):
            raise VoiceError("BLOQUEADO: las voces OneCore solo existen en Windows")
        items, places = [], {}
        for take in takes:
            document, places[take["id"]] = ssml(take["segments"], profile)
            items.append({"id": take["id"], "ssml": document, "wav": str(take["wav"])})
        job, output = folder / "engine-job.json", folder / "engine-report.json"
        job.write_text(json.dumps({"voice": profile["model"], "items": items, "output": str(output)}, ensure_ascii=False, indent=2), encoding="utf-8")
        script = Path(__file__).with_name("workers") / "windows_ssml.ps1"
        execute(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script, "-Job", job], timeout)
        report = json.loads(output.read_text(encoding="utf-8-sig"))
        for item, take in zip(report["items"], takes):
            item["words"] = visible_times(take["segments"], places[take["id"]], item.pop("cues"), item["seconds"])
        return report


def visible_times(segments: list[dict], places: list[int], cues: list[dict], seconds: float) -> list[dict] | None:
    """Pasa las marcas del motor (posición en el SSML) a las palabras visibles del guion."""
    starts = [None] * len(places)
    for cue in cues:
        index = next((i for i in range(len(places) - 1, -1, -1) if places[i] <= cue["offset"]), None)
        if index is not None and starts[index] is None:
            starts[index] = cue["start"]
    if sum(s is not None for s in starts) < 0.6 * len(starts):
        return None
    starts.append(seconds)
    starts[0] = starts[0] or 0.0
    for i in range(1, len(starts) - 1):
        if starts[i] is None:
            after = next(j for j in range(i + 1, len(starts)) if starts[j] is not None)
            starts[i] = starts[i - 1] + (starts[after] - starts[i - 1]) / (after - i + 1)
    words, base = [], 0
    for segment in segments:
        for token, (a, b) in zip(segment["text"].split(), segment["word_map"]):
            words.append({"text": token, "start": round(starts[base + a], 3), "end": round(starts[min(base + b, len(starts) - 1)], 3)})
        base += len(segment["spoken"].split())
    return words
