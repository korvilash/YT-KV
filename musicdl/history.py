"""Persistencia SQLite: historial de descargas y tareas en curso (recuperación tras interrupciones)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

from .paths import data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT, title TEXT, artist TEXT, album TEXT, year INTEGER,
  cover_path TEXT, file_path TEXT, fmt TEXT, quality TEXT, processed_at REAL,
  meta_status TEXT, cover_status TEXT, lyrics_status TEXT, confidence INTEGER, source_url TEXT,
  source_json TEXT, meta_json TEXT, candidates_json TEXT, lyrics_candidates_json TEXT, audio_json TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS ix_hist_video ON history(video_id);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, video_id TEXT, url TEXT, title TEXT, phase TEXT, error TEXT,
  options_json TEXT, source_json TEXT, created_at REAL, updated_at REAL);
"""


class Database:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else data_dir() / "musicdl.db"
        self._lock = threading.RLock()
        self._con = sqlite3.connect(self.path, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        with self._lock:
            self._con.executescript(SCHEMA)
            self._con.commit()

    def close(self):
        with self._lock:
            self._con.close()

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._con.execute(sql, args)
            self._con.commit()
            return cur

    def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._con.execute(sql, args).fetchall()]

    # ------------------------------------------------------------ historial
    def add_history(self, **f: Any) -> int:
        f.setdefault("processed_at", time.time())
        cols = ", ".join(f)
        q = ", ".join("?" for _ in f)
        return self._exec(f"INSERT INTO history({cols}) VALUES({q})", tuple(f.values())).lastrowid

    def update_history(self, hid: int, **f: Any) -> None:
        if not f:
            return
        sets = ", ".join(f"{k}=?" for k in f)
        self._exec(f"UPDATE history SET {sets} WHERE id=?", (*f.values(), hid))

    def get_history(self, hid: int) -> Optional[dict]:
        r = self._all("SELECT * FROM history WHERE id=?", (hid,))
        return r[0] if r else None

    def list_history(self, search: str = "", limit: int = 2000) -> list[dict]:
        if search:
            s = f"%{search}%"
            return self._all("SELECT * FROM history WHERE title LIKE ? OR artist LIKE ? OR album LIKE ? "
                             "ORDER BY processed_at DESC LIMIT ?", (s, s, s, limit))
        return self._all("SELECT * FROM history ORDER BY processed_at DESC LIMIT ?", (limit,))

    def find_by_video(self, video_id: str) -> Optional[dict]:
        r = self._all("SELECT * FROM history WHERE video_id=? ORDER BY processed_at DESC LIMIT 1", (video_id,))
        return r[0] if r else None

    def delete_history(self, hid: int) -> None:
        self._exec("DELETE FROM history WHERE id=?", (hid,))

    def clear_history(self) -> None:
        self._exec("DELETE FROM history")

    # ------------------------------------------------------------ tareas
    def add_task(self, video_id: str, url: str, title: str, options: dict, source: dict) -> int:
        now = time.time()
        return self._exec("INSERT INTO tasks(video_id,url,title,phase,options_json,source_json,created_at,updated_at)"
                          " VALUES(?,?,?,?,?,?,?,?)",
                          (video_id, url, title, "queued", json.dumps(options), json.dumps(source), now, now)).lastrowid

    def update_task(self, tid: int, phase: str, error: str = "") -> None:
        self._exec("UPDATE tasks SET phase=?, error=?, updated_at=? WHERE id=?", (phase, error, time.time(), tid))

    def delete_task(self, tid: int) -> None:
        self._exec("DELETE FROM tasks WHERE id=?", (tid,))

    def unfinished_tasks(self) -> list[dict]:
        return self._all("SELECT * FROM tasks WHERE phase NOT IN ('done','skipped','review','cancelled') "
                         "ORDER BY id")

    def mark_interrupted(self) -> int:
        """Al arrancar: lo que quedó a medias pasa a 'interrupted' (recuperable con Reintentar)."""
        return self._exec("UPDATE tasks SET phase='interrupted' WHERE phase NOT IN "
                          "('done','skipped','review','cancelled','error','interrupted')").rowcount

    def purge_finished_tasks(self) -> None:
        self._exec("DELETE FROM tasks WHERE phase IN ('done','skipped','review','cancelled')")
