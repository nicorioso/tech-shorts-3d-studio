"""Interpreta los argumentos de la skill y solicitudes en lenguaje natural.

  parse_request.py "script Por qué se calienta un procesador --duration 45"
  echo "$TEXTO" | parse_request.py --stdin

Devuelve JSON: mode, confidence, target, options, project, warnings. Es una ayuda:
si confidence es "low", decide con el contexto de la conversación.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata

from common.cli import main_guard
from common.config import list_styles
from common.paths import CONFIG_DIR, StudioError, read_json

MODES = ("ideas", "research", "script", "storyboard", "inspect", "model", "animate", "preview",
         "render", "edit", "qa", "publish-pack", "full", "resume", "doctor")
ALIASES = {"idea": "ideas", "investigar": "research", "investiga": "research", "guion": "script",
           "escenas": "storyboard", "inspeccionar": "inspect", "modelo": "model", "modelar": "model",
           "animar": "animate", "previsualizar": "preview", "renderizar": "render", "editar": "edit",
           "montar": "edit", "publicar": "publish-pack", "publish": "publish-pack", "completo": "full",
           "continuar": "resume", "reanudar": "resume", "diagnostico": "doctor"}
GENERATORS = {"gpu": r"\b(gpu|tarjetas? (grafica|de video)s?)\b", "ram": r"\b(memorias? ram|ram)\b",
              "cpu": r"\b(cpu|procesador(es)?)\b", "motherboard": r"\b(placas? (base|madre)|motherboard)\b",
              "cooler": r"\b(disipador(es)?|cooler)\b", "fan": r"\bventilador(es)?\b",
              "case": r"\b(gabinete|chasis|torre)\b", "ssd": r"\b(ssd|m\.?2|nvme)\b",
              "psu": r"\b(fuente de (alimentacion|poder)|psu)\b", "setup": r"\b(monitor|escritorio|setup)\b"}
# Primera coincidencia gana: de lo más específico a lo más general.
RULES = (
    ("resume", r"\b(continua|continuar|retoma|retomar|reanuda|sigue con)\b.*\b(video|short|proyecto|produccion)|\bdejamos (pendiente|a medias)\b"),
    ("doctor", r"\b(diagnostic\w*|dependencias|que (me )?falta (instalar|para renderizar))\b"),
    ("edit", r"\b(corrige|arregla|ajusta|cambia)\b.*\b(subtitulos?|audio|musica|montaje|volumen|transicion\w*)\b|\b(monta|edita)r?\b.*\b(video|short|escenas)\b"),
    ("qa", r"\b(calidad|control de calidad|qa)\b.*\b(video|short|produccion)\b|\b(revisa|evalua)\b.*\b(video|short|montaje)\b"),
    ("publish-pack", r"\b(titulos?|hashtags?|descripcion(es)?|portadas?|miniaturas?)\b.*\b(video|short|reel|tiktok|publica\w*)\b"),
    ("inspect", r"\b(revisa|inspecciona|analiza|verifica)\b.*(\b(modelo|malla|archivo)\b|\.glb|\.blend|\.obj|\.gltf)"),
    ("script", r"\b(guion|libreto)\b"),
    ("storyboard", r"\bstoryboard\b|\b(escenas|planos)\b.*\b(video|short)\b"),
    ("ideas", r"\bideas?\b"),
    ("animate", r"\b(anima|animacion|animar)\b"),
    ("model", r"\b(modela|modelar|modelo 3d|crea un modelo)\b"),
    ("preview", r"\bprevisualiza\w*\b|\bpreview\b"),
    ("render", r"\brenderiza\w*\b"),
    ("full", r"\b(crea|haz|produce|genera|hazme|quiero)\b.*\b(short|video|reel|tiktok)\b"),
    ("research", r"\b(investiga|verifica|contrasta)\b|\b(noticia|rumor)\b"),
    ("full", r"\bcompara\b"),
)
VALUE_OPTIONS = {"duration": float, "fps": int, "style": str, "profile": str, "platform": str, "slug": str,
                 "wpm": int, "voice": str, "detail": str, "seed": int, "output": str, "root": str,
                 "scene": str, "engine": str}
FLAG_OPTIONS = {"dry-run", "no-audio", "no-burn", "json"}


def plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def tokenize(text: str) -> list[str]:
    """Separa por espacios respetando comillas dobles; conserva '\\' de rutas Windows."""
    if text.count('"') % 2:
        text = text.replace('"', " ")
    return [quoted or bare for quoted, bare in re.findall(r'"([^"]*)"|(\S+)', text) if quoted or bare]


def parse_options(tokens: list[str]) -> tuple[list[str], dict, list[str]]:
    words, options, warnings = [], {}, []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not re.match(r"--[a-zA-Z]", token):
            words.append(token)
            continue
        name, has_value, value = token[2:].partition("=")
        name = name.lower()
        if name in FLAG_OPTIONS:
            options[name.replace("-", "_")] = True
            continue
        if name not in VALUE_OPTIONS:
            warnings.append(f"Opción desconocida ignorada: --{name}")
            continue
        if not has_value:
            if index >= len(tokens) or tokens[index].startswith("--"):
                warnings.append(f"--{name} necesita un valor")
                continue
            value = tokens[index]
            index += 1
        try:
            options[name] = VALUE_OPTIONS[name](value.rstrip("s") if name == "duration" else value)
        except ValueError:
            warnings.append(f"Valor inválido para --{name}: {value}")
    return words, options, warnings


def check_options(options: dict, warnings: list[str]) -> None:
    """Normaliza y avisa de valores fuera de lo previsto; no los cambia en silencio."""
    if "style" in options:
        name = plain(options["style"]).replace(" ", "-").replace("_", "-")
        matches = [s for s in list_styles() if name == s or name in s]
        if len(matches) == 1:
            options["style"] = matches[0]
        else:
            warnings.append(f"Estilo no reconocido: {options.pop('style')}. Disponibles: {', '.join(list_styles())}")
    profiles = read_json(CONFIG_DIR / "render-profiles.json")["profiles"]
    if options.get("profile", "draft") not in profiles:
        warnings.append(f"Perfil no reconocido: {options.pop('profile')}. Disponibles: {', '.join(profiles)}")
    if options.get("duration", 45) not in (30, 45, 60):
        warnings.append(f"Duración no estándar: {options['duration']} s (habituales: 30, 45, 60)")
    if options.get("fps", 30) not in (30, 60):
        warnings.append(f"FPS no estándar: {options['fps']}")


def parse(text: str) -> dict:
    words, options, warnings = parse_options(tokenize(text.strip()))
    if words and words[0].lstrip("/") == "tech-shorts-3d-studio":
        words = words[1:]
    target = " ".join(words)
    mode, confidence = None, "high"
    if words:
        first = plain(words[0])
        first = ALIASES.get(first, first)
        if first in MODES:
            mode, target = first, " ".join(words[1:])
    low = plain(target)
    if mode is None and target:
        confidence = "medium"
        mode = next((name for name, pattern in RULES if re.search(pattern, low)), None)
        if mode is None:
            mode, confidence = "full", "low"
            warnings.append("No se reconoció un modo; se propone 'full'. Confirma la intención por contexto.")
    if mode is None:
        confidence = "low"
        warnings.append("Sin argumentos: muestra los modos disponibles o pregunta qué producir.")
    if "duration" not in options:
        spoken = re.search(r"\b(\d{2,3})\s*(s|seg|segundos)\b", low)
        if spoken:
            options["duration"] = float(spoken.group(1))
    check_options(options, warnings)
    result = {"mode": mode, "confidence": confidence, "target": target, "options": options, "warnings": warnings}
    if mode in ("model", "animate"):
        result["generator"] = next((g for g, pattern in GENERATORS.items() if re.search(pattern, low)), None)
    if mode == "resume":
        result["project"] = None if re.search(r"\b(video|dejamos|pendiente|produccion)\b", low) or not target else target
    if mode in ("edit", "qa", "render", "preview", "publish-pack") and re.search(r"\b(anterior|ultim[oa])\b", low):
        result["project"] = None
    if "project" in result and result["project"] is None:
        result["project_hint"] = "latest"
    needs_target = {"research", "script", "inspect", "model", "full"}
    if mode in needs_target and not target:
        warnings.append(f"El modo '{mode}' necesita un tema, modelo o ruta.")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     add_help=False)
    parser.add_argument("--stdin", action="store_true")
    parser.add_argument("--help", action="help")
    known, rest = parser.parse_known_args()
    # Un argumento con espacios que no sea el único conserva sus comillas.
    text = sys.stdin.read() if known.stdin else (
        rest[0] if len(rest) == 1 else " ".join(f'"{r}"' if " " in r else r for r in rest))
    if not isinstance(text, str):
        raise StudioError("Entrada no válida")
    print(json.dumps(parse(text), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    main_guard(main)
