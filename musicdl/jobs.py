"""Gestor de tareas: cola, concurrencia, progreso, cancelación, reintentos y recuperación."""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from . import pipeline
from .models import Candidate, Phase, SourceTrack, TrackOptions
from .pipeline import Services, TaskContext, TrackResult


@dataclass
class TaskState:
    id: int
    src: SourceTrack
    options: TrackOptions
    kind: str = "download"                 # download | reprocess
    phase: Phase = Phase.QUEUED
    message: str = ""
    progress: Optional[float] = None
    downloaded: int = 0
    total: Optional[int] = None
    speed: Optional[float] = None
    eta: Optional[float] = None
    meta_status: str = ""
    cover_status: str = ""
    lyrics_status: str = ""
    confidence: int = 0
    quality: str = ""
    file: str = ""
    history_id: Optional[int] = None
    alternatives: list = field(default_factory=list)
    forced: Optional[Candidate] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    batch: int = 0
    t_start: float = 0.0
    t_end: float = 0.0

    @property
    def title(self) -> str:
        return self.src.yt_track or self.src.video_title or self.src.video_id


class _Run(QRunnable):
    def __init__(self, mgr: "JobManager", st: TaskState):
        super().__init__()
        self.mgr, self.st = mgr, st
        self.setAutoDelete(True)

    def run(self):
        st = self.st
        st.t_start, st.t_end = time.time(), 0.0
        if st.cancel_event.is_set():
            self.mgr._finish(st, TrackResult(Phase.CANCELLED, "Cancelado"))
            return
        last = [0.0]

        def report(phase: Phase, message: str = "", **kw):
            now = time.monotonic()
            if phase == Phase.DOWNLOADING and "downloaded" in kw and now - last[0] < 0.2:
                return
            last[0] = now
            st.phase = phase
            if message:
                st.message = message
            for k in ("downloaded", "total", "speed", "eta", "meta_status", "cover_status", "lyrics_status",
                      "confidence", "quality", "file"):
                if k in kw and kw[k] is not None:
                    setattr(st, k, kw[k])
            if "progress" in kw:
                st.progress = kw["progress"]
            self.mgr.changed.emit(st.id)
            if phase != Phase.DOWNLOADING or "downloaded" not in kw:
                self.mgr.svc.db.update_task(st.id, phase.value, message if phase == Phase.ERROR else "")

        ctx = TaskContext(st.src, st.options, cancelled=st.cancel_event.is_set, report=report)
        if st.kind == "reprocess":
            hist = self.mgr.svc.db.get_history(st.history_id) if st.history_id else None
            res = pipeline.reprocess(self.mgr.svc, ctx, hist, st.forced) if hist else \
                TrackResult(Phase.ERROR, "Elemento de historial no encontrado")
        else:
            res = pipeline.process_track(self.mgr.svc, ctx)
        self.mgr._finish(st, res)


class JobManager(QObject):
    changed = Signal(int)          # id de tarea modificada
    added = Signal(int)
    removed = Signal(int)
    history_changed = Signal()

    def __init__(self, svc: Services):
        super().__init__()
        self.svc = svc
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(svc.cfg.concurrent_downloads)
        self.tasks: dict[int, TaskState] = {}
        self._batch = 0
        self._recover()

    # ------------------------------------------------------------ ajustes
    def apply_settings(self):
        self.pool.setMaxThreadCount(self.svc.cfg.concurrent_downloads)

    # ------------------------------------------------------------ recuperación
    def _recover(self):
        db = self.svc.db
        db.mark_interrupted()
        db.purge_finished_tasks()
        for row in db.unfinished_tasks():
            try:
                src = SourceTrack.from_json(row["source_json"])
                opts = TrackOptions.from_json(row["options_json"])
            except Exception:
                db.delete_task(row["id"])
                continue
            phase = Phase(row["phase"]) if row["phase"] in Phase._value2member_map_ else Phase.INTERRUPTED
            st = TaskState(row["id"], src, opts, phase=phase,
                           message=row.get("error") or "Interrumpida por un cierre inesperado: pulsa Reintentar (se reanuda)")
            self.tasks[st.id] = st

    # ------------------------------------------------------------ API
    def enqueue(self, entries: list[SourceTrack], options: Optional[TrackOptions] = None) -> list[int]:
        self._batch += 1
        ids = []
        for e in entries:
            opts = options or TrackOptions()
            tid = self.svc.db.add_task(e.video_id, e.url, e.video_title, opts.to_dict(), e.to_dict())
            st = TaskState(tid, e, opts, batch=self._batch)
            self.tasks[tid] = st
            ids.append(tid)
            self.added.emit(tid)
            self.pool.start(_Run(self, st))
        return ids

    def reprocess(self, history_id: int, forced: Optional[Candidate] = None) -> Optional[int]:
        h = self.svc.db.get_history(history_id)
        if not h:
            return None
        src = SourceTrack.from_json(h["source_json"]) if h.get("source_json") else SourceTrack(video_id=h["video_id"])
        tid = self.svc.db.add_task(src.video_id, src.url, h["title"] or "", {}, src.to_dict())
        st = TaskState(tid, src, TrackOptions(force=True), kind="reprocess", history_id=history_id, forced=forced)
        st.message = "Reprocesando sin descargar de nuevo"
        self.tasks[tid] = st
        self.added.emit(tid)
        self.pool.start(_Run(self, st))
        return tid

    def cancel(self, tid: int):
        st = self.tasks.get(tid)
        if st and not st.phase.finished:
            st.cancel_event.set()

    def cancel_all(self):
        for t in list(self.tasks):
            self.cancel(t)

    def retry(self, tid: int, allow_alternative: bool = False):
        st = self.tasks.get(tid)
        if not st or not st.phase.finished or st.phase == Phase.DONE:
            return
        st.cancel_event = threading.Event()
        st.phase, st.message, st.progress = Phase.QUEUED, "", None
        st.options.force = st.options.force or False
        if allow_alternative:
            st.options.allow_alternative = True
        st.alternatives = []
        self.svc.db.update_task(st.id, "queued")
        self.changed.emit(tid)
        self.pool.start(_Run(self, st))

    def remove_finished(self):
        for tid, st in list(self.tasks.items()):
            if st.phase.finished:
                self.svc.db.delete_task(tid)
                del self.tasks[tid]
                self.removed.emit(tid)

    def remove(self, tid: int):
        st = self.tasks.get(tid)
        if st and st.phase.finished:
            self.svc.db.delete_task(tid)
            del self.tasks[tid]
            self.removed.emit(tid)

    def overall(self) -> tuple[int, int, float]:
        """(finalizadas, total, progreso 0-1) sobre las tareas del último lote activo."""
        ts = [t for t in self.tasks.values() if t.batch == self._batch] or list(self.tasks.values())
        if not ts:
            return 0, 0, 0.0
        done = sum(1 for t in ts if t.phase.finished)
        prog = sum(1.0 if t.phase.finished else min(0.95, (t.progress or 0) * 0.8) for t in ts) / len(ts)
        return done, len(ts), prog

    def eta_total(self) -> Optional[float]:
        """Segundos estimados hasta terminar todo lo pendiente (None si no hay nada en curso)."""
        ts = list(self.tasks.values())
        pend = [t for t in ts if not t.phase.finished]
        if not pend:
            return None
        durs = [t.t_end - t.t_start for t in ts if t.phase == Phase.DONE and t.t_end and t.t_start]
        avg = sum(durs) / len(durs) if durs else 30.0
        workers = max(1, self.svc.cfg.concurrent_downloads)
        running = [t for t in pend if t.phase not in (Phase.QUEUED,)]
        queued = [t for t in pend if t.phase == Phase.QUEUED]
        rem = 0.0
        for t in running:
            if t.phase == Phase.DOWNLOADING and t.eta is not None:
                rem += t.eta + 8
            else:
                rem += max(3.0, avg * 0.3)
        rem += len(queued) * avg
        return rem / min(workers, max(1, len(pend)))

    def active_count(self) -> int:
        return sum(1 for t in self.tasks.values() if not t.phase.finished)

    # ------------------------------------------------------------ interno
    def _finish(self, st: TaskState, res: TrackResult):
        st.t_end = time.time()
        st.phase = res.phase
        st.message = res.message or st.message
        st.history_id = res.history_id or st.history_id
        st.file = res.file_path or st.file
        st.alternatives = res.alternatives
        if res.phase in (Phase.DONE, Phase.REVIEW, Phase.SKIPPED):
            st.progress = 1.0
        self.svc.db.update_task(st.id, res.phase.value, res.message if res.phase == Phase.ERROR else "")
        self.changed.emit(st.id)
        self.history_changed.emit()
