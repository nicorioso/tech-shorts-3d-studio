"""Edición y posproducción de una toma: pausas, prosodia, énfasis y cadena de audio a 48 kHz.

Nunca toca la toma original. Se ejecuta con el Python del entorno de voz. Un trabajo JSON describe
cada clip: {"raw", "output", "segments", "parts", "profile", "native": [...]}; "native" son los controles que
el motor ya aplicó por su cuenta, para no aplicarlos dos veces.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_voice import align_words, analyze, level_runs, transcribe
from prepare_text import speak

CONFIG = Path(__file__).resolve().parents[1] / "config"
LEAD, RELEASE, ONSET = 0.03, 0.07, 0.04


def remove_dc(y, rate):
    """Quita la continua sin desfase. Restar la media no basta: Raul solo la tiene mientras habla."""
    from scipy import signal
    return signal.sosfiltfilt(signal.butter(2, 35, "highpass", fs=rate, output="sos"), y)


def retime(y, rate, sentences, gaps_ms, inside_max_ms, tail_ms=120):
    """Ajusta las pausas entre frases y acorta las internas demasiado largas.

    Devuelve el audio, la función que traduce tiempos y el detalle de cada pausa.
    """
    import numpy as np
    level, _, speech = level_runs(y, rate)
    seconds = len(y) / rate
    cuts, notes = [], []
    for i, (now, after) in enumerate(zip(sentences, sentences[1:])):
        near = [(a[1], b[0]) for a, b in zip(speech, speech[1:]) if b[0] > now["end"] - 0.25 and a[1] < after["start"] + 0.25]
        if near:
            a, b = max(near, key=lambda g: g[1] - g[0])
            notes.append({"after": now["text"], "before_ms": round((b - a) * 1000), "target_ms": gaps_ms[i]})
        else:
            # Frases pegadas: se corta en el punto de menor energía
            lo, hi = int((now["end"] - 0.08) / 0.01), int((after["start"] + 0.08) / 0.01) + 1
            a = b = (lo + int(np.argmin(level[lo:hi]))) * 0.01
            notes.append({"after": now["text"], "before_ms": 0, "target_ms": gaps_ms[i]})
        # Las marcas pueden pasarse o quedarse cortas: el final y el inicio reales los da la energía
        if near and a > now["start"] + 0.1:
            now["end"], after["start"] = a + 0.01, b - 0.01
        else:
            now["end"], after["start"] = min(now["end"], a + 0.02), max(after["start"], b - 0.02)
        cuts.append((a, b, gaps_ms[i] / 1000))
    for a, b in zip(speech, speech[1:]):
        if (b[0] - a[1]) * 1000 > inside_max_ms and not any(c[0] < b[0] and c[1] > a[1] for c in cuts):
            cuts.append((a[1], b[0], inside_max_ms / 1000))
    sentences[-1]["end"] = max(sentences[-1]["start"] + 0.1, speech[-1][1])
    cuts.sort()
    spans, start = [], max(0.0, speech[0][0] - LEAD)
    for a, b, gap in cuts:
        # La pausa pedida incluye la cola y el ataque que se conservan alrededor del corte
        keep = min(1.0, gap / (RELEASE + ONSET)) if b > a else 0
        end, resume = min(a + RELEASE * keep, (a + b) / 2), max(b - ONSET * keep, (a + b) / 2)
        spans.append((start, end, max(0.0, gap - (end - a) - (b - resume))))
        start = resume
    spans.append((start, min(seconds, speech[-1][1] + tail_ms / 1000), 0.0))
    pieces, table, cursor = [], [], 0.0
    for a, b, gap in spans:
        part = y[int(a * rate):int(b * rate)].copy()
        fade_in, fade_out = min(len(part) // 2, int(0.006 * rate)), min(len(part) // 2, int(0.012 * rate))
        if fade_in:
            part[:fade_in] *= np.linspace(0, 1, fade_in)
            part[-fade_out:] *= np.linspace(1, 0, fade_out)
        pieces += [part, np.zeros(int(gap * rate))]
        table.append((a, b, cursor))
        cursor += (len(part) + int(gap * rate)) / rate

    def moved(t):
        for a, b, at in table:
            if t <= b:
                return round(at + max(0.0, t - a), 4)
        return round(cursor, 4)
    return np.concatenate(pieces), moved, notes


def ending(times, st, phrase, cadence):
    """Lleva el final de la frase al tono pedido (en semitonos sobre la media) y corrige solo lo que falta."""
    import numpy as np
    goal = cadence.get("question_st" if phrase["question"] else "statement_st")
    inside = (times >= phrase["start"]) & (times <= phrase["end"] + 0.08)
    if goal is None or inside.sum() < 8:
        return
    last = times[inside][-1]
    final = float(np.median(st[inside & (times > last - 0.1)]))
    missing = goal - final + float(st[inside].mean())
    missing = max(0.0, missing) if phrase["question"] else min(0.0, missing)
    missing = float(np.clip(missing, -cadence.get("limit_st", 6), cadence.get("limit_st", 6)))
    start = max(phrase["start"], last - max(0.22, min(0.45, last - phrase["last"]["start"])))
    bend = np.clip((times - start) / max(0.05, last - 0.05 - start), 0, 1)
    st[inside] += missing * (bend[inside] ** 1.6)


def pace_and_pitch(y, rate, words, settings):
    """Corrige la deriva entre tomas: frena lo que va demasiado rápido y acerca el tono al de la voz elegida."""
    import numpy as np
    import parselmouth
    change = {"speed": 1.0, "pitch_st": 0.0}
    spoken = sum(b - a for a, b in level_runs(y, rate)[2])
    pace = len(speak(" ".join(w["text"] for w in words))[0].split()) * 60 / max(0.5, spoken)
    if settings.get("max_speech_wpm") and pace * settings.get("speed", 1.0) > settings["max_speech_wpm"]:
        change["speed"] = settings["max_speech_wpm"] / (pace * settings.get("speed", 1.0))
    if settings.get("f0_anchor_hz"):
        pitch = parselmouth.Sound(y, rate).to_pitch_ac(0.01, 60, pitch_ceiling=350).selected_array["frequency"]
        away = 12 * math.log2(settings["f0_anchor_hz"] / float(np.median(pitch[pitch > 0])))
        # Dentro de un semitono es variación natural; el resto se corrige en parte
        if abs(away) > 1:
            change["pitch_st"] = math.copysign(min(2.5, 0.7 * (abs(away) - 1) + 0.3), away)
    return change


def shape(y, rate, segments, words, settings, native):
    """Prosodia con PSOLA (Praat): melodía, velocidad por frase y énfasis en un único paso.

    Solo actúa sobre lo que el motor no controla. Con todo en neutro devuelve el audio intacto.
    """
    import numpy as np
    import parselmouth
    from parselmouth.praat import call
    follow = settings.get("follow_intent", 0.0)
    neutral = {"speed": 1.0, "pitch_st": 0.0, "range": 1.0}
    plan, index = [], 0
    for segment in segments:
        count = len(segment["text"].split())
        part = words[index:index + count]
        index += count
        values = {k: neutral[k] + (segment[k] - neutral[k]) * follow for k in neutral if k not in native}
        speed = values.get("speed", 1.0) * settings.get("speed", 1.0)
        plan.append({"start": part[0]["start"], "end": part[-1]["end"], "speed": max(0.88, min(1.15, speed)), "pitch": values.get("pitch_st", 0.0) + settings.get("pitch_st", 0.0),
                     "range": values.get("range", 1.0) * settings.get("range", 1.0), "strength": segment["emphasis_strength"], "words": [w for w in part if w.get("stress")], "question": segment["question"], "last": part[-1]})
    anchor = pace_and_pitch(y, rate, words, settings)
    for p in plan:
        p["speed"], p["pitch"] = max(0.84, min(1.15, p["speed"] * anchor["speed"])), p["pitch"] + anchor["pitch_st"]
    lift = 0.0 if "emphasis" in native else settings.get("emphasis_pitch_st", 0.0)
    style = settings.get("stylize", 0.0)
    cadence = settings.get("cadence", {})
    if not style and not lift and not cadence and anchor == {"speed": 1.0, "pitch_st": 0.0} and all(abs(p["speed"] - 1) < 0.005 and abs(p["pitch"]) < 0.05 and abs(p["range"] - 1) < 0.01 for p in plan):
        return y, lambda t: t, False
    # Praat usa azar al resintetizar: con semilla fija la misma toma da siempre el mismo audio
    parselmouth.praat.run("random_initializeWithSeedUnsafelyButPredictably (1)")
    sound = parselmouth.Sound(y, rate)
    guess = sound.to_pitch_ac(0.01, 60, pitch_ceiling=400).selected_array["frequency"]
    q1, q3 = np.percentile(guess[guess > 0], [25, 75])
    floor, ceiling = max(55, 0.7 * q1), min(500, 1.9 * q3)
    change = call(sound, "To Manipulation", 0.01, floor, ceiling)
    tier = call(change, "Extract pitch tier")
    count = call(tier, "Get number of points")
    times = np.array([call(tier, "Get time from index", i + 1) for i in range(count)])
    values = np.array([call(tier, "Get value at index", i + 1) for i in range(count)])
    middle = float(np.median(values))
    st = 12 * np.log2(values / middle)
    if style:
        # Melodía por tramos rectos: conserva la intención y quita el temblor humano fino
        smooth = call(tier, "Copy", "liso")
        call(smooth, "Stylize", 1.5, "Semitones")
        straight = np.array([call(smooth, "Get value at time", float(t)) for t in times])
        st = (1 - style) * st + style * 12 * np.log2(straight / middle)
    duration = call(change, "Extract duration tier")
    clock = [(0.0, 1.0)]
    for p in plan:
        inside = (times >= p["start"] - 0.02) & (times <= p["end"] + 0.06)
        st[inside] = st[inside] * p["range"] + p["pitch"]
        for word in p["words"]:
            span = max(0.08, word["end"] - word["start"])
            bell = np.clip((times - word["start"]) / span, 0, 1)
            st += lift * p["strength"] * np.sin(np.pi * bell) ** 2
        ending(times, st, p, cadence)
        clock += [(p["start"], 1.0), (p["start"] + 0.005, 1 / p["speed"]), (p["end"], 1 / p["speed"]), (p["end"] + 0.005, 1.0)]
    total = len(y) / rate
    clock = sorted({round(min(t, total), 4): v for t, v in [*clock, (total, 1.0)]}.items())
    for t, v in clock:
        call(duration, "Add point", t, v)
    fresh = call("Create PitchTier", "nuevo", 0.0, total)
    for t, v in zip(times, st):
        call(fresh, "Add point", float(t), float(middle * 2 ** (v / 12)))
    call([change, fresh], "Replace pitch tier")
    call([change, duration], "Replace duration tier")
    result = call(change, "Get resynthesis (overlap-add)").values[0]

    def moved(t):
        out = 0.0
        for (a, va), (b, vb) in zip(clock, clock[1:]):
            if t <= a:
                break
            stop = min(t, b)
            v_stop = va + (vb - va) * (stop - a) / max(1e-9, b - a)
            out += (stop - a) * (va + v_stop) / 2
        return round(out, 4)
    return result, moved, True


def accent(y, rate, segments, words, settings, native):
    """Volumen: nivel por intención y pequeño realce de las palabras enfatizadas, con rampas suaves."""
    import numpy as np
    gain, index, ramp = np.zeros(len(y)), 0, max(1, int(0.025 * rate))
    follow, boost = settings.get("follow_intent", 0.0), settings.get("emphasis_db", 0.0)
    for segment in segments:
        count = len(segment["text"].split())
        part = words[index:index + count]
        index += count
        a, b = int(max(0, part[0]["start"] - 0.05) * rate), int((part[-1]["end"] + 0.1) * rate)
        if "level_db" not in native:
            gain[a:b] += segment["level_db"] * follow
        for word in part:
            if word.get("stress") and boost:
                gain[int(word["start"] * rate):int(word["end"] * rate)] += boost * segment["emphasis_strength"]
    if not gain.any():
        return y
    kernel = np.hanning(2 * ramp + 1)
    gain = np.convolve(np.pad(gain, ramp, mode="edge"), kernel / kernel.sum(), mode="valid")
    return y * 10 ** (gain / 20)


def build_chain(steps, measured):
    """Filtros de FFmpeg para los pasos cuya condición se cumple."""
    filters, applied, skipped = [], [], []
    bands = measured["bands_db"]
    sibilance = bands["5-9k"] - bands["2-5k"]
    for step in steps:
        when, reason = step.get("when", {}), ""
        if "sibilance_above_db" in when and sibilance <= when["sibilance_above_db"]:
            reason = f"sibilancia {sibilance:.1f} dB, por debajo de {when['sibilance_above_db']}"
        if "dynamic_range_above_db" in when and measured["dynamic_range_db"] <= when["dynamic_range_above_db"]:
            reason = f"rango dinámico {measured['dynamic_range_db']} dB, ya controlado"
        if reason:
            skipped.append({"type": step["type"], "reason": reason})
            continue
        kind = step["type"]
        if kind == "highpass":
            filters.append(f"highpass=f={step['hz']}:poles=2")
        elif kind == "eq":
            filters.append(f"equalizer=f={step['hz']}:t=q:w={step['q']}:g={step['gain_db']}")
        elif kind == "deesser":
            filters.append(f"deesser=i={step['intensity']}:m=0.5:f=0.5")
        elif kind == "compressor":
            filters.append(f"acompressor=threshold={step['threshold_db']}dB:ratio={step['ratio']}:attack={step['attack_ms']}:release={step['release_ms']}:knee=6")
        elif kind == "saturation":
            filters.append(f"asoftclip=type=tanh:threshold={1 - 0.5 * step['amount']:.3f}:oversample=4")
        else:
            raise ValueError(f"Paso de procesado desconocido: {kind}")
        applied.append(step)
    return filters, applied, skipped


def ffmpeg(arguments):
    tool = shutil.which("ffmpeg")
    if not tool:
        raise RuntimeError("BLOQUEADO: FFmpeg no está en el PATH")
    result = subprocess.run([tool, "-hide_banner", "-nostdin", "-y", *map(str, arguments)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if result.returncode:
        raise RuntimeError(f"FFmpeg falló: {result.stderr[-600:]}")
    return result.stderr


def loudness(path, chain="anull"):
    tail = ffmpeg(["-i", path, "-af", f"{chain},ebur128=peak=true", "-f", "null", "-"])[-1500:]
    return float(re.search(r"I:\s+(-?[\d.]+) LUFS", tail)[1]), float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)[1])


def master(source, target, steps, measured, target_lufs, true_peak):
    """Cadena de filtros, ganancia lineal al nivel pedido y limitador solo si hace falta."""
    filters, applied, skipped = build_chain(steps, measured)
    chain = ",".join(["aresample=48000:resampler=swr:filter_size=64", *filters])
    level, peak = loudness(source, chain)
    gain = target_lufs - level
    limit = ""
    if peak + gain > true_peak:
        # El limitador trabaja a 4x para respetar el pico real entre muestras
        limit = f",aresample=192000,alimiter=limit={10 ** ((true_peak - 0.3) / 20):.4f}:attack=3:release=60:level=disabled,aresample=48000"
        for _ in range(3):
            now, _ = loudness(source, f"{chain},volume={gain:.3f}dB{limit}")
            if abs(target_lufs - now) < 0.1:
                break
            gain += target_lufs - now
        applied.append({"type": "limiter", "true_peak_db": true_peak, "over_db": round(peak + gain - true_peak, 1)})
    ffmpeg(["-i", source, "-af", f"{chain},volume={gain:.3f}dB{limit}", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s24le", target])
    return {"applied": applied, "skipped": skipped, "gain_db": round(gain, 2)}


def mark_stress(words, segments):
    """Señala en las palabras visibles las que el guion pide enfatizar."""
    bare = lambda s: re.sub(r"^\W+|\W+$", "", s.lower())
    index = 0
    for segment in segments:
        tokens = [bare(t) for t in segment["text"].split()]
        for phrase in segment["emphasis"]:
            target = [bare(t) for t in phrase.split()]
            for k in range(len(tokens) - len(target) + 1):
                if tokens[k:k + len(target)] == target:
                    for j in range(len(target)):
                        words[index + k + j]["stress"] = True
                    break
        index += len(tokens)
    return words


def process(job, whisper):
    import soundfile
    presets = json.loads((CONFIG / "processing-presets.json").read_text(encoding="utf-8"))
    raw, output, segments, settings = Path(job["raw"]), Path(job["output"]), job["segments"], job["profile"]
    native = set(job.get("native", []))
    y, rate = soundfile.read(str(raw), always_2d=True)
    y = y.mean(axis=1)
    y = remove_dc(y, rate)
    text = " ".join(s["text"] for s in segments)
    if job.get("words"):
        words = [dict(w) for w in job["words"]]
    else:
        words, _, _ = align_words(text, transcribe(y, rate, whisper), len(y) / rate)
    mark_stress(words, segments)
    sentences, index = [], 0
    for segment in segments:
        part = words[index:index + len(segment["text"].split())]
        index += len(part)
        sentences.append({"text": segment["text"], "start": part[0]["start"], "end": part[-1]["end"], "words": part})
    y, moved, pauses = retime(y, rate, sentences, [s["gap_ms"] for s in segments[:-1]], settings.get("inside_max_ms", 160), settings.get("tail_ms", 120))
    for sentence in sentences:
        sentence["words"][0]["start"], sentence["words"][-1]["end"] = sentence["start"], sentence["end"]
    words = [{**w, "start": moved(w["start"]), "end": moved(w["end"])} for w in words]
    y, moved, used = shape(y, rate, segments, words, settings, native)
    words = [{**w, "start": moved(w["start"]), "end": moved(w["end"])} for w in words]
    y = accent(y, rate, segments, words, settings, native)
    middle = output.with_suffix(".edit.wav")
    soundfile.write(str(middle), y * min(1.0, 0.98 / max(1e-9, abs(y).max())), rate, subtype="FLOAT")
    try:
        measured = analyze(middle)
        target = {**presets["loudness"], **settings.get("loudness", {})}
        chain = master(middle, output, presets["presets"][settings.get("preset", "clean")]["steps"], measured, target["target_lufs"], target["true_peak_db"])
    finally:
        middle.unlink(missing_ok=True)
    return {"parts": split(output, job["parts"], segments, words, len(y) / rate), "pauses": pauses, "psola": used, "chain": chain}


def split(whole, parts, segments, words, limit):
    """Separa el párrafo en sus bloques por la mitad de las pausas y pone a cero los tiempos de cada uno."""
    import soundfile
    y, rate = soundfile.read(str(whole))
    total, spans, index = {}, [], 0
    for segment in segments:
        total[segment["block"]] = total.get(segment["block"], 0) + len(segment["text"].split())
    for part in parts:
        spans.append(words[index:index + total[part["id"]]])
        index += total[part["id"]]
    result = []
    for k, (part, own) in enumerate(zip(parts, spans)):
        start = 0.0 if k == 0 else max(own[0]["start"] - 0.05, (spans[k - 1][-1]["end"] + own[0]["start"]) / 2)
        end = limit if k == len(parts) - 1 else min(own[-1]["end"] + 0.12, (own[-1]["end"] + spans[k + 1][0]["start"]) / 2)
        clip = y[int(start * rate):int(end * rate)].copy()
        fade = min(len(clip) // 2, int(0.004 * rate))
        ramp = [i / fade for i in range(fade)]
        clip[:fade] *= ramp
        clip[-fade:] *= ramp[::-1]
        soundfile.write(part["output"], clip, rate, subtype="PCM_24")
        seconds = len(clip) / rate
        inside = lambda t: round(min(max(0.0, t - start), seconds), 3)
        result.append({"id": part["id"], "output": part["output"], "seconds": round(seconds, 4), "word_match": round(sum(w.get("ok", True) for w in own) / len(own), 3), "not_recognized": [w["text"] for w in own if not w.get("ok", True)],
                       "words": [{"text": w["text"], "start": inside(w["start"]), "end": inside(w["end"])} for w in own]})
    return result


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job", type=Path, help='JSON {"clips": [...], "output": informe}')
    parser.add_argument("--whisper", type=Path)
    args = parser.parse_args()
    job = json.loads(args.job.read_text(encoding="utf-8"))
    report = [process(clip, args.whisper) for clip in job["clips"]]
    Path(job["output"]).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
