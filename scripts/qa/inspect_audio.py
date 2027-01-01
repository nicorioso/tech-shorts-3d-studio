"""Inspección de audio: loudness, pico real, recorte y silencios inesperados. Mide, no escucha."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_config, load_thresholds
from common.ffmpeg import ffmpeg, probe
from common.findings import finding, save
from common.paths import sha256_file
from common.timecode import short_time


def number(text: str, pattern: str) -> float | None:
    match = re.findall(pattern, text)
    return None if not match or "inf" in match[-1] or "nan" in match[-1] else float(match[-1])


def inspect(path: Path, settings: dict, *, quiet: list[tuple[float, float]] = (), log_dir: Path | None = None) -> tuple[dict, list[dict]]:
    """Devuelve (métricas, hallazgos). 'quiet' son intervalos donde el silencio está previsto."""
    limits = load_thresholds()["audio"]
    info = probe(path)
    if not info["audio"]:
        return {}, [finding("NOT_CHECKED", "El archivo no tiene pista de audio", check="audio")]
    log = ffmpeg(["-i", path, "-map", "0:a:0", "-af", f"ebur128=peak=true,astats=measure_perchannel=none,silencedetect=noise={limits['silence_db']}dB:d={limits['silence_min_seconds']}", "-f", "null", "-"], log_dir=log_dir).stderr
    summary = log[log.rindex("Summary:"):] if "Summary:" in log else ""
    metrics = {"duration": info["audio"]["duration"], "integrated_lufs": number(summary, r"I:\s+(\S+) LUFS"), "loudness_range": number(summary, r"LRA:\s+(\S+) LU"), "true_peak_dbtp": number(summary, r"Peak:\s+(\S+) dBFS"),
               "sample_peak_db": number(log, r"Peak level dB: (\S+)"), "flat_factor": number(log, r"Flat factor: (\S+)")}
    found = []
    level, peak = metrics["integrated_lufs"], metrics["true_peak_dbtp"]
    if level is None or level < -60:
        found.append(finding("ERROR", "La pista de audio está en silencio", check="loudness"))
    elif abs(level - settings["target_lufs"]) > limits["lufs_tolerance"]:
        found.append(finding("WARNING", f"Loudness {level:.1f} LUFS frente al objetivo interno de {settings['target_lufs']}", check="loudness", solution="Revisa las ganancias y repite la etapa audio"))
    if peak is not None and peak > settings["true_peak_db"] + limits["true_peak_margin_db"]:
        found.append(finding("ERROR" if peak > 0 else "WARNING", f"Pico real de {peak:.1f} dBTP por encima de {settings['true_peak_db']}", check="clipping", solution="Reduce true_peak_db o las ganancias"))
    if metrics["sample_peak_db"] is not None and metrics["sample_peak_db"] > -0.05 and (metrics["flat_factor"] or 0) > 1:
        found.append(finding("ERROR", "Recorte digital (clipping)", check="clipping", evidence=f"factor plano {metrics['flat_factor']}"))
    starts, ends = re.findall(r"silence_start: (-?[\d.]+)", log), re.findall(r"silence_end: ([\d.]+)", log)
    for index, start in enumerate(starts):
        a, b = max(0.0, float(start)), float(ends[index]) if index < len(ends) else metrics["duration"]
        planned = any(a >= x - 0.3 and b <= y + 0.3 for x, y in quiet)
        found.append(finding("INFO" if planned else "WARNING", f"Silencio {'previsto' if planned else 'inesperado'} de {b - a:.1f} s", timecode=short_time(a), check="silence", status="intentional" if planned else "open", solution="" if planned else "Comprueba la narración o añade música o ambiente"))
    return metrics, found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="WAV o video")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    metrics, found = inspect(args.audio, load_config()["audio"])
    if args.report:
        save(args.report, "audio", found, metrics=metrics, target_sha256=sha256_file(args.audio))
    for key, value in metrics.items():
        print(f"{key}: {value}")
    for item in found:
        print(f"{item['severity']:<12}{item['timecode']} {item['problem']}")
    return 1 if any(f["severity"] in ("ERROR", "BLOCKER") for f in found) else 0


if __name__ == "__main__":
    main_guard(main)
