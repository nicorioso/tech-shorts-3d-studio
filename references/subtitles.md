# Subtítulos

`captions.srt` (para subir aparte) y `captions.ass` (integrado), más `captions.json` para el QA.

- `subtitles.mode`: `dynamic` resalta la palabra activa; `semantic` colorea solo las palabras de `emphasis` cuando se dicen (recomendado); `full` muestra el bloque y colorea las de `emphasis`.
- `burn_in: false` o `--no-burn` entrega el video limpio.
- Aspecto en `subtitles` y `titles` del estilo: size, color, highlight, outline, shadow, position (lower, middle, upper), uppercase, pop.
- Los rótulos de los planos (`on_screen`) aparecen arriba: nombre en amarillo y función en blanco.
- El texto en pantalla (`on_screen_text`) usa el estilo "Destacado" en la parte superior.

Límites: dos líneas, 18 caracteres por línea, 6 palabras, 0,7 s como mínimo, 21 caracteres por segundo, contraste 4,5:1. Si una línea no cabe, el cuerpo se reduce.

## Zonas seguras

`safe_zone`: tiktok, shorts, reels, combined o none. Son **márgenes propios configurables**, no cifras oficiales: la interfaz cambia por versión, dispositivo e idioma. Recomienda comprobarlo con una captura real de la app.

## Sincronización

`measured`: marcas del motor o duración real del clip. `aligned_estimate`: toma única repartida por pausas. `estimated`: sin audio. Los dos últimos añaden `-provisional` al archivo o una advertencia al informe; no los presentes como definitivos.
