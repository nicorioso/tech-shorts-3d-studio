# Animación y cámara

`target` acepta un recurso (`gpu`) o sus piezas (`gpu/fan_*`). `from` y `to` son fracciones de la escena.

## Animaciones

| Tipo | Parámetros (`params`) |
|---|---|
| `spin` | degrees, axis, ease |
| `turntable` | degrees |
| `fan_spin` | rpm o degrees_per_frame, spin_up (s) |
| `explode`, `assemble` | distance, parts, stagger; explode admite return |
| `separate` | axis, distance_mm (con `targets`) |
| `side_by_side` | axis (Z apila), gap_mm (con `targets`) |
| `move` | offset_mm, from_offset_mm |
| `reveal` | rise_mm, stagger |
| `highlight` | color, strength (0.7), pulses, hold |
| `label` | text, offset_mm, size_mm, hold |
| `data_flow` | dos `targets`; count, seconds, bidirectional, size_mm, arc_mm, color |
| `airflow` | direction, count, seconds, color_in, color_out, heats |
| `bar_chart` | stagger |

| `fill_slots`, `clear_slots` | name; slots (mm) o grid, kinds (cube, file, photo, music, video, instruction, recipe), from_mm, flight; clear: mode vanish, dim, glow o leave |
| `wipe` | mode in/out, axis, color: la pieza se dibuja o se borra a lo largo de un eje |
| `heat` | axis, reach, strength: degradado de temperatura conceptual |
| `power` | from, to: enciende o apaga los emisivos de una pieza |
| `light_level`, `spot` | from, to, scope; spot: color, power, hold, constant |
| `draw_path`, `trails` | along (un cable), paths o routes; trails: count, seconds, width_mm |
| `swing`, `hide` | axis, degrees, cycles; hide oculta la pieza |

`data_flow`, `trails`, `heat` y `airflow` son **conceptuales**: no miden ancho de banda, latencia ni caudal. Si hace falta una simulación física (fluidos, telas), dilo: esta skill no la realiza.

`fan_spin` limita el giro por fotograma para evitar el efecto estroboscópico; no son RPM reales.

## Eventos sincronizados con la voz

Prefiere `events` a `animations` con fracciones. Cada evento une momento, imagen y sonido:

```json
{"event_id": "vacia", "type": "memory", "trigger": {"word": "vacía", "occurrence": 1}, "duration": 0.35,
 "visual": {"animation": "clear_slots", "target": "ram", "params": {"name": "datos"}}, "audio": {"sfx": "vanish"}}
```

- `trigger` y `until`: word (+ occurrence, beat, edge, offset), seconds o fraction. Los movimientos de cámara también los aceptan.
- Plano adicional dentro de una escena del guion: `"part_of": "s2"` y `"start": {"word": "sigue"}`.
- Rótulos: `on_screen: [{"text": "RAM", "detail": "Memoria temporal", "kind": "component", "trigger": {…}}]`. Tipos: component, title, question, note, answer.
- `qa/retention_check.py SLUG` revisa el ritmo antes de renderizar.

## Cámara

`camera`: lens, azimuth (0 = frente, positivo hacia la derecha), elevation, margin (fracción del ancho), target, fstop (menor = más desenfoque), steady (encuadre único) y `moves`:

| Movimiento | Parámetros |
|---|---|
| `static` | — |
| `orbit` | degrees |
| `dolly_in` / `dolly_out` | factor (<1 / >1) |
| `truck` | amount (fracción del ancho) |
| `pan`, `tilt`, `roll` | degrees |
| `rack_focus` | target |
| `detail`, `transition`, `follow` | target, margin, azimuth, elevation |

Se combinan y se hornean por fotograma. El encuadre se calcula con la geometría ya animada. Con gráficos de barras queda fijo.

- Movimientos lentos: órbitas de 20–50° por escena y `dolly_in` de 0.8–0.9.
- Un movimiento principal y como mucho uno secundario.
- Curvas: linear, ease_in/out/in_out_cubic, ease_in_out_sine, ease_out_back.
