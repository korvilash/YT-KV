"""Gestor de cola: concurrencia, cancelación, reintento y recuperación tras cierre inesperado."""
import threading
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from musicdl import jobs as jobs_mod
from musicdl import pipeline
from musicdl.config import Settings
from musicdl.history import Database
from musicdl.models import Phase, SourceTrack
from musicdl.pipeline import Services, TrackResult


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])


def mk(tmp_path, n=1):
    svc = Services(Settings(output_dir=str(tmp_path / "m"), concurrent_downloads=n), Database(tmp_path / "j.db"))
    return svc, jobs_mod.JobManager(svc)


def wait(mgr, cond, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def tracks(n):
    return [SourceTrack(video_id=f"v{i}", url=f"https://www.youtube.com/watch?v=v{i}", video_title=f"T{i}") for i in range(n)]


def test_concurrency_limit_is_respected(qapp, tmp_path, monkeypatch):
    svc, mgr = mk(tmp_path, 2)
    live, peak, lock = [0], [0], threading.Lock()

    def fake(svc_, ctx):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.15)
        with lock:
            live[0] -= 1
        return TrackResult(Phase.DONE, "ok")
    monkeypatch.setattr(pipeline, "process_track", fake)
    mgr.enqueue(tracks(5))
    assert wait(mgr, lambda: all(t.phase == Phase.DONE for t in mgr.tasks.values()))
    assert peak[0] == 2
    done, total, prog = mgr.overall()
    assert (done, total) == (5, 5) and prog == 1.0


def test_cancel_running_and_queued(qapp, tmp_path, monkeypatch):
    svc, mgr = mk(tmp_path, 1)
    started = threading.Event()

    def fake(svc_, ctx):
        started.set()
        for _ in range(200):
            if ctx.cancelled():
                return TrackResult(Phase.CANCELLED, "x")
            time.sleep(0.01)
        return TrackResult(Phase.DONE, "ok")
    monkeypatch.setattr(pipeline, "process_track", fake)
    ids = mgr.enqueue(tracks(2))
    assert started.wait(3)
    mgr.cancel_all()
    assert wait(mgr, lambda: all(t.phase == Phase.CANCELLED for t in mgr.tasks.values()))
    assert len(ids) == 2


def test_retry_after_error(qapp, tmp_path, monkeypatch):
    svc, mgr = mk(tmp_path, 1)
    calls = [0]

    def fake(svc_, ctx):
        calls[0] += 1
        return TrackResult(Phase.ERROR, "fallo") if calls[0] == 1 else TrackResult(Phase.DONE, "ok")
    monkeypatch.setattr(pipeline, "process_track", fake)
    (tid,) = mgr.enqueue(tracks(1))
    assert wait(mgr, lambda: mgr.tasks[tid].phase == Phase.ERROR)
    mgr.retry(tid)
    assert wait(mgr, lambda: mgr.tasks[tid].phase == Phase.DONE) and calls[0] == 2


def test_unfinished_tasks_come_back_as_interrupted(qapp, tmp_path, monkeypatch):
    svc, mgr = mk(tmp_path, 1)
    block = threading.Event()
    monkeypatch.setattr(pipeline, "process_track", lambda s, c: (block.wait(5), TrackResult(Phase.DONE))[1])
    (tid,) = mgr.enqueue(tracks(1))
    wait(mgr, lambda: False, 0.3)
    # "cierre inesperado": se crea un gestor nuevo sobre la misma base de datos
    mgr2 = jobs_mod.JobManager(Services(svc.cfg, svc.db))
    assert mgr2.tasks[tid].phase == Phase.INTERRUPTED
    block.set()
    mgr.pool.waitForDone(3000)
