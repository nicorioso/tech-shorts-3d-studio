"""Utilidades compartidas de las pruebas: carpeta aislada, ejecución de scripts y medios sintéticos."""
from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

from common.paths import find_blender, find_tool  # noqa: E402

needs_blender = unittest.skipUnless(find_blender(), "BLOQUEADO: Blender no está instalado")
needs_ffmpeg = unittest.skipUnless(find_tool("ffmpeg") and find_tool("ffprobe"), "BLOQUEADO: FFmpeg no está instalado")


def script(name: str, *args, code: int | None = 0, cwd: Path | None = None, timeout: float = 240, env: dict | None = None) -> subprocess.CompletedProcess:
    """Ejecuta un script como lo haría Claude y comprueba el código de salida."""
    result = subprocess.run([sys.executable, str(SCRIPTS / name), *map(str, args)], capture_output=True, text=True, encoding="utf-8", cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL, env={**os.environ, **(env or {})})
    if code is not None and result.returncode != code:
        raise AssertionError(f"{name} {' '.join(map(str, args))}\nsalida {result.returncode}, se esperaba {code}\n{result.stdout[-1500:]}\n{result.stderr[-2500:]}")
    return result


class TempCase(unittest.TestCase):
    """Cada clase trabaja en una carpeta con espacios y acentos, para probar esas rutas siempre."""

    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp(prefix="ts prueba ñ "))
        cls.addClassCleanup(shutil.rmtree, cls.folder, ignore_errors=True)


@functools.cache
def mini_script() -> dict:
    return json.loads((FIXTURES / "mini_script.json").read_text(encoding="utf-8"))


def fresh(data: dict) -> dict:
    return json.loads(json.dumps(data))


def synthetic_video(path: Path, *, seconds: float = 2, size: str = "360x640", fps: int = 30, audio: str | None = "sine=f=440:r=48000", source: str = "testsrc2", extra: tuple = ()) -> Path:
    """Video de prueba generado con lavfi."""
    from common.ffmpeg import ffmpeg
    command = ["-f", "lavfi", "-i", f"{source}{':' if '=' in source else '='}s={size}:r={fps}:d={seconds}"]
    if audio:
        command += ["-f", "lavfi", "-i", audio, "-c:a", "aac", "-shortest"]
    ffmpeg([*command, "-t", str(seconds), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", *extra, path], timeout=60)
    return path


def make_project(root: Path, slug: str, *, style: str = "low-poly-studio", voice: str = "none"):
    """Proyecto mínimo de dos escenas con guion y storyboard construidos."""
    from common.project import Project
    config = {"style": style, "video": {"duration_seconds": 4}, "voice": {"engine": voice}, "render": {"jobs": 2}}
    project = Project.create("Prueba sintética", slug=slug, root=str(root), config=config)
    for name, target in (("mini_script.json", "scripts/script.json"), ("mini_scenes.json", "storyboard/scenes_draft.json")):
        shutil.copy2(FIXTURES / name, project.path / target)
    for name in ("build_script", "build_storyboard"):
        script(f"editorial/{name}.py", slug, "--root", root)
    return Project.open(slug, str(root))
