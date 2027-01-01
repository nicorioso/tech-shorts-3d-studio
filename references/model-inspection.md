# Inspección de modelos

```bash
py "$S/blender_run.py" inspect modelo.glb --profile final
```

Abre `.blend`, `.glb`, `.gltf` u `.obj` en un Blender sin ventana, con configuración de fábrica y ejecución automática desactivada. Nunca guarda sobre el original.

**No es un entorno aislado.** Desactivar los scripts evita los incrustados, pero un archivo malicioso podría aprovechar un fallo del propio Blender. Si el origen es dudoso, recomienda una máquina virtual.

## Qué revisa

Escala y dimensiones, transformaciones sin aplicar, origen y pivotes, normales, aristas no manifold, caras degeneradas, geometría suelta, densidad, modificadores costosos, UV, materiales, texturas ausentes y tamaño, nombres, duplicados, jerarquía, animaciones, cámaras, luces, scripts incrustados, bibliotecas enlazadas y compatibilidad con glTF.

Cada hallazgo es `deterministic`, `heuristic` o `manual`, con severidad INFO, WARNING, ERROR o NOT_CHECKED. Las heurísticas pueden equivocarse: confírmalas con la vista previa.

| Estado | Significa |
|---|---|
| APROBADO | Sin errores ni advertencias |
| APROBADO_CON_ADVERTENCIAS | Utilizable; revisa lo indicado |
| CORREGIR | Hay errores que afectan el resultado |
| NO_VERIFICABLE | No se pudo abrir: no está aprobado |

Presenta el estado, los errores con su arreglo y lo que exige revisión manual. Corrige solo si lo piden y sobre una copia. Umbrales: `config/quality-thresholds.json` o `--config`.
