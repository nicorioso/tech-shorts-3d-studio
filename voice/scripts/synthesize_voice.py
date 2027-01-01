"""Genera narraciones con la identidad vocal elegida y administra esa elección.

  synthesize_voice.py "Texto" --profile neo-loquendo --output carpeta
  synthesize_voice.py guion.json --output carpeta
  synthesize_voice.py --list | --select neo-loquendo | --restore

Por cada bloque: prepara el texto, genera tomas, descarta las que fallan en mediciones objetivas,
edita pausas y procesa. Guarda la toma original, el WAV final y los tiempos por palabra.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from voice.engines.base import VOICE_DIR, VoiceError, home, lab, registry
from voice.scripts.prepare_text import prepare

DEFAULTS = VOICE_DIR / "config" / "voice-defaults.json"


def _local() -> Path:
    """Elección de este equipo. Va aparte para no mezclarla con los valores compartidos de la skill."""
    return DEFAULTS.with_suffix(".local.json")


def defaults() -> dict:
    data = json.loads(DEFAULTS.read_text(encoding="utf-8"))
    return {**data, **json.loads(_local().read_text(encoding="utf-8"))} if _local().is_file() else data


def _remember(data: dict) -> None:
    _local().write_text(json.dumps({k: data[k] for k in ("active_profile", "history")}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def profiles() -> dict[str, dict]:
    found = (json.loads(p.read_text(encoding="utf-8")) for p in sorted((VOICE_DIR / "profiles").glob("*.json")))
    return {p["id"]: p for p in found}


def profile(name: str) -> dict:
    known = profiles()
    if name not in known:
        raise VoiceError(f"No existe el perfil de voz '{name}'. Disponibles: {', '.join(known)}")
    return known[name]


def select(name: str | None) -> dict:
    """Fija la voz del canal (None = voz anterior de la skill) y guarda la que había."""
    if name:
        problem = registry()[profile(name)["engine"]].missing(profile(name))
        if problem:
            raise VoiceError(f"BLOQUEADO: '{name}' no se puede usar todavía: {problem}")
    data = defaults()
    data["history"] = [*data["history"], {"profile": data["active_profile"], "until": datetime.now().isoformat(timespec="seconds")}][-20:]
    data["active_profile"] = name
    _remember(data)
    return data


def restore() -> str | None:
    """Vuelve a la voz anterior a la última elección."""
    data = defaults()
    if not data["history"]:
        raise VoiceError("No hay una elección anterior que recuperar")
    data["active_profile"] = data["history"].pop()["profile"]
    _remember(data)
    return data["active_profile"]


def judge(report: dict, segments: list[dict], voice: dict, target: list[int]) -> tuple[float, list[str]]:
    """Penaliza lo que se puede medir: palabras perdidas, preguntas que caen, tono fuera del personaje.

    No decide si una voz es agradable; solo evita entregar tomas con fallos objetivos.
    """
    cost, notes = 12 * (1 - report.get("word_match", 1)), []
    if report.get("not_recognized"):
        notes.append(f"palabras dudosas: {' '.join(report['not_recognized'])}")
    for segment, melody in zip(segments, report.get("sentences", [])):
        rising = melody.get("final_st", 0) - melody.get("mean_st", 0)
        if segment["question"] and not segment["text"].startswith(("¿Cuál", "¿Cuánto")) and rising < 1.5:
            cost += min(3, (1.5 - rising) * 0.35)
            notes.append("la pregunta no sube al final")
        if not segment["question"] and rising > 1:
            cost += min(3, rising * 0.4)
            notes.append(f"'{segment['text']}' no cierra con caída")
    low, high = voice.get("f0_range_hz", (70, 400))
    middle = report["f0"]["median_hz"]
    if not low <= middle <= high:
        cost += min(4, abs(middle - min(max(middle, low), high)) / 10)
        notes.append(f"tono medio {middle} Hz fuera de {low}-{high}")
    speed = report.get("wpm_speech", target[0])
    if not target[0] - 5 <= speed <= target[1] + 25:
        cost += min(3, abs(speed - sum(target) / 2) / 20)
        notes.append(f"{speed} palabras por minuto de habla")
    if report["clipped_samples"] or report["click_candidates"]:
        cost += 3
        notes.append("saturación o clics")
    return round(cost, 2), notes


def group(segments: list[dict], limit: int) -> dict[str, list[dict]]:
    """Une bloques seguidos en párrafos: el modelo mantiene mejor el ritmo y la melodía que con frases sueltas."""
    passages, current, size = [], [], 0
    for block in dict.fromkeys(s["block"] for s in segments):
        own = [s for s in segments if s["block"] == block]
        words = sum(len(s["spoken"].split()) for s in own)
        if current and size + words > limit:
            passages.append(current)
            current, size = [], 0
        current, size = current + own, size + words
    passages.append(current)
    names = ((p[0]["block"], p[-1]["block"]) for p in passages)
    return {a if a == b else f"{a}-{b}": p for (a, b), p in zip(names, passages)}


def speak(blocks: list[dict], voice: dict, output: Path, takes: int | None = None, seed: int | None = None, extra: dict | None = None, raw_takes: dict[str, Path] | None = None, keep_takes: bool = False) -> dict:
    """blocks: [{"id", "text", ...dirección opcional}]. Devuelve el informe con un clip por bloque.

    raw_takes reutiliza tomas guardadas: repite la edición y el procesado sin volver a sintetizar.
    keep_takes conserva todas las tomas en raw/<bloques>_tN.wav para poder elegir otra.
    """
    begin, settings = time.perf_counter(), defaults()
    engine = registry().get(voice["engine"])
    if not engine:
        raise VoiceError(f"Motor desconocido: {voice['engine']}")
    takes = 1 if raw_takes or not engine.samples else takes or voice.get("takes") or settings["takes"]
    seed = seed or voice.get("seed", 1)
    (output / "raw").mkdir(parents=True, exist_ok=True)
    whisper = home() / "models" / "whisper"
    segments = prepare(blocks, voice["engine"], extra=extra)
    for segment in segments:
        segment["gap_ms"] = round(segment["gap_ms"] * voice.get("pause_scale", 1))
    passages = group(segments, 10**6 if raw_takes else voice.get("passage_words") or settings["passage_words"])
    with tempfile.TemporaryDirectory(prefix="ts_voz_") as temp:
        folder = Path(temp)
        jobs = [{"id": f"{name}_t{k + 1}", "passage": name, "segments": own, "wav": folder / f"{name}_t{k + 1}.wav"} for name, own in passages.items() for k in range(takes)]
        size = voice.get("batch", 8)
        for n, job in enumerate(jobs):
            job["batch"], job["seed"] = f"lote{n // size}", seed + n // size
        if raw_takes:
            for job in jobs:
                shutil.copyfile(raw_takes[job["segments"][0]["block"]], job["wav"])
            made = {"load_seconds": 0, "peak_memory_mb": 0, "items": [{"id": j["id"], "seconds": 0, "generation_seconds": 0} for j in jobs]}
        else:
            made = engine.render([{k: v for k, v in j.items() if k != "passage"} for j in jobs], voice, folder, settings["timeout_seconds"])
        timing = {i["id"]: i for i in made["items"]}
        options = {name: [{"take": f"{name}_t1", "cost": 0, "notes": [], "wav": folder / f"{name}_t1.wav"}] for name in passages}
        if takes > 1:
            options = {name: [] for name in passages}
            (folder / "analyze.json").write_text(json.dumps([{"file": str(j["wav"]), "text": " ".join(s["text"] for s in j["segments"])} for j in jobs], ensure_ascii=False), encoding="utf-8")
            lab("analyze_voice.py", ["--job", folder / "analyze.json", "--whisper", whisper, "--output", folder / "analysis.json"])
            for job, measured in zip(jobs, json.loads((folder / "analysis.json").read_text(encoding="utf-8"))):
                cost, notes = judge(measured, job["segments"], voice, settings["target_wpm"])
                options[job["passage"]].append({"take": job["id"], "cost": cost, "notes": notes, "wav": job["wav"]})
        if keep_takes:
            for job in jobs:
                shutil.copyfile(job["wav"], output / "raw" / f"{job['id']}.wav")
        works = []
        for name, own in passages.items():
            options[name].sort(key=lambda o: o["cost"])
            raw = output / "raw" / f"{name}-raw.wav"
            shutil.copyfile(options[name][0]["wav"], raw)
            works.append({"raw": str(raw), "output": str(folder / f"{name}-final.wav"), "segments": own, "profile": voice, "native": sorted(engine.native), "words": timing[options[name][0]["take"]].get("words"),
                          "parts": [{"id": b, "output": str(output / f"{b}.wav")} for b in dict.fromkeys(s["block"] for s in own)]})
        (folder / "process.json").write_text(json.dumps({"clips": works, "output": str(folder / "processed.json")}, ensure_ascii=False), encoding="utf-8")
        lab("process_voice.py", [folder / "process.json", "--whisper", whisper])
        done = json.loads((folder / "processed.json").read_text(encoding="utf-8"))
    clips, details = [], []
    for name, result in zip(passages, done):
        for part in result.pop("parts"):
            own = [s for s in segments if s["block"] == part["id"]]
            clips.append({**part, "output": None, "file": Path(part["output"]).name, "raw": f"raw/{name}-raw.wav", "segments": [{k: s[k] for k in ("intent", "text", "spoken", "emphasis", "gap_ms")} for s in own]})
            del clips[-1]["output"]
        details.append({"id": name, **result, "takes": [{k: v for k, v in o.items() if k != "wav"} for o in options[name]]})
    report = {"profile": voice["id"], "engine": voice["engine"], "model": voice["model"], "seed": seed, "takes": takes, "clips": clips, "passages": details,
              "resources": {"load_seconds": made["load_seconds"], "generation_seconds": round(sum(i["generation_seconds"] for i in made["items"]), 1), "generated_speech_seconds": round(sum(i["seconds"] for i in made["items"]), 1), "peak_memory_mb": made["peak_memory_mb"], "total_seconds": round(time.perf_counter() - begin, 1)}}
    (output / "voice-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def read_blocks(source: str) -> list[dict]:
    path = Path(source) if len(source) < 240 and "\n" not in source else None
    if not (path and path.is_file()):
        return [{"id": "voz", "text": source}]
    text = path.read_text(encoding="utf-8")
    if path.suffix != ".json":
        return [{"id": path.stem, "text": text}]
    data = json.loads(text)
    if isinstance(data, dict) and "beats" in data:
        return [{"id": b["id"], "text": b["narration"]} for b in data["beats"] if b["narration"].strip()]
    return data if isinstance(data, list) else [data]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", nargs="?", help="Texto, .txt, script.json o JSON de bloques")
    parser.add_argument("--profile", help="Por defecto, la voz elegida para el canal")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--raw", type=Path, help="Toma guardada que se vuelve a editar y procesar (solo con un bloque)")
    parser.add_argument("--takes", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--select", metavar="PERFIL", help="Fija la voz del canal; 'legacy' recupera la voz original de la skill")
    parser.add_argument("--restore", action="store_true", help="Deshace la última elección")
    args = parser.parse_args()
    try:
        if args.select:
            select(None if args.select == "legacy" else args.select)
        if args.restore:
            restore()
        if args.list or args.select or args.restore:
            active, engines = defaults()["active_profile"], registry()
            print(f"{'*' if not active else ' '} legacy: voz original de la skill")
            for name, data in profiles().items():
                problem = engines[data["engine"]].missing(data)
                print(f"{'*' if name == active else ' '} {name}: {data['summary']}" + (f"  [NO DISPONIBLE: {problem}]" if problem else ""))
            return 0
        if not args.source or not args.output:
            parser.error("indica el texto y --output")
        name = args.profile or defaults()["active_profile"]
        if not name:
            raise VoiceError("Todavía no hay una voz elegida: usa --profile o --select")
        blocks = read_blocks(args.source)
        if args.raw and len(blocks) != 1:
            parser.error("--raw necesita un único bloque de texto")
        report = speak(blocks, profile(name), args.output, args.takes, args.seed, raw_takes={blocks[0]["id"]: args.raw} if args.raw else None)
    except VoiceError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 4 if str(exc).startswith("BLOQUEADO") else 1
    for clip in report["clips"]:
        print(f"{clip['id']}: {clip['seconds']:.2f} s, palabras reconocidas {clip['word_match']:.0%}" + (f", revisar: {' '.join(clip['not_recognized'])}" if clip["not_recognized"] else ""))
    print(f"{report['profile']} en {report['resources']['total_seconds']:.0f} s, memoria máxima {report['resources']['peak_memory_mb']} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
