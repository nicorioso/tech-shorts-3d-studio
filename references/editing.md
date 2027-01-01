# Montaje

`produce.py --stages edit` une las secuencias, añade transiciones, mezcla y subtítulos, y exporta. Herramientas sueltas:

```bash
py "$S/media/export_video.py" --video v.mp4 --audio mix.wav --ass captions.ass --size 1080x1920 --fps 30 --output final.mp4
py "$S/media/extract_frames.py" final.mp4 --output fotogramas --times 1.5,12
py "$S/qa/contact_sheet.py" final.mp4 --output hojas
```

Salida: MP4, H.264, yuv420p, BT.709, AAC 48 kHz y faststart. Nunca sobrescribe: crea `-v2`, `-v3`…

- La línea de tiempo manda. Para mover un corte, cambia el beat y repite desde `voice`.
- Corte directo por defecto. `crossfade` para continuar una idea, `fade_black` para cambiar de bloque. Tres tipos por video como máximo.
- `encode.encoder`: `libx264` por calidad. Un codificador de GPU es más rápido; `doctor.py` prueba si funciona.
- Edición externa: entrega las secuencias PNG, `mix.wav`, `captions.srt` y `editing/timeline.json`.
