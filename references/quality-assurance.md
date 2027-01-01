# Control de calidad

## 1. Automático

`produce.py` lo ejecuta tras el montaje: integridad, resolución, 9:16, FPS, fotogramas, códecs, faststart, pistas, sincronía, negros, congelamientos, fotogramas de un solo color, silencios, loudness, recorte, línea de tiempo, subtítulos, encuadre y franjas de texto.

Además, en una versión que se va a entregar:

- `qa/retention_check.py SLUG`: acción en el primer segundo y esperas sin cambio visible.
- `qa/inspect_stems.py SLUG`: cuánto sobresale la voz de la música y de los efectos, frase por frase.
- `qa/compare_versions.py SLUG SLUG@v02`: fotogramas equivalentes de dos versiones en `comparison/before-after/`.

## 2. Visual

Abre `reports/contact/general*.png`, `planos*.png` (cinco por plano) y `cortes*.png` con la herramienta de lectura y comprueba los criterios `acceptance` de cada escena:

- primer fotograma con contenido y gancho legible
- sujeto completo, nítido y sin piezas que se atraviesen
- título y subtítulos sin tapar lo importante
- exposición y color coherentes antes y después de cada corte
- lo que se ve corresponde a lo que se dice
- ortografía y datos del texto en pantalla

Escribe `reports/visual-review.json`:

```json
{"schema_version": 1, "kind": "visual", "target_sha256": "<video_sha256 de qa-report.json>", "metrics": {},
 "reviewed": true, "frames_reviewed": ["general.png", "cortes.png"],
 "findings": [{"severity": "WARNING", "timecode": "00:12.00", "scene": "s3", "check": "visual", "problem": "…", "evidence": "general.png, fotograma 365", "solution": "…", "status": "open"}]}
```

Repite `qa/generate_report.py SLUG --profile draft`. Si el video cambia, la revisión caduca. Anota solo lo que viste. `status`: open, fixed, accepted o intentional.

## Severidad y resultado

BLOCKER (no se puede usar), ERROR (hay que corregir), WARNING (conviene), INFO y NOT_CHECKED. Resultado: RECHAZADO, PENDIENTE_DE_REVISION_VISUAL, APROBADO_CON_ADVERTENCIAS o APROBADO.

## Correcciones

Corrige la causa en el JSON de origen y ejecuta `produce.py SLUG --new-cycle`. Máximo `qa.max_auto_cycles` (2). Después, presenta opciones al usuario.

## Límites

El audio se mide, no se escucha. El movimiento se juzga por fotogramas sueltos. Dilo en la entrega.
