"""CLI sin interfaz: `python -m musicdl.cli <url> [--out DIR]` (pruebas y automatización)."""
from __future__ import annotations

import argparse
import os
import sys

from .config import load_settings
from .history import Database
from .logging_setup import setup_logging
from .models import SourceTrack, TrackOptions
from .pipeline import Services, TaskContext, process_track
from .ytdlp_service import analyze


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Music Downloader (modo consola)")
    ap.add_argument("url")
    ap.add_argument("--out", help="carpeta de destino")
    ap.add_argument("--select", help="índices (1-based) separados por comas")
    ap.add_argument("--allow-alt", action="store_true", help="permitir formato alternativo si no hay OPUS")
    ap.add_argument("--report", help="escribe la salida en este archivo (útil con el ejecutable sin consola)")
    a = ap.parse_args(argv)
    if a.report:
        sys.stdout = open(a.report, "w", encoding="utf-8", buffering=1)
    elif sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    setup_logging()
    cfg = load_settings()
    if a.out:
        cfg.output_dir = a.out
    svc = Services(cfg, Database())
    res = analyze(a.url)
    print(f"[{res.kind}] {res.title} — {len(res.entries)} pista(s)")
    entries = [SourceTrack.from_dict(e) for e in res.entries]
    if a.select:
        idx = {int(i) for i in a.select.split(",")}
        entries = [e for i, e in enumerate(entries, 1) if i in idx]
    rc = 0
    for e in entries:
        def rep(phase, msg="", **kw):
            extra = {k: v for k, v in kw.items() if k in ("meta_status", "cover_status", "lyrics_status", "quality")}
            if phase.value != "downloading":
                print(f"  {e.video_title[:40]:40} {phase.label}: {msg} {extra if extra else ''}")
        r = process_track(svc, TaskContext(e, TrackOptions(allow_alternative=a.allow_alt), report=rep))
        print(f"=> {r.phase.label}: {r.file_path or r.message}")
        rc |= r.phase.value == "error"
    return rc


if __name__ == "__main__":
    sys.exit(main())
