"""Genera subtítulos SRT y ASS desde la línea de tiempo, más los textos destacados en pantalla.

Modos: 'full' (bloques) y 'dynamic' (resalta la palabra activa). Con marcas reales del
motor de voz los tiempos son medidos; sin ellas se reparten por longitud y se marcan como estimados.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cli import main_guard
from common.config import load_safe_zone, load_style, resolve_font
from common.paths import StudioError, read_json, write_json, write_text
from common.project import Project
from common.timecode import ass_time, srt_time
from common.timeline import active_file, load_timeline, plain, timed_words

WIDTH, HEIGHT = 1080, 1920  # lienzo de referencia: libass escala a cualquier resolución
# Palabras que no deben quedar colgando al final de una línea o bloque, ni resaltarse
WEAK = set("el la los las un una unos unas lo al del de en y o u e que se su sus tu tus mi con sin por para ya es son a no le les te me como cuando muchos".split())
CHAR_WIDTH = 0.58  # ancho medio de carácter respecto al cuerpo, para tipografías negras


def wrap(words: list[str], limit: int, lines: int) -> list[list[int]] | None:
    """Reparte índices de palabras en líneas equilibradas; None si no caben."""
    def length(chunk):
        return sum(len(words[i]) for i in chunk) + len(chunk) - 1
    everything = list(range(len(words)))
    if length(everything) <= limit:
        return [everything]
    if lines < 2:
        return None
    options = [(everything[:k], everything[k:]) for k in range(1, len(words))]
    options = [o for o in options if max(map(length, o)) <= limit]
    hanging = lambda line: 7 if plain(words[line[-1]]) in WEAK else 0
    return list(min(options, key=lambda o: abs(length(o[0]) - length(o[1])) + hanging(o[0]))) if options else None


def group(words: list[dict], settings: dict) -> list[dict]:
    """Agrupa en bloques cortando por puntuación, cambio de beat, longitud o pausa."""
    captions, current = [], []
    def flush():
        if current:
            texts = [w["text"] for w in current]
            captions.append({"words": list(current), "lines": wrap(texts, settings["max_chars_per_line"], settings["max_lines"]) or [list(range(len(texts)))]})
            current.clear()
    for word in words:
        texts = [w["text"] for w in current] + [word["text"]]
        if current and (word["beat"] != current[-1]["beat"] or len(texts) > settings["max_words"] or word["start"] - current[-1]["end"] > 0.45
                        or wrap(texts, settings["max_chars_per_line"], settings["max_lines"]) is None):
            # Un artículo o una preposición al final pasa al bloque siguiente, con su palabra
            carried = []
            while len(current) > 2 and word["beat"] == current[-1]["beat"] and plain(current[-1]["text"]) in WEAK and current[-1]["text"][-1] not in ".!?…:;,":
                carried.insert(0, current.pop())
            flush()
            current.extend(carried)
        current.append(word)
        if word["text"][-1] in ".!?…:;" or (word["text"][-1] == "," and len(current) >= 3):
            flush()
    flush()
    # Una palabra suelta al final se une al bloque anterior del mismo beat si cabe
    merged: list[dict] = []
    for caption in captions:
        previous = merged[-1] if merged else None
        if previous and len(caption["words"]) == 1 and previous["words"][-1]["beat"] == caption["words"][0]["beat"] and previous["words"][-1]["text"][-1] not in ".!?…":
            words_ = previous["words"] + caption["words"]
            lines = wrap([w["text"] for w in words_], settings["max_chars_per_line"], settings["max_lines"])
            if lines:
                merged[-1] = {"words": words_, "lines": lines}
                continue
        merged.append(caption)
    for index, caption in enumerate(merged):
        start, end = caption["words"][0]["start"], caption["words"][-1]["end"]
        following = merged[index + 1]["words"][0]["start"] if index + 1 < len(merged) else caption["words"][-1]["limit"]
        # Permanece hasta el siguiente si hay poca pausa, y nunca menos del mínimo posible
        end = following if following - end < 0.35 else max(end + 0.1, min(following, start + settings["min_seconds"]))
        caption.update(start=round(start, 3), end=round(min(end, following), 3))
    return merged


def caption_text(caption: dict, separator: str = "\n") -> str:
    return separator.join(" ".join(caption["words"][i]["text"] for i in line) for line in caption["lines"])


def ass_color(value: str, alpha: int = 0) -> str:
    red, green, blue = value.lstrip("#")[0:2], value.lstrip("#")[2:4], value.lstrip("#")[4:6]
    return f"&H{alpha:02X}{blue}{green}{red}".upper()


def escape(text: str) -> str:
    return text.replace("\\", "⧵").replace("{", "(").replace("}", ")")


def screen_labels(scenes: dict) -> list[dict]:
    """Textos de los planos con su intervalo. Uno que continúa en el plano siguiente no parpadea."""
    found: list[dict] = []
    for scene in scenes.get("scenes", []):
        for item in scene.get("on_screen", []):
            previous = found[-1] if found else None
            if previous and previous["end_frame"] >= item["start_frame"] - 2 and all(previous.get(k) == item.get(k) for k in ("text", "detail", "kind")):
                previous["end_frame"] = item["end_frame"]
            else:
                found.append(dict(item))
    return found


def label_lines(labels: list[dict], fps: int, style: dict, zone: dict, fonts: tuple[str, str], fit) -> list[tuple]:
    """Rótulos: nombre de la pieza en amarillo con su función debajo, preguntas, títulos y conclusiones."""
    look, titles = style["subtitles"], style["titles"]
    yellow, white = ass_color(look["highlight"]), ass_color(titles["color"])
    side, rows = max(zone["left"], zone["right"]), []
    center, top = WIDTH // 2, zone["top"] + 24
    notes = 0
    for item in labels:
        kind, start, end = item.get("kind", "component"), item["start_frame"] / fps, item["end_frame"] / fps - 0.03
        lines = [l.strip() for l in escape(item["text"]).split("/")]
        size = {"component": titles["size"] * 1.12, "title": titles["size"], "question": titles["size"] * 0.9, "note": titles["size"] * 0.72, "answer": titles["size"] * 0.72}[kind]
        size = int(min(size, (WIDTH - 2 * side) / (max(map(len, lines)) * CHAR_WIDTH * (1.09 if kind != "note" else 1.0))))
        y = top
        if kind in ("note", "answer"):
            # Dos notas simultáneas se apilan: la segunda responde a la primera
            overlapping = [n for n in labels if n is not item and n.get("kind") in ("note", "answer") and n["start_frame"] < item["start_frame"] < n["end_frame"]]
            y += int(size * 1.25) * len(overlapping)
        color = white if kind == "note" else yellow
        enter = f"\\move({center},{y + 26},{center},{y},0,160)\\fad(110,90)" if item["start_frame"] else f"\\pos({center},{y})\\fad(0,90)"
        rows.append((start, end, f"{{\\an8{enter}\\fs{size}\\c{color[:2]}{color[4:]}&}}" + "\\N".join(lines)))
        if item.get("detail"):
            small = int(min(titles.get("detail_size", titles["size"] * 0.5), (WIDTH - 2 * side) / (len(item["detail"]) * CHAR_WIDTH)))
            below = y + int(size * 1.12 * len(lines)) + 8
            rows.append((min(end, start + 0.1), end, f"{{\\an8\\move({center},{below + 18},{center},{below},0,160)\\fad(140,90)\\fs{small}\\bord{max(3, titles['outline'] - 2)}\\c{white[:2]}{white[4:]}&}}" + escape(item["detail"])))
    return rows


def build_ass(timeline: dict, captions: list[dict], style: dict, zone: dict, mode: str, labels: list[dict] | None = None) -> str:
    look, titles = style["subtitles"], style["titles"]
    font, title_font = resolve_font(style["typography"]["caption"]), resolve_font(style["typography"]["title"])
    side = max(zone["left"], zone["right"])
    alignment, margin = {"lower": (2, zone["bottom"] + 20), "middle": (5, 0), "upper": (8, zone["top"] + 20)}[look["position"]]
    rows = ["Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Subtitulo,{font},{look['size']},{ass_color(look['color'])},{ass_color(look['highlight'])},{ass_color(look['outline_color'])},{ass_color(look['outline_color'], 96)},-1,0,0,0,100,100,0,0,1,{look['outline']},{look['shadow']},{alignment},{side},{side},{margin},1",
            f"Destacado,{title_font},{titles['size']},{ass_color(titles['color'])},{ass_color(look['highlight'])},{ass_color(look['outline_color'])},{ass_color(look['outline_color'], 96)},-1,0,0,0,100,100,0,0,1,{titles['outline']},{look['shadow']},8,{side},{side},{zone['top'] + 20},1"]
    out = ["[Script Info]", f"Title: {timeline.get('project', '')}", "ScriptType: v4.00+", f"PlayResX: {WIDTH}", f"PlayResY: {HEIGHT}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
           "[V4+ Styles]", f"Format: {rows[0]}", *(f"Style: {r}" for r in rows[1:]), "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    usable = WIDTH - 2 * side
    def fit(lines: list[str], size: int) -> str:
        """Reduce el cuerpo si la línea más larga no cabe en la zona segura."""
        need = max(len(l) for l in lines) * size * CHAR_WIDTH
        return f"{{\\fs{int(size * usable / need)}}}" if need > usable else ""
    def line(layer, start, end, name, text):
        if ass_time(end) > ass_time(start):
            out.append(f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},{name},,0,0,0,,{text}")
    emphasis = {beat["id"]: {re.sub(r"\W", "", w).lower() for phrase in beat.get("emphasis", []) for w in phrase.split()} for beat in timeline["beats"]}
    keywords = {beat["id"]: {plain(w) for phrase in beat.get("emphasis", []) for w in phrase.split()} - WEAK for beat in timeline["beats"]}
    accent, normal = f"{{\\c{ass_color(look['highlight'])[:2]}{ass_color(look['highlight'])[4:]}&}}", f"{{\\c{ass_color(look['color'])[:2]}{ass_color(look['color'])[4:]}&}}"
    for caption in captions:
        words = caption["words"]
        shown = [escape(w["text"].upper() if look["uppercase"] else w["text"]) for w in words]
        size = fit([" ".join(shown[i] for i in l) for l in caption["lines"]], look["size"])
        key = emphasis.get(words[0]["beat"], set())
        def compose(active):
            return size + "\\N".join(" ".join(accent + shown[i] + normal if (i == active if active is not None else re.sub(r"\W", "", words[i]["text"]).lower() in key) else shown[i] for i in l) for l in caption["lines"])
        if mode == "semantic":
            # Solo se colorean las palabras con significado, y justo cuando se dicen
            marks = [i for i, w in enumerate(words) if plain(w["text"]) in keywords.get(w["beat"], ())]
            times = [caption["start"], *(max(caption["start"], words[i]["start"]) for i in marks), caption["end"]]
            for step in range(len(marks) + 1):
                lit = set(marks[:step])
                body = size + "\\N".join(" ".join(accent + shown[i] + normal if i in lit else shown[i] for i in l) for l in caption["lines"])
                line(0, times[step], times[step + 1], "Subtitulo", ("{\\fad(60,0)}" if step == 0 and look.get("pop") else "") + body)
        elif mode == "dynamic":
            for index, word in enumerate(words):
                start = caption["start"] if index == 0 else word["start"]
                end = words[index + 1]["start"] if index + 1 < len(words) else caption["end"]
                effect = "{\\fad(70,0)}" if index == 0 and look.get("pop") else ""
                line(0, start, end, "Subtitulo", effect + compose(index))
        else:
            line(0, caption["start"], caption["end"], "Subtitulo", ("{\\fad(70,60)}" if look.get("pop") else "") + compose(None))
    for beat in timeline["beats"]:
        text = beat.get("on_screen_text", "").strip()
        if text:
            words = escape(text).split()
            # Dos líneas salvo que el texto indique cortes con '/'
            parts = [p.strip() for p in escape(text).split("/")] if "/" in text else None
            lines = parts or [" ".join(words[i] for i in l) for l in (wrap(words, 15, 2) or wrap(words, 24, 2) or [list(range(len(words)))])]
            line(1, beat["start_frame"] / timeline["fps"] + 0.1, beat["end_frame"] / timeline["fps"] - 0.05, "Destacado", "{\\fad(140,120)}" + fit(lines, titles["size"]) + "\\N".join(lines))
    for start, end, text in label_lines(labels or [], timeline["fps"], style, zone, (font, title_font), fit):
        line(1, start, end, "Destacado", text)
    return "\n".join(out) + "\n"


def generate(project: Project, mode: str | None = None) -> dict:
    """Escribe subtitles/captions.srt, captions.ass y captions.json."""
    config = project.config
    settings = config["subtitles"]
    timeline = load_timeline(active_file(project.path, "timeline.json"))
    words = timed_words(timeline, config["voice"]["beat_gap_seconds"])
    captions = group(words, settings)
    try:
        labels = screen_labels(read_json(active_file(project.path, "scenes.json")))
    except StudioError:
        labels = []
    style = load_style(config["style"])
    folder = project.path / "subtitles"
    write_text(folder / "captions.srt", "\n".join(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{caption_text(c)}\n" for i, c in enumerate(captions, 1)))
    write_text(folder / "captions.ass", build_ass(timeline, captions, style, load_safe_zone(config["safe_zone"]), mode or settings["mode"], labels))
    measured = bool(words) and all(w["measured"] for w in words) and timeline["timing_status"] == "measured"
    result = {"schema_version": 1, "timing_status": "measured" if measured else "aligned_estimate" if timeline["timing_status"] == "aligned_estimate" else "estimated", "duration": timeline["total_frames"] / timeline["fps"],
              "captions": [{"start": c["start"], "end": c["end"], "text": caption_text(c), "lines": len(c["lines"]), "beat": c["words"][0]["beat"]} for c in captions],
              "colors": {"text": style["subtitles"]["color"], "highlight": style["subtitles"]["highlight"], "outline": style["subtitles"]["outline_color"]}}
    write_json(folder / "captions.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--root")
    parser.add_argument("--mode", choices=("full", "dynamic", "semantic"))
    args = parser.parse_args()
    result = generate(Project.open(args.project, args.root), args.mode)
    print(f"{len(result['captions'])} subtítulos, tiempos: {result['timing_status']}")
    return 0


if __name__ == "__main__":
    main_guard(main)
