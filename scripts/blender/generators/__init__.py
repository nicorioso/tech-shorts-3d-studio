"""Registro de generadores. Cada módulo expone DEFAULTS, LIMITS, VIEW, LABEL y build()."""
from __future__ import annotations

import importlib

NAMES = ("gpu", "cpu", "ram", "motherboard", "cooler", "fan", "case", "ssd", "psu", "setup", "bar_chart",
         # información y energía
         "data_item", "cable", "outlet", "energy_wave", "world_view",
         # analogía de la cocina (opcional: ningún otro modelo depende de ella)
         "chef", "work_table", "pantry", "dish", "extractor", "kitchen")


def module(name: str):
    if name not in NAMES:
        raise ValueError(f"Generador desconocido: {name}. Disponibles: {', '.join(NAMES)}")
    return importlib.import_module(f"generators.{name}")


def build(name: str, ctx, params: dict | None = None, object_name: str | None = None):
    """Construye un modelo y devuelve su objeto raíz."""
    source = module(name)
    params = params or {}
    ctx.colors = params.get("colors", {})
    return source.build(ctx, params, object_name or name)
