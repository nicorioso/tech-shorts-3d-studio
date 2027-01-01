"""Convención temporal única de la skill.

- El fotograma entero es la fuente de verdad; los segundos se derivan (f / fps).
- La línea de tiempo empieza en 0 y los intervalos son semiabiertos [inicio, fin).
- En Blender cada escena empieza en 1: blender = linea - inicio_escena + 1.
- Las duraciones se convierten acumulando segundos y redondeando la frontera,
  nunca cada tramo, para no acumular errores.
"""
from __future__ import annotations

import math
from typing import Sequence


def to_frame(seconds: float, fps: int) -> int:
    """Fotograma más cercano (mitades hacia arriba, sin redondeo bancario)."""
    return math.floor(seconds * fps + 0.5)


def to_seconds(frame: int, fps: int) -> float:
    return round(frame / fps, 6)


def boundaries(durations: Sequence[float], fps: int) -> list[int]:
    """Fronteras acumuladas en fotogramas: len(durations) + 1 valores."""
    total, result = 0.0, [0]
    for duration in durations:
        total += duration
        result.append(max(to_frame(total, fps), result[-1] + 1))
    return result


def to_blender(frame: int, scene_start: int) -> int:
    return frame - scene_start + 1


def srt_time(seconds: float) -> str:
    millis = math.floor(seconds * 1000 + 0.5)
    return f"{millis // 3600000:02}:{millis // 60000 % 60:02}:{millis // 1000 % 60:02},{millis % 1000:03}"


def ass_time(seconds: float) -> str:
    centis = math.floor(seconds * 100 + 0.5)
    return f"{centis // 360000}:{centis // 6000 % 60:02}:{centis // 100 % 60:02}.{centis % 100:02}"


def short_time(seconds: float) -> str:
    """mm:ss.cc para tablas e informes."""
    centis = math.floor(seconds * 100 + 0.5)
    return f"{centis // 6000:02}:{centis // 100 % 60:02}.{centis % 100:02}"
