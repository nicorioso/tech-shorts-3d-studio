"""Mediciones acústicas objetivas de una o varias narraciones (no juzga si "suena bien").

Se ejecuta con el Python del entorno de voz (numpy, scipy, soundfile, parselmouth, pyloudnorm y,
con --text, faster-whisper). synthesize_voice.py y compare_voices.py lo invocan con ese entorno.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_text import speak

HOP = 0.01


def level_runs(y, rate, floor_db=-38.0, minimum=0.05):
    """Tramos de silencio y de voz según la energía relativa al máximo."""
    import numpy as np
    hop, size = int(rate * HOP), int(rate * 0.02)
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(y, (0, size)), size)[::hop]
    level = 20 * np.log10(np.sqrt((frames**2).mean(axis=1)) + 1e-9)
    active = level > np.percentile(level, 95) + floor_db + 6
    edges = np.flatnonzero(np.diff(np.concatenate(([0], active.view(np.int8), [0]))))
    spans = [[a * HOP, b * HOP] for a, b in zip(edges[::2], edges[1::2])]
    joined = []
    for a, b in spans:
        if joined and a - joined[-1][1] < minimum:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    return level, active, [(round(a, 3), round(min(b, len(y) / rate), 3)) for a, b in joined if b - a >= 0.03]


def semitones(values, reference):
    import numpy as np
    return 12 * np.log2(np.asarray(values) / reference)


def contour(times, pitch, start, end, reference):
    """Melodía de una frase: recorrido y dirección de su final, en semitonos."""
    import numpy as np
    inside = (times >= start) & (times <= end) & (pitch > 0)
    if inside.sum() < 8:
        return None
    t, st = times[inside], semitones(pitch[inside], reference)
    low, high = np.percentile(st, [5, 95])
    tail = t > t[-1] - 0.35
    slope = float(np.polyfit(t[tail], st[tail], 1)[0]) if tail.sum() > 4 else 0.0
    return {"range_st": round(float(high - low), 2), "mean_st": round(float(st.mean()), 2), "final_st": round(float(np.median(st[-5:])), 2),
            "final_slope_st_per_s": round(slope, 1), "ending": "asciende" if slope > 4 else "desciende" if slope < -4 else "sostenida"}


def plain(text):
    text = unicodedata.normalize("NFD", text.lower())
    return re.findall(r"[a-z0-9ñ]+", "".join(c for c in text if not unicodedata.combining(c)))


_MODELS = {}


def transcribe(audio, rate, model_dir):
    from faster_whisper import WhisperModel
    from scipy import signal
    audio = signal.resample_poly(audio, 16000, rate).astype("float32")
    if model_dir not in _MODELS:
        _MODELS[model_dir] = WhisperModel(str(model_dir), device="cpu", compute_type="int8", cpu_threads=6, local_files_only=True)
    segments, _ = _MODELS[model_dir].transcribe(audio, language="es", beam_size=5, word_timestamps=True, condition_on_previous_text=False, temperature=0.0)
    return [{"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3), "p": round(w.probability, 3)} for s in segments for w in s.words]


def align_words(text, heard, seconds):
    """Lleva los tiempos oídos a las palabras del guion; interpola las que no coinciden.

    Compara formas habladas, para que "32 GB" y "treinta y dos gigas" cuenten como lo mismo.
    """
    tokens = text.split()
    spoken, ranges = speak(text)
    wanted = ["".join(plain(w)) for w in spoken.split()]
    said, clock, whole = [], [], []
    for word in heard:
        # Whisper parte "M.2" o "6,000" en dos piezas: se vuelven a unir
        if whole and re.match(r"[.,]\d", word["text"]):
            whole[-1] = {**whole[-1], "text": whole[-1]["text"] + word["text"], "end": word["end"]}
        else:
            whole.append(word)
    heard = whole
    heard_text, heard_ranges = speak(" ".join(w["text"] for w in heard))
    heard_words = heard_text.split()
    for word, (a, b) in zip(heard, heard_ranges):
        size = b - a
        for k in range(size):
            if a + k < len(heard_words):
                said.append("".join(plain(heard_words[a + k])))
                clock.append((word["start"] + (word["end"] - word["start"]) * k / size, word["start"] + (word["end"] - word["start"]) * (k + 1) / size))
    times = [None] * len(wanted)
    for a, b, size in difflib.SequenceMatcher(None, wanted, said, autojunk=False).get_matching_blocks():
        for k in range(size):
            times[a + k] = clock[b + k]
    matched = [t is not None for t in times]
    for i, value in enumerate(times):
        if value is None:
            before = next((times[j][1] for j in range(i - 1, -1, -1) if times[j]), 0.0)
            after = next(((j, times[j][0]) for j in range(i + 1, len(times)) if times[j]), (len(times), seconds))
            step = max(0.0, after[1] - before) / (after[0] - i)
            times[i] = (before, before + step)
    words = [{"text": t, "start": round(times[a][0], 3), "end": round(times[min(b, len(times)) - 1][1], 3), "ok": all(matched[a:b])} for t, (a, b) in zip(tokens, ranges)]
    missed = [t for t, (a, b) in zip(tokens, ranges) if not all(matched[a:b])]
    return words, round(sum(matched) / max(1, len(matched)), 3), missed


def analyze(path: Path, text: str | None = None, whisper: Path | None = None) -> dict:
    import numpy as np
    import parselmouth
    import pyloudnorm
    import soundfile
    from parselmouth.praat import call
    from scipy import signal
    y, rate = soundfile.read(str(path), always_2d=True)
    y = y.mean(axis=1)
    seconds = len(y) / rate
    level, active, speech = level_runs(y, rate)
    gaps = [{"at": round(a[1], 3), "ms": round((b[0] - a[1]) * 1000)} for a, b in zip(speech, speech[1:])]
    talk = sum(b - a for a, b in speech)
    sound = parselmouth.Sound(y, rate)
    first = sound.to_pitch_ac(HOP, 60, pitch_ceiling=400).selected_array["frequency"]
    q1, q3 = np.percentile(first[first > 0], [25, 75])
    track = sound.to_pitch_ac(HOP, max(55, 0.7 * q1), pitch_ceiling=min(500, 1.9 * q3))
    times, pitch = track.xs(), track.selected_array["frequency"]
    voiced = pitch[pitch > 0]
    middle = float(np.median(voiced))
    meter = pyloudnorm.Meter(rate)
    oversampled = signal.resample_poly(y, 4, 1)
    freq, power = signal.welch(y, rate, nperseg=min(4096, len(y)))
    total = power.sum()
    share = lambda a, b: round(10 * float(np.log10(power[(freq >= a) & (freq < b)].sum() / total + 1e-12)), 1)
    jumps = np.abs(np.diff(y, 2))
    local = signal.medfilt(jumps, 31) + 1e-4
    harmonicity = sound.to_harmonicity_cc().values
    marks = call(sound, "To PointProcess (periodic, cc)", 60, 400)
    spoken = level[active]
    report = {
        "file": path.name, "sample_rate": rate, "seconds": round(seconds, 3),
        "speech_seconds": round(talk, 3), "silence_share": round(1 - talk / seconds, 3),
        "pauses": gaps, "longest_pause_ms": max((g["ms"] for g in gaps), default=0), "leading_silence_ms": round(speech[0][0] * 1000), "trailing_silence_ms": round((seconds - speech[-1][1]) * 1000),
        "f0": {"median_hz": round(middle, 1), "p5_hz": round(float(np.percentile(voiced, 5)), 1), "p95_hz": round(float(np.percentile(voiced, 95)), 1), "sd_semitones": round(float(semitones(voiced, middle).std()), 2)},
        "intensity_sd_db": round(float(spoken.std()), 2), "dynamic_range_db": round(float(np.percentile(spoken, 95) - np.percentile(spoken, 10)), 1),
        "loudness_lufs": round(float(meter.integrated_loudness(y)), 2), "true_peak_dbtp": round(20 * float(np.log10(np.abs(oversampled).max() + 1e-9)), 2),
        "clipped_samples": int((np.abs(y) >= 0.999).sum()), "dc_offset": round(float(y.mean()), 5),
        "click_candidates": int(((jumps > 0.12) & (jumps > 25 * local)).sum()),
        "bands_db": {"<120": share(0, 120), "120-500": share(120, 500), "500-2k": share(500, 2000), "2-5k": share(2000, 5000), "5-9k": share(5000, 9000), ">9k": share(9000, rate)},
        "hnr_db": round(float(np.mean(harmonicity[harmonicity > -200])), 1), "jitter_percent": round(100 * call(marks, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3), 2), "shimmer_percent": round(100 * call([sound, marks], "Get shimmer (local)", 0, 0, 0.0001, 0.02, 1.3, 1.6), 2)}
    if text:
        # Ritmo en palabras dichas: "6000 MT/s" son cinco, no dos
        count = len(speak(text)[0].split())
        report.update(words=count, wpm_total=round(count * 60 / seconds), wpm_speech=round(count * 60 / talk))
    if text and whisper:
        heard = transcribe(y, rate, whisper)
        words, score, missed = align_words(text, heard, seconds)
        report.update(heard=" ".join(w["text"] for w in heard), word_match=score, not_recognized=missed, word_times=words)
        sentences, start = [], 0
        for i, word in enumerate(words):
            if re.search(r"[.?!…]+[\"»]?$", word["text"]):
                part = words[start:i + 1]
                inside = [s for s in speech if s[1] > part[0]["start"] and s[0] < part[-1]["end"]]
                a, b = part[0]["start"], max(part[-1]["end"], min(inside[-1][1], part[-1]["end"] + 0.15) if inside else 0)
                melody = contour(times, pitch, a, b, middle)
                sentences.append({"text": " ".join(w["text"] for w in part), "start": a, "end": round(b, 3), "wpm": round(len(part) * 60 / max(0.1, b - a)), **(melody or {})})
                start = i + 1
        report["sentences"] = sentences
    return report


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    warnings.filterwarnings("ignore")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--text", help="Texto narrado: añade velocidad y, con --whisper, palabras y melodía por frase")
    parser.add_argument("--whisper", type=Path, help="Carpeta del modelo faster-whisper")
    parser.add_argument("--job", type=Path, help='JSON [{"file", "text"}] para analizar varias tomas con una sola carga')
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    items = json.loads(args.job.read_text(encoding="utf-8")) if args.job else [{"file": str(f), "text": args.text} for f in args.files]
    if not items:
        parser.error("indica al menos un archivo o --job")
    result = [analyze(Path(i["file"]), i.get("text"), args.whisper) for i in items]
    content = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(content, encoding="utf-8")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
