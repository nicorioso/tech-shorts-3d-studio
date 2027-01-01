"""Inspección técnica de un video: formato, fotogramas, negros y congelamientos."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_thresholds
from common.ffmpeg import ffmpeg, probe, require_filter
from common.findings import finding, save
from common.paths import StudioError, sha256_file
from common.timecode import short_time


def has_faststart(path: Path) -> bool:
    """El átomo moov precede a mdat."""
    import struct
    with open(path, "rb") as handle:
        while header := handle.read(8):
            if len(header) < 8:
                return False
            size, kind = struct.unpack(">I4s", header)
            if kind in (b"moov", b"mdat"):
                return kind == b"moov"
            if size == 1:
                handle.seek(struct.unpack(">Q", handle.read(8))[0] - 16, 1)
            elif size < 8:
                return False
            else:
                handle.seek(size - 8, 1)
    return False


def flat_frames(path: Path, minimum: float, fades, fps: float, log_dir=None) -> list[dict]:
    """Fotogramas de un solo color fuera de los fundidos previstos: el destello que deja una transición mal elegida."""
    require_filter("entropy", "metadata")
    log = ffmpeg(["-i", path, "-map", "0:v:0", "-vf", "scale=270:-2,entropy,metadata=print:key=lavfi.entropy.entropy.normal.Y", "-f", "null", "-"], log_dir=log_dir).stderr
    values = [float(v) for v in re.findall(r"entropy\.normal\.Y=([\d.]+)", log)]
    flat = [i for i, v in enumerate(values) if v < minimum and not any(a - 0.1 <= i / fps <= b + 0.1 for a, b in fades)]
    groups: list[list[int]] = []
    for i in flat:
        groups[-1].append(i) if groups and i == groups[-1][-1] + 1 else groups.append([i])
    return [finding("WARNING", f"Imagen casi de un solo color ({len(g)} fotograma{'s' if len(g) > 1 else ''})", timecode=short_time(g[0] / fps), check="flat", evidence=f"entropía {min(values[i] for i in g):.2f}", solution="Cambia la transición o el encuadre de ese instante") for g in groups]


def inspect(path: Path, *, size: tuple[int, int] | None = None, fps: int | None = None, frames: int | None = None, needs_audio: bool | None = None, fades: list[tuple[float, float]] = (), log_dir: Path | None = None) -> tuple[dict, list[dict]]:
    """Devuelve (métricas, hallazgos). 'fades' son intervalos donde el negro es intencional."""
    limits = load_thresholds()["video"]
    try:
        info = probe(path, count_frames=True)
    except StudioError as exc:
        return {}, [finding("BLOCKER", "El archivo no existe o no se puede leer", check="integrity", evidence=str(exc)[-300:], solution="Repite la exportación")]
    found, video = [], info["video"]
    if not video:
        return info, [finding("BLOCKER", "No hay pista de video", check="streams")]
    width, height = size or (video["width"], video["height"])
    checks = [
        ((video["width"], video["height"]) == (width, height), "ERROR", f"Resolución {video['width']}×{video['height']}, se esperaba {width}×{height}", "resolution"),
        (abs(video["width"] / video["height"] - 9 / 16) < 0.005, "ERROR", f"Relación de aspecto {video['width']}:{video['height']}, no es 9:16", "aspect"),
        (video["codec"] == "h264", "WARNING", f"Códec {video['codec']}, se esperaba h264", "codec"),
        (video["pixel_format"] == "yuv420p", "ERROR", f"Formato de píxel {video['pixel_format']}", "codec"),
        (not fps or abs(video["fps"] - fps) < 0.01, "ERROR", f"{video['fps']:.3f} FPS, se esperaban {fps}", "fps"),
        (not frames or abs(video["frames"] - frames) <= limits["duration_tolerance_frames"], "ERROR", f"{video['frames']} fotogramas, se esperaban {frames}", "duration"),
        (path.suffix.lower() != ".mp4" or has_faststart(path), "WARNING", "Sin faststart: el índice está al final", "container"),
        (needs_audio is not True or info["audio"], "ERROR", "Falta la pista de audio", "streams"),
        (needs_audio is not None or info["audio"], "INFO", "El video no tiene audio", "streams"),
    ]
    found += [finding(severity, text, check=name) for passed, severity, text, name in checks if not passed]
    if info["audio"]:
        if info["audio"]["sample_rate"] != 48000:
            found.append(finding("WARNING", f"Audio a {info['audio']['sample_rate']} Hz", check="audio"))
        gap = abs(info["audio"]["duration"] - video["duration"])
        if gap > load_thresholds()["audio"]["duration_tolerance_seconds"]:
            found.append(finding("ERROR", f"Audio y video difieren {gap:.2f} s", check="sync"))
    require_filter("blackdetect", "freezedetect")
    log = ffmpeg(["-i", path, "-map", "0:v:0", "-vf", f"blackdetect=d={limits['black_min_seconds']}:pic_th={limits['black_pixel_ratio']}:pix_th={limits['black_luma']},freezedetect=n={limits['freeze_noise_db']}dB:d={limits['freeze_min_seconds']}", "-f", "null", "-"], log_dir=log_dir).stderr
    if re.search(r"(Error|Invalid|corrupt)", log, re.I):
        found.append(finding("ERROR", "FFmpeg avisó de errores al decodificar", check="integrity", evidence=re.search(r".*(?:Error|Invalid|corrupt).*", log, re.I)[0][:300]))
    for start, end in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log):
        a, b = float(start), float(end)
        planned = any(a >= x - 0.1 and b <= y + 0.1 for x, y in fades)
        found.append(finding("INFO" if planned else "WARNING", "Fundido a negro previsto" if planned else "Tramo negro no previsto", timecode=short_time(a), check="black", evidence=f"{a:.2f}–{b:.2f} s", status="intentional" if planned else "open", solution="" if planned else "Revisa iluminación, cámara o aparición de objetos"))
    starts, ends = re.findall(r"freeze_start: ([\d.]+)", log), re.findall(r"freeze_end: ([\d.]+)", log)
    for index, start in enumerate(starts):
        end = float(ends[index]) if index < len(ends) else info["duration"]
        found.append(finding("WARNING", f"Imagen inmóvil durante {end - float(start):.1f} s", timecode=short_time(float(start)), check="freeze", solution="Añade un movimiento de cámara leve o márcalo como intencional"))
    found += flat_frames(path, limits["flat_min_entropy"], fades, video["fps"], log_dir)
    return info, found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--size", help="ANCHOxALTO esperado")
    parser.add_argument("--fps", type=int)
    parser.add_argument("--frames", type=int)
    parser.add_argument("--report", type=Path, help="Guarda el resultado en JSON")
    args = parser.parse_args()
    info, found = inspect(args.video, size=tuple(map(int, args.size.split("x"))) if args.size else None, fps=args.fps, frames=args.frames)
    if args.report:
        save(args.report, "video", found, metrics=info, target_sha256=sha256_file(args.video) if args.video.is_file() else "")
    if info:
        print(info["video"], info["audio"], sep="\n")
    for item in found:
        print(f"{item['severity']:<10}{item['timecode']} {item['problem']} {item['evidence']}")
    return 1 if any(f["severity"] in ("ERROR", "BLOCKER") for f in found) else 0


if __name__ == "__main__":
    main_guard(main)
