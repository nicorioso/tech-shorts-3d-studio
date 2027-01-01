"""Utilidades de los procesos aislados que cargan cada modelo neuronal.

Un worker recibe un JSON con {"model_dir", "options", "items": [{"id", "text", "wav", ...}]} y
escribe otro con la duración, el tiempo de generación y la memoria máxima de cada toma.
"""
import json
import os
import sys
import threading
import time
from pathlib import Path


class PeakMemory:
    """Memoria residente máxima del proceso, en MB."""

    def __init__(self):
        import psutil
        self.process, self.peak, self.active = psutil.Process(), 0, True
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        while self.active:
            self.peak = max(self.peak, self.process.memory_info().rss)
            time.sleep(0.25)

    def stop(self) -> int:
        self.active = False
        return round(self.peak / 2**20)


def batches(items: list[dict]) -> list[list[dict]]:
    """Agrupa las tomas con el mismo "batch": comparten semilla y se generan a la vez."""
    groups = {}
    for item in items:
        groups.setdefault(item.get("batch", item["id"]), []).append(item)
    return list(groups.values())


def serve(load, generate) -> None:
    """Carga el modelo una vez y genera todas las tomas del trabajo."""
    import soundfile
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    memory, begin = PeakMemory(), time.perf_counter()
    model = load(Path(job["model_dir"]), job.get("options", {}))
    report = {"load_seconds": round(time.perf_counter() - begin, 2), "items": []}
    groups = batches(job["items"]) if getattr(generate, "batched", False) else [[item] for item in job["items"]]
    for group in groups:
        begin = time.perf_counter()
        produced = generate(model, group if getattr(generate, "batched", False) else group[0], job.get("options", {}))
        takes, rate = produced if getattr(generate, "batched", False) else ([produced[0]], produced[1])
        spent = time.perf_counter() - begin
        total = sum(len(audio) for audio in takes)
        for item, audio in zip(group, takes):
            soundfile.write(item["wav"], audio, rate, subtype="PCM_16")
            report["items"].append({"id": item["id"], "seconds": round(len(audio) / rate, 3), "generation_seconds": round(spent * len(audio) / total, 2), "sample_rate": rate})
        print(f"{', '.join(i['id'] for i in group)}: {total / rate:.2f} s de voz en {spent:.1f} s", flush=True)
    report["peak_memory_mb"] = memory.stop()
    Path(job["output"]).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
