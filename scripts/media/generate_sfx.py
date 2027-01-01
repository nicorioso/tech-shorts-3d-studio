"""Efectos y música ambiental originales, sintetizados con FFmpeg: sin descargas ni licencias ajenas.

  generate_sfx.py list
  generate_sfx.py create whoosh salida.wav
  generate_sfx.py create ambient musica.wav --seconds 45
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.ffmpeg import ffmpeg
from common.paths import StudioError

# nombre: (duración, fuente lavfi, filtros). Las expresiones usan t en segundos.
EFFECTS = {
    "whoosh": (0.55, "anoisesrc=d=0.55:c=pink:r=48000:a=0.9:seed=7", "bandpass=f=900:width_type=h:w=1100,afade=t=in:d=0.25:curve=qsin,afade=t=out:st=0.27:d=0.28:curve=qsin,volume=2.2"),
    "whoosh_soft": (0.8, "anoisesrc=d=0.8:c=brown:r=48000:a=0.9:seed=11", "highpass=f=180,lowpass=f=1400,afade=t=in:d=0.4:curve=qsin,afade=t=out:st=0.4:d=0.4:curve=qsin,volume=2.4"),
    "click": (0.06, "aevalsrc='0.8*sin(2*PI*2400*t)*exp(-t*140)+0.4*sin(2*PI*900*t)*exp(-t*90)':d=0.06:s=48000", "volume=0.9"),
    "pop": (0.14, "aevalsrc='0.9*sin(2*PI*(320+900*exp(-t*38))*t)*exp(-t*30)':d=0.14:s=48000", "volume=0.9"),
    "tick": (0.05, "aevalsrc='0.7*sin(2*PI*3600*t)*exp(-t*180)':d=0.05:s=48000", "volume=0.8"),
    "impact": (1.1, "aevalsrc='0.95*sin(2*PI*(44+70*exp(-t*16))*t)*exp(-t*4.2)+0.25*(random(0)*2-1)*exp(-t*36)':d=1.1:s=48000", "lowpass=f=3200,volume=0.95"),
    "riser": (1.4, "aevalsrc='0.5*sin(2*PI*(180*t+260*t*t))*t/1.4+0.18*(random(1)*2-1)*t/1.4':d=1.4:s=48000", "lowpass=f=4200,afade=t=out:st=1.32:d=0.08,volume=0.9"),
    "data": (0.5, "aevalsrc='0.45*sin(2*PI*(900+300*floor(mod(t*16,4)))*t)*exp(-mod(t*16,1)*3)*(1-t/0.5)':d=0.5:s=48000", "highpass=f=400,volume=0.8"),
    "hum": (2.0, "aevalsrc='0.35*sin(2*PI*55*t)+0.2*sin(2*PI*110*t)+0.08*sin(2*PI*220*t)':d=2:s=48000", "afade=t=in:d=0.4,afade=t=out:st=1.5:d=0.5"),
}
CHORDS = ((110.0, 164.81, 220.0, 261.63), (87.31, 130.81, 174.61, 261.63), (130.81, 196.0, 261.63, 329.63), (98.0, 146.83, 196.0, 293.66))


def create(name: str, target: Path, seconds: float | None = None, log_dir: Path | None = None) -> Path:
    """Sintetiza un efecto o la base ambiental en WAV de 48 kHz."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if name == "ambient":
        return _ambient(target, seconds or 45, log_dir)
    if name not in EFFECTS:
        raise StudioError(f"Efecto desconocido: {name}. Disponibles: {', '.join([*EFFECTS, 'ambient'])}")
    duration, source, filters = EFFECTS[name]
    ffmpeg(["-f", "lavfi", "-i", source, "-af", filters, "-t", str(duration), "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", target], timeout=60, log_dir=log_dir)
    return target


def _ambient(target: Path, seconds: float, log_dir: Path | None) -> Path:
    """Progresión lenta de cuatro acordes con pulso grave: discreta bajo la voz."""
    length, voices = 4.0, []
    for index, chord in enumerate(CHORDS):
        # Cada acorde suena cuando le toca y se funde con los vecinos
        gate = f"pow(max(0,cos(PI*(mod(t/{length}-{index}+2,4)-2)/1.9))*lt(abs(mod(t/{length}-{index}+2,4)-2),0.95),0.7)"
        tones = "+".join(f"{0.17 / (k + 1):.3f}*(sin(2*PI*{f}*t)+0.6*sin(2*PI*{f * 1.004:.3f}*t))" for k, f in enumerate(chord))
        voices.append(f"({gate})*({tones})")
    pulse = "0.16*sin(2*PI*55*t)*exp(-mod(t,1)*5)+0.02*(random(0)*2-1)*exp(-mod(t+0.5,1)*26)"
    ffmpeg(["-f", "lavfi", "-i", f"aevalsrc='{'+'.join(voices)}+{pulse}':d={seconds}:s=48000", "-af", "lowpass=f=2600,aecho=0.7:0.5:90|140:0.25|0.18,volume=0.8", "-t", str(seconds), "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", target], timeout=300, log_dir=log_dir)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    make = sub.add_parser("create")
    make.add_argument("name")
    make.add_argument("output", type=Path)
    make.add_argument("--seconds", type=float)
    args = parser.parse_args()
    if args.command == "list":
        print("\n".join([f"{n} ({d[0]} s)" for n, d in EFFECTS.items()] + ["ambient (duración libre)"]))
    else:
        if args.output.exists():
            raise StudioError(f"Ya existe {args.output}")
        print(create(args.name, args.output, args.seconds))
    return 0


if __name__ == "__main__":
    main_guard(main)
