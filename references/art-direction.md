# Dirección de arte

| Estilo | Para | Carácter |
|---|---|---|
| `tech-cinematic` (por defecto) | Producto, noticias | Fondo oscuro, contraluz frío, reflejos suaves |
| `technical-explainer` | Cómo funciona algo | Azul plano técnico, cuadrícula, colores por función |
| `low-poly-studio` | Conceptos simples, humor | Formas facetadas, colores vivos, rebote |
| `dark-minimal` | Comparativas, datos | Negro puro, un acento, sin suelo |

Cada archivo de `config/styles/` define palette, typography, materials, lighting, background, animation, camera, subtitles, titles y view. Un estilo nuevo puede declarar `"extends": "tech-cinematic"` y cambiar solo lo necesario.

- Un estilo por video; un segundo solo si separa dos tipos de contenido. En una escena: `style`, o `style_override` para un ajuste.
- El color de acento señala lo importante. No lo repartas.
- Mantén la misma dirección de luz y el mismo eje entre planos consecutivos.
- No imites marcas, logotipos ni diseños reconocibles. Las etiquetas son genéricas.
- El resaltado debe dejar leer la etiqueta del chip: no subas `strength` por encima de 1.
