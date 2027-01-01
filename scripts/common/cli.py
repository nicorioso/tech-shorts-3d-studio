"""Punto de entrada común: consola UTF-8 y códigos de salida.

0 correcto · 1 error esperado o validación fallida · 2 argumentos inválidos
3 falta una autorización · 4 dependencia ausente (BLOQUEADO)
"""
from __future__ import annotations

import argparse
import sys
from typing import Callable

from .paths import StudioError, setup_console


class AuthorizationRequired(StudioError):
    """La operación necesita una autorización registrada en el manifiesto."""


def root_anywhere(parser: argparse.ArgumentParser, commands: argparse._SubParsersAction) -> None:
    """Acepta --root antes o después del subcomando."""
    parser.add_argument("--root", help="Raíz de trabajo (por defecto, el directorio actual)")
    for command in commands.choices.values():
        command.add_argument("--root", default=argparse.SUPPRESS, help=argparse.SUPPRESS)


def main_guard(main: Callable[[], int | None]) -> None:
    setup_console()
    try:
        sys.exit(main() or 0)
    except AuthorizationRequired as exc:
        print(f"AUTORIZACIÓN REQUERIDA: {exc}", file=sys.stderr)
        sys.exit(3)
    except StudioError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(4 if str(exc).startswith("BLOQUEADO") else 1)
    except KeyboardInterrupt:
        print("Interrumpido. El proyecto puede reanudarse.", file=sys.stderr)
        sys.exit(130)
