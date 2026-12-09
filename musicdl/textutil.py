"""Normalización de texto, similitud y detección de versiones.

Es la base de las comparaciones de título/artista de MusicBrainz y LRCLIB.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Etiquetas de versión que cambian la grabación (o su letra) => no intercambiables.
HARD_FLAGS = {
    "live": r"\blive\b|\ben vivo\b|\bin concert\b|\bunplugged\b|\bdirecto\b",
    "remix": r"\bremix(?:ed)?\b|\brework\b|\bbootleg\b|\bflip\b|\bmashup\b",
    "acoustic": r"\bacoustic\b|\bac[uú]stic[oa]\b|\bstripped\b",
    "instrumental": r"\binstrumental\b",
    "radio edit": r"\bradio (?:edit|version|mix)\b|\bsingle (?:edit|version)\b|\bedit(?:ed)? version\b|\bshort version\b",
    "extended": r"\bextended\b|\bclub (?:mix|version)\b|\blong version\b|\bfull length\b",
    "demo": r"\bdemo\b",
    "karaoke": r"\bkaraoke\b",
    "cover": r"\bcover\b|\btribute\b",
    "sped up": r"\bsped[ -]?up\b|\bnightcore\b|\bspeed up\b",
    "slowed": r"\bslowed\b|\breverb\b",
    "a cappella": r"\ba[ -]?cappella\b",
    "version alt": r"\balternate (?:version|take)\b|\balt(?:\.|ernate)? (?:version|take)\b|\bsession\b",
}
# Etiquetas “suaves”: la grabación base es la misma.
SOFT_FLAGS = {
    "remaster": r"\bremaster(?:ed)?\b|\bremasteri[sz]ad[oa]\b",
    "explicit": r"\bexplicit\b",
    "clean": r"\bclean\b",
    "deluxe": r"\bdeluxe\b|\bexpanded\b|\banniversary\b|\bspecial edition\b|\bbonus\b",
    "mono": r"\bmono\b",
    "stereo": r"\bstereo\b",
}

_BRACKETS = re.compile(r"[\(\[\{]([^\)\]\}]*)[\)\]\}]")
_DASH_SUFFIX = re.compile(r"\s[-–—]\s(.+)$")
_FEAT = re.compile(r"\b(?:feat(?:uring)?|ft|con)\b\.?\s+", re.I)
_NOISE = re.compile(
    r"\b(?:official(?:\s+(?:music\s+)?(?:video|audio|lyric(?:s)?\s+video|visuali[sz]er))?|"
    r"lyrics?|lyric video|audio|video oficial|videoclip|hd|4k|hq|mv|m/v|visuali[sz]er|"
    r"topic|remastered(?:\s+\d{4})?|\d{4}\s+remaster(?:ed)?)\b",
    re.I,
)


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalize(s: str) -> str:
    s = strip_accents(s or "").lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def detect_flags(text: str) -> tuple[set[str], set[str]]:
    """Devuelve (flags duros, flags suaves) presentes en `text`."""
    t = strip_accents(text or "").lower()
    hard = {k for k, rx in HARD_FLAGS.items() if re.search(rx, t)}
    soft = {k for k, rx in SOFT_FLAGS.items() if re.search(rx, t)}
    return hard, soft


def split_title(title: str) -> tuple[str, str]:
    """Separa un título en (núcleo, decoraciones) quitando (…), […] y sufijos ' - …'.

    Los 'feat.' dentro de paréntesis se consideran decoración.
    """
    t = title or ""
    deco: list[str] = []

    def grab(m):
        deco.append(m.group(1))
        return " "

    core = _BRACKETS.sub(grab, t)
    m = _DASH_SUFFIX.search(core)
    if m:
        # Solo es decoración si parece una etiqueta de versión
        tail = m.group(1)
        h, s = detect_flags(tail)
        if h or s or _FEAT.search(tail):
            deco.append(tail)
            core = core[: m.start()]
    # feat. sin paréntesis
    m = _FEAT.search(core)
    if m:
        deco.append(core[m.start():])
        core = core[: m.start()]
    return re.sub(r"\s+", " ", core).strip(), " ".join(deco).strip()


def title_core(title: str) -> str:
    return normalize(split_title(title)[0])


def title_flags(title: str) -> tuple[set[str], set[str]]:
    """Flags de versión de un título completo (incluye decoraciones)."""
    return detect_flags(title)


def ratio(a: str, b: str) -> float:
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    seq = SequenceMatcher(None, a, b).ratio()
    ta, tb = set(a.split()), set(b.split())
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0.0
    # Subconjunto de tokens: penalización suave para evitar "love" == "love story"
    return max(seq, jac * 0.95)


def title_similarity(a: str, b: str) -> float:
    """Similitud entre dos títulos ignorando decoraciones de versión/feat."""
    ca, cb = split_title(a)[0], split_title(b)[0]
    return ratio(ca, cb)


_ART_SPLIT = re.compile(
    r"\s*(?:,|;|/|&|\bx\b|\band\b|\by\b|\bfeat(?:uring)?\.?|\bft\.?|\bwith\b|\bcon\b|\bvs\.?)\s*", re.I
)


def split_artists(s: str) -> list[str]:
    parts = [p.strip() for p in _ART_SPLIT.split(s or "") if p and p.strip()]
    return parts or ([s.strip()] if s and s.strip() else [])


def artist_similarity(claim: list[str] | str, cand: list[str] | str) -> float:
    """Similitud de artistas. Prioriza el artista principal (primero de la lista)."""
    ca = claim if isinstance(claim, list) else split_artists(claim)
    cb = cand if isinstance(cand, list) else split_artists(cand)
    ca = [c for c in ca if c]
    cb = [c for c in cb if c]
    if not ca or not cb:
        return 0.0
    full_a, full_b = normalize(" ".join(ca)), normalize(" ".join(cb))
    if full_a == full_b:
        return 1.0
    prim = max(ratio(ca[0], x) for x in cb)          # principal declarado vs cualquiera del candidato
    prim_rev = max(ratio(cb[0], x) for x in ca)      # principal del candidato vs cualquiera declarado
    return min(prim, prim_rev) * 0.5 + max(prim, prim_rev) * 0.5 if min(prim, prim_rev) > 0.5 else min(prim, prim_rev)


def duration_score(a: float | None, b: float | None) -> float | None:
    """1.0 = idénticas; None si falta alguna duración."""
    if not a or not b:
        return None
    d = abs(a - b)
    if d <= 1.5:
        return 1.0
    if d <= 3:
        return 0.9
    if d <= 5:
        return 0.6
    if d <= 8:
        return 0.25
    return 0.0


def flags_conflict(hard_a: set[str], hard_b: set[str]) -> bool:
    return hard_a != hard_b


def guess_from_video_title(video_title: str, channel: str = "") -> tuple[str, str]:
    """Heurística débil 'Artista - Título' a partir del título de un vídeo.

    Devuelve (artista, título); cadenas vacías si no puede deducirse.
    """
    t = _NOISE.sub(" ", video_title or "")
    t = re.sub(r"\s+", " ", t).strip(" -–—|")
    parts = re.split(r"\s[-–—|]\s", t, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    ch = re.sub(r"\s*-\s*topic$|vevo$", "", channel or "", flags=re.I).strip()
    if ch and t:
        return ch, t
    return "", t


def clean_channel_artist(channel: str) -> str:
    return re.sub(r"\s*-\s*Topic$", "", channel or "", flags=re.I).strip()


_EDITION = re.compile(
    r"\s*[\(\[]?\s*(?:deluxe|expanded|remaster(?:ed)?|anniversary|special|bonus|collector'?s?|"
    r"super deluxe|platinum|standard|explicit|clean|edition|version|\d{4}|ep|single)[^\)\]]*[\)\]]?\s*$",
    re.I,
)


def album_core(album: str) -> str:
    a = album or ""
    for _ in range(3):
        n = _BRACKETS.sub(lambda m: " " if (detect_flags(m.group(1))[1] or _EDITION.search(m.group(1))) else m.group(0), a)
        if n == a:
            break
        a = n
    return normalize(a)


def album_similarity(a: str, b: str) -> float:
    """Similitud de álbumes ignorando ediciones, '(feat. …)' y '[From …]'."""
    if not a or not b:
        return 0.0
    return max(ratio(album_core(a), album_core(b)), ratio(split_title(a)[0], split_title(b)[0]))


_WIN_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def sanitize_component(s: str, max_len: int = 110) -> str:
    """Hace que `s` sea un nombre de archivo/carpeta válido en Windows."""
    s = unicodedata.normalize("NFC", s or "")
    s = re.sub(r"\s*:\s*", " - ", s)             # "A: B" -> "A - B"
    s = re.sub(r"\s*[/\\]\s*", "-", s)
    s = _WIN_BAD.sub("", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    if s.lower().split(".")[0] in _RESERVED:
        s = "_" + s
    if len(s) > max_len:
        s = s[:max_len].rstrip(". ")
    return s
