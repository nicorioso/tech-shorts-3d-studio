"""Une las secuencias de fotogramas de cada escena en un video sin audio, con transiciones.

La cola de cada escena (handle_frames) alimenta el fundido, así que el total no cambia.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_profile
from common.ffmpeg import choose_encoder, encoder_args, ffmpeg, probe, require_filter
from common.frames import pending_frames
from common.paths import StudioError, read_json
from common.project import Project
from common.timecode import to_frame
from common.timeline import active_file

TRANSITIONS = {"crossfade": "fade", "fade_black": "fadeblack", "wipe_left": "wipeleft", "slide_up": "slideup", "zoom": "zoomin"}


def assemble(scenes: dict, folders: dict[str, Path], target: Path, *, size: tuple[int, int], encoder: str = "libx264", crf: int = 14, preset: str = "fast", log_dir: Path | None = None) -> dict:
    """Monta el video. 'folders' asocia escena con su carpeta de fotogramas."""
    fps, items, inputs, filters = scenes["fps"], scenes["scenes"], [], []
    for index, scene in enumerate(items):
        count, folder = scene["blender_range"][1], folders[scene["id"]]
        missing = pending_frames(folder, count, size)
        if missing:
            raise StudioError(f"{scene['id']}: faltan {len(missing)} fotogramas en {folder} (primero: {missing[0]})")
        inputs += ["-framerate", str(fps), "-start_number", "1", "-i", folder / "frame_%04d.png"]
        filters.append(f"[{index}:v]trim=end_frame={count},settb=1/{fps},setpts=N,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1[s{index}]")
    current = "s0"
    for index in range(1, len(items)):
        handle, kind = items[index - 1]["handle_frames"], items[index - 1].get("transition_out", {}).get("type", "cut")
        label = f"m{index}"
        if handle:
            require_filter("xfade")
            offset = items[index]["start_frame"] / fps
            filters.append(f"[{current}][s{index}]xfade=transition={TRANSITIONS[kind]}:duration={handle / fps:.6f}:offset={offset:.6f},settb=1/{fps}[{label}]")
        else:
            filters.append(f"[{current}][s{index}]concat=n=2:v=1:a=0,settb=1/{fps},setpts=N[{label}]")
        current = label
    closing = items[-1].get("transition_out", {"type": "cut"})
    total = scenes["total_frames"]
    if closing["type"] != "cut":
        frames = max(1, to_frame(closing.get("seconds", 0.4), fps))
        filters.append(f"[{current}]fade=t=out:start_frame={total - frames}:nb_frames={frames}[end]")
        current = "end"
    target.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg([*inputs, "-filter_complex", ";".join(filters), "-map", f"[{current}]", "-r", str(fps), *encoder_args(choose_encoder(encoder), crf, preset), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", target], log_dir=log_dir)
    info = probe(target, count_frames=True)
    if info["video"]["frames"] != total:
        raise StudioError(f"El montaje tiene {info['video']['frames']} fotogramas y la línea de tiempo {total}")
    return info


def frame_folders(project: Project, scenes: dict, profile: str) -> dict[str, Path]:
    """Carpetas vigentes según renders/<perfil>/index.json."""
    index = read_json(project.path / "renders" / profile / "index.json")
    return {s["id"]: project.path / index[s["id"]]["folder"] for s in scenes["scenes"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    parser.add_argument("--profile", default="draft")
    args = parser.parse_args()
    project, profile = Project.open(args.project, args.root), load_profile(args.profile)
    scenes = read_json(active_file(project.path, "scenes.json"))
    target = project.path / "editing" / f"video_{args.profile}.mp4"
    info = assemble(scenes, frame_folders(project, scenes, args.profile), target, size=(profile["width"], profile["height"]), log_dir=project.log_dir)
    print(f"{target}: {info['video']['frames']} fotogramas")
    return 0


if __name__ == "__main__":
    main_guard(main)
