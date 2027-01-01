"""Exporta el MP4: video montado + mezcla + subtítulos integrados. Nunca sobrescribe: añade -v2, -v3…

Uso directo:
  export_video.py --video v.mp4 [--audio mix.wav] [--ass captions.ass] [--size 1080x1920] [--fps 30] --output final.mp4
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.ffmpeg import choose_encoder, encoder_args, ffmpeg, next_version, probe, require_filter
from common.paths import StudioError


def export(video: Path, output: Path, *, audio: Path | None = None, ass: Path | None = None, size: tuple[int, int] | None = None, fps: int | None = None, encoder: str = "libx264", crf: int = 18, preset: str = "medium",
           audio_bitrate: str = "192k", sample_rate: int = 48000, metadata: dict | None = None, log_dir: Path | None = None) -> Path:
    """Devuelve la ruta creada. La duración es siempre la del video."""
    source = probe(video, count_frames=True)
    for path in (audio, ass):
        if path and not path.is_file():
            raise StudioError(f"No existe {path}")
    output.parent.mkdir(parents=True, exist_ok=True)
    final = next_version(output)
    filters = []
    if fps and round(source["video"]["fps"], 3) != fps:
        filters.append(f"fps={fps}")
    if size and size != (source["video"]["width"], source["video"]["height"]):
        width, height = size
        filters.append(f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
    with tempfile.TemporaryDirectory(prefix="ts_export_") as temp:
        if ass:
            require_filter("ass")
            # Nombre relativo desde su carpeta: evita escapar ':' y '\' de Windows en el filtro
            shutil.copy2(ass, Path(temp) / "captions.ass")
            filters.append("ass=captions.ass")
        filters.append("format=yuv420p")
        command = ["-i", video.resolve()] + (["-i", audio.resolve()] if audio else []) + ["-map", "0:v:0"]
        if audio:
            command += ["-map", "1:a:0", "-c:a", "aac", "-b:a", audio_bitrate, "-ar", str(sample_rate), "-ac", "2"]
        command += ["-vf", ",".join(filters), *encoder_args(choose_encoder(encoder), crf, preset), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", "-t", f"{source['video']['frames'] / source['video']['fps']:.6f}"]
        for key, value in (metadata or {}).items():
            command += ["-metadata", f"{key}={value}"]
        partial = final.with_name(f".{final.stem}.part.mp4").resolve()
        try:
            ffmpeg([*command, partial], cwd=Path(temp), log_dir=log_dir)
            partial.replace(final)
        finally:
            partial.unlink(missing_ok=True)
    return final


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--ass", type=Path)
    parser.add_argument("--size", help="ANCHOxALTO")
    parser.add_argument("--fps", type=int)
    parser.add_argument("--crf", type=int, default=18)
    parser.add_argument("--encoder", default="libx264")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    size = tuple(map(int, args.size.lower().split("x"))) if args.size else None
    print(export(args.video, args.output, audio=args.audio, ass=args.ass, size=size, fps=args.fps, crf=args.crf, encoder=args.encoder))
    return 0


if __name__ == "__main__":
    main_guard(main)
