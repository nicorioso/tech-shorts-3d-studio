"""Secuencias de fotogramas: nombres, integridad PNG y detección de pendientes."""
from __future__ import annotations

import struct
from pathlib import Path


def frame_name(number: int) -> str:
    return f"frame_{number:04d}.png"


def png_size(path: Path) -> tuple[int, int] | None:
    """Dimensiones si el PNG está completo (cabecera e IEND); None si falta o está truncado."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(24)
            handle.seek(-12, 2)
            tail = handle.read(12)
    except OSError:
        return None
    if head[:8] != b"\x89PNG\r\n\x1a\n" or tail[4:8] != b"IEND":
        return None
    return struct.unpack(">II", head[16:24])


def pending_frames(folder: Path, count: int, size: tuple[int, int]) -> list[int]:
    """Fotogramas ausentes, truncados o con otra resolución."""
    return [n for n in range(1, count + 1) if png_size(folder / frame_name(n)) != tuple(size)]


def runs(numbers: list[int]) -> list[tuple[int, int]]:
    """[1,2,3,7,8] -> [(1,3), (7,8)]"""
    result: list[tuple[int, int]] = []
    for number in sorted(numbers):
        if result and number == result[-1][1] + 1:
            result[-1] = (result[-1][0], number)
        else:
            result.append((number, number))
    return result
