# Music Downloader

Aplicación de escritorio **nativa para Windows 10/11** que descarga música de YouTube y YouTube Music con
[yt-dlp](https://github.com/yt-dlp/yt-dlp), la identifica con varias fuentes, la etiqueta con precisión y la
organiza en tu biblioteca. Sin navegador, sin servidor propio: todo funciona en local.

> **Principio del proyecto:** la precisión está por encima de la automatización. Si no hay seguridad de que un
> metadato, una carátula o una letra pertenecen exactamente a esa canción, versión, álbum y artista, **se deja vacío**
> (y se ofrecen los candidatos para que elijas tú).

## Características

| Área | Qué hace |
|---|---|
| **Audio** | Descarga el flujo **OPUS original** (itags 249/250/251, excluye las variantes `-drc`) y lo remuxea a `.opus` con `-c copy`: **sin recodificar**. Si no hay OPUS avisa y lista alternativas; nunca convierte sin permiso. Muestra códec, bitrate, frecuencia, canales y tamaño, distinguiendo la *calidad de la fuente* del *archivo final medido con FFprobe*. |
| **Identificación** | Contrasta metadatos de YouTube Music, **MusicBrainz** (título, artista, álbum, duración, ISRC, versión/lanzamiento) y, opcionalmente, **Discogs**. Puntuación de confianza **Alta / Media / Baja**. Con confianza baja no completa nada y muestra las coincidencias. Distingue original, remix, remaster, live, acoustic, instrumental, radio edit, extended, explícita/limpia y ediciones del álbum. |
| **Carátulas** | **Cover Art Archive** (portada frontal del lanzamiento identificado, máxima resolución) → carátula de álbum de YouTube Music como alternativa (solo si el álbum coincide y es cuadrada ≥ 500 px). Incrusta en el `.opus` y guarda `cover.jpg`. Nunca usa miniaturas de vídeo. |
| **Letras** | **LRCLIB** con puntuación por título, artista, duración, versión y álbum. Prioriza sincronizadas (LRC), valida los timestamps contra la duración real, rechaza otras versiones y, si hay varias letras distintas igual de buenas, pide selección manual. Guarda `.lrc` (timestamps originales intactos) e incrusta en `LYRICS`. |
| **Organización** | `Artista/Álbum (Año)/01 - Canción.opus`, plantillas editables, nombres válidos en Windows, discos múltiples (`2-05`), sin duplicados y **sin sobrescribir** salvo autorización explícita. |
| **Gestor de tareas** | Cola con concurrencia configurable, progreso por pista y global, velocidad, tamaño, ETA, cancelación, reintentos, **recuperación tras cierres inesperados** (reanuda la descarga parcial) y **reprocesado sin volver a descargar**. |
| **Historial** | Persistente (SQLite): canción, artista, álbum, carátula, fecha, formato, calidad, estado de metadatos/carátula/letras y ubicación (abrir en el Explorador). |
| **Archivos locales** | Suelta audio que ya tienes (.opus, .flac, .m4a, .mp3) y pega el enlace de YouTube Music del álbum, EP o canción: la app empareja cada archivo con su pista por el nombre (y la duración), y escribe metadatos, carátula y letra sin recodificar (comprueba la huella del audio antes de sustituir el original). |
| **Letras** | Para audio que ya tiene sus metadatos: suelta los archivos y la app busca la letra en LRCLIB (sincronizada si existe) y la incrusta sin tocar el resto de etiquetas ni el audio. No pisa letras existentes salvo que lo pidas. |
| **Interfaz** | PySide6, tema oscuro, barra lateral, redimensionable, todo en segundo plano. En español con arquitectura de idiomas (`musicdl/locales/*.json`). |

## Instalación (usuarios)

1. Descarga `MusicDownloader-Setup-<versión>.exe` (o la versión portable `.zip`) desde *Releases*.
2. Ejecuta el instalador (no requiere administrador). Incluye FFmpeg, FFprobe y Deno.
3. Abre **Music Downloader**, pega una URL y pulsa **Analizar**.

Ajustes, historial y registros se guardan en `%APPDATA%\MusicDownloader` y se conservan al desinstalar.

## Ejecutar desde el código (desarrolladores)

Requisitos: Windows 10/11, Python 3.11+, FFmpeg + FFprobe y [Deno](https://deno.com) en el `PATH`
(o en una carpeta `vendor\` / `bin\` junto al proyecto).

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m musicdl            # interfaz gráfica
.\.venv\Scripts\python -m musicdl.cli <url>  # modo consola (--out DIR, --select 1,3)
```

## Compilar el ejecutable y el instalador

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

El script copia `ffmpeg.exe`, `ffprobe.exe` y `deno.exe` a `vendor\`, genera el icono, ejecuta las pruebas, compila con
PyInstaller (`musicdl.spec`, modo *onedir*), **comprueba el ejecutable con `--selftest`**, crea
`dist\MusicDownloader-portable-<versión>.zip` y, si [Inno Setup 6](https://jrsoftware.org/isinfo.php) está instalado
(`winget install JRSoftware.InnoSetup`), `installer\Output\MusicDownloader-Setup-<versión>.exe`.

Notas: la compilación de FFmpeg «full» de gyan.dev pesa ~220 MB por ejecutable; para un instalador más pequeño coloca
en `vendor\` una compilación *essentials* o *shared*. FFmpeg es GPL/LGPL según la compilación: respeta su licencia si
redistribuyes los binarios.

## Pruebas

```powershell
.\.venv\Scripts\python -m pytest            # unitarias + integración (sin red, FFmpeg y Mutagen reales)
.\.venv\Scripts\python -m pytest --live     # además, contra YouTube, MusicBrainz y LRCLIB reales
```

Cubren, entre otras cosas: selección OPUS (sin `-drc`), **huella MD5 de los paquetes de audio idéntica** antes/después
de remuxar y de etiquetar (carátula + letras), identificación de versiones (live/remix/radio edit/…), ambigüedad de
candidatos, validación y desempate de letras, almacenamiento `.lrc`, plantillas y nombres de Windows, no
sobrescritura, historial persistente, recuperación de tareas interrumpidas, cola (concurrencia, cancelación, reintento).

## Documentación

- [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md) — módulos, flujo de una pista, sistema de confianza.
- [`docs/INVESTIGACION.md`](docs/INVESTIGACION.md) — capacidades y límites reales de yt-dlp, FFmpeg, Mutagen,
  MusicBrainz, Cover Art Archive, LRCLIB y compatibilidad de OPUS con etiquetas de letras.

## Aviso legal

Úsalo solo con contenido que tengas derecho a descargar. La aplicación **no elude DRM ni restricciones de acceso**
y no gestiona credenciales. Respeta las condiciones de YouTube y los derechos de autor de cada país. El audio de
YouTube ya es con pérdida: la aplicación nunca lo «mejora» ni genera FLAC artificiales.
