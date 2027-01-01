# Tech Shorts 3D Studio

**Videos verticales de tecnología con animación 3D, desde una frase hasta el MP4.**

Skill de [Claude Code](https://claude.com/claude-code) que investiga un tema, escribe el guion, diseña las escenas, modela y anima el hardware en Blender, narra, subtitula, mezcla, monta y revisa el resultado. El render, la voz y el montaje se hacen en tu equipo, sin servicios de pago adicionales.

![Modelos creados por la skill: gabinete, cocina, tarjeta gráfica, placa base, memoria RAM y procesador](docs/images/modelos.jpg)

<sub>Modelos generados por código, sin recursos descargados.</sub>

## Índice

- [Qué hace](#qué-hace)
- [Cómo funciona](#cómo-funciona)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Tu primer video](#tu-primer-video)
- [Modos](#modos)
- [Uso desde la terminal](#uso-desde-la-terminal)
- [Personalización](#personalización)
- [Estructura](#estructura)
- [Pruebas](#pruebas)
- [Seguridad](#seguridad)
- [Límites](#límites)
- [Licencia](#licencia)

## Qué hace

| Área | Incluye |
|---|---|
| **Contenido** | Ideas puntuadas, investigación con fuentes, verificación de datos, guion de 15 a 60 segundos y storyboard |
| **3D** | 22 generadores (CPU, GPU, RAM, SSD, placa base, fuente, gabinete, cocina…), 25 animaciones y 5 estilos visuales |
| **Sincronía** | Cada evento se ata a una palabra de la narración y mueve a la vez la imagen, el sonido y los rótulos |
| **Voz** | Voces del sistema, tus grabaciones o 5 identidades vocales con dirección por intención |
| **Sonido** | 42 efectos sintetizados, música original o propia, y mezcla a −14 LUFS |
| **Subtítulos** | SRT y ASS, con las palabras importantes resaltadas |
| **Calidad** | Control automático de video, audio, ritmo y encuadre, más revisión de fotogramas |
| **Publicación** | Títulos, descripciones, hashtags y portadas. La skill nunca publica por ti |

Los proyectos se pueden pausar y reanudar: si cambias una escena, solo se renderiza esa.

## Cómo funciona

```mermaid
flowchart TD
    A[Tu tema] --> B[Investigación, guion y storyboard]
    B --> C[Voz y escenas 3D]
    C --> D[Render, sonido, subtítulos y montaje]
    D --> E{Control de calidad}
    E -->|corregir| B
    E -->|aprobado| F[MP4 y textos para publicar]
```

Claude escribe el contenido y toma las decisiones creativas. Los scripts validan los datos, calculan los tiempos y producen los archivos. El render final siempre se estima antes y espera tu aprobación.

## Requisitos

| Programa | Para qué | ¿Obligatorio? |
|---|---|---|
| [Claude Code](https://claude.com/claude-code) | Dirigir la producción | Sí |
| [Python](https://www.python.org/downloads/) 3.10 o posterior | Ejecutar los scripts; no necesita paquetes | Sí |
| [Blender](https://www.blender.org/download/) 4.2 LTS o posterior | Modelos, animación y render | Para producir video |
| [FFmpeg](https://ffmpeg.org/download.html) con libx264 y libass | Audio, subtítulos y montaje | Para producir video |
| Voz en español (Windows, Piper o eSpeak NG) | Narración | No: puedes grabarla |
| [Entorno de voz neuronal](voice/README.md#instalación) | Cuatro de las cinco identidades vocales | No |

Probada en Windows 11 con Blender 4.2 LTS y 5.1. El código contempla macOS y Linux, pero no se ha comprobado en ellos.

## Instalación

**Para todos tus proyectos:**

```powershell
git clone https://github.com/nicorioso/tech-shorts-3d-studio.git "$HOME\.claude\skills\tech-shorts-3d-studio"
```

**Solo para un proyecto**, desde su carpeta:

```powershell
git clone https://github.com/nicorioso/tech-shorts-3d-studio.git ".claude\skills\tech-shorts-3d-studio"
```

Conserva el nombre de la carpeta: la skill lo necesita. Después comprueba el equipo:

```powershell
py "$HOME\.claude\skills\tech-shorts-3d-studio\scripts\doctor.py" --gpu-test
```

El diagnóstico indica qué falta y cómo habilitarlo. No instala nada. En macOS y Linux usa `python3` en lugar de `py`.

Para actualizarla:

```powershell
git -C "$HOME\.claude\skills\tech-shorts-3d-studio" pull
```

## Tu primer video

1. Abre Claude Code en la carpeta donde quieras guardar tus producciones.
2. Escribe: **«Produce el ejemplo ram-explainer en borrador»**.
3. Abre el MP4 de `output/por-que-necesitas-ram/previews/`.
4. Pide cambios con tus palabras: «más corto», «otra voz», «la escena 3 más lenta».
5. Pide la versión final. Claude estima el tiempo y el espacio, y espera tu confirmación.
6. Mira y escucha el resultado completo antes de publicarlo.

> [!TIP]
> Si tu carpeta se sincroniza con OneDrive, guarda los renders en otra: `setx TECH_SHORTS_OUTPUT "D:\tech-shorts"` y reinicia Claude Code.

Para un tema propio:

```text
/tech-shorts-3d-studio full "¿Por qué tu computador necesita RAM?" --duration 45 --style technical-explainer
```

También entiende lenguaje natural: «Crea un Short de 30 segundos sobre los SSD».

## Modos

| Modo | Resultado |
|---|---|
| `full` | Producción completa |
| `ideas` | Ideas de video puntuadas |
| `research` | Investigación con fuentes y verificación |
| `script` | Guion, ganchos y línea de tiempo |
| `storyboard` | Escenas, planos y recursos |
| `model` | Modelo 3D en `.blend` y `.glb`, con vista previa |
| `inspect` | Informe de un modelo `.blend`, `.glb`, `.gltf` u `.obj` |
| `animate` | Escenas animadas de Blender |
| `preview` | Borrador o previsualización |
| `render` | Render final, con tu autorización |
| `edit` | Montaje con audio y subtítulos |
| `qa` | Informe de calidad |
| `publish-pack` | Textos y portadas para publicar |
| `resume` | Continúa un proyecto pendiente |
| `doctor` | Diagnóstico del equipo |

## Uso desde la terminal

Todas las herramientas funcionan sin Claude y aceptan `--help`.

```powershell
$S = "$HOME\.claude\skills\tech-shorts-3d-studio\scripts"

# Crear un modelo 3D
py "$S\blender_run.py" generators
py "$S\blender_run.py" model gpu --set fans=2

# Producir el ejemplo incluido, en borrador
py "$S\project_manager.py" create --from ram-explainer
py "$S\editorial\fact_check.py" por-que-necesitas-ram
py "$S\editorial\build_script.py" por-que-necesitas-ram
py "$S\editorial\build_storyboard.py" por-que-necesitas-ram
py "$S\produce.py" por-que-necesitas-ram
```

| Perfil | Tamaño | Uso |
|---|---|---|
| `draft` | 360×640 | Revisar ritmo y contenido |
| `preview` | 540×960 | Revisar luz, materiales y encuadre |
| `final` | 1080×1920 | Entrega; requiere autorización |
| `cinematic` | 1080×1920 con Cycles | Máxima calidad; requiere autorización |

## Personalización

- **Estilo visual:** copia un archivo de `config/styles/` y cambia colores, luz y cámara.
- **Voz:** elige la de tu canal con `--select`, o graba un archivo por frase en `audio/voice_src/` (`b01.wav`, `b02.wav`…). Detalles en [voice/README.md](voice/README.md).
- **Música:** pon tus archivos en `audios/musica de fondo/` dentro de tu carpeta de trabajo y usa `--music library`. Con `--music original` se usa una base compuesta por la skill.
- **Valores generales:** duración, volúmenes, subtítulos y límites están en [config/defaults.json](config/defaults.json).
- **Aprendizajes:** [references/lessons.md](references/lessons.md) reúne las correcciones de videos anteriores. Claude lo lee antes de cada producción; añade ahí las tuyas.

## Estructura

```text
SKILL.md       instrucciones para Claude
references/    guías por tarea
scripts/       herramientas de producción
voice/         identidades vocales y dirección de la narración
config/        valores, estilos y perfiles de render
schemas/       formatos de los archivos JSON
templates/     puntos de partida
examples/      tres producciones con fuentes
tests/         pruebas y evaluaciones
```

Los videos se guardan en `output/<proyecto>/` y los modelos reutilizables en `library/`, ambos en tu carpeta de trabajo y nunca dentro de la skill.

## Pruebas

```powershell
cd "$HOME\.claude\skills\tech-shorts-3d-studio"
py tests/run_tests.py          # todo
py tests/run_tests.py --fast   # sin Blender
```

Si falta Blender o FFmpeg, las pruebas que los necesitan se omiten e indican el motivo. Más en [tests/README.md](tests/README.md).

## Seguridad

- No instala programas ni publica contenido.
- Pide autorización antes de los renders finales, las descargas y los servicios de pago.
- Trabaja sobre copias y guarda versiones en lugar de sobrescribir.
- Inspecciona los modelos ajenos con sus scripts desactivados. Blender no queda aislado: no abras archivos de origen dudoso.

## Límites

- Los modelos son estilizados, no réplicas de productos reales.
- Los flujos de datos, energía y aire son ilustrativos; no hay simulación física.
- El control de calidad mide el audio, pero no lo escucha, y revisa el movimiento por fotogramas.
- Las zonas seguras son márgenes propios, no cifras oficiales de las plataformas.
- Eres responsable de los derechos de la música y los modelos que añadas.

## Licencia

Publicado bajo la [licencia MIT](LICENSE): puedes usarlo, modificarlo y distribuirlo, también con fines comerciales, si conservas el aviso de copyright. Se ofrece sin garantía.

Blender, FFmpeg y los modelos de voz no forman parte del repositorio y tienen sus propias licencias.

---

Historial de versiones en [CHANGELOG.md](CHANGELOG.md).
