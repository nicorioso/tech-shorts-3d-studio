# Módulo de voz

Narración en español con identidad propia. Prepara el guion, lo sintetiza en tu equipo, edita pausas y melodía, procesa el audio y mide el resultado.

## Uso

```powershell
$V = ".claude\skills\tech-shorts-3d-studio\voice\scripts"
py $V\synthesize_voice.py --list                       # voces y cuál está activa
py $V\synthesize_voice.py "Tu texto" --profile neo-loquendo --output output\prueba
py $V\synthesize_voice.py --select neo-loquendo        # fija la voz del canal
py $V\synthesize_voice.py --restore                    # vuelve a la elección anterior
py $V\synthesize_voice.py --select legacy              # recupera la voz original de la skill
py $V\validate_voice.py output\prueba                  # control objetivo
```

También puedes pedirlo en la conversación: "narra este guion con Cinematic Tech", "usa Neo Loquendo en todos los videos". Con una voz elegida, `produce.py` la usa sola; `--voice-engine studio --voice <perfil>` la cambia en un video.

## Perfiles

| Perfil | Motor | Carácter |
|---|---|---|
| `legacy-refined` | Windows (Raul) | La voz robótica original, mejor dirigida |
| `neo-loquendo` | Qwen3-TTS | Ingenioso, grave, con un punto sintético |
| `tech-creator` | Qwen3-TTS | Natural y cercano |
| `cinematic-tech` | Qwen3-TTS | Documental, con peso |
| `dynamic-explainer` | Qwen3-TTS | Ágil, para videos cortos |

Las voces de Qwen3 se inventaron a partir de una descripción (`origin.instruct` en cada perfil). Su muestra congelada en `profiles/references/` es lo que mantiene el mismo narrador de un video a otro: no la borres.

## Dirigir un guion

La intención se deduce de cada frase. Para decidirla tú, escribe marcas al usar `synthesize_voice.py`:

```
{HOOK} ¿Por qué tu PC va *lento*? [250ms] {IRONY} *Claro*, será el clima.
```

Intenciones: `HOOK`, `EXPLANATION`, `SURPRISE`, `CONTRAST`, `TECHNICAL`, `IRONY`, `PUNCHLINE`, `CTA`. En un proyecto de video no pongas marcas en el guion, porque saldrían en los subtítulos: usa `audio/voice-direction.json`.

```json
{"b01": {"intent": "HOOK", "energy": 0.85, "speed": 1.04, "emphasis": ["memoria RAM", "enorme"], "pause_after_ms": 250}}
```

## Qué controla cada motor

| Control | Windows | Qwen3 con voz fija | Chatterbox | Piper, Kokoro |
|---|---|---|---|---|
| Velocidad por frase | SSML | edición | edición | edición |
| Tono y melodía | SSML; rango por edición | edición | edición | edición |
| Énfasis | tono y velocidad por palabra | tono y volumen por edición | igual | igual |
| Pausas | edición | edición | edición | edición |
| Emoción o estilo por instrucción | no | no: se hereda de la muestra | un solo valor de intensidad | no |

"Edición" es PSOLA de Praat sobre la toma, con límites para no sonar artificial. Qwen3 *VoiceDesign* sí entiende instrucciones, pero cambia de timbre en cada toma; por eso solo se usa para crear voces. El modelo interpreta la puntuación y el sentido del texto, y se elige la mejor de varias tomas.

## Corregir una pronunciación

Edita `config/pronunciation-es.json`. Los subtítulos no cambian. Comprueba cómo se leerá:

```powershell
py $V\prepare_text.py --spoken "La RTX 4070 Ti usa 12 GB"
```

Si solo falla un motor, usa `engine_overrides`.

## Configuración

- `config/voice-defaults.json`: tomas por párrafo y tamaño del párrafo. La voz activa y su historial se guardan en `config/voice-defaults.local.json`, propio de cada equipo.
- `config/prosody-profiles.json`: velocidad, tono, énfasis y pausas por intención.
- `config/processing-presets.json`: cadena de audio, condiciones de cada paso y sonoridad.
- `profiles/*.json`: cada voz. `stylize` (0 a 1) regula el carácter sintético; `cadence`, la subida de preguntas y la caída de remates.

Conserva siempre la toma original en `raw/`. Para reprocesarla sin volver a sintetizar: `--raw toma.wav`.

## Instalación

`legacy-refined` y el análisis necesitan el entorno `lab`; las demás voces, también `qwen`. Todo va en `C:\Users\<tu usuario>\tech-shorts-voice` (o en `TECH_SHORTS_VOICE_HOME`), fuera de OneDrive. No modifica tu Python, el PATH ni el registro.

```powershell
$H = "$HOME\tech-shorts-voice"
$env:UV_PYTHON_INSTALL_DIR = "$H\python"; $env:UV_CACHE_DIR = "$H\cache\uv"
py -m venv "$H\envs\tools"
& "$H\envs\tools\Scripts\python" -m pip install uv
& "$H\envs\tools\Scripts\uv" python install 3.12 --no-bin --no-registry
foreach ($e in "lab","qwen") { & "$H\envs\tools\Scripts\uv" venv --python 3.12 --managed-python "$H\envs\$e" }
& "$H\envs\tools\Scripts\uv" pip install --python "$H\envs\lab\Scripts\python.exe" -r .claude\skills\tech-shorts-3d-studio\voice\config\requirements-lab.txt
& "$H\envs\tools\Scripts\uv" pip install --python "$H\envs\qwen\Scripts\python.exe" -r .claude\skills\tech-shorts-3d-studio\voice\config\requirements-qwen.txt
& "$H\envs\qwen\Scripts\hf" download Qwen/Qwen3-TTS-12Hz-1.7B-Base --local-dir "$H\models\qwen3-base"
& "$H\envs\qwen\Scripts\hf" download Systran/faster-whisper-medium --local-dir "$H\models\whisper"
```

Para quitarlo todo, borra esa carpeta: la skill vuelve a funcionar con las voces de Windows.

## Límites

- Las mediciones detectan fallos (palabras perdidas, clics, preguntas que caen), no si una voz gusta. Escucha siempre antes de publicar.
- Qwen3 funciona sin tarjeta gráfica y usa unos 16 GB de RAM: cierra Blender y los juegos mientras narra.
- Cada toma es distinta. La semilla ayuda, pero cambiar el texto o el tamaño del lote cambia la interpretación; lo que se conserva es el timbre.
- La comprobación con Whisper a veces duda de una palabra bien dicha. Si el informe señala una, escúchala.
- Chatterbox añade una marca de agua inaudible y su proyecto dejó de mantenerse en agosto de 2026.
