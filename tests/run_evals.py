"""Ejecuta las evaluaciones de activación con Claude y guarda el resultado en skill-evals.json.

  py tests/run_evals.py --model haiku --budget 0.10

Consume uso de tu cuenta de Claude. Trabaja en una carpeta temporal con una copia de SKILL.md y
solo la herramienta Skill: comprueba si Claude elige la skill, no produce nada.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
CASES = SKILL / "tests" / "skill-evals.json"


def ask(claude: str, folder: Path, case: dict, model: str, budget: float) -> dict:
    command = [claude, "-p", "--model", model, "--tools", "Skill", "--allowedTools", "Skill", "--setting-sources", "project", "--strict-mcp-config",
               "--no-session-persistence", "--max-budget-usd", str(budget), "--output-format", "stream-json", "--verbose"]
    used, cost, answer = False, 0.0, ""
    try:
        result = subprocess.run(command, input=case["prompt"], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=folder, timeout=150)
    except subprocess.TimeoutExpired:
        return {"id": case["id"], "activated": None, "error": "tiempo agotado"}
    finished = False
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "assistant":
            used |= any(part.get("type") == "tool_use" and part["name"] == "Skill" and SKILL.name in json.dumps(part["input"]) for part in event["message"]["content"])
        elif event.get("type") == "result":
            finished, cost, answer = True, event.get("total_cost_usd", 0.0), str(event.get("result") or event.get("subtype") or "")
            failed = bool(event.get("is_error")) and not used
    if not finished or failed:
        return {"id": case["id"], "activated": None, "error": (answer or result.stderr or "sin respuesta")[-300:]}
    return {"id": case["id"], "activated": used, "cost_usd": round(cost, 4)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--budget", type=float, default=0.10, help="Tope en dólares por caso")
    parser.add_argument("--only", nargs="*", help="Identificadores concretos")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    claude = shutil.which("claude")
    if not claude:
        print("OMITIDO: no se encontró el comando 'claude'")
        return 4
    data = json.loads(CASES.read_text(encoding="utf-8"))
    chosen = [c for c in data["cases"] if (c["id"] in args.only if args.only else c["category"] in ("should_trigger", "should_not_trigger"))]
    with tempfile.TemporaryDirectory(prefix="ts-evals-", ignore_cleanup_errors=True) as name:
        target = Path(name) / ".claude" / "skills" / SKILL.name
        target.mkdir(parents=True)
        shutil.copy(SKILL / "SKILL.md", target)
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda c: ask(claude, Path(name), c, args.model, args.budget), chosen))
    wanted = {c["id"]: {"should_trigger": True, "should_not_trigger": False}.get(c["category"]) for c in chosen}
    for item in results:
        expected = wanted[item["id"]]
        item["passed"] = None if item["activated"] is None or expected is None else item["activated"] == expected
        print({True: "OK   ", False: "FALLO", None: "—    "}[item["passed"]], item["id"], "activada" if item["activated"] else item.get("error", "no activada"))
    scored = [r for r in results if r["passed"] is not None]
    passed = sum(r["passed"] for r in scored)
    data["runs"].append({"date": datetime.now().astimezone().isoformat(timespec="seconds"), "model": args.model, "measures": "activación", "passed": passed, "scored": len(scored), "results": results})
    CASES.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"\n{passed}/{len(scored)} correctas, {len(results) - len(scored)} sin puntuar, {sum(r.get('cost_usd', 0) for r in results):.2f} USD estimados")
    return 0 if scored and passed == len(scored) else 1


if __name__ == "__main__":
    sys.exit(main())
