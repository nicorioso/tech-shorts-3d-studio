# Ideas

Entrega de 5 a 10 ideas, la recomendada y por qué. Escribe un JSON con el formato de [ideas.json](../templates/ideas.json) y ejecuta `scripts/editorial/score_ideas.py`.

**Pilares:** noticias, mitos, comparativas, curiosidades, historia, optimizacion, errores, funcionamiento, compra, explicacion_visual, experimentos, polemicas. Varía los pilares salvo que pidan uno.

**Campos:** id, title, pillar, central_question, audience, promise, hook, twist, payoff, visual_concept, resources, complexity (baja, media, alta), shelf_life, misinformation_risk (bajo, medio, alto) y scores.

## Puntuación editorial (0–100)

| Criterio | Máximo | Pregunta |
|---|---|---|
| hook | 20 | ¿La primera frase detiene el desplazamiento? |
| curiosity | 15 | ¿Hay tensión hasta el final? |
| practical_value | 15 | ¿Sirve para algo? |
| visual_3d | 15 | ¿Mejora al verlo en 3D? |
| clarity | 10 | ¿Se resume en una frase? |
| interaction | 10 | ¿Invita a responder? |
| differentiation | 10 | ¿Aporta un ángulo propio? |
| feasibility | 5 | ¿Se produce con los recursos disponibles? |

Cada criterio lleva `points` y una `reason` breve. Es una heurística editorial, **no una predicción de viralidad**: dilo al presentarla.

Descarta el clickbait que el video no resuelve y lo que no pueda verificarse. Para la recomendada, propone duración, estilo y el ejemplo o generador del que partir.
