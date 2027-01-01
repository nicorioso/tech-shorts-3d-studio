"""Control de calidad objetivo de una narración terminada. No sustituye escucharla.

  validate_voice.py carpeta_con_voice-report.json     # o varias
Código de salida: 0 correcto, 2 hay algo que revisar.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from voice.engines.base import VoiceError, home, lab

CONFIG = Path(__file__).resolve().parents[1] / "config"


def check(measured: dict, clip: dict, loudness: dict, maximum_pause: int, alone: bool = True) -> list[tuple[str, bool, str]]:
    """Cada regla con su resultado y el dato medido."""
    allowed = max([maximum_pause, *(s["gap_ms"] for s in clip["segments"])]) + 40
    rising = [s for s, d in zip(measured.get("sentences", []), clip["segments"]) if "?" in d["text"]]
    # El nivel se fija por párrafo: cada escena conserva su intensidad relativa. Los clips muy cortos miden con menos precisión
    tolerance = 0.7 if alone and measured["seconds"] >= 3 else 3.0
    return [
        ("48 kHz", measured["sample_rate"] == 48000, f"{measured['sample_rate']} Hz"),
        ("sonoridad", abs(measured["loudness_lufs"] - loudness["target_lufs"]) <= tolerance, f"{measured['loudness_lufs']} LUFS"),
        ("pico real", measured["true_peak_dbtp"] <= loudness["true_peak_db"] + 0.3, f"{measured['true_peak_dbtp']} dBTP"),
        ("sin saturación", not measured["clipped_samples"], f"{measured['clipped_samples']} muestras"),
        ("sin clics", not measured["click_candidates"], f"{measured['click_candidates']} candidatos"),
        ("sin continua", abs(measured["dc_offset"]) < 0.002, str(measured["dc_offset"])),
        ("pausas", measured["longest_pause_ms"] <= allowed, f"máxima {measured['longest_pause_ms']} ms de {allowed}"),
        ("palabras", measured.get("word_match", 1) >= 0.95, f"{measured.get('word_match', 1):.0%} reconocidas" + (f", dudosas: {' '.join(measured['not_recognized'])}" if measured.get("not_recognized") else "")),
        ("preguntas", all(s.get("final_st", 0) > s.get("mean_st", 0) for s in rising), f"{len(rising)} preguntas: " + ", ".join(f"{s.get('final_st', 0) - s.get('mean_st', 0):+.1f} st" for s in rising))]


def validate(folder: Path) -> list[dict]:
    report = json.loads((folder / "voice-report.json").read_text(encoding="utf-8"))
    loudness = json.loads((CONFIG / "processing-presets.json").read_text(encoding="utf-8"))["loudness"]
    maximum = json.loads((CONFIG / "prosody-profiles.json").read_text(encoding="utf-8"))["pauses_ms"]["maximum"]
    with tempfile.TemporaryDirectory(prefix="ts_val_") as temp:
        job, output = Path(temp) / "job.json", Path(temp) / "out.json"
        job.write_text(json.dumps([{"file": str(folder / c["file"]), "text": " ".join(s["text"] for s in c["segments"])} for c in report["clips"]], ensure_ascii=False), encoding="utf-8")
        lab("analyze_voice.py", ["--job", job, "--whisper", home() / "models" / "whisper", "--output", output])
        measured = json.loads(output.read_text(encoding="utf-8"))
    return [{"clip": c["id"], "checks": [{"rule": r, "ok": ok, "detail": d} for r, ok, d in check(m, c, loudness, maximum, len(report["clips"]) == 1)]} for c, m in zip(report["clips"], measured)]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    bad = 0
    try:
        for folder in args.folders:
            for clip in validate(folder):
                failed = [c for c in clip["checks"] if not c["ok"]]
                bad += len(failed)
                print(f"{folder.name}/{clip['clip']}: {len(clip['checks']) - len(failed)}/{len(clip['checks'])} correctas" + "".join(f"\n  REVISAR {c['rule']}: {c['detail']}" for c in failed))
    except (VoiceError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 4 if str(exc).startswith("BLOQUEADO") else 1
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
