# Storyboard

Escribe `storyboard/scenes_draft.json` (formato de `scenes.json` sin tiempos; pon `start_frame: 0` y `end_frame: 1`, se recalculan). Plantilla de una escena: [scene.json](../templates/scene.json).

## Campos

- `assets`: cada uno con exactamente uno de `generator`, `catalog_id` o `file`, más `params`, `position_mm`, `rotation_deg` y `scale`.
- `camera` y `animations`: ver [animation-and-camera](animation-and-camera.md).
- `transition_out`: cut, crossfade, fade_black, wipe_left, slide_up o zoom, con `seconds`.
- `acceptance`: criterios comprobables mirando un fotograma.
- `conceptual: true` si ilustra algo que no es una simulación.

Ejes: X a la derecha, Z arriba, el frente mira a −Y, medidas en milímetros. CPU, SSD y placa base descansan planos; para verlos de frente usa `"rotation_deg": [90, 0, 0]`.

## Encuadre vertical

- Apila en Z en lugar de alinear en X: el cuadro es estrecho.
- El sujeto ocupa la franja central; arriba va el título y abajo los subtítulos. La cámara ya reserva ese espacio y el QA avisa si se invade.
- No empieces con todo entrando por `reveal`: el primer fotograma quedaría vacío.
- Para mostrar lo que hay bajo un disipador, levanta las piezas con `move` y apunta la cámara a `gpu/pcb`. La vista explotada las aleja hacia la cámara y las tapa.
- Entre 5 y 8 escenas para 45 s. Alterna plano general y detalle.

`build_storyboard.py` comprueba recursos, piezas, intervalos y correspondencia con el guion.
