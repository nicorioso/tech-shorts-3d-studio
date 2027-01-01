"""Validador del subconjunto de JSON Schema usado por la skill (sin dependencias).

Admite: type, required, properties, additionalProperties (false), items, enum,
const, pattern, minimum, maximum, minLength, minItems, maxItems, uniqueItems,
anyOf y $ref local (#/$defs/...). Una palabra clave no admitida es un error,
para que ninguna regla de un esquema se ignore en silencio.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .paths import SCHEMAS_DIR, StudioError, read_json

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "integer": int, "number": (int, float), "null": type(None),
}
_KNOWN = {
    "type", "required", "properties", "additionalProperties", "items", "enum", "const",
    "pattern", "minimum", "maximum", "minLength", "minItems", "maxItems", "uniqueItems",
    "anyOf", "$ref", "$defs", "$schema", "$id", "title", "description", "default",
}


def _is_type(value: Any, name: str) -> bool:
    if name in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, _TYPES[name])


def validate(data: Any, schema: dict, root: dict | None = None, where: str = "$") -> list[str]:
    """Devuelve la lista de errores; vacía si los datos son válidos."""
    root = root or schema
    unknown = set(schema) - _KNOWN
    if unknown:
        raise StudioError(f"Palabras clave de esquema no admitidas en {where}: {sorted(unknown)}")
    if "$ref" in schema:
        node: Any = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            node = node[part]
        return validate(data, node, root, where)
    if "anyOf" in schema:
        attempts = [validate(data, option, root, where) for option in schema["anyOf"]]
        if not any(not errors for errors in attempts):
            return [f"{where}: no cumple ninguna alternativa ({min(attempts, key=len)[0]})"]
    errors: list[str] = []
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(data, name) for name in names):
            return [f"{where}: se esperaba {'/'.join(names)}, llegó {type(data).__name__}"]
    if "enum" in schema and data not in schema["enum"]:
        errors.append(f"{where}: {data!r} no está en {schema['enum']}")
    if "const" in schema and data != schema["const"]:
        errors.append(f"{where}: debe ser {schema['const']!r}")
    if isinstance(data, str):
        if len(data) < schema.get("minLength", 0):
            errors.append(f"{where}: texto demasiado corto")
        if "pattern" in schema and not re.search(schema["pattern"], data):
            errors.append(f"{where}: {data!r} no cumple {schema['pattern']}")
    if isinstance(data, (int, float)) and not isinstance(data, bool):
        if "minimum" in schema and data < schema["minimum"]:
            errors.append(f"{where}: {data} < {schema['minimum']}")
        if "maximum" in schema and data > schema["maximum"]:
            errors.append(f"{where}: {data} > {schema['maximum']}")
    if isinstance(data, list):
        if len(data) < schema.get("minItems", 0):
            errors.append(f"{where}: requiere al menos {schema['minItems']} elementos")
        if "maxItems" in schema and len(data) > schema["maxItems"]:
            errors.append(f"{where}: admite como máximo {schema['maxItems']} elementos")
        if schema.get("uniqueItems") and len({repr(i) for i in data}) != len(data):
            errors.append(f"{where}: hay elementos repetidos")
        if "items" in schema:
            for index, item in enumerate(data):
                errors += validate(item, schema["items"], root, f"{where}[{index}]")
    if isinstance(data, dict):
        properties = schema.get("properties", {})
        errors += [f"{where}: falta '{key}'" for key in schema.get("required", []) if key not in data]
        for key, value in data.items():
            if key in properties:
                errors += validate(value, properties[key], root, f"{where}.{key}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"{where}: campo no permitido '{key}'")
    return errors


def load_schema(name: str) -> dict:
    return read_json(SCHEMAS_DIR / f"{name}.schema.json")


def validate_file(path: Path, schema_name: str) -> list[str]:
    return validate(read_json(path), load_schema(schema_name))


def require_valid(data: Any, schema_name: str, label: str = "") -> None:
    """Lanza StudioError con todos los problemas encontrados."""
    errors = validate(data, load_schema(schema_name))
    if errors:
        raise StudioError(f"{label or schema_name} no cumple el esquema:\n  - " + "\n  - ".join(errors[:25]))
