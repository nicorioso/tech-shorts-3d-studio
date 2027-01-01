"""Contrato común de los generadores: parámetros validados y metadatos del modelo."""
from __future__ import annotations

from typing import Any

from geometry import BuildContext, descendants, empty

DISCLAIMER = "Representación estilizada genérica. No es una réplica exacta de un producto comercial."


def merge_params(defaults: dict[str, Any], limits: dict[str, tuple[float, float]], params: dict) -> dict:
    """Combina con los valores por defecto y rechaza nombres, tipos o rangos inválidos."""
    unknown = set(params) - set(defaults) - {"colors"}
    if unknown:
        raise ValueError(f"Parámetros desconocidos: {sorted(unknown)}. Admitidos: {sorted(defaults) + ['colors']}")
    merged = {**defaults, **{k: p for k, p in params.items() if k != "colors"}}
    for name, value in merged.items():
        base = defaults[name]
        if isinstance(base, bool) != isinstance(value, bool) or (
                isinstance(base, (int, float)) and not isinstance(value, (int, float))):
            raise ValueError(f"Tipo inválido en '{name}': {value!r}")
        if isinstance(base, int) and not isinstance(base, bool) and value != int(value):
            raise ValueError(f"'{name}' debe ser entero: {value}")
        if name in limits and not limits[name][0] <= value <= limits[name][1]:
            raise ValueError(f"'{name}'={value} fuera de {limits[name][0]}–{limits[name][1]}")
    return merged


def make_root(ctx: BuildContext, name: str, kind: str, params: dict):
    root = empty(ctx, name)
    root["ts_generator"] = kind
    root["ts_params"] = repr(params)
    root["ts_disclaimer"] = DISCLAIMER
    return root


def nest(child, parent, name: str, location, rotation=(0, 0, 0), explode=(0, 0, 0)):
    """Coloca un modelo completo como componente de otro; conserva sus partes internas."""
    import math
    from geometry import v
    child.parent = parent
    child.location = v(location)
    child.rotation_euler = [math.radians(a) for a in rotation]
    child["ts_part"] = name
    child["ts_explode"] = list(v(explode))
    for obj in descendants(child)[1:]:
        if "ts_part" in obj:
            obj["ts_part"] = f"{name}.{obj['ts_part']}"
            # Al explotar el conjunto solo se mueve el componente completo.
            obj["ts_explode"] = [0.0, 0.0, 0.0]
    return child
