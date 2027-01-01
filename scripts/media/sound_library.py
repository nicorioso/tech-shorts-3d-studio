"""Biblioteca de sonidos sincronizables con lo que pasa en pantalla, y una base musical original.

Todo se sintetiza aquí en Python puro: sin descargas, sin muestras ajenas y sin dependencias.
Cada efecto acepta la duración del evento visual, así un flujo de datos suena mientras se ve.

  sound_library.py list
  sound_library.py create whoosh_soft salida.wav [--seconds 0.8]
"""
from __future__ import annotations

import argparse
import array
import math
import random
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard

RATE = 48000
TAU = 2 * math.pi


def _n(seconds: float) -> int:
    return max(1, int(seconds * RATE))


def noise(seconds, seed=1):
    rng = random.Random(seed)
    return [rng.uniform(-1, 1) for _ in range(_n(seconds))]


def sweep(seconds, start, end, shape=1.0, harmonics=((1, 1.0),)):
    """Tono que va de una frecuencia a otra; 'harmonics' son pares (múltiplo, nivel)."""
    count, phase, out = _n(seconds), 0.0, []
    ratio = end / start
    for i in range(count):
        phase += TAU * start * ratio ** ((i / count) ** shape) / RATE
        out.append(sum(level * math.sin(phase * k) for k, level in harmonics))
    return out


def band(signal, low=None, high=None, q=0.707):
    """Filtros de segundo orden. 'low' corta graves y 'high' agudos; aceptan número o función del progreso 0..1."""
    for kind, limit in (("high", high), ("low", low)):
        if limit is None:
            continue
        x1 = x2 = y1 = y2 = 0.0
        out, count, moving = [], len(signal), callable(limit)
        b0 = b1 = b2 = a1 = a2 = 0.0
        for i, x in enumerate(signal):
            if i == 0 or (moving and i % 64 == 0):
                w = TAU * min(RATE * 0.45, limit(i / count) if moving else limit) / RATE
                c, alpha = math.cos(w), math.sin(w) / (2 * q)
                norm = 1 + alpha
                edge = (1 - c) if kind == "high" else (1 + c)
                b0, b1 = edge / 2 / norm, (edge if kind == "high" else -edge) / norm
                b2, a1, a2 = b0, -2 * c / norm, (1 - alpha) / norm
            y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2, x1, y2, y1 = x1, x, y1, y
            out.append(y)
        signal = out
    return signal


def shape(signal, attack=0.005, release=0.1, curve=2.0):
    """Envolvente: entrada suave y caída al final."""
    count, a, r = len(signal), _n(attack), _n(release)
    return [s * min(1.0, i / a) * min(1.0, (count - i) / r) ** curve for i, s in enumerate(signal)]


def decay(signal, rate):
    return [s * math.exp(-rate * i / RATE) for i, s in enumerate(signal)]


def bell(signal, peak=0.5, width=0.28):
    """Crece y decrece alrededor de un punto: la forma de un paso rápido."""
    count = len(signal)
    return [s * math.exp(-(((i / count) - peak) / width) ** 2 * 2) * min(1, (count - i) / 480) for i, s in enumerate(signal)]


def mix(*layers):
    """Capas (señal, nivel, inicio en segundos)."""
    length = max(len(s) + _n(at) - 1 for s, _, at in layers)
    out = [0.0] * (length + 1)
    for signal, level, at in layers:
        start = int(at * RATE)
        for i, value in enumerate(signal):
            out[start + i] += value * level
    return out


def room(signal, amount=0.25, size=0.031, tail=0.25):
    """Sala corta con cuatro rebotes que se apagan."""
    out = signal + [0.0] * _n(tail)
    for k, factor in enumerate((1.0, 1.37, 1.83, 2.41)):
        delay, level = int(size * factor * RATE), amount * 0.72 ** k
        for i in range(len(signal)):
            out[i + delay] += signal[i] * level
    return out


def _whoosh(seconds, low, high, seed, peak=0.55):
    sweepband = lambda t: low + (high - low) * math.exp(-((t - peak) / 0.3) ** 2)
    return bell(band(noise(seconds, seed), low=lambda t: sweepband(t) * 0.45, high=sweepband), peak, 0.3)


def _ping(freq, seconds=0.18, rate=22, bright=0.3):
    return decay(shape(sweep(seconds, freq, freq, harmonics=((1, 1), (2.01, bright), (3.02, bright * 0.4))), 0.002, 0.03), rate)


def _click(freq=1800, seed=3, body=220):
    return mix((decay(band(noise(0.05, seed), low=freq * 0.6, high=freq * 2), 130), 1.0, 0), (decay(sweep(0.09, body * 1.5, body), 55), 0.9, 0))


def _sequence(make, seconds, count, spread=0.0, seed=5):
    rng = random.Random(seed)
    layers = []
    for k in range(count):
        at = max(0.0, seconds * k / max(1, count) + rng.uniform(-spread, spread))
        layers.append((make(k), rng.uniform(0.75, 1.0), at))
    return mix(*layers)


SCALE = (523.25, 587.33, 659.25, 783.99, 880.0, 1046.5, 1174.66, 1318.5)


def _stream(seconds, base, every, seed):
    """Granos cortos y agudos: datos en movimiento."""
    rng = random.Random(seed)
    return _sequence(lambda k: _ping(base * rng.choice((1, 1.125, 1.25, 1.5, 1.667, 2)), 0.07, 60, 0.15), seconds, max(2, int(seconds / every)), every * 0.25, seed)


# nombre: (función de la duración, duración por defecto, nivel relativo en dB, grupo)
# grupos: info (explica un cambio), transition (paso de cámara o escena), ambience (continuo, muy bajo)
LIBRARY = {
    "power_on": (lambda d: room(mix((_click(1400, 9, 150), 0.8, 0), (shape(sweep(0.5, 70, 220, 0.6, ((1, 1), (2, 0.4), (3, 0.2))), 0.03, 0.3), 0.55, 0.02), (_ping(659, 0.4, 9), 0.3, 0.16), (_ping(988, 0.45, 8), 0.3, 0.26))), None, 0, "info"),
    "power_off": (lambda d: mix((shape(sweep(0.45, 320, 42, 0.7, ((1, 1), (2, 0.35))), 0.004, 0.25), 0.8, 0), (_click(900, 4, 120), 0.5, 0.0)), None, 0, "info"),
    "panel_slide": (lambda d: mix((shape(band(noise(0.5, 21), low=700, high=lambda t: 2400 + 2200 * t), 0.06, 0.16), 0.5, 0), (shape(sweep(0.46, 130, 180, 1, ((1, 1), (2.7, 0.3))), 0.05, 0.2), 0.22, 0), (_click(2400, 8, 320), 0.55, 0.46)), None, -3, "info"),
    "separate": (lambda d: _sequence(lambda k: _click(1500 + 260 * k, 30 + k, 240 + 30 * k), 0.34, 6, 0.01), None, -6, "info"),
    "whoosh_fast": (lambda d: _whoosh(0.42, 300, 5200, 7), None, -1, "transition"),
    "whoosh_soft": (lambda d: _whoosh(0.75, 180, 2100, 11), None, -3, "transition"),
    "whoosh_low": (lambda d: _whoosh(0.6, 110, 1000, 13), None, 0, "transition"),
    "whoosh_deep": (lambda d: mix((_whoosh(0.85, 70, 700, 17), 1, 0), (bell(sweep(0.85, 48, 92), 0.6), 0.45, 0)), None, 0, "transition"),
    "soft_hit": (lambda d: room(mix((decay(sweep(0.5, 120, 52, 0.5), 9), 1, 0), (decay(band(noise(0.12, 2), high=1800), 40), 0.35, 0), (_ping(784, 0.5, 7, 0.1), 0.14, 0.01))), None, 1, "info"),
    "assemble_hit": (lambda d: room(mix((decay(sweep(0.8, 96, 40, 0.5), 5.5), 1, 0), (_click(1100, 5, 160), 0.7, 0), (_ping(523, 0.8, 5, 0.2), 0.16, 0.04), (_ping(784, 0.8, 5, 0.2), 0.14, 0.06))), None, 1, "info"),
    "snap": (lambda d: room(mix((_click(2100, 41, 260), 1, 0), (_click(1300, 42, 180), 0.7, 0.035)), 0.16, 0.019, 0.1), None, -2, "info"),
    "snap_low": (lambda d: room(mix((_click(1200, 43, 130), 1, 0), (_click(800, 44, 90), 0.9, 0.045)), 0.18, 0.023, 0.12), None, 0, "info"),
    "tick": (lambda d: _ping(1318, 0.09, 60, 0.2), None, -9, "info"),
    "paper": (lambda d: _sequence(lambda k: bell(band(noise(0.16, 50 + k), low=1800, high=6500), 0.4), d, 3, 0.02), 0.9, -7, "info"),
    "drops": (lambda d: _sequence(lambda k: decay(sweep(0.1, 260 + 38 * (k * 5 % 7), 150, 0.5, ((1, 1), (2.3, 0.3))), 34), d * 0.9, 8, 0.015, 3), 0.9, -5, "info"),
    "pops": (lambda d: _sequence(lambda k: decay(sweep(0.1, 300 + 90 * k, 620 + 120 * k, 0.6), 30), d * 0.8, 4, 0.0), 0.6, -5, "info"),
    "data_in": (lambda d: mix((_stream(d, 1046, 0.085, 61), 0.8, 0), (shape(band(noise(d, 62), low=2500, high=7000), 0.1, 0.2), 0.07, 0)), 1.2, -7, "info"),
    "data_out": (lambda d: mix(*[(_ping(f, 0.16, 20, 0.2), 0.8, k * 0.075) for k, f in enumerate(SCALE[3:8:1])]), None, -7, "info"),
    "data_stream": (lambda d: mix((_stream(d, 1318, 0.075, 71), 0.6, 0), (shape(sweep(d, 220, 240, 1, ((1, 1), (3, 0.2))), 0.15, 0.3), 0.12, 0)), 1.5, -11, "ambience"),
    "mem_write": (lambda d: _sequence(lambda k: mix((_ping(SCALE[k % 8] * 0.5, 0.12, 32, 0.25), 0.8, 0), (_click(2600, 80 + k, 420), 0.3, 0)), d * 0.92, 8, 0.008, 4), 1.0, -5, "info"),
    "process": (lambda d: shape(_sequence(lambda k: mix((_ping(330 * (1, 1.5, 1.25, 2)[k % 4], 0.07, 45, 0.4), 0.8, 0)), d, max(4, int(d / 0.06)), 0.0), 0.02, 0.15), 0.9, -9, "info"),
    "vanish": (lambda d: room(mix(*[(decay(sweep(0.16, 1500 - 130 * k, 500 - 40 * k, 0.6, ((1, 1), (2, 0.2))), 18), 0.5, k * 0.04) for k in range(7)], (bell(band(noise(0.5, 91), low=3000), 0.25), 0.2, 0)), 0.3), None, -2, "info"),
    "confirm": (lambda d: mix((_ping(659, 0.2, 16, 0.2), 0.8, 0), (_ping(988, 0.4, 9, 0.2), 0.9, 0.11)), None, -5, "info"),
    "cloche": (lambda d: room(mix((_ping(1975, 0.9, 5, 0.5), 0.5, 0), (_ping(2637, 0.8, 6, 0.3), 0.3, 0.01), (_whoosh(0.4, 400, 3000, 15), 0.35, 0))), None, -5, "info"),
    "screen_on": (lambda d: mix((shape(sweep(0.3, 200, 900, 0.5, ((1, 1), (2, 0.2))), 0.01, 0.18), 0.4, 0), (_ping(880, 0.35, 11), 0.5, 0.12)), None, -5, "info"),
    "build_1": (lambda d: mix((_ping(587, 0.3, 12, 0.2), 0.9, 0), (_whoosh(0.3, 500, 3000, 24), 0.35, 0)), None, -6, "info"),
    "build_2": (lambda d: mix((_ping(740, 0.3, 12, 0.2), 0.9, 0), (_whoosh(0.3, 600, 3600, 25), 0.35, 0)), None, -6, "info"),
    "build_3": (lambda d: room(mix((_ping(880, 0.6, 7, 0.2), 0.8, 0), (_ping(1109, 0.6, 7, 0.2), 0.6, 0.05), (_ping(1319, 0.7, 6, 0.2), 0.6, 0.1))), None, -5, "info"),
    "card_out": (lambda d: mix((_click(1500, 27, 190), 0.8, 0), (_whoosh(0.55, 200, 2600, 28, 0.65), 0.8, 0.05)), None, -2, "info"),
    "electric": (lambda d: shape([s * (0.72 + 0.28 * math.sin(TAU * 8 * i / RATE)) for i, s in enumerate(sweep(d, 120, 120, 1, ((1, 0.8), (2, 0.5), (3, 0.35), (5, 0.2), (7, 0.1))))], 0.08, 0.35), 2.0, -14, "ambience"),
    "power_flow": (lambda d: shape(band(sweep(d, 160, 330, 1.2, ((1, 1), (2, 0.5), (3, 0.25))), low=120, high=lambda t: 500 + 1600 * t), 0.3, 0.3), 1.5, -12, "ambience"),
    "connect_1": (lambda d: mix((_click(1700, 33, 200), 0.7, 0), (_ping(440, 0.28, 13), 0.7, 0)), None, -5, "info"),
    "connect_2": (lambda d: mix((_click(1900, 34, 220), 0.7, 0), (_ping(554, 0.28, 13), 0.7, 0)), None, -5, "info"),
    "connect_3": (lambda d: room(mix((_click(2100, 35, 240), 0.7, 0), (_ping(659, 0.5, 8), 0.8, 0))), None, -4, "info"),
    "option_1": (lambda d: _ping(587, 0.3, 13, 0.25), None, -5, "info"),
    "option_2": (lambda d: _ping(740, 0.3, 13, 0.25), None, -5, "info"),
    "option_3": (lambda d: room(_ping(880, 0.5, 9, 0.25)), None, -4, "info"),
    "trace": (lambda d: mix((_stream(d, 784, 0.045, 93), 0.6, 0), (shape(sweep(d, 300, 1200, 0.8), 0.05, 0.2), 0.18, 0)), 0.6, -7, "info"),
    "heat": (lambda d: bell(band(noise(d, 95), low=90, high=lambda t: 300 + 900 * t), 0.7, 0.4), 0.8, -8, "ambience"),
    "fan_spin": (lambda d: shape(mix((band(noise(d, 97), low=180, high=900), 0.8, 0), (sweep(d, 92, 118, 0.3, ((1, 0.5), (2, 0.3), (7, 0.1))), 0.22, 0)), 0.3, 0.3), 2.5, -17, "ambience"),
    "airflow": (lambda d: shape([s * (0.8 + 0.2 * math.sin(TAU * 1.7 * i / RATE)) for i, s in enumerate(band(noise(d, 99), low=350, high=1700))], 0.3, 0.45), 2.2, -12, "ambience"),
    "suspend": (lambda d: shape(sweep(1.3, 62, 70, 1, ((1, 1), (1.5, 0.4), (2.02, 0.25))), 0.5, 0.25), None, -7, "ambience"),
}


def save(signal, target: Path, peak: float = 0.7) -> Path:
    top = max(map(abs, signal)) or 1.0
    data = array.array("h", (int(max(-1, min(1, s / top * peak)) * 32767) for s in signal))
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(data.tobytes())
    return target


def create(name: str, target: Path, seconds: float | None = None) -> Path:
    make, default, _, _ = LIBRARY[name]
    return save(make(max(0.25, seconds) if seconds and default else default), target)


def level(name: str) -> tuple[float, str]:
    """Ganancia relativa (dB) y grupo de un efecto."""
    return LIBRARY[name][2:] if name in LIBRARY else (0.0, "info")


# --- base musical original ----------------------------------------------------
CHORDS = ((0, 4, 7, 11), (-3, 0, 4, 7), (5, 9, 12, 16), (-5, -1, 2, 5))


def kitchen_groove(target: Path, seconds: float, bpm: float = 104, seed: int = 8) -> Path:
    """Base alegre y ligera: marimba, bajo redondo y escobillas. Deja libre la zona de la voz (300-3000 Hz)."""
    rng, beat, total = random.Random(seed), 60 / bpm, _n(seconds)
    out = [0.0] * (total + RATE)
    hz = lambda semitone, base=261.63: base * 2 ** (semitone / 12)
    def put(signal, at, gain):
        start = int(at * RATE)
        for i, value in enumerate(signal[:max(0, len(out) - start)]):
            out[start + i] += value * gain
    cache: dict = {}
    def note(kind, freq):
        if (kind, freq) not in cache:
            if kind == "mallet":
                cache[kind, freq] = mix((decay(shape(sweep(0.5, freq, freq), 0.003, 0.05), 9), 1, 0), (decay(sweep(0.12, freq * 3.9, freq * 3.9), 45), 0.22, 0))
            elif kind == "bass":
                cache[kind, freq] = decay(shape(sweep(0.55, freq, freq, 1, ((1, 1), (2, 0.28), (3, 0.08))), 0.006, 0.08), 4.5)
            else:
                cache[kind, freq] = decay(band(noise(0.09, int(freq)), low=5200), 48)
        return cache[kind, freq]
    bars = int(seconds / (beat * 4)) + 1
    pattern = ((0, 0), (0.5, 2), (1.5, 1), (2, 3), (2.5, 2), (3.5, 1))
    for bar in range(bars):
        chord, start = CHORDS[bar % 4], bar * beat * 4
        put(note("bass", hz(chord[0], 65.41)), start, 0.62)
        put(note("bass", hz(chord[2], 65.41)), start + beat * 2.5, 0.42)
        for at, degree in pattern:
            if rng.random() < 0.9:
                put(note("mallet", hz(chord[degree] + (12 if (bar // 4) % 2 and at == 2 else 0))), start + beat * at, 0.2 + 0.05 * rng.random())
        for step in range(8):
            put(note("brush", 300 + step % 2), start + beat * step / 2, 0.11 if step % 2 else 0.05)
    return save(out[:total], target, 0.6)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Nombres, grupo y nivel relativo")
    one = commands.add_parser("create", help="Crea un efecto en WAV")
    one.add_argument("name", choices=sorted(LIBRARY))
    one.add_argument("output", type=Path)
    one.add_argument("--seconds", type=float)
    args = parser.parse_args()
    if args.command == "list":
        for name, (_, seconds, gain, group) in LIBRARY.items():
            print(f"{name:<14}{group:<12}{gain:>4} dB  {'sigue la duración del evento' if seconds else 'duración fija'}")
    else:
        print(create(args.name, args.output, args.seconds))
    return 0


if __name__ == "__main__":
    main_guard(main)
