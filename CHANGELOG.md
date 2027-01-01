# Cambios

## 1.2.0 — 2027-01-01

- Versiones independientes de un proyecto: `project_manager.py version` y `<slug>@v02`.
- Eventos atados a palabras: una sola definición mueve imagen, sonido, cámara y rótulos.
- Biblioteca de cocina (cocinero, mesa, despensa, plato, campana, cocina completa), iconos de datos, cable, enchufe, onda y escena de juego por etapas.
- Once animaciones nuevas: llenar y vaciar, barrido, calor, encendido, trazos, estelas, nivel de luz y foco.
- Estilo `tech-cinematic-explainer`, subtítulos `semantic` y rótulos de pieza con su función.
- 42 efectos sintetizados, música de la carpeta del usuario igualada por sonoridad, base original y pistas separadas.
- La narración se reutiliza: solo se graban las frases que cambian.
- Control de calidad: `retention_check.py`, `inspect_stems.py`, `compare_versions.py`, hojas de cinco fotogramas por plano y aviso de fotogramas de un solo color.
- `references/lessons.md`: aprendizajes que se leen antes de cada producción.
- La voz elegida se guarda en un archivo propio de cada equipo, fuera de los valores compartidos.
- Corregido: los efectos nuevos funcionan con todos los estilos y las lecturas de JSON esperan si otro proceso está escribiendo.

## 1.1.0

- Módulo `voice/`: cinco identidades vocales, diccionario técnico editable, dirección por intención, pausas y cadencia controladas, procesado a 48 kHz, comparación a volumen igualado y validación objetiva.
- Motor `studio` en `produce.py`. La voz predeterminada no cambia hasta elegir otra con `--select`; `--restore` deshace la elección.
- Motores neuronales en un entorno aislado y opcional.

## 1.0.0 — 2026-12-31

Primera versión.

- Quince modos en una sola skill, con argumentos o lenguaje natural.
- Proyectos reanudables con hash de entradas y salidas, y autorización para renders costosos.
- Investigación con afirmaciones y fuentes, guion con evaluación editorial y storyboard validado.
- Once generadores procedurales, 14 animaciones, 10 movimientos de cámara y 4 estilos.
- Inspector de .blend, .glb, .gltf y .obj.
- Render por escena con caché y reanudación por fotograma.
- Voz local con marcas por palabra, mezcla a −14 LUFS, subtítulos SRT y ASS.
- QA automático, hojas de contacto y revisión visual declarada.
- Paquete de publicación con portadas.
- Tres ejemplos con fuentes verificadas.
