"""Ejecución de funciones bloqueantes en segundo plano con callbacks en el hilo de la interfaz."""
from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

log = logging.getLogger(__name__)


class _Sig(QObject):
    ok = Signal(object)
    err = Signal(str)


class _Job(QRunnable):
    def __init__(self, fn: Callable, sig: _Sig):
        super().__init__()
        self.fn, self.sig = fn, sig

    def run(self):
        try:
            self.sig.ok.emit(self.fn())
        except Exception as e:  # noqa: BLE001
            log.exception("Error en tarea en segundo plano")
            msg = str(e).replace("\x1b[0;31mERROR:\x1b[0m ", "").replace("ERROR: ", "")
            self.sig.err.emit(msg or e.__class__.__name__)


_keep: set = set()


def run_async(fn: Callable, on_ok: Callable, on_err: Callable[[str], None]) -> None:
    sig = _Sig()
    _keep.add(sig)

    def done(*a):
        _keep.discard(sig)

    sig.ok.connect(on_ok)
    sig.err.connect(on_err)
    sig.ok.connect(done)
    sig.err.connect(done)
    QThreadPool.globalInstance().start(_Job(fn, sig))
