# Flujo de trabajo

## Etapas

| Etapa | La completa | Entrada que escribes tú | Salidas |
|---|---|---|---|
| brief | `project_manager.py stage` | brief.md | brief.md |
| research | `editorial/fact_check.py` | research/sources.json | research.md, fact-check.md |
| script | `editorial/build_script.py` | scripts/script.json | script.md, hooks.md, narration.txt, timeline.json |
| storyboard | `editorial/build_storyboard.py` | storyboard/scenes_draft.json | scenes.json, storyboard.md, shot-list.md, asset-list.json |
| voice | `produce.py` | grabaciones opcionales en audio/voice_src/ | audio/voice/, editing/timeline.json, editing/scenes.json |
| models, scenes | `produce.py` | modelos externos opcionales | blender/ESCENA_PERFIL.blend |
| render | `produce.py` | — | renders/PERFIL/ESCENA/CLAVE/frame_0001.png |
| audio | `produce.py` | música opcional en assets/audio/ | audio/mix.wav, mix.json |
| subtitles | `produce.py` | — | subtitles/captions.srt, .ass, .json |
| edit | `produce.py` | — | previews/ o exports/ |
| qa | `produce.py`, `qa/generate_report.py` | reports/visual-review.json | reports/qa-report.md, .json, contact/ |
| publish | `editorial/publish_pack.py` | publishing/publishing.json | publishing.md, portadas |

Estados: `PENDING`, `RUNNING`, `COMPLETED`, `FAILED`, `BLOCKED`, `NEEDS_REVIEW`, `SKIPPED`.

## Tiempo

- La línea de tiempo usa fotogramas enteros con base 0 e intervalos `[inicio, fin)`. Los segundos se derivan.
- En Blender, `fotograma = línea − inicio de escena + 1`.
- Una transición de N fotogramas añade N de cola a la escena saliente: el fundido no acorta el video.
- `scripts/timeline.json` es la estimación editorial. Cuando existe voz, `editing/timeline.json` toma la duración real y es la que usan escenas, mezcla, subtítulos y montaje.
- Los `from` y `to` de cámara y animación son fracciones de la escena (0 a 1): se adaptan solos al cambiar la duración.

## Reanudar

`project_manager.py resume SLUG` compara los hash registrados, marca `NEEDS_REVIEW` lo que cambió y lo que depende de ello, y devuelve a `PENDING` lo que quedó interrumpido. Después ejecuta la etapa que indique.

La carpeta de fotogramas lleva el hash de la escena, el estilo, el perfil, los FPS, la semilla, los modelos, el código de Blender y la versión usada. Cambiar un texto en pantalla no obliga a renderizar; cambiar la cámara sí, y solo en esa escena.

Las claves antiguas se conservan. Para liberar espacio, pide permiso y borra a mano las carpetas de `renders/` que no aparezcan en `renders/PERFIL/index.json`.

## Variables de entorno

| Variable | Uso |
|---|---|
| `TECH_SHORTS_ROOT` | Raíz de trabajo (por defecto, el directorio actual) |
| `TECH_SHORTS_OUTPUT` | Carpeta de proyectos, útil para salir de OneDrive |
| `TECH_SHORTS_LIBRARY` | Biblioteca de modelos compartida |
| `BLENDER_BIN`, `FFMPEG_BIN`, `FFPROBE_BIN` | Ejecutables concretos |
| `PIPER_MODEL` | Modelo .onnx de Piper |
