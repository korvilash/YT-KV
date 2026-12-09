"""Tema oscuro moderno (QSS) e iconos de glifo (Segoe Fluent Icons / MDL2)."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

BG = "#0b0c0f"
SURFACE = "#14161b"
SURFACE2 = "#1c1f26"
BORDER = "#2b2f3a"
TEXT = "#e9ecf3"
MUTED = "#8c95a8"
OK = "#3ecf8e"
WARN = "#f5a524"
ERR = "#ef5350"
INFO = "#4da3ff"

GLYPH = {
    "download": "", "queue": "", "history": "", "settings": "",
    "folder": "", "refresh": "", "cancel": "", "delete": "", "search": "",
    "paste": "", "check": "", "lyrics": "", "open": "", "retry": "",
    "local": "", "edit": "", "info": "", "music": "",
}


def _icon_family() -> str:
    fams = set(QFontDatabase.families())
    for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if f in fams:
            return f
    return "Segoe UI Symbol"


def icon(name: str, color: str = TEXT, size: int = 20) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.TextAntialiasing)
    f = QFont(_icon_family())
    f.setPixelSize(int(size * 1.5))
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size * 2, size * 2), Qt.AlignCenter, GLYPH.get(name, "?"))
    p.end()
    return QIcon(pm)


def rgba(hexcolor: str, alpha: float) -> str:
    h = hexcolor.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def on_accent(accent: str) -> str:
    """Color de texto legible sobre el acento (oscuro si el acento es claro)."""
    h = accent.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return "#15120a" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "white"


def qss(accent: str) -> str:
    a20, a85, a30 = rgba(accent, 0.20), rgba(accent, 0.85), rgba(accent, 0.30)
    a12, onacc = rgba(accent, 0.12), on_accent(accent)
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog, QWidget#root {{ background: {BG}; }}
QWidget#sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
QLabel#brand {{ font-size: 17px; font-weight: 700; padding: 6px 4px; letter-spacing: 0.3px; }}
QFrame#brandline {{ background: {BORDER}; max-height: 1px; border: none; }}
QLabel#h1 {{ font-size: 24px; font-weight: 700; }}
QLabel#h2 {{ font-size: 16px; font-weight: 600; }}
QLabel#muted, QLabel[muted="true"] {{ color: {MUTED}; }}
QLabel#version {{ color: {MUTED}; font-size: 11px; }}
QPushButton#nav {{ text-align: left; padding: 11px 14px; border: none; border-radius: 10px; background: transparent;
  color: {MUTED}; font-size: 14px; }}
QPushButton#nav:hover {{ background: {SURFACE2}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {a12}; color: {accent}; font-weight: 600; border-left: 3px solid {accent};
  border-top-left-radius: 4px; border-bottom-left-radius: 4px; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
QPushButton {{ background: {SURFACE2}; border: 1px solid {BORDER}; border-radius: 9px; padding: 8px 16px; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: #566; border-color: {SURFACE2}; }}
QPushButton#primary {{ background: {accent}; border: none; color: {onacc}; font-weight: 700; padding: 10px 24px; border-radius: 10px; }}
QPushButton#primary:hover {{ background: {a85}; }}
QPushButton#primary:disabled {{ background: {SURFACE2}; color: #667; }}
QPushButton#danger:hover {{ border-color: {ERR}; color: {ERR}; }}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {SURFACE2}; border: 1px solid {BORDER};
  border-radius: 9px; padding: 8px 10px; selection-background-color: {accent}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
QLineEdit#url {{ font-size: 15px; padding: 12px 14px; border-radius: 12px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {SURFACE2}; border: 1px solid {BORDER}; selection-background-color: {a30}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {BORDER}; background: {SURFACE2}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: none; }}
QCheckBox::indicator:hover {{ border-color: {accent}; }}
QTableWidget, QTreeWidget, QListWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px;
  gridline-color: transparent; outline: 0; alternate-background-color: {SURFACE}; }}
QTableWidget::item, QTreeWidget::item, QListWidget::item {{ padding: 6px; border: none; }}
QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{ background: {a20}; color: {TEXT}; }}
QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER};
  padding: 8px 6px; font-weight: 600; }}
QProgressBar {{ background: {SURFACE2}; border: none; border-radius: 5px; height: 10px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 5px; }}
QProgressBar[state="ok"]::chunk {{ background: {OK}; }}
QProgressBar[state="err"]::chunk {{ background: {ERR}; }}
QProgressBar[state="warn"]::chunk {{ background: {WARN}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {MUTED}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 4px; min-width: 30px; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 12px; margin-top: 16px; padding: 14px 12px 10px 12px; background: {SURFACE}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 6px; color: {MUTED}; font-weight: 600; }}
QToolTip {{ background: {SURFACE2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}
QMenu {{ background: {SURFACE2}; border: 1px solid {BORDER}; padding: 6px; border-radius: 8px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {a30}; }}
QScrollArea {{ border: none; background: transparent; }}
QLabel#pill {{ border-radius: 9px; padding: 2px 9px; font-size: 11px; font-weight: 600; }}
"""


def apply_theme(app: QApplication, accent: str) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(qss(accent))


PILL_COLORS = {
    "ok": OK, "ytm": INFO, "partial": WARN, "review": WARN, "none": MUTED, "missing": MUTED, "alt": INFO,
    "synced": OK, "plain": INFO, "disabled": MUTED, "instrumental": INFO, "error": ERR, "pending": MUTED,
}
PILL_TEXT = {
    "meta": {"ok": "Metadatos ✓", "partial": "Metadatos parciales", "review": "Metadatos: revisar",
             "ytm": "Metadatos (YT Music)", "none": "Sin identificar", "pending": "Metadatos …"},
    "cover": {"ok": "Carátula ✓", "alt": "Carátula (alt.)", "missing": "Sin carátula",
              "disabled": "Carátula off", "pending": "Carátula …"},
    "lyrics": {"synced": "Letra LRC ✓", "plain": "Letra (sin sync)", "none": "Sin letra",
               "review": "Letra: revisar", "instrumental": "Instrumental", "disabled": "Letras off",
               "pending": "Letra …"},
}


def pill_html(kind: str, status: str) -> str:
    status = status or "pending"
    color = PILL_COLORS.get(status, MUTED)
    txt = PILL_TEXT[kind].get(status, status)
    return (f'<span style="background-color:{rgba(color, 0.18)};color:{color};padding:2px 8px;'
            f'font-size:11px;font-weight:600;">{txt}</span>')
