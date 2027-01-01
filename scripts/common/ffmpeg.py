"""Envoltorios de FFmpeg y FFprobe con comprobación de filtros y codificadores."""
from __future__ import annotations

import json
import re
import subprocess
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Sequence

from .logging_utils import run
from .paths import StudioError, require_tool


def ffmpeg(args: Sequence[str | Path], *, timeout: float = 1800, log_dir: Path | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Ejecuta ffmpeg sobrescribiendo solo la ruta indicada. El log útil queda en stderr."""
    return run([require_tool("ffmpeg"), "-hide_banner", "-nostdin", "-y", *args], timeout=timeout, log_dir=log_dir, cwd=cwd)


@lru_cache(maxsize=None)
def listing(kind: str) -> frozenset[str]:
    """Nombres disponibles: kind es 'filters' o 'encoders'."""
    text = run([require_tool("ffmpeg"), "-hide_banner", f"-{kind}"], timeout=30).stdout
    return frozenset(re.findall(r"^\s*[A-Z.|]{2,6}\s+(\S+)", text, re.M))


def require_filter(*names: str) -> None:
    missing = [n for n in names if n not in listing("filters")]
    if missing:
        raise StudioError(f"BLOQUEADO: este FFmpeg no incluye: {', '.join(missing)}")


def choose_encoder(wanted: str) -> str:
    if wanted in listing("encoders"):
        return wanted
    if "libx264" in listing("encoders"):
        return "libx264"
    raise StudioError("BLOQUEADO: este FFmpeg no tiene un codificador H.264 (libx264)")


def encoder_args(encoder: str, crf: int, preset: str) -> list[str]:
    """Parámetros de calidad según el codificador."""
    if encoder == "h264_amf":
        return ["-c:v", encoder, "-quality", "quality", "-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf + 2)]
    return ["-c:v", encoder, "-crf", str(crf), "-preset", preset]


def probe(path: Path, *, count_frames: bool = False) -> dict:
    """Resumen de un archivo multimedia."""
    if not Path(path).is_file():
        raise StudioError(f"No existe {path}")
    args = [require_tool("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-of", "json"]
    data = json.loads(run(args + (["-count_frames"] if count_frames else []) + [path], timeout=600 if count_frames else 60).stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    info = {"format": data["format"]["format_name"], "duration": float(data["format"].get("duration", 0)), "bytes": int(data["format"].get("size", 0)), "video": None, "audio": None}
    if video:
        info["video"] = {"codec": video["codec_name"], "width": video["width"], "height": video["height"], "pixel_format": video.get("pix_fmt"), "fps": float(Fraction(video["avg_frame_rate"])) if video.get("avg_frame_rate", "0/0") != "0/0" else 0.0,
                         "frames": int(video["nb_read_frames"] if count_frames else video.get("nb_frames", 0) or 0), "duration": float(video.get("duration", 0) or 0), "color_space": video.get("color_space")}
    if audio:
        info["audio"] = {"codec": audio["codec_name"], "sample_rate": int(audio["sample_rate"]), "channels": audio["channels"], "duration": float(audio.get("duration", 0) or 0)}
    return info


def next_version(path: Path) -> Path:
    """Primera ruta libre: video.mp4, video-v2.mp4, video-v3.mp4…"""
    if not path.exists():
        return path
    number = 2
    while (candidate := path.with_name(f"{path.stem}-v{number}{path.suffix}")).exists():
        number += 1
    return candidate
