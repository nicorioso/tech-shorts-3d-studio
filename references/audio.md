# Audio

## Voz

`produce.py --stages voice` elige el motor con `voice.engine`:

| Motor | Uso | Tiempos |
|---|---|---|
| `files` | Grabaciones por beat en `audio/voice_src/<beat>.wav` (o mp3, m4a, flac, ogg) | measured |
| `--recording toma.wav` | Una sola toma; se reparte por pausas y palabras | aligned_estimate |
| `studio` | Identidades vocales de [voice](../voice/README.md): perfil elegido para el canal o `--voice <perfil>` | measured |
| `windows` | Voces OneCore locales, con marcas por palabra | measured |
| `piper`, `espeak-ng` | Si están instalados | measured por beat |
| `none` | Sin voz | estimated |

`auto` usa la voz elegida para el canal (`voice/scripts/synthesize_voice.py --list` la muestra y `--select` la cambia). Si no hay ninguna, prueba Piper, Windows y eSpeak NG. No cambies la voz del canal sin que el usuario lo pida.

Con `studio` puedes dirigir cada beat en `audio/voice-direction.json` (intención, énfasis, energía, pausa). Lee `audio/voice-report.json` al terminar y avisa de las palabras dudosas. Tarda varios minutos y usa unos 16 GB de RAM: ejecútalo en segundo plano y no renderices a la vez.

 La voz humana suele funcionar mejor: ofrécela. `synthesize_voice.py --list` muestra lo disponible. Ajusta `voice.voice_name`, `voice.rate` (−5 a 5) y `voice.pronunciation`.

Una voz sintética se declara en los créditos. Revisa las condiciones de uso de la voz antes de publicar con fines comerciales. No clones voces sin autorización de la persona.

## Música y efectos

- **Carpeta del usuario**: pon `"music": "library"` en los beats o usa `--music library`. Toma de `audio.music_folder` (por defecto `audios/musica de fondo`) la pista que menos tapa la voz; `audio.music_track` fija otra por parte del nombre.
- `--music original` compone una base propia; `--alt-music original` entrega además un segundo MP4 con ella. Úsalo siempre que la música tenga derechos dudosos.
- `assets/audio/music.*` o `--music archivo`: solo con licencia compatible; anótala en los créditos.
- Sin archivo se sintetiza una base ambiental original. `--music none` la quita.
- Efectos por evento: los de `media/sound_library.py` (42, todos sintetizados aquí), con la duración del evento.
- Efectos por beat: los nombres de `generate_sfx.py list` se sintetizan; un archivo `assets/audio/<nombre>.wav` los reemplaza.

## Mezcla

Ganancias por pista, fundidos, atenuación de la música con la voz, limitador y `loudnorm` en dos pasadas a 48 kHz. Objetivos internos: −14 LUFS y −1 dBTP. No son un requisito oficial de las plataformas. `audio/mix.json` guarda lo medido y `audio/stems/` la voz, los efectos y la música por separado.

Se mide el audio, no se escucha. Pide al usuario que lo oiga antes de publicar.
