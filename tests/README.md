# Pruebas

```bash
py tests/run_tests.py           # todo en paralelo
py tests/run_tests.py --fast    # sin Blender
py tests/smoke_test.py --keep C:/tmp/humo   # conserva los archivos
```

Solo usan la biblioteca estándar y recursos sintéticos en carpetas temporales con espacios y acentos.

| Archivo | Cubre |
|---|---|
| test_project.py | Creación, reanudación, autorizaciones, configuración, esquemas, argumentos, catálogo, consistencia de la skill |
| test_timeline.py | Fotogramas, solapamientos, transiciones, fotogramas truncados, subtítulos, marcas de voz |
| test_models.py | Inspección válida e inválida, texturas ausentes, generación, GLB de ida y vuelta, las 25 animaciones, las cámaras, importación |
| test_media.py | Transiciones, corte exacto, exportación, subtítulos integrados, efectos, mezcla, toma única |
| test_qa.py | Detección de defectos reales y honestidad del QA visual |
| smoke_test.py | De un proyecto vacío a un MP4 con informe |
| skill-evals.json | Solicitudes y comportamiento esperado |

Sin Blender o FFmpeg, las pruebas que los necesitan se **omiten** con el motivo; una omisión no es un aprobado.

## Evaluaciones

`skill-evals.json` distingue lo diseñado (`designed`) de lo ejecutado con un modelo (`runs`). Ejecutarlas consume tokens de tu cuenta: `claude -p "<prompt>"` en un proyecto con la skill instalada, o el complemento oficial skill-creator.
