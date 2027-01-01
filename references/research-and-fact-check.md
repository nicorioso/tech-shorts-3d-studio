# Investigación y verificación

## Prioridad de fuentes

1. Documentación técnica del fabricante. 2. Comunicado oficial. 3. Especificación o estándar. 4. Prueba independiente reproducible. 5. Medio especializado. 6. Fuente secundaria.

Abre la página antes de citarla: el resumen de un buscador no es una fuente. Usa dos fuentes si la mejor es un medio. Para noticias, comprueba la fecha y busca la fuente original.

## Formato de `research/sources.json`

Plantilla: [sources.json](../templates/sources.json). Por afirmación: `id`, `claim`, `kind`, `confidence`, `status`, `sources` (título, URL, medio, `published`, `accessed`, `tier`), `context`, `limitations`. `fact_check.py` añade los beats que la usan.

| `kind` | Cómo se dice en el guion |
|---|---|
| confirmed_fact | Directo |
| independent_test | Con quién lo midió y en qué condiciones |
| manufacturer_claim | "Según la marca…" |
| rumor, leak | "Se rumorea…", "una filtración…" |
| estimate | "Se estima…" |
| opinion | Como opinión o deducción propia |

`status` empieza en `pending`. Pasa a `verified` solo después de leer la fuente. El guion no puede usar afirmaciones `pending` ni `rejected`.

## Benchmarks

Registra en `benchmark`: resolution, application, settings, cpu, driver, upscaling, frame_generation, power, methodology. Si la fuente no lo dice, escribe `no publicado`. No compares cifras de pruebas distintas ni atribuyas la diferencia a un solo componente.

## Sin acceso web

Pon `"web_access": false`, deja las afirmaciones en `pending` y entrega el guion como borrador. Una plantilla sin investigar lleva `"is_template": true` y la etapa queda en `NEEDS_REVIEW`.

## Qué comprueba el script

Estructura, fuentes ausentes, rumores con confianza alta, benchmarks incompletos, cifras del guion sin afirmación y uso de afirmaciones no verificadas. No decide si una fuente dice la verdad.
