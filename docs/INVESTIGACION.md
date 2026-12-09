# Capacidades y límites reales de cada componente

Resultados comprobados durante el desarrollo (diciembre de 2026) y cubiertos por pruebas.

## yt-dlp
- YouTube ofrece audio **Opus** en WebM (itags `249` ≈ 50 kbps, `250` ≈ 70 kbps, `251` ≈ 130 kbps VBR, 48 kHz estéreo) y AAC
  (`139`, `140`). Existen variantes `-drc` (compresión de rango dinámico): **no son el original** y se excluyen.
- La calidad de la fuente es la que es: **Opus ya es con pérdida**. No se recodifica ni se «mejora».
- Desde 2025 YouTube exige resolver un reto JavaScript: hace falta un runtime (**Deno**) y el *solver* de
  [`yt-dlp-ejs`](https://pypi.org/project/yt-dlp-ejs/). La aplicación usa el paquete PyPI local, **sin descargar código
  remoto en tiempo de ejecución** (no usa `--remote-components`).
- `track/artist/album/release_year` solo existen cuando la descripción trae el bloque «Provided to YouTube by…» (subidas
  automáticas de YouTube Music). En canales *Topic* sin ese bloque se usa el nombre del canal como artista y «Released on».
  En vídeos normales **no** hay metadatos musicales fiables: por eso el título del vídeo nunca es fuente definitiva.
- Las listas de álbum de YouTube Music (`OLAK5uy…`) dan el nombre del álbum; se propaga a sus pistas.
- La actualización de yt-dlp (Configuración) descarga la *wheel* de PyPI, verifica su SHA-256 y la deja en
  `%APPDATA%\MusicDownloader\ytdlp_override`, que tiene prioridad; requiere reiniciar.

## FFmpeg / FFprobe
- WebM/Opus → Ogg/Opus con `-c:a copy`: **los paquetes de audio quedan idénticos** (MD5 de paquetes igual; test automático).
- FFprobe da códec, bitrate (si el flujo no lo declara se estima con tamaño/duración), frecuencia, canales y duración reales.

## Mutagen y OPUS
- Ogg Opus usa comentarios Vorbis (RFC 7845). Carátula: `METADATA_BLOCK_PICTURE` (bloque FLAC Picture en base64).
- Guardar etiquetas solo reescribe la cabecera de comentarios; verificado con la huella de paquetes tras etiquetar varias veces.

## Letras en OPUS (compatibilidad real)
- No existe un estándar para letras *sincronizadas* en comentarios Vorbis. La práctica extendida es un comentario
  `LYRICS` con el texto en formato LRC (lo leen foobar2000/ESLyric, MusicBee, Jellyfin, Poweramp, Symfonium…); otros
  reproductores solo leen un `.lrc` junto al archivo.
- Por eso se hacen **ambas cosas**: `LYRICS` (LRC si hay sincronizada, si no texto plano), `UNSYNCEDLYRICS` (texto plano) y
  `Canción.lrc` externo con los timestamps originales. Desactivable la incrustación en Configuración.

## MusicBrainz
- Límite de 1 petición/segundo (aplicado, con reintentos ante 429/503) y User-Agent identificable.
- Una grabación puede carecer de `length`: sin duración verificable **nunca** se alcanza confianza Alta.
- Los lanzamientos traen `status` (Official/Bootleg…) y tipos secundarios (`Live`, `Remix`, `Compilation`…), usados para no
  confundir directos y remixes. Puede haber grabaciones duplicadas de un mismo tema ⇒ se detecta la ambigüedad.
- Los géneros son votos de la comunidad (se toman los más votados, máx. 3).

## Cover Art Archive
- `GET /release/{mbid}` lista imágenes con indicador `front`; se descarga la original. Si el lanzamiento no tiene,
  se usa la del grupo de lanzamiento (misma obra, otra edición) y se anota en el historial.

## LRCLIB
- `GET /api/search` (título + artista [+ álbum]) y `GET /api/get` (firma exacta con duración). Cada resultado trae
  `duration`, `instrumental`, `plainLyrics` y `syncedLyrics`. Hay muchos duplicados con distinto álbum y desfases de ±1–3 s:
  de ahí la validación por duración y el desempate por cercanía.

## Discogs (opcional)
- Requiere token personal. Solo se acepta un resultado si artista y álbum coinciden ≥ 90 % (y el año ±1); aporta géneros.

## Límites conocidos
- La identificación de vídeos que no son música («Me at the zoo») termina correctamente en `_Por revisar/` sin etiquetas.
- Pistas muy recientes aún ausentes de MusicBrainz quedan como *Baja*; puedes aceptar «YouTube Music sin verificar» a mano.
- No se admite DRM, contenido privado ni de pago; no hay inicio de sesión ni cookies.
