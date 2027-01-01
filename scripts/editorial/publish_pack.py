"""Valida publishing/publishing.json y genera publishing.md por plataforma con portadas. No publica nada."""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import copy_font, load_style
from common.ffmpeg import ffmpeg, listing, probe
from common.frames import frame_name
from common.paths import StudioError, read_json, write_versioned
from common.project import Project
from common.timecode import short_time
from common.timeline import active_file
from common.validation import require_valid
from media.extract_frames import extract

NAMES = {"tiktok": "TikTok", "shorts": "YouTube Shorts", "reels": "Instagram Reels"}
TITLE_LIMIT = {"tiktok": 90, "shorts": 100, "reels": 90}  # 100 es el máximo de YouTube; el resto, criterio interno


def check(data: dict, duration: float | None) -> list[str]:
    """Reglas que el esquema no expresa."""
    problems = []
    for name, pack in data["platforms"].items():
        if pack["recommended_title"] not in pack["titles"]:
            problems.append(f"{name}: el título recomendado no está entre los cinco")
        problems += [f"{name}: título de {len(t)} caracteres: {t}" for t in pack["titles"] if len(t) > TITLE_LIMIT[name]]
        problems += [f"{name}: la portada en {c['time']} s queda fuera del video" for c in pack["covers"] if duration and c["time"] >= duration]
    return problems


def clean_frame(project: Project, video: Path, seconds: float) -> Path | None:
    """Fotograma renderizado sin títulos ni subtítulos que corresponde a un instante del video."""
    index = next((i for i in (project.path / "renders").glob("*/index.json") if f"-{i.parent.name}" in video.stem.removeprefix(project.slug)), None)
    if index is None:
        return None
    scenes, rendered = read_json(active_file(project.path, "scenes.json")), read_json(index)
    number = int(seconds * scenes["fps"])
    scene = next((s for s in scenes["scenes"] if s["start_frame"] <= number < s["end_frame"]), None)
    if scene is None or scene["id"] not in rendered:
        return None
    path = project.path / rendered[scene["id"]]["folder"] / frame_name(number - scene["start_frame"] + 1)
    return path if path.is_file() else None


def cover(video: Path, item: dict, target: Path, style: dict, log_dir: Path, frame: Path | None = None) -> Path:
    """Fotograma con el texto de portada. Sin 'frame' lo toma del video, que puede llevar texto integrado."""
    info = probe(video, count_frames=True)["video"]
    frame = frame or extract(video, [min(info["frames"] - 1, int(item["time"] * info["fps"]))], target.parent / "frames", prefix=target.stem, log_dir=log_dir)[0]
    if "drawtext" not in listing("filters"):
        raise StudioError("BLOQUEADO: este FFmpeg no incluye drawtext; usa publishing/frames como base")
    words, lines = item["text"].split(), [""]
    for word in words:
        if lines[-1] and len(lines[-1]) + len(word) + 1 > 12:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    longest = max(map(len, lines))
    size = min(info["width"] // 9, int(info["width"] * 0.84 / (longest * 0.62)))
    with tempfile.TemporaryDirectory(prefix="ts_portada_") as temp:
        folder, draws = Path(temp), []
        font = copy_font(style["typography"]["title"], folder)
        for index, line in enumerate(lines):
            (folder / f"{index}.txt").write_text(line, encoding="utf-8")
            draws.append(f"drawtext={font}:textfile={index}.txt:fontsize={size}:fontcolor=white:borderw={max(2, size // 12)}:bordercolor=black:x=(w-tw)/2:y=h*0.1+{int(index * size * 1.15)}")
        ffmpeg(["-i", frame.resolve(), "-vf", ",".join(draws), "-frames:v", "1", target.resolve()], cwd=folder, timeout=60, log_dir=log_dir)
    return target


def render(data: dict, topic: str, video: str, covers: dict) -> str:
    lines = [f"# Paquete de publicación — {topic}", "", f"Video: {video or 'sin exportar'}", "", "> Nada se publica automáticamente: revisa y sube tú el contenido.", ""]
    for key, pack in data["platforms"].items():
        lines += [f"## {NAMES[key]}", "", "**Títulos**", "", *[f"{i}. {t}{' ← recomendado' if t == pack['recommended_title'] else ''}" for i, t in enumerate(pack["titles"], 1)], "",
                  f"**Descripción breve:** {pack['short_description']}", "", f"**Descripción ampliada:** {pack['long_description']}", "", f"**Hashtags:** {' '.join(pack['hashtags'])}", "", f"**Palabras clave:** {', '.join(pack['keywords'])}", "",
                  f"**Comentario fijado:** {pack['pinned_comment']}", "", f"**CTA:** {pack.get('cta') or 'sin CTA'}", "", f"**Texto alternativo:** {pack.get('alt_text') or '—'}", "", "**Portadas**", ""]
        for index, item in enumerate(pack["covers"], 1):
            image = covers.get((item["text"], item["time"]))
            lines.append(f"{index}. «{item['text']}» — {item['concept']} ({short_time(item['time'])})" + (f" → `{image}`" if image else ""))
        lines.append("")
    lines += ["## Créditos", "", *[f"- {c}" for c in data["credits"]], "", "## Fuentes", "", *[f"- {s}" for s in data["sources"]], ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("--root")
    parser.add_argument("--no-covers", action="store_true")
    args = parser.parse_args()
    project = Project.open(args.project, args.root)
    folder = project.path / "publishing"
    data = read_json(folder / "publishing.json")
    require_valid(data, "publishing", "publishing.json")
    exported = project.manifest["stages"]["edit"].get("outputs", [])
    video = project.path / exported[-1]["path"] if exported else None
    duration = probe(video)["duration"] if video else None
    problems = check(data, duration)
    if problems:
        raise StudioError("Paquete con problemas:\n  - " + "\n  - ".join(problems))
    covers, outputs = {}, [folder / "publishing.json"]
    if video and not args.no_covers:
        style = load_style(project.config["style"])
        for pack in data["platforms"].values():
            for item in pack["covers"]:
                key = (item["text"], item["time"])
                if key not in covers:
                    target = cover(video, item, folder / f"cover_{len(covers) + 1}.png", style, project.log_dir, clean_frame(project, video, item["time"]))
                    covers[key] = project.rel(target)
                    outputs.append(target)
    write_versioned(folder / "publishing.md", render(data, project.manifest["topic"], project.rel(video) if video else "", covers))
    draft = not video or "/exports/" not in f"/{project.rel(video)}"
    project.set_stage("publish", "NEEDS_REVIEW" if draft else "COMPLETED", outputs=[*outputs, folder / "publishing.md"], note="Basado en un borrador o sin video final" if draft else "")
    print(f"{folder / 'publishing.md'}: {len(covers)} portadas")
    return 0


if __name__ == "__main__":
    main_guard(main)
