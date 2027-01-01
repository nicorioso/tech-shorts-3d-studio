# Problemas frecuentes

`py "$S/doctor.py"` primero; `--gpu-test` renderiza una muestra con EEVEE y Cycles.

| Síntoma | Causa y arreglo |
|---|---|
| `BLOQUEADO: …` (código 4) | Falta una dependencia. El mensaje dice cuál; instálala solo con permiso o define su variable `_BIN` |
| Código 3 | Perfil costoso sin autorización. Estima, pregunta y registra |
| "no tiene esa pieza" | `blender_run.py generators NOMBRE` lista las piezas |
| "Las escenas … no coinciden" | El orden de `scene` en los beats y en el storyboard debe ser igual |
| "faltan N fotogramas" | Ejecuta `produce.py SLUG --stages render,edit` |
| "se intersecan" | Separa los recursos con `position_mm` o, si es intencional, empieza `notes` con `allow_overlap` |
| "invade la franja" | Acerca los modelos entre sí o baja `margin` |
| Duración distinta a la pedida | Recorta el guion; `voice.rate` solo para ajustes pequeños |
| Voz con siglas mal leídas | Añade la sigla en `voice.pronunciation` |
| Render lento | Baja de perfil, `--jobs 1`, cierra programas que usen la GPU |
| Archivos bloqueados o lentos en OneDrive | Define `TECH_SHORTS_OUTPUT` fuera de la carpeta |
| `python` abre la tienda en Windows | Usa `py` |
| La skill no aparece | `/reload-skills` o reinicia Claude Code; comprueba `validate_project.py --skill` |

Códigos: 0 correcto, 1 error o validación fallida, 2 argumentos, 3 autorización, 4 dependencia ausente, 130 interrumpido.

Un fallo de Blender muestra el final de su salida; la completa está en `output/<slug>/logs/`. `validate_project.py SLUG` revisa la coherencia del proyecto.
