"""Junta varias voces al mismo volumen para escucharlas seguidas y mide cada una.

  compare_voices.py trabajo.json
Trabajo: {"text", "output", "lufs", "voices": [{"id", "name", "file", "raw"}]}. Escribe comparison.wav,
comparison-timestamps.md y acoustic-analysis.json en la carpeta "output".
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from voice.engines.base import VoiceError, home, lab

GAP = 1.0


def run(arguments: list) -> str:
    result = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *map(str, arguments)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if result.returncode:
        raise VoiceError(f"FFmpeg falló: {result.stderr[-500:]}")
    return result.stderr


def level(path: Path, target: float, output: Path) -> float:
    """Ganancia lineal, sin tocar la dinámica, hasta la sonoridad común."""
    gain = target - float(run(["-i", path, "-af", "ebur128", "-f", "null", "-"]).rsplit("I:", 1)[1].split("LUFS")[0])
    run(["-i", path, "-af", f"volume={gain:.3f}dB", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s24le", output])
    return round(gain, 2)


def stamp(seconds: float) -> str:
    return f"{int(seconds // 60):02d}:{seconds % 60:05.2f}"


def compare(job: dict) -> dict:
    output = Path(job["output"])
    target = job.get("lufs", -18)
    with tempfile.TemporaryDirectory(prefix="ts_cmp_") as temp:
        folder, rows, cursor, frames = Path(temp), [], 0.0, []
        for n, voice in enumerate(job["voices"]):
            leveled = folder / f"{n}.wav"
            gain = level(Path(voice["file"]), target, leveled)
            with wave.open(str(leveled)) as clip:
                seconds, parameters = clip.getnframes() / clip.getframerate(), clip.getparams()
                frames.append(clip.readframes(clip.getnframes()))
            rows.append({**voice, "start": round(cursor, 3), "end": round(cursor + seconds, 3), "matched_gain_db": gain})
            cursor += seconds + GAP
        with wave.open(str(output / "comparison.wav"), "wb") as mixed:
            mixed.setparams(parameters)
            mixed.writeframes((b"\0" * int(GAP * parameters.framerate) * parameters.sampwidth).join(frames))
        listed = [(v, kind, v[key]) for v in job["voices"] for kind, key in (("final", "file"), ("sin procesar", "raw")) if v.get(key)]
        request, answer = folder / "job.json", folder / "out.json"
        request.write_text(json.dumps([{"file": path, "text": job["text"]} for _, _, path in listed], ensure_ascii=False), encoding="utf-8")
        lab("analyze_voice.py", ["--job", request, "--whisper", home() / "models" / "whisper", "--output", answer])
        measured = json.loads(answer.read_text(encoding="utf-8"))
    analysis = {"text": job["text"], "comparison_lufs": target, "note": "Mediciones acústicas. No indican por sí solas si una voz suena natural o agradable.", "voices": {}}
    for (voice, kind, _), data in zip(listed, measured):
        analysis["voices"].setdefault(voice["id"], {"name": voice["name"]})[kind] = data
    (output / "acoustic-analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Guía de tiempos de comparison.wav", "", f"Todas las voces están a {target} LUFS, con {GAP:.0f} s de silencio entre ellas, sin música ni efectos.", "", "| Inicio | Fin | Voz |", "|---|---|---|"]
    lines += [f"| {stamp(r['start'])} | {stamp(r['end'])} | {r['name']} |" for r in rows]
    (output / "comparison-timestamps.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"rows": rows, "analysis": analysis}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job", type=Path)
    args = parser.parse_args()
    try:
        result = compare(json.loads(args.job.read_text(encoding="utf-8")))
    except VoiceError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 4 if str(exc).startswith("BLOQUEADO") else 1
    for row in result["rows"]:
        print(f"{stamp(row['start'])} {row['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
