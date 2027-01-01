# Paquete de publicación

Escribe `publishing/publishing.json` siguiendo el [ejemplo](../examples/ram-explainer/publishing.json) y ejecuta `editorial/publish_pack.py SLUG`.

Por plataforma (tiktok, shorts, reels): 5 títulos, título recomendado, descripción breve y ampliada, 5–8 hashtags, palabras clave, comentario fijado, CTA opcional, texto alternativo y 3 portadas (`text`, `concept`, `time`). Además, créditos y fuentes.

- Adapta el tono: no copies el mismo texto en las tres.
- El título promete lo que el video cumple. Sin cifras que no estén en `sources.json`.
- Portada: hasta 4 palabras y un fotograma nítido. El script extrae el fotograma y escribe el texto; mira el resultado.
- Hashtags concretos. No prometas alcance.
- Créditos: voz sintética, música, modelos externos y sus licencias. Si la plataforma pide declarar contenido generado con IA, recuérdaselo al usuario.

La etapa queda en `NEEDS_REVIEW` mientras se base en un borrador. **Nunca publiques**: subirlo es una acción del usuario y requiere una autorización aparte.
