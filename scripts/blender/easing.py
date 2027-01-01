"""Curvas de movimiento 0..1 y su equivalente en interpolación de fotogramas clave."""
from __future__ import annotations

import math


def _out_back(t: float) -> float:
    c = 1.4
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def _anticipate(t: float) -> float:
    """Retrocede un poco antes de salir y se pasa un poco antes de encajar."""
    c = 1.9
    return ((2 * t) ** 2 * ((c + 1) * 2 * t - c)) / 2 if t < 0.5 else ((2 * t - 2) ** 2 * ((c + 1) * (2 * t - 2) + c) + 2) / 2


EASES = {
    "linear": lambda t: t,
    "ease_in_cubic": lambda t: t ** 3,
    "ease_out_cubic": lambda t: 1 - (1 - t) ** 3,
    "ease_in_out_cubic": lambda t: 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
    "ease_in_out_quint": lambda t: 16 * t ** 5 if t < 0.5 else 1 - (-2 * t + 2) ** 5 / 2,
    "ease_in_out_sine": lambda t: -(math.cos(math.pi * t) - 1) / 2,
    "ease_out_back": _out_back, "anticipate": _anticipate,
    "ease_out_quint": lambda t: 1 - (1 - t) ** 5,
}
KEYFRAME = {"linear": ("LINEAR", "AUTO"), "ease_in_cubic": ("CUBIC", "EASE_IN"), "ease_out_cubic": ("CUBIC", "EASE_OUT"),
            "ease_in_out_cubic": ("CUBIC", "EASE_IN_OUT"), "ease_in_out_quint": ("QUINT", "EASE_IN_OUT"),
            "ease_in_out_sine": ("SINE", "EASE_IN_OUT"), "ease_out_back": ("BACK", "EASE_OUT"),
            "anticipate": ("BACK", "EASE_IN_OUT"), "ease_out_quint": ("QUINT", "EASE_OUT")}


def ease(name: str, t: float) -> float:
    if name not in EASES:
        raise ValueError(f"Curva desconocida: {name}. Disponibles: {', '.join(EASES)}")
    return EASES[name](min(1.0, max(0.0, t)))
