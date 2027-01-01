"""Comparación visual de dos versiones de un video en los mismos momentos de la narración.

  py qa/compare_versions.py <antes> <después>      # por ejemplo mi-video mi-video@v02

Deja en <después>/comparison/before-after/ una imagen por frase (izquierda antes, derecha después)
y una hoja general. Los instantes se eligen por frase, no por segundo: así son equivalentes.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.ffmpeg import ffmpeg
from common.paths import StudioError, read_json, write_json
from common.project import Project
from common.timeline import active_file
from media.extract_frames import extract
from qa.contact_sheet import sheet


def exported(project: Project) -> Path:
    outputs = project.manifest["stages"]["edit"].get("outputs", [])
    if not outputs:
        raise StudioError(f"{project.slug} no tiene ningún video exportado")
    return project.path / outputs[-1]["path"]


def compare(before: Project, after: Project, moments=(0.25, 0.8)) -> Path:
    folder = after.path / "comparison" / "before-after"
    folder.mkdir(parents=True, exist_ok=True)
    timelines = [read_json(active_file(p.path, "timeline.json")) for p in (before, after)]
    beats = [{b["id"]: b for b in t["beats"]} for t in timelines]
    shared = [i for i in beats[0] if i in beats[1]]
    picks = [[round(b[i]["start_frame"] + m * (b[i]["end_frame"] - b[i]["start_frame"])) for i in shared for m in moments] for b in beats]
    names = [f"{i} {round(m * 100)}%" for i in shared for m in moments]
    with tempfile.TemporaryDirectory(prefix="ts_comp_") as temp:
        sides = []
        for side, (project, wanted) in enumerate(zip((before, after), picks)):
            order = sorted(set(wanted))
            found = dict(zip(order, extract(exported(project), order, Path(temp) / str(side), log_dir=after.log_dir)))
            sides.append([found[f] for f in wanted])
        pairs = []
        for name, a, b in zip(names, *sides):
            target = folder / f"{name.replace(' ', '-').replace('%', '')}.png"
            ffmpeg(["-i", a, "-i", b, "-filter_complex", "[0]scale=540:960[a];[1]scale=540:960,pad=556:960:16:0:white[b];[a][b]hstack", "-frames:v", "1", target], log_dir=after.log_dir)
            pairs.append(target)
        general = sheet(pairs, names, folder / "general.png", columns=6, width=420, log_dir=after.log_dir)
    write_json(folder / "index.json", {"before": str(exported(before)), "after": str(exported(after)), "pairs": [{"moment": n, "before_frame": a, "after_frame": b} for n, a, b in zip(names, *picks)]})
    return general


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--root")
    args = parser.parse_args()
    print(compare(Project.open(args.before, args.root), Project.open(args.after, args.root)))
    return 0


if __name__ == "__main__":
    main_guard(main)
