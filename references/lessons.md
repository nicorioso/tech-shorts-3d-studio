# Aprendizajes de producción

Léelo antes de escribir un storyboard, antes de mezclar y antes de dar por bueno un borrador. Cada regla salió de una corrección real. Cuando corrijas algo que pueda repetirse, añade aquí una línea (qué pasaba → qué hacer) y, si se puede medir, conviértelo en comprobación o en valor por defecto.

## Narrativa visual

- Un objeto girando no explica nada → cada plano muestra **un cambio**: algo entra, se llena, se apaga, se conecta.
- Apertura lenta → acción física en el primer segundo (abrir, separar, encender). Lo comprueba `qa/retention_check.py`.
- Analogía solo dicha → muéstrala: pieza y equivalente en el mismo plano, y luego el interior de la pieza. Biblioteca de cocina: `chef`, `work_table`, `pantry`, `dish`, `extractor`, `kitchen`.
- Diferencias abstractas (RAM y SSD) → un solo plano con los dos y el mismo suceso: se va la energía, uno se vacía y el otro no.
- Una imagen que "aparece" → constrúyela por etapas (geometría, malla, superficies, luz).
- El último fotograma debe parecerse al primero: el video se repite en bucle.

## Sincronía

- No ates animaciones a fracciones de escena → usa `events` con palabra (`{"word": "vacía"}`). Si cambia la voz, todo se recoloca.
- Imagen y sonido nacen del mismo evento: nunca pongas el efecto por separado.
- Que no pasen más de 3 s sin un cambio visible.

## Imagen

- Fondo negro y metales apagados → estilo `tech-cinematic-explainer`, con fondo degradado y paneles de luz amplios. No lo arregles con la exposición global.
- Un efecto que usa un color nuevo debe funcionar en todos los estilos → da a ese nombre un valor en `MEANING` (`materials.py`) y prueba con un estilo que no lo defina.
- "Apagar" una escena → `light_level` entre 0.35 y 0.45, no a cero: se debe seguir viendo la pieza.
- `highlight` en superficies grandes → intensidad 0.05–0.3. En piezas pequeñas, 0.5–0.9. Más que eso borra el detalle.
- Interior del gabinete oscuro → un `spot` constante sobre la placa, con `specular` bajo para que no salga un disco blanco en los cristales.
- Gabinete, placa y módulos RAM de frente parecen planos → azimut 30–45° y elevación 10–20°.
- Un objeto horizontal (RAM, SSD) en vertical queda como una tira fina → gira la cámara (`roll` 14–20°) o acércate y recorta.
- Los iconos que salen de una pieza se pierden fuera del cuadro → deja sus destinos dentro del ancho de la pieza.
- Vista explotada con piezas cortadas → mientras se separa, aleja la cámara (`dolly_out` 1.2) en vez de acercarla.
- Dos superficies a la misma profundidad, una transparente, salen negras en EEVEE → sepáralas 0,6 mm.
- Un aro de revolución sin `ring=True` queda tapado como un disco y tiñe lo que hay debajo.
- La transición `zoom` amplía el centro hasta dejar un fotograma de color liso (un destello verde sobre una placa) → usa un fundido corto. El QA avisa de fotogramas lisos.
- Un panel que sube al separarse cruza el título → déjalo quieto o sácalo del cuadro.
- Revisa cinco fotogramas de cada plano antes de renderizarlo entero.

## Texto

- Resaltar cada palabra dicha cansa → `subtitles.mode: semantic`: solo las palabras de `emphasis`.
- El rótulo superior nombra la pieza y su función; el subtítulo lleva la narración. No repitas la misma frase en los dos.
- Deja libre la franja superior: con rótulo, el sujeto empieza por debajo del 20 % de la altura (`subject_offset_y` negativo lo baja).
- No pongas el rótulo sobre un texto grabado en la pieza: quita uno de los dos.
- Un título largo en una línea queda pequeño → divídelo con `/`.
- No cierres una línea con artículo o preposición: el agrupador ya lo evita.

## Sonido

- Las canciones vienen a volúmenes muy distintos → se igualan por sonoridad (`audio.music_lufs`), no con una ganancia fija.
- La música con mucha energía entre 300 y 3400 Hz tapa la voz → la selección automática elige la que menos ocupa esa zona.
- Jerarquía: voz, efectos que informan, música, ambiente. Compruébala en `stems_lufs` de `audio/mix.json`.
- "Sin copyright" dicho por alguien no es una licencia. Mira el título y el autor: si parece música de un videojuego, una película o un artista, avisa del riesgo de reclamación y entrega también la versión con `--alt-music original`.

## Voz

- Una pregunta que no sube al final → graba la frase sola en varias tomas y adopta la que sube sin cambiar de timbre (`synthesize_voice.py --adopt`).
- Cambiar la imagen o la mezcla no repite la narración: se reutiliza por huella. Si cambias una frase, solo se graba esa y la anterior queda en `audio/voice_history/`.
- No generes voz y renders a la vez: juntos agotan la memoria.

## Proceso

- Segunda versión de un video → `project_manager.py version <slug>` y trabaja en `<slug>@v02`. El original no se toca.
- No subas tu propia nota: compara fotogramas equivalentes de las dos versiones y deja que el usuario puntúe.
