"""Extrae fotogramas exactos de un video: representativos, alrededor de los cortes o en tiempos dados."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.ffmpeg import ffmpeg, probe
from common.paths import StudioError, read_json


def choose_frames(total: int, *, count: int = 10, cuts: list[int] = (), around: int = 2) -> list[int]:
    """Índices base 0: inicio, fin, repartidos y los contiguos a cada corte."""
    chosen = {min(total - 1, round((total - 1) * i / max(1, count - 1))) for i in range(count)}
    for cut in cuts:
        chosen |= {f for f in (cut - around, cut - 1, cut, cut + around) if 0 <= f < total}
    return sorted(chosen)


def extract(video: Path, frames: list[int], folder: Path, *, prefix: str = "f", log_dir: Path | None = None) -> list[Path]:
    """Guarda PNG por índice de fotograma (base 0)."""
    total = probe(video, count_frames=True)["video"]["frames"]
    wanted = sorted({f for f in frames if 0 <= f < total})
    if not wanted:
        raise StudioError("Ningún fotograma pedido está dentro del video")
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    # El evaluador de expresiones de FFmpeg no admite listas muy largas: se piden por tandas
    for first in range(0, len(wanted), 60):
        batch = wanted[first:first + 60]
        expression = "+".join(f"eq(n\\,{f})" for f in batch)
        ffmpeg(["-i", video, "-vf", f"select='{expression}'", "-fps_mode", "passthrough", folder / f".{prefix}_%05d.png"], log_dir=log_dir)
        for position, frame in enumerate(batch, 1):
            target = folder / f"{prefix}_{frame:05d}.png"
            (folder / f".{prefix}_{position:05d}.png").replace(target)
            paths.append(target)
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--times", help="Segundos separados por comas")
    parser.add_argument("--scenes", type=Path, help="scenes.json: añade los fotogramas de cada corte")
    args = parser.parse_args()
    info = probe(args.video, count_frames=True)["video"]
    if args.times:
        frames = [min(info["frames"] - 1, int(float(t) * info["fps"])) for t in args.times.split(",")]
    else:
        cuts = [s["start_frame"] for s in read_json(args.scenes)["scenes"][1:]] if args.scenes else []
        frames = choose_frames(info["frames"], count=args.count, cuts=cuts)
    for path in extract(args.video, frames, args.output):
        print(path)
    return 0


if __name__ == "__main__":
    main_guard(main)
