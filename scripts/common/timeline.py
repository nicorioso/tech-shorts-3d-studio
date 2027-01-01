"""Construcción y consulta de la línea de tiempo central."""
from __future__ import annotations

import copy
import re
import unicodedata
from pathlib import Path

from .paths import StudioError, read_json
from .timecode import boundaries, to_frame, to_seconds
from .validation import require_valid

CONVENTION = "fotogramas enteros, base 0, intervalos [inicio, fin); Blender = linea - inicio_escena + 1"


def count_words(text: str) -> int:
    """Palabras habladas aproximadas. Una cifra se lee como varias palabras."""
    total = 0
    for token in re.findall(r"[^\s]+", text):
        digits = len(re.sub(r"\D", "", token))
        if digits:
            total += max(1, (digits + 1) // 2) + (1 if re.search(r"[A-Za-z%]", token) else 0)
        elif re.search(r"\w", token):
            total += 1
    return total


def word_budget(seconds: float, wpm: float, pauses: float = 0.0) -> int:
    """Palabras que caben en la duración, descontando pausas."""
    return max(0, int((seconds - pauses) * wpm / 60))


def estimate_beat(beat: dict, voice: dict) -> float:
    """Duración estimada de un beat a partir del texto y las pausas."""
    speech = count_words(beat["narration"]) * 60 / voice["wpm"]
    gap = voice["beat_gap_seconds"] if speech else 0
    return max(speech + gap + beat.get("pause_after", 0), beat.get("min_seconds", 0.5))


def build_timeline(script: dict, config: dict, project: str = "", voice: dict | None = None) -> dict:
    """Convierte beats en intervalos de fotogramas.

    voice: resultado de synthesize_voice.py; con él la duración real manda.
    Sin voz, los tiempos quedan marcados como 'estimated'.
    """
    fps, settings = config["video"]["fps"], config["voice"]
    clips = (voice or {}).get("beats", {})
    durations = []
    for beat in script["beats"]:
        clip = clips.get(beat["id"])
        if clip:
            durations.append(max(clip["seconds"] + settings["beat_gap_seconds"] + beat.get("pause_after", 0),
                                 beat.get("min_seconds", 0)))
        else:
            durations.append(estimate_beat(beat, settings))
    durations[-1] += settings["tail_seconds"]
    target = config["video"]["duration_seconds"]
    total = sum(durations)
    if not clips and 0.85 * target <= total <= target:
        # Ajuste leve: reparte el sobrante para llegar a la duración pedida.
        durations = [d * target / total for d in durations]
    spoken = [b for b in script["beats"] if b["narration"].strip()]
    status = "estimated"
    if clips:
        complete = all(b["id"] in clips for b in spoken)
        status = voice.get("timing_status", "measured") if complete else "estimated"
    frames = boundaries(durations, fps)
    beats = []
    for index, beat in enumerate(script["beats"]):
        start, end = frames[index], frames[index + 1]
        item = {k: v for k, v in beat.items() if k != "min_seconds"}
        item.update(start_frame=start, end_frame=end, start=to_seconds(start, fps), end=to_seconds(end, fps),
                    duration=to_seconds(end - start, fps))
        clip = clips.get(beat["id"])
        if clip:
            item.update(voice_file=clip["file"], voice_seconds=clip["seconds"])
            if clip.get("words"):
                item["words"] = clip["words"]
        beats.append(item)
    timeline = {"schema_version": 1, "project": project, "fps": fps, "total_frames": frames[-1],
                "duration": to_seconds(frames[-1], fps), "timing_status": status, "wpm": settings["wpm"],
                "convention": CONVENTION, "beats": beats}
    require_valid(timeline, "timeline")
    return timeline


def load_timeline(path: Path) -> dict:
    timeline = read_json(path)
    require_valid(timeline, "timeline", str(path))
    return timeline


def active_file(project: Path, name: str) -> Path:
    """Versión activa (editing/) o, si aún no existe, la editorial de origen."""
    source = {"timeline.json": "scripts", "scenes.json": "storyboard"}[name]
    for folder in ("editing", source):
        if (project / folder / name).is_file():
            return project / folder / name
    raise StudioError(f"Falta {source}/{name} en {project.name}")


def check_timeline(timeline: dict) -> list[dict]:
    """Problemas deterministas: huecos, solapamientos, duraciones y voz que no cabe."""
    issues, fps, cursor = [], timeline["fps"], 0
    def add(severity, beat, text):
        issues.append({"severity": severity, "beat": beat, "problem": text})
    seen = set()
    for beat in timeline["beats"]:
        name, start, end = beat["id"], beat["start_frame"], beat["end_frame"]
        if name in seen:
            add("ERROR", name, "identificador repetido")
        seen.add(name)
        if end <= start:
            add("ERROR", name, f"intervalo vacío o invertido [{start}, {end})")
        if start < cursor:
            add("ERROR", name, f"se solapa {cursor - start} fotogramas con el beat anterior")
        elif start > cursor:
            add("ERROR", name, f"hueco de {start - cursor} fotogramas antes del beat")
        cursor = max(cursor, end)
        for key, frame in (("start", start), ("end", end)):
            if key in beat and to_frame(beat[key], fps) != frame:
                add("ERROR", name, f"{key}={beat[key]} s no corresponde al fotograma {frame}")
        if beat.get("voice_seconds") and beat["voice_seconds"] > (end - start) / fps + 0.5 / fps:
            add("ERROR", name, "la narración dura más que el beat")
        words = beat.get("words", [])
        if any(w["end"] < w["start"] for w in words) or any(a["start"] > b["start"] for a, b in zip(words, words[1:])):
            add("ERROR", name, "marcas de palabras desordenadas")
    if cursor != timeline["total_frames"]:
        add("ERROR", "", f"total_frames={timeline['total_frames']} pero los beats terminan en {cursor}")
    return issues


def timed_words(timeline: dict, gap: float) -> list[dict]:
    """Palabras con tiempos absolutos. 'measured' indica si provienen del motor de voz."""
    result = []
    for beat in timeline["beats"]:
        text = beat["narration"].strip()
        if not text:
            continue
        start, end = beat["start_frame"] / timeline["fps"], beat["end_frame"] / timeline["fps"]
        if beat.get("words"):
            items = [{"text": w["text"], "start": start + w["start"], "end": start + w["end"], "measured": True} for w in beat["words"]]
        else:
            spoken = beat.get("voice_seconds") or max(0.3, end - start - gap - beat.get("pause_after", 0))
            tokens = text.split()
            weights = [len(re.sub(r"\W", "", t)) + 2 + (3 if t[-1] in ".!?…:;" else 1 if t[-1] == "," else 0) for t in tokens]
            cursor, items = start, []
            for token, weight in zip(tokens, weights):
                length = spoken * weight / sum(weights)
                items.append({"text": token, "start": cursor, "end": cursor + length, "measured": False})
                cursor += length
        for item in items:
            item["beat"], item["limit"] = beat["id"], end
        result += items
    return result


def plain(text: str) -> str:
    """Palabra sin acentos, signos ni mayúsculas, para comparar."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode())


def resolve_trigger(trigger: dict, words: list[dict], span: tuple[int, int], fps: int, where: str) -> int:
    """Fotograma de la línea de tiempo en que ocurre un disparador.

    {"word": "vacía", "occurrence": 1, "beat": "b03", "edge": "start", "offset": 0.1} busca la palabra hablada;
    {"seconds": 0.4} cuenta desde el inicio del plano y {"fraction": 0.5} usa su proporción.
    """
    offset = trigger.get("offset", 0)
    if "word" in trigger:
        wanted = plain(trigger["word"])
        found = [w for w in words if plain(w["text"]) == wanted and trigger.get("beat", w["beat"]) == w["beat"]]
        number = trigger.get("occurrence", 1)
        if len(found) < number:
            raise StudioError(f"{where}: la palabra '{trigger['word']}' (aparición {number}) no está en la narración: {' '.join(w['text'] for w in words)}")
        return round((found[number - 1][trigger.get("edge", "start")] + offset) * fps)
    if "seconds" in trigger:
        return span[0] + round((trigger["seconds"] + offset) * fps)
    if "fraction" in trigger:
        return span[0] + round(trigger["fraction"] * (span[1] - span[0]) + offset * fps)
    raise StudioError(f"{where}: el disparador necesita word, seconds o fraction")


def resolve_events(scene: dict, words: list[dict], fps: int) -> list[dict]:
    """Traduce los eventos del plano a animaciones y devuelve sus sonidos.

    Es idempotente: las animaciones que nacen de un evento llevan su identificador y se recalculan.
    """
    span, last = (scene["start_frame"], scene["end_frame"]), scene["blender_range"][1]
    inside = [w for w in words if w["beat"] in scene["beats"]]
    def fraction(frame: int) -> float:
        return round(min(1.0, max(0.0, (frame - span[0]) / max(1, last - 1))), 5)
    def window(item: dict, where: str) -> tuple[int, int]:
        start = resolve_trigger(item["trigger"], inside, span, fps, where) if "trigger" in item else span[0]
        end = resolve_trigger(item["until"], inside, span, fps, where) if "until" in item else start + round(item["duration"] * fps) if "duration" in item else span[0] + last - 1
        if end <= start or start >= span[1] or end <= span[0]:
            raise StudioError(f"{where}: intervalo vacío o fuera del plano ({start}-{end}, plano {span[0]}-{span[1]})")
        return start, end
    for index, move in enumerate(scene["camera"]["moves"]):
        if "trigger" in move or "until" in move or "duration" in move:
            start, end = window(move, f"{scene['id']}/cámara {index + 1}")
            move["from"], move["to"] = fraction(start), fraction(end)
    animations, sounds = [a for a in scene.get("animations", []) if "event" not in a], []
    for event in scene.get("events", []):
        where = f"{scene['id']}/{event['event_id']}"
        start, end = window(event, where)
        visual, audio = event.get("visual"), event.get("audio")
        if visual:
            item = {"type": visual["animation"], "event": event["event_id"], "from": fraction(start), "to": max(fraction(end), round(fraction(start) + 1 / max(1, last - 1), 5))}
            animations.append({**item, **{k: visual[k] for k in ("target", "targets", "ease", "params") if k in visual}})
        for sound in [audio] if isinstance(audio, dict) else audio or []:
            sounds.append({"event": event["event_id"], "scene": scene["id"], "name": sound["sfx"], "frame": max(0, start + round(sound.get("offset", 0) * fps)), "gain_db": sound.get("gain_db", 0), "seconds": sound.get("seconds", round((end - start) / fps, 3))})
    for index, text in enumerate(scene.get("on_screen", [])):
        start, end = window(text, f"{scene['id']}/texto {index + 1}")
        text["start_frame"], text["end_frame"] = max(span[0], start), min(span[1], end)
    if animations or "animations" in scene:
        scene["animations"] = animations
    return sounds


def scene_spans(timeline: dict) -> dict[str, dict]:
    """Intervalo de cada escena según sus beats; exige que sean consecutivos."""
    spans: dict[str, dict] = {}
    last = None
    for beat in timeline["beats"]:
        name = beat["scene"]
        if name not in spans:
            spans[name] = {"start_frame": beat["start_frame"], "end_frame": beat["end_frame"], "beats": [beat["id"]]}
        elif name != last:
            raise StudioError(f"La escena {name} aparece en beats no consecutivos")
        else:
            spans[name]["end_frame"] = beat["end_frame"]
            spans[name]["beats"].append(beat["id"])
        last = name
    return spans


def retime_scenes(draft: dict, timeline: dict) -> dict:
    """Aplica los tiempos de la línea de tiempo a las escenas.

    Una transición de N fotogramas añade N de cola ('handle') a la escena saliente,
    de modo que el solape del fundido no acorta el total.
    """
    parents, fps, scenes = scene_spans(timeline), timeline["fps"], []
    order = list(dict.fromkeys(scene.get("part_of", scene["id"]) for scene in draft["scenes"]))
    if order != list(parents):
        raise StudioError(f"Las escenas del storyboard {order} no coinciden con las del guion {list(parents)}")
    words = timed_words(timeline, timeline.get("beat_gap", 0.18))
    items = [copy.deepcopy(scene) for scene in draft["scenes"]]
    # Un plano con 'part_of' comparte la narración de su escena y empieza en 'start'
    starts = []
    for index, scene in enumerate(items):
        parent = parents[scene.get("part_of", scene["id"])]
        first = index == 0 or items[index - 1].get("part_of", items[index - 1]["id"]) != scene.get("part_of", scene["id"])
        inside = [w for w in words if w["beat"] in parent["beats"]]
        starts.append(parent["start_frame"] if first else resolve_trigger(scene["start"], inside, (parent["start_frame"], parent["end_frame"]), fps, scene["id"]))
    edges = [*starts, timeline["total_frames"]]
    for scene, start, end in zip(items, edges, edges[1:]):
        if end - start < 6:
            raise StudioError(f"{scene['id']}: el plano dura {end - start} fotogramas; revisa su 'start' y el del siguiente")
    sounds = []
    for index, scene in enumerate(items):
        start, end = edges[index], edges[index + 1]
        beats = [b["id"] for b in timeline["beats"] if b["start_frame"] < end and b["end_frame"] > start and b["id"] in parents[scene.get("part_of", scene["id"])]["beats"]]
        transition, handle = scene.get("transition_out", {"type": "cut"}), 0
        if transition["type"] != "cut" and index < len(items) - 1:
            limit = (edges[index + 2] - edges[index + 1]) // 2
            handle = min(max(1, to_frame(transition.get("seconds", 0.3), fps)), max(1, limit))
        item = {**scene, "start_frame": start, "end_frame": end, "beats": beats, "handle_frames": handle, "blender_range": [1, end - start + handle]}
        # Los eventos pueden escuchar cualquier palabra de la escena completa
        sounds += resolve_events(item, words, fps)
        scenes.append(item)
    result = {**draft, "schema_version": 1, "fps": fps, "total_frames": timeline["total_frames"], "scenes": scenes}
    if sounds or "sound_events" in draft:
        result["sound_events"] = sounds
    require_valid(result, "scenes")
    return result
