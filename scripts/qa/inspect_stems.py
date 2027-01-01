"""Claridad de la voz frente a música y efectos, frase por frase, en mono y solo en la banda del habla.

Simula la condición más difícil (un teléfono: mono y sin graves). Mide, no escucha.

  py qa/inspect_stems.py <proyecto>
"""
from __future__ import annotations

import argparse
import array
import math
import sys
import tempfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.ffmpeg import ffmpeg
from common.findings import finding
from common.paths import read_json, write_json
from common.project import Project
from common.timeline import active_file

MINIMUM_DB = {"music": 9.0, "events": 4.0}
RATE = 8000


def load(path: Path, folder: Path) -> array.array:
    target = folder / f"{path.stem}.wav"
    ffmpeg(["-i", path, "-af", f"highpass=f=300,lowpass=f=3400,aresample={RATE}", "-ac", "1", "-c:a", "pcm_s16le", target])
    with wave.open(str(target)) as clip:
        data = array.array("h")
        data.frombytes(clip.readframes(clip.getnframes()))
    return data


def level(data: array.array, start: float, end: float) -> float:
    part = data[int(start * RATE):int(end * RATE)]
    return 20 * math.log10(max(1e-6, math.sqrt(sum(s * s for s in part) / max(1, len(part))) / 32768))


def inspect(project: Project) -> tuple[list[dict], list[dict]]:
    timeline, stems = read_json(active_file(project.path, "timeline.json")), project.path / "audio" / "stems"
    rows, found = [], []
    with tempfile.TemporaryDirectory(prefix="ts_pistas_") as temp:
        tracks = {p.stem: load(p, Path(temp)) for p in sorted(stems.glob("*.wav"))}
    for beat in timeline["beats"]:
        if not beat.get("voice_file"):
            continue
        start = beat["start_frame"] / timeline["fps"]
        end = start + beat["voice_seconds"]
        voice = level(tracks["voice"], start, end)
        row = {"beat": beat["id"], "voice_db": round(voice, 1)}
        for name, data in tracks.items():
            if name == "voice":
                continue
            margin = round(voice - level(data, start, end), 1)
            row[f"over_{name}_db"] = margin
            if margin < MINIMUM_DB[name.split("-")[0]]:
                found.append(finding("WARNING", f"La voz queda poco por encima de {name}", scene=beat["scene"], check="stems", evidence=f"{margin} dB en {beat['id']}", solution="Baja music_lufs, event_gain_db o el gain_db del evento"))
        rows.append(row)
    levels = [r["voice_db"] for r in rows]
    if levels and max(levels) - min(levels) > 5:
        found.append(finding("WARNING", "La voz cambia de volumen entre frases", check="stems", evidence=f"{max(levels) - min(levels):.1f} dB"))
    write_json(project.path / "reports" / "qa-stems.json", {"rows": rows, "findings": found})
    return rows, found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    args = parser.parse_args()
    rows, found = inspect(Project.open(args.project, args.root))
    for row in rows:
        print("  ".join(f"{k} {v}" for k, v in row.items()))
    print(f"{len(found)} avisos" + "".join(f"\n  {f['problem']}: {f['evidence']}" for f in found))
    return 0


if __name__ == "__main__":
    main_guard(main)
