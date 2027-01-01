"""Narración por beat: voz local, grabaciones propias o una toma única.

Motores: studio (identidad vocal del módulo voice/), windows (OneCore), piper, espeak-ng,
files (audio/voice_src/<beat>.wav) y recording (una sola grabación, repartida por pausas:
alineación estimada). Con auto manda la voz elegida para el canal, si hay una.
Escribe audio/voice/<beat>.wav y audio/voice.json con duraciones reales.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.ffmpeg import ffmpeg
from common.logging_utils import run
from common.paths import StudioError, find_tool, read_json, sha256_data, write_json
from common.project import Project
from common.timeline import count_words

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from voice.engines.base import VoiceError
from voice.scripts import synthesize_voice as studio

AUDIO_TYPES = (".wav", ".mp3", ".m4a", ".flac", ".ogg")


def _powershell(job: dict, folder: Path, timeout: float) -> dict | list:
    job_file = write_json(folder / "job.json", {**job, "output": str(folder / "result.json")})
    run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", Path(__file__).with_name("windows_tts.ps1"), "-Job", job_file], timeout=timeout)
    return read_json(folder / "result.json")


def windows_voices() -> list[dict]:
    """Voces OneCore instaladas; vacío fuera de Windows."""
    if os.name != "nt":
        return []
    with tempfile.TemporaryDirectory(prefix="ts_") as temp:
        return _powershell({"list": True}, Path(temp), 60)


def piper_model() -> Path | None:
    value = os.environ.get("PIPER_MODEL")
    return Path(value) if value and Path(value).is_file() else None


def available_engines() -> dict[str, str]:
    """Motores locales utilizables y su detalle."""
    engines = {}
    if find_tool("piper") and piper_model():
        engines["piper"] = str(piper_model())
    spanish = [v["name"] for v in windows_voices() if v["language"].startswith("es")]
    if spanish:
        engines["windows"] = ", ".join(spanish)
    if find_tool("espeak-ng"):
        engines["espeak-ng"] = "es-419"
    return engines


def spoken_form(text: str, pronunciation: dict) -> tuple[str, list[tuple[int, int]]]:
    """Aplica reemplazos de pronunciación y devuelve el rango de cada palabra original."""
    output, ranges = "", []
    for token in text.split():
        core = re.match(r"^(\W*)(.*?)(\W*)$", token, re.S)
        said = core.group(1) + pronunciation.get(core.group(2), core.group(2)) + core.group(3)
        start = len(output) + (1 if output else 0)
        output += (" " if output else "") + said
        ranges.append((start, len(output)))
    return output, ranges


def map_words(text: str, ranges: list, cues: list[dict], seconds: float) -> list[dict]:
    """Asigna las marcas del motor a las palabras del guion original."""
    starts: dict[int, float] = {}
    for cue in cues:
        index = next((i for i, (a, b) in enumerate(ranges) if a <= cue["offset"] < b + 1), None)
        if index is not None:
            starts.setdefault(index, cue["start"])
    tokens = text.split()
    if len(starts) < 0.6 * len(tokens):
        return []
    known = sorted(starts) + [len(tokens)]
    starts[len(tokens)] = seconds
    if 0 not in starts:
        starts[0], known = 0.0, [0, *known]
    for a, b in zip(known, known[1:]):
        for i in range(a + 1, b):
            starts[i] = starts[a] + (starts[b] - starts[a]) * (i - a) / (b - a)
    return [{"text": w, "start": round(min(starts[i], seconds), 3), "end": round(min(starts[i + 1], seconds), 3)} for i, w in enumerate(tokens)]


def normalize_clip(source: Path, target: Path, log_dir: Path) -> float:
    """48 kHz mono sin silencio final. El inicio no se recorta para no mover las marcas."""
    tail = "areverse,silenceremove=start_periods=1:start_duration=0.02:start_threshold=-50dB,areverse"
    ffmpeg(["-i", source, "-af", f"aresample=48000,aformat=channel_layouts=mono,{tail}", "-c:a", "pcm_s16le", target], timeout=120, log_dir=log_dir)
    with wave.open(str(target)) as clip:
        seconds = clip.getnframes() / clip.getframerate()
    if seconds < 0.05:
        raise StudioError(f"La narración de {source.name} está vacía o en silencio")
    return round(seconds, 4)


def split_recording(source: Path, beats: list[dict], folder: Path, log_dir: Path) -> dict[str, Path]:
    """Reparte una toma única: proporción de palabras ajustada a la pausa más cercana."""
    probe = ffmpeg(["-i", source, "-af", "silencedetect=noise=-36dB:d=0.16", "-f", "null", "-"], timeout=300, log_dir=log_dir).stderr
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe)
    if not duration:
        raise StudioError(f"No se pudo leer la duración de {source}")
    total = int(duration[1]) * 3600 + int(duration[2]) * 60 + float(duration[3])
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.-]+)", probe)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", probe)]
    pauses = [(a + b) / 2 for a, b in zip(starts, ends) if 0.05 < a and b < total - 0.05]
    words = [max(1, count_words(b["narration"])) for b in beats]
    cuts, run_total = [0.0], 0
    for amount in words[:-1]:
        run_total += amount
        guess = total * run_total / sum(words)
        window = total / len(words) * 0.45
        near = [p for p in pauses if abs(p - guess) < window and p > cuts[-1] + 0.3]
        cuts.append(min(near, key=lambda p: abs(p - guess)) if near else guess)
    cuts.append(total)
    clips = {}
    for beat, a, b in zip(beats, cuts, cuts[1:]):
        clips[beat["id"]] = folder / f"{beat['id']}.wav"
        ffmpeg(["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", source, clips[beat["id"]]], timeout=120, log_dir=log_dir)
    return clips


def fingerprint(beat: dict, direction: dict, name: str, pronunciation: dict) -> str:
    """Huella de lo que cambia el sonido de un beat: texto, dirección, voz y pronunciación."""
    return sha256_data([beat["narration"], direction, name, pronunciation])[:16]


def reusable(project: Project, beats: list[dict], prints: dict[str, str]) -> dict:
    """Clips ya narrados que siguen valiendo. Cambiar la imagen o la mezcla nunca repite la voz."""
    file = project.path / "audio" / "voice.json"
    if not file.is_file():
        return {}
    known = read_json(file)
    report = project.path / "audio" / "voice-report.json"
    texts = {c["id"]: " ".join(s["text"] for s in c["segments"]) for c in read_json(report)["clips"]} if report.is_file() else {}
    kept = {}
    for beat in beats:
        clip = known.get("beats", {}).get(beat["id"])
        if not clip or not (project.path / clip["file"]).is_file():
            continue
        # Las narraciones anteriores a esta huella se reconocen por su texto
        same = clip["fingerprint"] == prints[beat["id"]] if "fingerprint" in clip else texts.get(beat["id"], "").split() == beat["narration"].split()
        if same:
            kept[beat["id"]] = {**clip, "fingerprint": prints[beat["id"]]}
    return kept


def archive(project: Project, beat: str) -> None:
    """Guarda la versión anterior de un clip antes de reemplazarlo."""
    current = project.path / "audio" / "voice" / f"{beat}.wav"
    if current.is_file():
        folder = project.path / "audio" / "voice_history"
        folder.mkdir(exist_ok=True)
        shutil.copyfile(current, folder / f"{beat}-{len(list(folder.glob(beat + '-*.wav'))) + 1:02d}.wav")


def adopt(project: Project, folder: Path, names: list[str]) -> None:
    """Pone en el proyecto frases de otra sesión (por ejemplo audio/alternates). La versión anterior queda en voice_history/."""
    report = read_json(folder / "voice-report.json")
    clips = {c["id"]: c for c in report["clips"]}
    target, direction_file = project.path / "audio", project.path / "audio" / "voice-direction.json"
    direction = read_json(direction_file) if direction_file.is_file() else {}
    beats = {b["id"]: b for b in read_json(project.path / "scripts" / "script.json")["beats"]}
    voice, current = read_json(target / "voice.json"), read_json(target / "voice-report.json")
    extra = project.config["voice"].get("pronunciation") or {}
    for name in names:
        clip = clips.get(name)
        if not clip or " ".join(s["text"] for s in clip["segments"]).split() != beats[name]["narration"].split():
            raise StudioError(f"{folder} no tiene una toma de {name} con el texto actual del guion")
        archive(project, name)
        shutil.copyfile(folder / clip["file"], target / "voice" / f"{name}.wav")
        direction[name] = {**direction.get(name, {}), "intent": clip["segments"][0]["intent"], "emphasis": list(dict.fromkeys(e for s in clip["segments"] for e in s["emphasis"]))}
        voice["beats"][name] = {"file": f"audio/voice/{name}.wav", "seconds": clip["seconds"], "words": clip["words"], "fingerprint": fingerprint(beats[name], direction[name], voice["voice"], extra)}
        current["clips"] = [clip if c["id"] == name else c for c in current["clips"]]
    write_json(direction_file, direction)
    write_json(target / "voice-report.json", current)
    finish(project, [b for b in beats.values() if b["narration"].strip()], voice)


def synthesize_studio(project: Project, beats: list[dict], name: str | None) -> dict:
    """Narra con un perfil de voice/. audio/voice-direction.json puede fijar intención y énfasis por beat."""
    name = name or studio.defaults()["active_profile"]
    if not name:
        raise StudioError("No hay una voz elegida: usa --voice <perfil> o voice/scripts/synthesize_voice.py --select <perfil>")
    direction_file = project.path / "audio" / "voice-direction.json"
    direction = read_json(direction_file) if direction_file.is_file() else {}
    extra = project.config["voice"].get("pronunciation") or {}
    prints = {b["id"]: fingerprint(b, direction.get(b["id"], {}), name, extra) for b in beats}
    kept_clips = reusable(project, beats, prints)
    pending = [b for b in beats if b["id"] not in kept_clips]
    if not pending:
        print("  voz: se reutiliza la narración existente")
        return {"schema_version": 1, "engine": "studio", "voice": name, "timing_status": "measured", "beats": kept_clips}
    print(f"  voz: se narran {', '.join(b['id'] for b in pending)}; el resto se reutiliza")
    blocks = [{**direction.get(b["id"], {}), "id": b["id"], "text": b["narration"]} for b in pending]
    target, kept = project.path / "audio" / "voice", project.path / "audio" / "voice_raw"
    kept.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ts_voz_") as temp:
        try:
            report = studio.speak(blocks, studio.profile(name), Path(temp), extra=extra)
        except VoiceError as exc:
            raise StudioError(str(exc)) from exc
        result = {"schema_version": 1, "engine": "studio", "voice": name, "timing_status": "measured", "beats": {}}
        made = {}
        for clip in report["clips"]:
            archive(project, clip["id"])
            shutil.copyfile(Path(temp) / clip["file"], target / f"{clip['id']}.wav")
            shutil.copyfile(Path(temp) / clip["raw"], kept / Path(clip["raw"]).name)
            made[clip["id"]] = {"file": f"audio/voice/{clip['id']}.wav", "seconds": clip["seconds"], "words": clip["words"], "fingerprint": prints[clip["id"]]}
            if clip["not_recognized"]:
                project.warn("voice", f"Escucha {clip['id']}: la comprobación no reconoció {' '.join(clip['not_recognized'])}")
        result["beats"] = {b["id"]: made.get(b["id"]) or kept_clips[b["id"]] for b in beats}
        previous = project.path / "audio" / "voice-report.json"
        if kept_clips and previous.is_file():
            report["clips"] = [c for c in read_json(previous)["clips"] if c["id"] in kept_clips] + report["clips"]
        write_json(previous, report)
    return result


def finish(project: Project, beats: list[dict], result: dict) -> dict:
    spoken = sum(b["seconds"] for b in result["beats"].values())
    result["words_per_minute"] = round(sum(count_words(b["narration"]) for b in beats) * 60 / spoken, 1)
    write_json(project.path / "audio" / "voice.json", result)
    return result


def synthesize(project: Project, engine: str = "auto", voice_name: str | None = None, recording: Path | None = None) -> dict | None:
    """Genera la narración. Devuelve None si no hay motor: la producción sigue con tiempos estimados."""
    config = project.config
    settings = config["voice"]
    beats = [b for b in read_json(project.path / "scripts" / "script.json")["beats"] if b["narration"].strip()]
    if not beats:
        return None
    pronunciation = {**settings.get("pronunciation", {})}
    if engine == "auto":
        engine = settings["engine"]
    if engine == "auto" and not recording and studio.defaults()["active_profile"]:
        engine, voice_name = "studio", voice_name if voice_name in studio.profiles() else None
    if recording:
        engine = "recording"
    if engine == "auto":
        engine = next(iter(available_engines()), "none")
    if engine == "none":
        return None
    target = project.path / "audio" / "voice"
    target.mkdir(parents=True, exist_ok=True)
    if engine == "studio":
        return finish(project, beats, synthesize_studio(project, beats, voice_name))
    result = {"schema_version": 1, "engine": engine, "voice": voice_name or settings["voice_name"], "timing_status": "measured", "beats": {}}
    with tempfile.TemporaryDirectory(prefix="ts_voz_") as temp:
        folder, cues, ranges, raw = Path(temp), {}, {}, {}
        said = {}
        for beat in beats:
            said[beat["id"]], ranges[beat["id"]] = spoken_form(beat["narration"], pronunciation)
        if engine == "windows":
            names = [v["name"] for v in windows_voices() if v["language"].startswith("es")]
            chosen = result["voice"] or next((n for n in names), None)
            if not chosen:
                raise StudioError("BLOQUEADO: no hay voces en español de Windows. Instálalas en Configuración > Hora e idioma > Voz")
            output = _powershell({"voice": chosen, "rate": 1.0 + settings["rate"] / 10, "items": [{"id": b["id"], "text": said[b["id"]], "wav": str(folder / f"{b['id']}.wav")} for b in beats]}, folder, config["timeouts"]["tts"])
            result["voice"] = output["voice"]
            cues = {item["id"]: item["cues"] for item in output["items"]}
            raw = {b["id"]: folder / f"{b['id']}.wav" for b in beats}
        elif engine in ("piper", "espeak-ng"):
            tool = find_tool(engine)
            if not tool or (engine == "piper" and not piper_model()):
                raise StudioError(f"BLOQUEADO: {engine} no está disponible" + (" (define PIPER_MODEL)" if engine == "piper" else ""))
            for beat in beats:
                text_file, wav = folder / f"{beat['id']}.txt", folder / f"{beat['id']}.wav"
                text_file.write_text(said[beat["id"]], encoding="utf-8")
                command = [tool, "--model", piper_model(), "--input-file", text_file, "--output_file", wav] if engine == "piper" else [tool, "-v", "es-419", "-s", str(settings["wpm"]), "-f", text_file, "-w", wav]
                run(command, timeout=config["timeouts"]["tts"], log_dir=project.log_dir)
                raw[beat["id"]] = wav
        elif engine == "files":
            source = project.path / "audio" / "voice_src"
            for beat in beats:
                found = [source / f"{beat['id']}{s}" for s in AUDIO_TYPES if (source / f"{beat['id']}{s}").is_file()]
                if not found:
                    raise StudioError(f"Falta la grabación {source / (beat['id'] + '.wav')}")
                raw[beat["id"]] = found[0]
        elif engine == "recording":
            if not recording or not recording.is_file():
                raise StudioError("Indica una grabación existente con --recording")
            raw = split_recording(recording, beats, folder, project.log_dir)
            result["timing_status"] = "aligned_estimate"
        else:
            raise StudioError(f"Motor de voz desconocido: {engine}")
        for beat in beats:
            name = beat["id"]
            seconds = normalize_clip(raw[name], target / f"{name}.wav", project.log_dir)
            entry = {"file": f"audio/voice/{name}.wav", "seconds": seconds}
            words = map_words(beat["narration"], ranges[name], cues.get(name, []), seconds)
            if words:
                entry["words"] = words
            result["beats"][name] = entry
    return finish(project, beats, result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", nargs="?")
    parser.add_argument("--root")
    parser.add_argument("--engine", default="auto", choices=("auto", "studio", "windows", "piper", "espeak-ng", "files", "none"))
    parser.add_argument("--voice")
    parser.add_argument("--recording", type=Path)
    parser.add_argument("--adopt", nargs="+", metavar=("CARPETA", "BEAT"), help="Usa frases ya sintetizadas en otra carpeta")
    parser.add_argument("--list", action="store_true", help="Muestra los motores y voces locales")
    args = parser.parse_args()
    if args.list:
        for name, detail in available_engines().items():
            print(f"{name}: {detail}")
        return 0
    if args.adopt:
        folder, *names = args.adopt
        adopt(Project.open(args.project, args.root), Path(folder), names)
        print(f"Frases reemplazadas: {', '.join(names)}. Las anteriores están en audio/voice_history/")
        return 0
    if not args.project:
        parser.error("indica un proyecto o --list")
    result = synthesize(Project.open(args.project, args.root), args.engine, args.voice, args.recording)
    if result is None:
        print("Sin motor de voz: se mantiene la línea de tiempo estimada.")
        return 0
    print(f"{result['engine']} ({result['voice'] or 's/n'}): {len(result['beats'])} beats, {sum(b['seconds'] for b in result['beats'].values()):.2f} s, {result['words_per_minute']} ppm")
    return 0


if __name__ == "__main__":
    main_guard(main)
