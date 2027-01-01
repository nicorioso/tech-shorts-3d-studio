# Render

| Perfil | Tamaño | Motor | Autorización | Destino |
|---|---|---|---|---|
| draft | 360×640 | EEVEE, 8 muestras | No | previews/ |
| preview | 540×960 | EEVEE, 24, trazado | No | previews/ |
| final | 1080×1920 | EEVEE, 64, trazado, desenfoque | **Sí** | exports/ |
| cinematic | 1080×1920 | Cycles, 256 | **Sí** | exports/ |

EEVEE cubre casi todo. Usa Cycles si la escena depende de vidrio, cáusticas o luz indirecta, y compáralo con un fotograma antes de proponerlo: `--engine cycles`. Necesita una GPU funcional (`doctor.py --gpu-test`); por CPU es muy lento.

## Antes de un final

1. Borrador aprobado y QA visual hecho.
2. `produce.py SLUG --profile final --estimate`: renderiza tres fotogramas por escena y calcula un intervalo de tiempo y el disco. Es una extrapolación.
3. Muestra el intervalo y pide autorización.
4. Ejecuta en segundo plano. Si se corta, repite el mismo comando: sigue con los fotogramas pendientes.

`--jobs N` lanza varias escenas a la vez. Con 8 GB de VRAM, usa 1 en final y hasta 3 en draft.

Los fotogramas son PNG por escena. Se consideran pendientes los ausentes, truncados o de otro tamaño. Cada `.blend` de `blender/` se puede abrir y ajustar a mano, pero `produce.py` lo regenera: guarda tu versión con otro nombre y úsala como `file`.
