"""Mezcla narración, música y efectos según la línea de tiempo, con ducking y normalización en dos pasadas."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.ffmpeg import ffmpeg, require_filter
from common.paths import StudioError, read_json, work_root, write_json
from common.project import Project
from common.timeline import active_file, load_timeline
from media import sound_library
from media.generate_sfx import EFFECTS, create as create_sfx

SUFFIXES = (".wav", ".mp3", ".flac", ".ogg", ".m4a")


def resolve_effect(project: Project, name: str, seconds: float | None = None) -> Path:
    """Efecto del proyecto (assets/audio/<nombre>.*) o, si no existe, sintetizado."""
    folder = project.path / "assets" / "audio"
    for suffix in SUFFIXES:
        if (folder / f"{name}{suffix}").is_file():
            return folder / f"{name}{suffix}"
    if name in sound_library.LIBRARY:
        timed = seconds if sound_library.LIBRARY[name][1] else None
        target = folder / "library" / f"{name}{f'_{timed:.2f}s' if timed else ''}.wav"
        return target if target.is_file() else sound_library.create(name, target, timed)
    if name not in EFFECTS:
        raise StudioError(f"Efecto desconocido: {name}. Disponibles: {', '.join([*sound_library.LIBRARY, *EFFECTS])}")
    return create_sfx(name, folder / f"{name}.wav", log_dir=project.log_dir)


def library_track(project: Project) -> Path | None:
    """Pista de la carpeta de música del usuario que menos tapa la voz.

    Compara, en cada archivo, la energía de la zona del habla (300-3400 Hz) con la total.
    """
    settings = project.config["audio"]
    folder = Path(settings["music_folder"])
    folder = folder if folder.is_absolute() else work_root() / folder
    files = sorted(f for f in folder.glob("*") if f.suffix.lower() in SUFFIXES) if folder.is_dir() else []
    if not files:
        return None
    wanted = settings.get("music_track", "")
    if wanted:
        chosen = next((f for f in files if wanted.lower() in f.name.lower()), None)
        if chosen is None:
            raise StudioError(f"No hay música que contenga '{wanted}' en {folder}: {', '.join(f.name for f in files)}")
        return chosen
    def mean(path: Path, extra: str) -> float:
        text = ffmpeg(["-t", "60", "-i", path, "-af", f"{extra}volumedetect", "-f", "null", "-"], log_dir=project.log_dir).stderr
        return float(re.search(r"mean_volume: (-?[\d.]+)", text)[1])
    scores = {f: round(mean(f, "highpass=f=300,lowpass=f=3400,") - mean(f, ""), 1) for f in files}
    best = min(files, key=scores.get)
    write_json(project.path / "assets" / "audio" / "music-choice.json", {"chosen": str(best), "voice_band_db": {f.name: s for f, s in scores.items()}, "rights": "Archivo aportado por el usuario; la skill no verifica sus derechos de uso"})
    return best


def find_music(project: Project, duration: float, requested: str | None) -> Path | None:
    """Música indicada, assets/audio/music.*, 'ambient' (sintetizada) o ninguna ('none')."""
    folder = project.path / "assets" / "audio"
    if requested == "none":
        return None
    if requested == "library":
        requested = None if (track := library_track(project)) is None else str(track)
    if requested == "original":
        target = folder / f"original_{int(duration) + 1}s.wav"
        return target if target.is_file() else sound_library.kitchen_groove(target, int(duration) + 1)
    if requested and requested != "ambient":
        path = Path(requested)
        if not path.is_file():
            raise StudioError(f"No existe la música {path}")
        return path
    if not requested:
        found = next((folder / f"music{s}" for s in SUFFIXES if (folder / f"music{s}").is_file()), None)
        if found:
            return found
    target = folder / f"ambient_{int(duration) + 1}s.wav"
    return target if target.is_file() else create_sfx("ambient", target, int(duration) + 1, project.log_dir)


def loudness(path: Path, settings: dict, log_dir: Path | None, extra: str = "") -> dict:
    """Mide con loudnorm (primera pasada)."""
    text = ffmpeg(["-i", path, "-af", f"loudnorm=I={settings['target_lufs']}:TP={settings['true_peak_db'] - 0.5}:LRA={settings['lra']}{extra}:print_format=json", "-f", "null", "-"], log_dir=log_dir).stderr
    return json.loads(text[text.rindex("{"):text.rindex("}") + 1])


def measure(path: Path, log_dir: Path | None = None) -> tuple[float, float]:
    """(LUFS integrados, pico real en dBTP)."""
    text = ffmpeg(["-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"], log_dir=log_dir).stderr
    tail = text[text.rindex("Summary:"):]
    return float(re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", tail)[1]), float(re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)[1])


def mix(project: Project, music: str | None = None, name: str = "mix") -> dict | None:
    """Genera audio/<name>.wav con la duración exacta y sus pistas en audio/stems/. None si no hay nada que mezclar."""
    require_filter("loudnorm", "sidechaincompress", "amix", "adelay", "alimiter")
    timeline = load_timeline(active_file(project.path, "timeline.json"))
    settings, fps, rate = project.config["audio"], timeline["fps"], project.config["audio"]["sample_rate"]
    samples = round(timeline["total_frames"] * rate / fps)
    duration = samples / rate
    inputs, filters, voices, effects, events = [], [], [], [], []
    def add(path: Path, *options) -> int:
        inputs.extend([*options, "-i", path])
        return sum(1 for item in inputs if item == "-i") - 1
    shape = f"aresample={rate},aformat=sample_fmts=fltp:channel_layouts=stereo"
    for beat in timeline["beats"]:
        start = round(beat["start_frame"] * rate / fps)
        if beat.get("voice_file"):
            index = add(project.path / beat["voice_file"])
            filters.append(f"[{index}:a]{shape},volume={settings['voice_gain_db']}dB,adelay={start}S:all=1[v{index}]")
            voices.append(f"[v{index}]")
        for effect in beat.get("sfx", []):
            index = add(resolve_effect(project, effect["name"]))
            offset = start + round(effect.get("at", 0) * rate)
            filters.append(f"[{index}:a]{shape},volume={settings['sfx_gain_db'] + effect.get('gain_db', 0)}dB,adelay={offset}S:all=1[e{index}]")
            effects.append(f"[e{index}]")
    try:
        sounds = read_json(active_file(project.path, "scenes.json")).get("sound_events", [])
    except StudioError:
        sounds = []
    for sound in sounds:
        gain, group = sound_library.level(sound["name"])
        index = add(resolve_effect(project, sound["name"], sound.get("seconds")))
        total_gain = settings["event_gain_db"] + gain + sound.get("gain_db", 0)
        filters.append(f"[{index}:a]{shape},volume={total_gain}dB,adelay={round(sound['frame'] * rate / fps)}S:all=1[s{index}]")
        events.append(f"[s{index}]")
    named = [b["music"] for b in timeline["beats"] if b.get("music") and b["music"].lower() not in ("none", "sin música", "—")]
    wants_music = music or (next((n for n in named if n in ("library", "original")), "ambient") if named else None)
    track = find_music(project, duration, wants_music) if wants_music else None
    buses = []
    def bus(labels: list[str], name: str):
        filters.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,apad=whole_len={samples},atrim=end_sample={samples}[{name}]")
        buses.append(f"[{name}]")
    if voices:
        bus(voices, "voice")
    if effects:
        bus(effects, "sfx")
    if events:
        bus(events, "events")
        if voices:
            # La voz manda: los efectos ceden un poco mientras se habla, sin perder su ataque
            buses[-1] = "[events_out]"
            buses[0] = "[voice_a]"
            filters.append("[voice]asplit=2[voice_a][voice_b]")
            filters.append("[events][voice_b]sidechaincompress=threshold=0.05:ratio=2.2:attack=8:release=180[events_out]")
    if track:
        index = add(track, "-stream_loop", "-1")
        # Cada canción viene a un volumen distinto: se iguala por sonoridad, no con una ganancia fija
        gain = settings["music_gain_db"] if track.name.startswith("ambient_") else round(settings["music_lufs"] - measure(track, project.log_dir)[0], 1)
        fade = min(settings["music_fade_out"], duration / 3)
        filters.append(f"[{index}:a]{shape},atrim=end_sample={samples},volume={gain}dB,afade=t=in:d={min(settings['music_fade_in'], duration / 3)},afade=t=out:st={duration - fade:.4f}:d={fade}[music0]")
        duck = settings["ducking"]
        if voices and duck["enabled"]:
            source, buses[0] = buses[0], "[voice_out]"
            filters.append(f"{source}asplit=2[voice_out][voice_key]")
            filters.append(f"[music0][voice_key]sidechaincompress=threshold={duck['threshold']}:ratio={duck['ratio']}:attack={duck['attack_ms']}:release={duck['release_ms']}[music]")
            buses.append("[music]")
        else:
            buses.append("[music0]")
    if not buses:
        return None
    folder = project.path / "audio"
    raw, final = folder / f"{name}_raw.wav", folder / f"{name}.wav"
    stems = {}
    for position, label in enumerate(list(buses)):
        stem = "voice" if label.startswith("[voice") else label.strip("[]").split("_")[0].rstrip("0")
        stems[stem] = folder / "stems" / (f"{stem}.wav" if name == "mix" or stem != "music" else f"{stem}-{name}.wav")
        filters.append(f"{label}asplit=2[bus{position}][stem{position}]")
        buses[position] = f"[bus{position}]"
    (folder / "stems").mkdir(parents=True, exist_ok=True)
    stem_outputs = [item for position, path in enumerate(stems.values()) for item in ("-map", f"[stem{position}]", "-ar", str(rate), "-c:a", "pcm_s16le", path)]
    filters.append(f"{''.join(buses)}amix=inputs={len(buses)}:normalize=0:duration=longest,alimiter=limit=0.95:level=0[out]")
    ffmpeg([*inputs, "-filter_complex", ";".join(filters), "-map", "[out]", "-ar", str(rate), "-c:a", "pcm_s24le", raw, *stem_outputs], log_dir=project.log_dir)
    first = loudness(raw, settings, project.log_dir)
    if first["input_i"] == "-inf" or float(first["input_i"]) < -65:
        normalize, normalized = "anull", False
    else:
        extra = ":".join(["", *(f"measured_{k}={first[v]}" for k, v in (("I", "input_i"), ("TP", "input_tp"), ("LRA", "input_lra"), ("thresh", "input_thresh"))), f"offset={first['target_offset']}", "linear=true"])
        normalize, normalized = f"loudnorm=I={settings['target_lufs']}:TP={settings['true_peak_db'] - 0.5}:LRA={settings['lra']}{extra}", True
    # loudnorm trabaja a 192 kHz: se devuelve a la frecuencia pedida y a la longitud exacta
    ffmpeg(["-i", raw, "-af", f"{normalize},aresample={rate},apad=whole_len={samples},atrim=end_sample={samples}", "-ar", str(rate), "-c:a", "pcm_s16le", final], log_dir=project.log_dir)
    raw.unlink()
    integrated, peak = measure(final, project.log_dir)
    result = {"file": f"audio/{name}.wav", "duration": duration, "samples": samples, "normalized": normalized, "integrated_lufs": integrated,
              "true_peak_dbtp": peak, "stems_lufs": {k: measure(p, project.log_dir)[0] for k, p in stems.items()}, "voice_clips": len(voices), "effects": len(effects) + len(events), "music": track.name if track else None, "timing_status": timeline["timing_status"]}
    write_json(folder / f"{name}.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("--root")
    parser.add_argument("--music", help="Archivo con licencia compatible, 'library' (carpeta de música), 'original', 'ambient' o 'none'")
    parser.add_argument("--name", default="mix", help="Nombre de la mezcla; 'mix' es la que usa el montaje")
    args = parser.parse_args()
    result = mix(Project.open(args.project, args.root), args.music, args.name)
    print("No hay voz, música ni efectos: el video quedará sin pista de audio." if result is None else f"{result['duration']:.2f} s · {result['integrated_lufs']} LUFS · pico {result['true_peak_dbtp']} dBTP")
    return 0


if __name__ == "__main__":
    main_guard(main)
