"""Internacionalización mínima: el texto fuente está en español.

Para añadir un idioma basta con crear ``locales/<codigo>.json`` con un
diccionario ``{"texto en español": "traducción"}``.
"""
from __future__ import annotations

import json
from pathlib import Path

from .paths import resource_dir

_lang = "es"
_table: dict[str, str] = {}


def available_languages() -> list[str]:
    d = resource_dir() / "locales"
    langs = ["es"]
    if d.exists():
        langs += sorted(p.stem for p in d.glob("*.json") if p.stem != "es")
    return langs


def set_language(lang: str) -> None:
    global _lang, _table
    _lang = lang
    _table = {}
    if lang == "es":
        return
    f: Path = resource_dir() / "locales" / f"{lang}.json"
    if f.exists():
        _table = json.loads(f.read_text(encoding="utf-8"))


def tr(text: str, **kw) -> str:
    out = _table.get(text, text)
    return out.format(**kw) if kw else out
