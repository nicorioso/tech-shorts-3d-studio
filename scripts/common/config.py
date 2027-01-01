"""Carga y combinación de configuración: defaults < proyecto < argumentos."""
from __future__ import annotations

import copy
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from .paths import CONFIG_DIR, StudioError, read_json


def deep_merge(base: dict, override: dict) -> dict:
    """Fusiona diccionarios sin modificar los originales; las listas se reemplazan."""
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def load_config(override: dict | None = None) -> dict:
    """Configuración efectiva, con rangos validados."""
    config = deep_merge(read_json(CONFIG_DIR / "defaults.json"), override or {})
    video, voice = config["video"], config["voice"]
    for key in ("width", "height"):
        if not isinstance(video[key], int) or video[key] < 16 or video[key] % 2:
            raise StudioError(f"video.{key} debe ser un entero par (yuv420p): {video[key]}")
    if video["width"] >= video["height"]:
        raise StudioError(f"El video debe ser vertical: {video['width']}×{video['height']}")
    if not isinstance(video["fps"], int) or not 1 <= video["fps"] <= 120:
        raise StudioError(f"video.fps debe ser un entero entre 1 y 120: {video['fps']}")
    if not 3 <= video["duration_seconds"] <= 180:
        raise StudioError("video.duration_seconds debe estar entre 3 y 180")
    if not voice["wpm_min"] <= voice["wpm"] <= voice["wpm_max"]:
        raise StudioError(f"voice.wpm fuera de {voice['wpm_min']}-{voice['wpm_max']}: {voice['wpm']}")
    load_style(config["style"])
    return config


def list_styles() -> list[str]:
    return sorted(p.stem for p in (CONFIG_DIR / "styles").glob("*.json"))


def load_style(name: str, override: dict | None = None) -> dict:
    """Estilo por nombre. Un estilo puede heredar de otro mediante 'extends'."""
    path = CONFIG_DIR / "styles" / f"{name}.json"
    if not path.is_file():
        raise StudioError(f"Estilo desconocido '{name}'. Disponibles: {', '.join(list_styles())}")
    style = read_json(path)
    parent = style.pop("extends", None)
    if parent:
        style = deep_merge(load_style(parent), style)
    return deep_merge(style, override or {})


def load_profile(name: str) -> dict:
    profiles = read_json(CONFIG_DIR / "render-profiles.json")["profiles"]
    if name not in profiles:
        raise StudioError(f"Perfil desconocido '{name}'. Disponibles: {', '.join(profiles)}")
    return {"name": name, **profiles[name]}


def load_thresholds() -> dict:
    return read_json(CONFIG_DIR / "quality-thresholds.json")


def load_safe_zone(platform: str) -> dict:
    zones = read_json(CONFIG_DIR / "safe-zones.json")["zones"]
    if platform not in zones:
        raise StudioError(f"Zona segura desconocida '{platform}'. Disponibles: {', '.join(zones)}")
    return zones[platform]


@lru_cache(maxsize=1)
def font_files() -> dict[str, Path]:
    """Nombre de cada tipografía instalada, en minúsculas, y su archivo."""
    found: dict[str, Path] = {}
    if os.name == "nt":
        import winreg
        system = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                    for index in range(winreg.QueryInfoKey(key)[1]):
                        label, value, _ = winreg.EnumValue(key, index)
                        for part in label.split(" (")[0].split("&"):
                            found[part.strip().lower()] = system / str(value)  # una ruta absoluta reemplaza a 'system'
            except OSError:
                continue
    else:
        try:
            listing = subprocess.run(["fc-list", ":", "file", "family"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired):
            return {}
        for line in listing.splitlines():
            file, _, names = line.partition(":")
            for name in names.split(","):
                found.setdefault(name.strip().lower(), Path(file.strip()))
    return found


def installed_fonts() -> frozenset[str]:
    return frozenset(font_files())


def copy_font(candidates: list[str], folder: Path) -> str:
    """Copia la tipografía junto al trabajo y devuelve la opción para drawtext.

    Sin archivo explícito, drawtext depende de Fontconfig, que en Windows suele faltar.
    """
    files = font_files()
    options = [files[n.lower()] for n in [*candidates, "Arial", "Segoe UI", "DejaVu Sans"] if n.lower() in files]
    source = next((p for p in options if p.is_file()), None) or next((p for p in files.values() if p.suffix.lower() in (".ttf", ".otf") and p.is_file()), None)
    if source is None:
        raise StudioError("BLOQUEADO: no se encontró ninguna tipografía TrueType para escribir texto sobre imágenes")
    shutil.copyfile(source, folder / f"font{source.suffix}")
    return f"fontfile=font{source.suffix}"


def resolve_font(candidates: list[str]) -> str:
    """Primera tipografía instalada; si ninguna lo está, la última de la lista."""
    available = installed_fonts()
    return next((name for name in candidates if name.lower() in available), candidates[-1])


def get_path(data: dict, dotted: str) -> Any:
    for key in dotted.split("."):
        data = data[key]
    return data


def project_config(project: Path) -> dict:
    """Configuración efectiva de un proyecto (project.json > config)."""
    return load_config(read_json(project / "project.json").get("config"))
