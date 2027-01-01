"""Convierte un guion en segmentos dirigidos: intención, énfasis, pausas y forma hablada.

El texto en pantalla nunca cambia: cada palabra visible conserva su posición y se guarda aparte
la forma que lee el sintetizador. Acepta texto, un JSON de segmentos o scripts/script.json.

Marcas opcionales dentro del texto:  {HOOK} intención   *palabra* énfasis   [300ms] pausa
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

VOICE_DIR = Path(__file__).resolve().parents[1]
CONFIG = VOICE_DIR / "config"
UNITS = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho diecinueve veinte "
         "veintiuno veintidós veintitrés veinticuatro veinticinco veintiséis veintisiete veintiocho veintinueve").split()
TENS = {3: "treinta", 4: "cuarenta", 5: "cincuenta", 6: "sesenta", 7: "setenta", 8: "ochenta", 9: "noventa"}
HUNDREDS = {1: "ciento", 2: "doscientos", 3: "trescientos", 4: "cuatrocientos", 5: "quinientos", 6: "seiscientos", 7: "setecientos", 8: "ochocientos", 9: "novecientos"}
STOP = set("a al con de del e el ella ellas ellos en entre es esa ese eso esta este esto la las le les lo los más me mi no nos o para pero por porque que qué se ser si sin son su sus te tiene tu tus u un una uno unos y ya muy como cómo cuando".split())


def load(name: str) -> dict:
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))


def integer(n: int) -> str:
    """Número entero en palabras."""
    if n < 0:
        return "menos " + integer(-n)
    if n < 30:
        return UNITS[n]
    if n < 100:
        return TENS[n // 10] + (f" y {UNITS[n % 10]}" if n % 10 else "")
    if n < 1000:
        return "cien" if n == 100 else HUNDREDS[n // 100] + (f" {integer(n % 100)}" if n % 100 else "")
    for size, one, many in ((10**12, "un billón", "billones"), (10**6, "un millón", "millones"), (1000, "mil", "mil")):
        if n >= size:
            head, rest = divmod(n, size)
            return (one if head == 1 else f"{shorten(integer(head))} {many}") + (f" {integer(rest)}" if rest else "")
    raise AssertionError(n)


def shorten(words: str) -> str:
    """uno → un delante de un sustantivo masculino."""
    return re.sub(r"veintiuno$", "veintiún", re.sub(r"(^|\s)uno$", r"\1un", words))


def number(text: str) -> str:
    """Acepta 1.000, 1 000, 3,5 y 3.5. Los decimales se dicen con "punto" (uso latinoamericano)."""
    clean = text.replace("\u00a0", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", clean):
        return integer(int(re.sub(r"[.,]", "", clean)))
    whole, _, decimals = clean.replace(",", ".").partition(".")
    if not decimals:
        return integer(int(whole))
    zeros = len(decimals) - len(decimals.lstrip("0"))
    return " ".join([integer(int(whole)), "punto", *["cero"] * zeros, *([integer(int(decimals))] if decimals.strip("0") else [])])


def model_number(digits: str) -> str:
    """4070 → cuarenta setenta; 6600 → seis mil seiscientos."""
    if len(digits) == 4 and digits[2:] != "00" and digits[2] != "0":
        return f"{integer(int(digits[:2]))} {integer(int(digits[2:]))}"
    if len(digits) == 5 and digits[2:] != "000":
        return f"{integer(int(digits[:2]))} {integer(int(digits[2:])) if digits[2] != '0' else 'cero ' + integer(int(digits[3:]))}"
    return integer(int(digits))


@lru_cache(maxsize=8)
def rules(engine: str, extra: tuple = ()) -> list:
    """Expresiones ordenadas: primero lo más específico."""
    data = load("pronunciation-es.json")
    terms = {**dict(extra), **data["terms"], **data["engine_overrides"].get(engine, {})}
    units, suffixes, symbols = data["units"], data["models"]["suffixes"], data["symbols"]
    amount = r"\d{1,3}(?:[.,\u00a0 ]\d{3})+(?!\d)|\d+(?:[.,]\d+)?"
    any_of = lambda names: "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))

    def said(name: str) -> str:
        return " ".join(terms.get(w, number(w) if w.isdigit() else w) for w in name.split()) if name not in terms else terms[name]

    def model(m):
        tail = m["suffix"]
        return f"{said(m['brand'])} {model_number(m['digits'])}" + (f" {suffixes[tail]}" if tail else "")

    def unit(m):
        quantity = number(m[1])
        one, many = units[m[2]]
        return f"{shorten(quantity)} {one if quantity == 'uno' else many}"

    found = [(re.compile(rf"\b(?P<brand>{any_of(data['models']['brands'])})[ -](?P<digits>\d{{3,5}})(?P<suffix>{any_of(suffixes)})?\b"), model),
             (re.compile(rf"(?<![\w.])(?:{any_of(data['resolutions'])})\b"), lambda m: data["resolutions"][m[0]]),
             (re.compile(rf"(?:US)?\$ ?({amount})"), lambda m: f"{shorten(number(m[1]))} {'dólar' if number(m[1]) == 'uno' else 'dólares'}"),
             (re.compile(rf"(?<![\w.,])({amount}) ?({any_of(units)})(?![\w/])"), unit)]
    for name in sorted(terms, key=len, reverse=True):
        acronym = name.upper() == name or re.search(r"[a-z][A-Z]|\d", name)
        spoken = terms[name]
        found.append((re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", 0 if acronym or len(name) < 3 else re.I), lambda m, s=spoken: s))
    found.append((re.compile(rf"(?<![\w.,])(?:{amount})(?!\w)"), lambda m: number(m[0])))
    found.append((re.compile(rf"(?<!\S)(?:{any_of(symbols)})(?!\S)"), lambda m: symbols[m[0]]))
    return found


def speak(text: str, engine: str = "", extra: dict | None = None) -> tuple[str, list[list[int]]]:
    """Devuelve la forma hablada y, por palabra visible, su rango [inicio, fin) de palabras habladas."""
    spans, taken = [], [False] * len(text)
    for pattern, action in rules(engine, tuple(sorted((extra or {}).items()))):
        for match in pattern.finditer(text):
            if not any(taken[match.start():match.end()]):
                spans.append((match.start(), match.end(), action(match)))
                taken[match.start():match.end()] = [True] * (match.end() - match.start())
    spans.sort()
    tokens = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    spoken, ranges, index = [], [], 0
    while index < len(tokens):
        # Un reemplazo puede abarcar varias palabras visibles: se resuelven juntas
        last = index
        while any(a < tokens[last][1] < b for a, b, _ in spans) and last + 1 < len(tokens):
            last += 1
        start, end = tokens[index][0], tokens[last][1]
        piece, cursor = "", start
        for a, b, said in spans:
            if start <= a < end:
                piece += text[cursor:a] + said
                cursor = b
        words = (piece + text[cursor:end]).split()
        size, base = last - index + 1, len(spoken)
        for k in range(size):
            ranges.append([base + len(words) * k // size, max(base + len(words) * k // size + 1, base + len(words) * (k + 1) // size)])
        spoken += words
        index = last + 1
    return " ".join(spoken), ranges


def split_sentences(text: str) -> list[str]:
    """Corta en frases sin romper 3.5, M.2 ni abreviaturas; conserva la puntuación."""
    return [s.strip() for s in re.findall(r".+?(?:[.?!…]+[\"»)]*(?=\s|$)|$)", " ".join(text.split())) if s.strip()]


def guess_intent(sentence: str, index: int, total: int, prosody: dict) -> str:
    """Intención por reglas simples y visibles; el guion puede fijarla y manda sobre esto."""
    low = sentence.lower()
    words = re.findall(r"\w+", low)
    for intent in ("CTA", "SURPRISE", "IRONY", "CONTRAST"):
        if any(re.search(rf"(^|\W){re.escape(cue)}(\W|$)", low) for cue in prosody["cues"][intent]):
            return intent
    if index == 0 or "?" in sentence:
        return "HOOK"
    if len(words) <= 5 and index >= total / 2:
        return "PUNCHLINE"
    if len(re.findall(r"\d[\d.,]*", sentence)) >= 2:
        return "TECHNICAL"
    return "EXPLANATION"


def guess_emphasis(sentence: str) -> list[str]:
    """Términos técnicos del diccionario y la última palabra con contenido."""
    known = [t for t in load("pronunciation-es.json")["terms"] if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", sentence)]
    content = [w for w in re.findall(r"[^\W\d_]{4,}", sentence) if w.lower() not in STOP]
    return list(dict.fromkeys(known[:2] + content[-1:]))


def parse_marks(sentence: str) -> tuple[str, dict]:
    """Extrae {INTENCIÓN}, *énfasis* y [300ms] y devuelve el texto limpio."""
    marks = {}
    intent = re.match(r"\s*\{(\w+)\}\s*", sentence)
    if intent:
        marks["intent"], sentence = intent[1].upper(), sentence[intent.end():]
    pause = re.search(r"\s*\[(\d+) ?ms\]\s*$", sentence)
    if pause:
        marks["pause_after_ms"], sentence = int(pause[1]), sentence[:pause.start()]
    stressed = re.findall(r"\*([^*]+)\*", sentence)
    if stressed:
        marks["emphasis"] = stressed
    return re.sub(r"\*([^*]+)\*", r"\1", sentence), marks


def prepare(source: str | list[dict], engine: str = "", prefix: str = "s", extra: dict | None = None) -> list[dict]:
    """Segmentos con todo lo que necesita el motor. Cada frase es un segmento."""
    prosody = load("prosody-profiles.json")
    raw = []
    for block in ([{"text": source}] if isinstance(source, str) else source):
        # La pausa [300ms] va detrás del punto: se pega a su frase antes de cortar
        text = re.sub(r"([.?!…]+)\s*(\[\d+ ?ms\])", lambda m: f" {m[2]}{m[1]}", block["text"])
        for sentence in split_sentences(text):
            moved = re.sub(r"\s*(\[\d+ ?ms\])([.?!…]+)$", r"\2 \1", sentence)
            clean, marks = parse_marks(moved)
            raw.append({**{k: v for k, v in block.items() if k != "text"}, **marks, "text": clean})
    segments = []
    for i, item in enumerate(raw):
        intent = (item.get("intent") or guess_intent(item["text"], i, len(raw), prosody)).upper()
        if intent not in prosody["intents"]:
            raise ValueError(f"Intención desconocida '{intent}'. Usa: {', '.join(prosody['intents'])}")
        profile = prosody["intents"][intent]
        spoken, ranges = speak(item["text"], engine, extra)
        energy = float(item.get("energy", 0.7))
        segments.append({
            "block": item.get("id", prefix), "id": item.get("id") if len(raw) == 1 and item.get("id") else f"{item.get('id', prefix)}_{i + 1:02d}", "intent": intent, "question": "?" in item["text"],
            "text": item["text"], "spoken": spoken, "word_map": ranges, "emphasis": item.get("emphasis") or guess_emphasis(item["text"]),
            "speed": round(float(item.get("speed", 1.0)) * profile["speed"], 3), "pitch_st": profile["pitch_st"], "range": profile["range"],
            "level_db": round(profile["level_db"] + (energy - 0.7) * 4, 2), "emphasis_strength": profile["emphasis"], "energy": energy, "instruct": profile["instruct"],
            "pause_before_ms": profile["pause_before_ms"], "pause_after_ms": item.get("pause_after_ms", profile["pause_after_ms"]), "pause_is_explicit": "pause_after_ms" in item})
    limit = prosody["pauses_ms"]["maximum"]
    for now, after in zip(segments, segments[1:] + [None]):
        # Entre dos frases manda la mayor de las dos pausas; una pausa escrita en el guion siempre gana
        wanted = now["pause_after_ms"] if now["pause_is_explicit"] or not after else max(now["pause_after_ms"], after["pause_before_ms"])
        now["gap_ms"] = 0 if after is None else wanted if now["pause_is_explicit"] else min(limit, wanted)
    return segments


def main() -> int:
    for stream in (sys.stdout, sys.stdin):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", help="Texto, archivo .txt, JSON de segmentos, script.json o - para la entrada estándar")
    parser.add_argument("--engine", default="")
    parser.add_argument("--spoken", action="store_true", help="Muestra solo cómo se leerá")
    args = parser.parse_args()
    path = Path(args.source) if len(args.source) < 240 and "\n" not in args.source else None
    text = sys.stdin.read() if args.source == "-" else path.read_text(encoding="utf-8") if path and path.is_file() else args.source
    source = text
    if text.lstrip()[:1] in "[{" and re.match(r'\s*(\[\s*\{|\{\s*")', text):
        data = json.loads(text)
        source = [{"id": b["id"], "text": b["narration"]} for b in data["beats"] if b["narration"].strip()] if isinstance(data, dict) and "beats" in data else data if isinstance(data, list) else [data]
    segments = prepare(source, args.engine)
    print("\n".join(f"{s['intent']:<12}{s['spoken']}" for s in segments) if args.spoken else json.dumps(segments, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
