"""Widgets reutilizables: carátula asíncrona, tarjetas, utilidades de formato."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import QObject, QPropertyAnimation, QRect, QRunnable, QSize, Qt, QThreadPool, Signal, QEasingCurve
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QLabel, QStackedWidget, QWidget

from .. import http
from . import theme


# ------------------------------------------------------------------ formato
def fmt_size(n) -> str:
    if not n:
        return "—"
    n = float(n)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return "—"


def fmt_speed(s) -> str:
    return f"{fmt_size(s)}/s" if s else "—"


def fmt_dur(sec) -> str:
    if not sec:
        return "—"
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def open_location(path: str) -> None:
    """Abre el Explorador de Windows con el archivo seleccionado."""
    p = Path(path)
    if p.exists():
        subprocess.Popen(["explorer", "/select,", str(p)])
    elif p.parent.exists():
        os.startfile(str(p.parent))  # type: ignore[attr-defined]


# ------------------------------------------------------------------ imágenes
class _Signals(QObject):
    done = Signal(str, QImage)


class _Fetch(QRunnable):
    def __init__(self, url: str, sig: _Signals):
        super().__init__()
        self.url, self.sig = url, sig

    def run(self):
        img = QImage()
        try:
            if os.path.exists(self.url):
                img.load(self.url)
            else:
                r = http.get(self.url, timeout=20)
                if r.ok:
                    img.loadFromData(r.content)
        except Exception:
            pass
        self.sig.done.emit(self.url, img)


class ImageLoader(QObject):
    """Caché de imágenes con carga en segundo plano (URL o ruta local)."""
    _inst = None

    def __init__(self):
        super().__init__()
        self.cache: dict[str, QImage] = {}
        self.waiting: dict[str, list] = {}
        self.sig = _Signals()
        self.sig.done.connect(self._on_done)
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(4)

    @classmethod
    def get(cls) -> "ImageLoader":
        if cls._inst is None:
            cls._inst = ImageLoader()
        return cls._inst

    def load(self, key: str, cb):
        if key in self.cache:
            cb(self.cache[key])
            return
        first = key not in self.waiting
        self.waiting.setdefault(key, []).append(cb)
        if first:
            self.pool.start(_Fetch(key, self.sig))

    def invalidate(self, key: str):
        self.cache.pop(key, None)

    def _on_done(self, key: str, img: QImage):
        if not img.isNull():
            self.cache[key] = img
        for cb in self.waiting.pop(key, []):
            try:
                cb(img)
            except RuntimeError:
                pass  # widget destruido


class CoverLabel(QLabel):
    """Carátula cuadrada con esquinas redondeadas y marcador de posición."""

    def __init__(self, size: int = 160, radius: int = 12, parent=None):
        super().__init__(parent)
        self._size, self._radius = size, radius
        self._key = ""
        self.setFixedSize(size, size)
        self.clear_cover()

    def clear_cover(self):
        self._key = ""
        self._set_pixmap(None)

    def set_source(self, key: str):
        if not key:
            self.clear_cover()
            return
        self._key = key
        ImageLoader.get().load(key, lambda img, k=key: self._apply(k, img))

    def set_bytes(self, data: bytes, key: str):
        """Muestra una imagen ya descargada (JPEG/PNG en memoria)."""
        img = QImage()
        if data and img.loadFromData(data):
            self._key = key
            self._set_pixmap(QPixmap.fromImage(img))

    def _apply(self, key: str, img: QImage):
        if key != self._key:
            return
        self._set_pixmap(None if img.isNull() else QPixmap.fromImage(img))

    def _set_pixmap(self, pm):
        s = self._size
        dpr = self.devicePixelRatioF()
        out = QPixmap(int(s * dpr), int(s * dpr))
        out.setDevicePixelRatio(dpr)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(0, 0, s, s, self._radius, self._radius)
        p.setClipPath(path)
        if pm is None:
            p.fillRect(0, 0, s, s, QColor(theme.SURFACE2))
            isz = int(s * 0.38)
            theme.icon("music", theme.MUTED, isz).paint(p, QRect((s - isz) // 2, (s - isz) // 2, isz, isz))
        else:
            side = min(pm.width(), pm.height())
            crop = pm.copy((pm.width() - side) // 2, (pm.height() - side) // 2, side, side)
            p.drawPixmap(0, 0, s, s, crop.scaled(int(s * dpr), int(s * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        p.end()
        self.setPixmap(out)


def card(parent=None) -> QFrame:
    f = QFrame(parent)
    f.setObjectName("card")
    return f


def muted(text: str = "") -> QLabel:
    l = QLabel(text)
    l.setProperty("muted", True)
    return l


class FadeStack(QStackedWidget):
    """QStackedWidget con transición de fundido discreta."""

    def set_index(self, i: int):
        if i == self.currentIndex():
            return
        self.setCurrentIndex(i)
        w = self.currentWidget()
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", w)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: w.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeleteWhenStopped)
