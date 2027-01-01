"""Rutas, localización de herramientas externas, hashes y escritura atómica."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
SKILL_DIR = SCRIPTS_DIR.parent
CONFIG_DIR = SKILL_DIR / "config"
SCHEMAS_DIR = SKILL_DIR / "schemas"
TEMPLATES_DIR = SKILL_DIR / "templates"

PROJECT_DIRS = (
    "research", "scripts", "storyboard", "assets/models", "assets/textures",
    "assets/audio", "assets/fonts", "blender", "previews", "renders", "audio",
    "subtitles", "editing", "exports", "publishing", "reports", "logs",
)


class StudioError(Exception):
    """Error esperado: se muestra al usuario sin traza."""


def setup_console() -> None:
    """Fuerza UTF-8 en la consola (Windows usa la página de códigos local)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8-sig", errors="replace")  # PowerShell puede anteponer un BOM


def work_root(explicit: str | os.PathLike | None = None) -> Path:
    """Raíz de trabajo: argumento, TECH_SHORTS_ROOT o directorio actual."""
    return Path(explicit or os.environ.get("TECH_SHORTS_ROOT") or Path.cwd()).resolve()


def output_root(root: str | os.PathLike | None = None) -> Path:
    """Carpeta de producciones. TECH_SHORTS_OUTPUT permite sacarla de OneDrive."""
    override = os.environ.get("TECH_SHORTS_OUTPUT")
    if override and root is None:
        return Path(override).resolve()
    return work_root(root) / "output"


def slugify(text: str, max_length: int = 60) -> str:
    """Convierte un tema en un identificador de carpeta ASCII seguro."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    if len(slug) > max_length:
        slug = slug[:max_length].rsplit("-", 1)[0].strip("-") or slug[:max_length]
    if not slug:
        raise StudioError(f"No se puede derivar un slug de: {text!r}")
    if slug in {"con", "prn", "aux", "nul"} or re.fullmatch(r"(com|lpt)\d", slug):
        slug = f"video-{slug}"
    return slug


def project_dir(slug_or_path: str, root: str | os.PathLike | None = None) -> Path:
    """Resuelve un proyecto existente por ruta o slug (admite prefijo único). 'slug@v02' abre una versión."""
    slug_or_path, _, version = str(slug_or_path).partition("@")
    if version:
        folder = project_dir(slug_or_path, root) / "versions" / version
        if not (folder / "manifest.json").is_file():
            raise StudioError(f"No existe la versión {version} de {slug_or_path}")
        return folder
    direct = Path(slug_or_path)
    if (direct / "manifest.json").is_file():
        return direct.resolve()
    base = output_root(root)
    try:
        slug = slugify(slug_or_path)
    except StudioError:
        slug = slug_or_path
    if (base / slug / "manifest.json").is_file():
        return base / slug
    options = [p.parent for p in base.glob("*/manifest.json") if slug in p.parent.name]
    if len(options) == 1:
        return options[0]
    if options:
        raise StudioError("Proyecto ambiguo: " + ", ".join(sorted(p.name for p in options)))
    raise StudioError(f"No existe el proyecto '{slug_or_path}' en {base}")


def ensure_inside(path: Path, parent: Path) -> Path:
    """Impide escribir fuera de la carpeta indicada (p. ej. rutas con '..')."""
    resolved, base = path.resolve(), parent.resolve()
    if resolved != base and base not in resolved.parents:
        raise StudioError(f"Ruta fuera de {base}: {resolved}")
    return resolved


def sha256_file(path: str | os.PathLike) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_data(data: Any) -> str:
    """Hash estable de datos serializables."""
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sha256_files(paths: Iterable[Path]) -> str:
    """Hash combinado de varios archivos (nombre + contenido)."""
    return sha256_data([[p.name, sha256_file(p)] for p in sorted(paths)])


def read_json(path: str | os.PathLike) -> Any:
    try:
        return json.loads(_patiently(lambda: Path(path).read_text(encoding="utf-8-sig")))
    except FileNotFoundError:
        raise StudioError(f"No existe el archivo: {path}") from None
    except json.JSONDecodeError as exc:
        raise StudioError(f"JSON inválido en {path}: línea {exc.lineno}, {exc.msg}") from None


def write_text(path: str | os.PathLike, text: str) -> Path:
    """Escritura atómica: archivo temporal en la misma carpeta y os.replace."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        _patiently(lambda: os.replace(temp, target))
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    return target


def _patiently(action):
    """Reintenta ante bloqueos breves: OneDrive, el antivirus u otro proceso que está reemplazando el archivo."""
    import time
    for attempt in range(6):
        try:
            return action()
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.1 * (attempt + 1))


@contextmanager
def file_lock(path: Path, timeout: float = 30, stale: float = 120):
    """Bloqueo entre procesos mediante creación exclusiva de un archivo."""
    import time
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - path.stat().st_mtime > stale:
                    path.unlink(missing_ok=True)  # quedó de un proceso interrumpido
                    continue
            except OSError:
                pass  # otro proceso acaba de soltar el bloqueo: se reintenta
            if time.monotonic() > deadline:
                raise StudioError(f"Otro proceso mantiene el bloqueo {path}") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def write_json(path: str | os.PathLike, data: Any) -> Path:
    return write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def backup_if_changed(path: Path, new_text: str) -> Path | None:
    """Guarda la versión anterior como nombre.vN.ext si el contenido va a cambiar."""
    if not path.is_file() or path.read_text(encoding="utf-8") == new_text:
        return None
    number = 1
    while (copy := path.with_name(f"{path.stem}.v{number}{path.suffix}")).exists():
        number += 1
    shutil.copy2(path, copy)
    return copy


def write_versioned(path: Path, text: str) -> Path:
    """Escritura atómica que conserva la versión previa."""
    backup_if_changed(path, text)
    return write_text(path, text)


def _version_key(path: Path) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", path.parent.name)) or (0,)


def find_blender() -> Path | None:
    """BLENDER_BIN, PATH o ubicaciones habituales (la versión más reciente)."""
    override = os.environ.get("BLENDER_BIN")
    if override:
        if not Path(override).is_file():
            raise StudioError(f"BLOQUEADO: BLENDER_BIN apunta a un archivo inexistente: {override}")
        return Path(override)
    found = shutil.which("blender")
    if found:
        return Path(found)
    installs = find_all_blenders()
    return installs[0] if installs else None


def find_all_blenders() -> list[Path]:
    """Instalaciones locales conocidas, de más nueva a más antigua."""
    options: list[Path] = []
    if os.name == "nt":
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(variable)
            if base:
                options += Path(base, "Blender Foundation").glob("Blender */blender.exe")
    else:
        options += [p for p in map(Path, ("/usr/bin/blender", "/usr/local/bin/blender",
                                          "/snap/bin/blender")) if p.is_file()]
        for base in (Path("/opt"), Path.home()):
            options += base.glob("blender*/blender")
    return sorted(options, key=_version_key, reverse=True)


def find_tool(name: str) -> Path | None:
    """FFmpeg/FFprobe/otros: variable <NOMBRE>_BIN o PATH."""
    override = os.environ.get(f"{name.upper().replace('-', '_')}_BIN")
    found = override or shutil.which(name)
    return Path(found) if found else None


def require_tool(name: str) -> str:
    path = find_blender() if name == "blender" else find_tool(name)
    if not path:
        raise StudioError(f"BLOQUEADO: no se encontró '{name}'. Ejecuta doctor.py para ver cómo habilitarlo.")
    return str(path)
