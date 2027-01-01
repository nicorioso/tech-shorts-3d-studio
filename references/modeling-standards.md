# Modelado

## Generadores

`blender_run.py generators [nombre]` muestra parámetros, límites y piezas: gpu, cpu, ram, motherboard, cooler, fan, case, ssd, psu, setup y bar_chart.

```bash
py "$S/blender_run.py" model gpu --set fans=2 --set colors.shroud=#D8DEE9 --name gpu-blanca --catalog
```

Crea `.blend`, `.glb`, vista previa, manifiesto e informe. Reimporta el GLB y compara dimensiones, piezas y pivotes. Son **modelos estilizados con medidas plausibles, no réplicas** de un producto: no los presentes como tales.

`bar_chart`: `values` [{label, value}], `unit`, `decimals`, `title`. Sin `data_source` muestra la nota "ilustrativo".

## Convenciones

- 1 unidad de Blender = 100 mm (`scale_length` 0.1). Las medidas de los archivos van en milímetros. El GLB se exporta en metros.
- Las piezas son vacíos con `ts_part`; sus mallas cuelgan de ellos. `ts_explode` define la separación y `ts_spin_axis` el eje de giro.
- Pivotes en el eje de rotación real. Escalas aplicadas. Nombres descriptivos.

## Nuevo generador

Crea un módulo en `scripts/blender/generators/` con `DEFAULTS`, `LIMITS`, `VIEW`, `LABEL` y `build(ctx, params, name)`, usando `part`, `box`, `plate`, `cylinder` y `text`. Toma [ssd.py](../scripts/blender/generators/ssd.py) como modelo. Debe quedar `APROBADO` y con el GLB conforme.

## glTF

Se conservan geometría, jerarquía, materiales PBR básicos y propiedades. Se pierden los relieves y patrones procedurales, las luces de área, el entorno y los nodos que no sean Principled. Para producir dentro de la skill usa el `.blend`.

## Catálogo

`asset_catalog.py add|search|show|verify|use`. Guarda en `library/` copia, hash, licencia, medidas y versiones. Rechaza licencias desconocidas y detecta duplicados por contenido.
