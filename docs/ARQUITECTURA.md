# Arquitectura

```
musicdl/
├── app.py / __main__.py     arranque Qt, tema, servicios, --selftest
├── cli.py                   modo consola (pruebas / automatización)
├── config.py                ajustes persistentes (JSON en %APPDATA%)
├── i18n.py + locales/       textos fuente en español; <idioma>.json = {"español": "traducción"}
├── paths.py, tools.py       rutas, localización de ffmpeg/ffprobe/deno (sin shell)
├── urlcheck.py              validación estricta de URL (solo YouTube/YT Music)
├── ytdlp_loader.py          carga yt-dlp desde disco + actualización autónoma (PyPI, SHA-256)
├── ytdlp_service.py         análisis (vídeo/álbum/playlist), formatos, descarga con progreso, remux a .opus
├── probe.py                 FFprobe + huella MD5 de paquetes de audio
├── textutil.py              normalización, similitud, detección de versiones, nombres de Windows
├── musicbrainz.py           cliente MB (1 req/s, reintentos)
├── identify.py              puntuación de confianza y selección de candidatos
├── coverart.py              Cover Art Archive → alternativa YT Music; validación de imagen
├── discogs.py               opcional (token del usuario): solo corrobora y aporta géneros
├── lrclib.py                búsqueda, validación LRC, puntuación y desempate de letras
├── tagger.py                Vorbis comments/METADATA_BLOCK_PICTURE (Opus), MP4 (alternativa)
├── organizer.py             plantillas seguras, rutas Windows, política de conflictos
├── history.py               SQLite: historial + tareas (recuperación)
├── pipeline.py              orquestación por pista (descarga → identificar → carátula → letras → etiquetar)
├── jobs.py                  gestor de tareas Qt (QThreadPool, señales, cancelar/reintentar/recuperar)
└── ui/                      tema QSS, widgets, diálogos y páginas (Descargas, Cola, Historial, Configuración)
```

La capa de lógica (todo salvo `jobs.py` y `ui/`) **no depende de Qt** y se prueba sin interfaz.

## Flujo de una pista (`pipeline.process_track`)

1. **Analizando** – `fetch_track` (formatos + metadatos de YouTube Music). Duplicado por `video_id` ⇒ omitida.
2. **Formato** – mejor OPUS no-DRC. Sin OPUS ⇒ error con alternativas, salvo autorización (ajuste o botón).
3. **Descargando** – flujo exacto elegido, en `%APPDATA%\MusicDownloader\work\<id>` (reanudable). Remux `-c copy` a `.opus`.
4. **Identificando** – `identify.identify` → `Identification` (confianza + candidatos).
5. **Carátula** – solo si hay metadatos aceptados; CAA y, si no, YT Music (álbum coincidente, cuadrada ≥ 500 px).
6. **Letras** – solo con metadatos aceptados; `lrclib.find_lyrics` → `LyricsDecision`.
7. **Etiquetas** – sobre una **copia temporal**; se compara la huella MD5 de los paquetes de audio antes/después y se
   aborta si cambia; luego `os.replace` al destino. `cover.jpg` y `.lrc` se escriben de forma atómica.
8. **Historial** – una fila por pista con estados (`ok/partial/review/none`, carátula, letras) y candidatos si procede.

Identificación no fiable **pero con datos de YouTube Music** (pista autogenerada: título, artista, álbum, año) ⇒ se usan esos datos
(estado `ytm`, «Metadatos (YT Music)»), sin inventar número de pista ni identificadores, y la portada de YouTube Music si el
álbum coincide (se recorta el fotograma 16:9 solo si las barras laterales son de color uniforme). Los candidatos de MusicBrainz
se conservan para revisarlos.

Identificación dudosa **y sin datos de YouTube Music** ⇒ el audio queda **sin etiquetas** en `_Por revisar/` y el historial guarda los candidatos;
al elegir uno (`reprocess`) se etiqueta, se busca carátula/letra y se **mueve** a su sitio sin volver a descargar.

## Sistema de confianza – identificación (`identify.py`)

Para cada grabación candidata de MusicBrainz se puntúa: título 35 %, artista 30 %, duración 20 % (desconocida = 0,4),
álbum 15 % (si YouTube lo declara). Se compara el conjunto de **etiquetas de versión duras** (`live`, `remix`, `acoustic`,
`instrumental`, `radio edit`, `extended`, `demo`, `karaoke`, `cover`, `sped up`, `slowed`, `a cappella`) entre lo declarado
y la grabación (título, desambiguación y tipo secundario del lanzamiento); si difieren la puntuación se multiplica por
0,45. Única tolerancia: YouTube no declara versión y la duración coincide con una *radio edit*/*extended* (máximo MEDIA).

| Nivel | Condiciones |
|---|---|
| **Alta** | Metadatos musicales de YouTube Music **y** título ≥ 90 %, artista ≥ 85 %, duración ≤ 3 s, álbum coincidente, versión idéntica, sin ambigüedad |
| **Media** | Título ≥ 80 %, artista ≥ 70 %, duración no incompatible, sin ambigüedad. Álbum solo si MusicBrainz lo verifica (o si la grabación pertenece a **un único** álbum de estudio oficial) |
| **Baja** | Discrepancias, duración incompatible, versión distinta o varias grabaciones con puntuación similar ⇒ **no se completa nada** |

Ajustable en Configuración (mínimo *Media* o *Alta*). Siempre se ofrece el candidato manual «YouTube Music sin verificar».

## Sistema de confianza – letras (`lrclib.py`)

Puntuación: título 35 %, artista 30 %, duración 30 %, álbum 5 %; versión distinta ×0,4; LRC cuya última marca excede la
duración del audio (+4 s) se descarta. **Alta**: título ≥ 92 %, artista ≥ 90 %, duración ≤ 3 s. **Media**: ≥ 85 %, ≥ 80 %, ≤ 5 s.
Por defecto solo se acepta *Alta*. Letras con el mismo texto (solape de bigramas ≥ 75 %) son duplicados y se elige la de
duración más cercana (sincronizada primero). Letras *distintas* (transcripciones diferentes) con puntuación similar ⇒ se elige la que mejor coincide con las demás (la más «central»; a igualdad, duración más cercana). Solo se aplica entre candidatos que ya superan la confianza mínima y son de la misma versión; el usuario puede cambiarla en Historial ▸ Revisar letra.

## Seguridad y estabilidad

- Solo URL `http(s)` de YouTube/YouTube Music; nunca se pasa texto del usuario a una shell (`subprocess` con lista, `shell=False`).
- Plantillas de nombre con parser propio (nada de `str.format`), valores sin separadores de ruta, límite de 245 caracteres.
- Sin credenciales, sin cookies; el token de Discogs es opcional y local. User-Agent genérico (`MusicDownloader/x.y`).
- Escrituras atómicas (temporal + `os.replace`), verificación de huella de audio, registros rotativos en `%APPDATA%\MusicDownloader\logs`.
