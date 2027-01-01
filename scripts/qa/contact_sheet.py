"""Hojas de contacto con número de fotograma y tiempo, para la revisión visual."""
from __future__ import annotations

import argparse
import math
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import copy_font
from common.ffmpeg import ffmpeg, listing, probe
from common.paths import StudioError, read_json, write_json
from common.timecode import short_time
from media.extract_frames import choose_frames, extract


def sheet(images: list[Path], labels: list[str], target: Path, *, columns: int = 5, width: int = 270, log_dir: Path | None = None) -> Path:
    """Compone las imágenes en una cuadrícula etiquetada (si FFmpeg incluye drawtext)."""
    if not images:
        raise StudioError("No hay imágenes para la hoja de contacto")
    columns = min(columns, len(images))
    with tempfile.TemporaryDirectory(prefix="ts_hoja_") as temp:
        folder = Path(temp)
        font = copy_font(["Segoe UI"], folder) if "drawtext" in listing("filters") else ""
        for index, (image, text) in enumerate(zip(images, labels)):
            filters = f"scale={width}:-2"
            if font:
                (folder / f"t{index}.txt").write_text(text, encoding="utf-8")
                filters += f",drawtext={font}:expansion=none:textfile=t{index}.txt:fontsize={width // 15}:fontcolor=white:box=1:boxcolor=black@0.7:boxborderw=5:x=6:y=6"
            ffmpeg(["-i", image.resolve(), "-vf", filters, "-frames:v", "1", folder / f"c_{index:04d}.png"], cwd=folder, timeout=60, log_dir=log_dir)
        rows = math.ceil(len(images) / columns)
        target.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg(["-framerate", "1", "-i", folder / "c_%04d.png", "-vf", f"tile={columns}x{rows}:margin=6:padding=6:color=0x202020", "-frames:v", "1", target], timeout=120, log_dir=log_dir)
    return target


def build(video: Path, folder: Path, *, scenes: dict | None = None, count: int = 15, columns: int = 5, log_dir: Path | None = None) -> dict:
    """Crea la hoja general y, si hay cortes, otra con los fotogramas contiguos a cada uno."""
    info = probe(video, count_frames=True)["video"]
    cuts = [s["start_frame"] for s in scenes["scenes"][1:]] if scenes else []
    groups = {"general": choose_frames(info["frames"], count=min(count, info["frames"]))}
    if cuts:
        groups["cortes"] = sorted({f for c in cuts for f in (c - 2, c - 1, c, c + 2) if 0 <= f < info["frames"]})
        # Una fila por plano: principio, cuartos y final, para juzgar encuadre y movimiento
        groups["planos"] = [min(info["frames"] - 1, round(s["start_frame"] + 2 + k * (s["end_frame"] - s["start_frame"] - 5) / 4)) for s in scenes["scenes"] if "end_frame" in s for k in range(5)]
    wanted = sorted(set().union(*groups.values()))
    paths = dict(zip(wanted, extract(video, wanted, folder / "frames", log_dir=log_dir)))
    result = {"video": video.name, "sheets": [], "frames": [p.name for p in paths.values()]}
    for name, frames in groups.items():
        if not frames:
            continue
        width, cols = (270, columns) if name == "general" else (300, 5) if name == "planos" else (230, 4)
        for page in range(0, len(frames), cols * 4):
            part = frames[page:page + cols * 4]
            target = folder / f"{name}{'' if page == 0 else f'-{page // (cols * 4) + 1}'}.png"
            sheet([paths[f] for f in part], [f"{f} {short_time(f / info['fps'])}" for f in part], target, columns=cols, width=width, log_dir=log_dir)
            result["sheets"].append(target.name)
    write_json(folder / "index.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenes", type=Path)
    parser.add_argument("--count", type=int, default=15)
    args = parser.parse_args()
    result = build(args.video, args.output, scenes=read_json(args.scenes) if args.scenes else None, count=args.count)
    print("\n".join(str(args.output / s) for s in result["sheets"]))
    return 0


if __name__ == "__main__":
    main_guard(main)
