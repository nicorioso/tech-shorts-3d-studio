"""Diagnóstico del entorno: qué hay, qué falta, qué se degrada y cómo habilitarlo. No instala nada.

  doctor.py            # comprobación completa (sondas en paralelo)
  doctor.py --gpu-test # además renderiza una escena mínima con EEVEE y con la GPU en Cycles
  doctor.py --json
Salida 1 si falta algo imprescindible para producir video.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common.blender_runner import run_blender
from common.cli import main_guard
from common.config import load_style, resolve_font
from common.ffmpeg import listing
from common.logging_utils import run
from common.paths import CONFIG_DIR, SKILL_DIR, StudioError, find_all_blenders, find_blender, find_tool, output_root, read_json

OK, WARN, FAIL = "OK", "AVISO", "FALTA"
NEEDED_FILTERS = {"ass": "subtítulos integrados", "xfade": "transiciones", "loudnorm": "normalización", "sidechaincompress": "ducking", "blackdetect": "QA de negros", "freezedetect": "QA de congelamientos",
                  "silencedetect": "QA de silencios", "ebur128": "medición de loudness", "tile": "hojas de contacto", "drawtext": "textos de portada", "alimiter": "limitador"}


def item(name: str, state: str, detail: str, fix: str = "", needed: bool = False) -> dict:
    return {"name": name, "state": state, "detail": detail, "fix": fix, "required": needed}


def check_python() -> list[dict]:
    good = sys.version_info >= (3, 10)
    return [item("Python", OK if good else FAIL, f"{platform.python_version()} ({sys.executable})", "" if good else "Instala Python 3.10 o posterior", True)]


def check_blender() -> list[dict]:
    try:
        chosen = find_blender()
    except StudioError as exc:
        return [item("Blender", FAIL, str(exc), "Instala Blender 4.2 LTS o posterior desde blender.org, o define BLENDER_BIN", True)]
    result = []
    for path in find_all_blenders():
        text = run([path, "--version"], timeout=60).stdout.splitlines()[0]
        version = tuple(map(int, re.search(r"(\d+)\.(\d+)", text).groups()))
        mark = " ← en uso" if Path(path) == Path(chosen) else ""
        result.append(item("Blender", OK if version >= (4, 2) else WARN, f"{text}: {path}{mark}", "" if version >= (4, 2) else "Se recomienda 4.2 LTS o posterior", bool(mark)))
    return result


def check_ffmpeg() -> list[dict]:
    result = []
    for tool in ("ffmpeg", "ffprobe"):
        path = find_tool(tool)
        detail = run([path, "-version"], timeout=30).stdout.splitlines()[0][:70] if path else "no encontrado"
        result.append(item(tool, OK if path else FAIL, detail, "" if path else f"Instala FFmpeg (ffmpeg.org) o define {tool.upper()}_BIN", True))
    if find_tool("ffmpeg"):
        missing = [f"{n} ({why})" for n, why in NEEDED_FILTERS.items() if n not in listing("filters")]
        result.append(item("Filtros", WARN if missing else OK, "faltan: " + ", ".join(missing) if missing else f"{len(NEEDED_FILTERS)} necesarios disponibles", "Usa una compilación 'full' de FFmpeg" if missing else ""))
        encoders = [e for e in ("libx264", "h264_amf", "h264_nvenc", "h264_qsv") if e in listing("encoders")]
        result.append(item("H.264", OK if "libx264" in encoders else FAIL, ", ".join(encoders) or "ninguno", "" if "libx264" in encoders else "Instala un FFmpeg con libx264", True))
        # Aparecer en la lista no implica que el equipo lo soporte: se codifica una muestra
        for encoder in encoders[1:]:
            try:
                run([find_tool("ffmpeg"), "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=640x1136:d=0.3", "-pix_fmt", "yuv420p", "-c:v", encoder, "-f", "null", "-"], timeout=30)
                result.append(item(f"Codificación {encoder}", OK, "probada (opcional: config encode.encoder)"))
            except StudioError:
                result.append(item(f"Codificación {encoder}", WARN, "incluida en FFmpeg pero no funciona en este equipo", "Se usa libx264 (CPU)"))
    return result


def check_voice() -> list[dict]:
    from media.synthesize_voice import available_engines
    try:
        engines = available_engines()
    except (StudioError, OSError) as exc:
        return [item("Voz local", WARN, f"no se pudo consultar: {exc}", "Usa grabaciones propias en audio/voice_src/")]
    if not engines:
        return [item("Voz local", WARN, "ninguna en español", "Instala una voz en Windows (Configuración > Hora e idioma > Voz), Piper con PIPER_MODEL, o graba la narración. Sin voz se trabaja con tiempos estimados")]
    return [item("Voz local", OK, f"{name}: {detail}") for name, detail in engines.items()]


def check_voice_profiles() -> list[dict]:
    """Identidades vocales del módulo voice/ y cuál usa el canal."""
    from media.synthesize_voice import studio
    from voice.engines.base import registry
    engines, active = registry(), studio.defaults()["active_profile"]
    missing = {name: engines[data["engine"]].missing(data) for name, data in studio.profiles().items()}
    ready = [name for name, problem in missing.items() if not problem]
    detail = f"{len(ready)} de {len(missing)} perfiles listos; voz del canal: {active or 'la original de la skill'}"
    broken = len(ready) < len(missing) if not active else active not in ready
    return [item("Identidad vocal", WARN if broken else OK, detail, "Instalación en voice/README.md" if broken else "")]


def check_fonts() -> list[dict]:
    missing = {}
    for path in (CONFIG_DIR / "styles").glob("*.json"):
        typography = load_style(path.stem)["typography"]
        for role in ("title", "caption"):
            wanted = typography[role]
            first = wanted[0] if isinstance(wanted, list) else wanted
            chosen = resolve_font(wanted)
            if chosen != first:
                missing[first] = chosen
    return [item("Tipografías", WARN if missing else OK, "; ".join(f"{a} → {b}" for a, b in missing.items()) if missing else "las preferidas están instaladas", "Se usa la alternativa indicada" if missing else "")]


def check_system(root: str | None) -> list[dict]:
    result = [item("Sistema", OK, f"{platform.system()} {platform.release()}, {os.cpu_count()} hilos")]
    output = output_root(root)
    existing = next(p for p in (output, *output.parents) if p.exists())
    free = shutil.disk_usage(existing).free / 1e9
    result.append(item("Disco", OK if free > 20 else WARN, f"{free:.0f} GB libres en {existing.anchor}", "" if free > 20 else "Libera espacio: un render final puede ocupar varios GB"))
    writable = os.access(existing, os.W_OK)
    result.append(item("Salida", OK if writable else FAIL, str(output), "" if writable else "Sin permiso de escritura: usa --root o TECH_SHORTS_OUTPUT", True))
    if "onedrive" in str(output).lower():
        result.append(item("OneDrive", WARN, "la salida está en una carpeta sincronizada: miles de PNG se subirían a la nube", "Define TECH_SHORTS_OUTPUT con una carpeta fuera de OneDrive, por ejemplo D:\\tech-shorts-output"))
    if os.name == "nt":
        try:
            names = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"], capture_output=True, text=True, timeout=30, check=True, stdin=subprocess.DEVNULL).stdout.split("\n")
            result.append(item("GPU", OK, ", ".join(n.strip() for n in names if n.strip()) or "no detectada"))
        except (OSError, subprocess.SubprocessError) as exc:
            result.append(item("GPU", WARN, f"no se pudo consultar: {exc}"))
    return result


def gpu_test() -> list[dict]:
    """Renderiza de verdad: que Blender liste la GPU no demuestra que funcione."""
    def attempt(engine: str) -> dict:
        label = {"eevee": "EEVEE sin ventana", "cycles": "Cycles con GPU"}[engine]
        with tempfile.TemporaryDirectory(prefix="ts_gpu_") as temp:
            report = Path(temp) / "r.json"
            try:
                run_blender("gpu_probe.py", ["--engine", engine, "--output", report], timeout=240, expect=report)
                data = read_json(report)
            except StudioError as exc:
                return item(label, WARN, f"falló: {str(exc)[-200:]}", "Usa el otro motor o Cycles por CPU (--engine cycles)")
        if engine == "cycles" and data["device"] == "CPU":
            return item(label, WARN, f"sin GPU compatible: Cycles usará CPU ({data['seconds']} s la muestra)", "Actualiza el controlador de video; mientras tanto usa EEVEE")
        return item(label, OK if data["pixels_ok"] else WARN, f"{data['device']} {data['name']}, {data['seconds']} s, imagen {'correcta' if data['pixels_ok'] else 'vacía'}")
    return [attempt("eevee"), attempt("cycles")]


def diagnose(root: str | None = None, gpu: bool = False) -> list[dict]:
    probes = [check_python, check_blender, check_ffmpeg, check_voice, check_voice_profiles, check_fonts, lambda: check_system(root)]
    with ThreadPoolExecutor() as pool:
        groups = list(pool.map(lambda probe: probe(), probes))
    return [i for group in groups for i in group] + (gpu_test() if gpu else [])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root")
    parser.add_argument("--gpu-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    started = time.monotonic()
    found = diagnose(args.root, args.gpu_test)
    blocked = [i for i in found if i["state"] == FAIL and i["required"]]
    if args.json:
        print(json.dumps({"skill": str(SKILL_DIR), "ready": not blocked, "checks": found}, ensure_ascii=False, indent=2))
        return 1 if blocked else 0
    for i in found:
        print(f"[{i['state']:<5}] {i['name']}: {i['detail']}")
        if i["fix"]:
            print(f"         → {i['fix']}")
    if not args.gpu_test:
        print("[INFO ] Render por GPU no probado: añade --gpu-test")
    print(f"\n{'Falta lo imprescindible: ' + ', '.join(i['name'] for i in blocked) if blocked else 'Listo para producir.'} ({time.monotonic() - started:.1f} s)")
    return 1 if blocked else 0


if __name__ == "__main__":
    main_guard(main)
