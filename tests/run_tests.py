"""Ejecuta toda la batería repartida en procesos paralelos.

  py tests/run_tests.py            # todo, incluida la prueba de humo
  py tests/run_tests.py --fast     # sin Blender
  py tests/run_tests.py --log carpeta
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Los grupos con Blender no pasan de dos a la vez, para no agotar la memoria de la GPU
FAST = ["test_project", "test_timeline", "test_media", "test_qa", "voice"]
SLOW = ["test_models.Scenes", "test_models.Inspection test_models.Generators test_models.Catalogue", "smoke_test"]


def execute(group: str) -> tuple[str, int, float, str]:
    command = [sys.executable, str(HERE / "smoke_test.py")] if group == "smoke_test" else [sys.executable, "-m", "unittest", "discover", "-v", "-s", str(HERE.parent / "voice" / "tests")] if group == "voice" else [sys.executable, "-m", "unittest", "-v", *group.split()]
    begin = time.monotonic()
    try:
        result = subprocess.run(command, cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, stdin=subprocess.DEVNULL, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        return group, result.returncode, time.monotonic() - begin, result.stdout + result.stderr
    except subprocess.TimeoutExpired as exc:
        return group, 124, time.monotonic() - begin, f"Tiempo agotado\n{exc.stdout or ''}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--log", type=Path, help="Carpeta donde guardar la salida completa")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    begin = time.monotonic()
    with ThreadPoolExecutor(4) as light, ThreadPoolExecutor(2) as heavy:
        jobs = [light.submit(execute, g) for g in FAST] + ([] if args.fast else [heavy.submit(execute, g) for g in SLOW])
        results = [j.result() for j in jobs]
    total = skipped = 0
    for group, code, seconds, output in results:
        ran, omitted = re.search(r"Ran (\d+) tests?", output), re.search(r"skipped=(\d+)", output)
        smoke = re.search(r"(\d+) correctos, (\d+) con fallo, (\d+) omitidos", output)
        count, missing = (sum(map(int, smoke.groups())), int(smoke[3])) if smoke else (int(ran[1]) if ran else 0, int(omitted[1]) if omitted else 0)
        total, skipped = total + count, skipped + missing
        print(f"[{'OK' if code == 0 else 'FALLO'}] {group}: {count} pruebas, {missing} omitidas, {seconds:.0f} s")
        if args.log:
            args.log.mkdir(parents=True, exist_ok=True)
            (args.log / f"{group.split()[0]}.log").write_text(output, encoding="utf-8")
        if code:
            print(output[-4000:])
    failed = sum(code != 0 for _, code, _, _ in results)
    print(f"\n{total} pruebas, {skipped} omitidas, {failed} grupos con fallo, {time.monotonic() - begin:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
