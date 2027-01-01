# Guion y retención

Escribe `scripts/script.json` a partir de [script.json](../templates/script.json). `build_script.py --budget 45` da el presupuesto de palabras.

## Estructura

Gancho (`hook`, 0–2 s) → problema → desarrollo → revelación → recompensa (`payoff`) → cierre → CTA opcional. El último plano debería enlazar con el primero.

- **Tres ganchos como mínimo**: curiosidad, dato verificable y debate. Elige uno en `selected_hook`.
- Una idea por beat. Frases de hasta 18 palabras. Algo cambia en pantalla cada 3–5 s.
- Nada de "hola", "en este video" ni promesas que el video no cumple.
- Escribe como se habla. Las siglas se pronuncian según `voice.pronunciation`.
- `on_screen_text`: 2 a 5 palabras que resumen, no que repiten. `/` fuerza un corte de línea.
- `emphasis`: palabras que se colorean en el modo `full`.

## Beats

`id`, `scene`, `section`, `narration`, `visual`, `camera`, `animation`, `on_screen_text`, `emphasis`, `sfx`, `music`, `claims`, `direction`, `edit_notes`, `pause_after`, `min_seconds`, `silent`. Varios beats seguidos pueden compartir escena. Efectos disponibles: `generate_sfx.py list`.

## Ritmo

155 palabras por minuto por defecto (140–170). Las cifras cuentan como varias palabras. La estimación puede desviarse un 10 % de la voz real: ajusta después de la etapa `voice`, recortando texto antes que acelerando.

## Evaluación

El script señala gancho largo, relleno, frases extensas, beats de más de 7 s, ideas repetidas y revelación tardía. Son reglas heurísticas: no miden retención. Corrige lo que mejore el video y explica lo que dejes.
