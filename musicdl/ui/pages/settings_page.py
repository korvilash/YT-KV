"""Configuración: biblioteca, audio, metadatos, letras, interfaz y dependencias."""
from __future__ import annotations

import os
import platform
import sys
from dataclasses import asdict

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ... import __version__, i18n, organizer, tools, ytdlp_loader
from ...config import Settings, save_settings
from ...i18n import tr
from ...models import SourceTrack, TrackMetadata
from ...paths import data_dir, logs_dir
from .. import theme
from ..workers import run_async

ACCENTS = {"Amarillo": "#ffc400", "Violeta": "#7c5cff", "Azul": "#3b82f6", "Verde": "#10b981", "Rosa": "#ec4899", "Naranja": "#f97316"}


class SettingsPage(QWidget):
    saved = Signal()

    def __init__(self, cfg: Settings, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 28, 32, 24)
        t = QLabel(tr("Configuración"))
        t.setObjectName("h1")
        outer.addWidget(t)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("root")
        sa.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 12, 0)
        lay.setSpacing(6)
        outer.addWidget(sa, 1)

        # ---- biblioteca
        g = QGroupBox(tr("Biblioteca"))
        f = QFormLayout(g)
        self.out = QLineEdit()
        b = QPushButton(theme.icon("folder", size=16), "")
        b.clicked.connect(self._pick)
        r = QHBoxLayout()
        r.addWidget(self.out, 1)
        r.addWidget(b)
        f.addRow(tr("Carpeta de destino"), r)
        self.folder_tpl = QLineEdit()
        self.file_tpl = QLineEdit()
        f.addRow(tr("Plantilla de carpetas"), self.folder_tpl)
        f.addRow(tr("Plantilla de nombre"), self.file_tpl)
        self.tpl_prev = QLabel()
        self.tpl_prev.setProperty("muted", True)
        self.tpl_prev.setWordWrap(True)
        f.addRow("", self.tpl_prev)
        hint = QLabel(tr("Variables: ") + ", ".join("{" + v + "}" for v in organizer.TEMPLATE_VARS))
        hint.setProperty("muted", True)
        hint.setWordWrap(True)
        f.addRow("", hint)
        self.conflict = QComboBox()
        for k, v in (("skip", tr("Omitir (no sobrescribir)")), ("rename", tr("Conservar ambos (añadir sufijo)")),
                     ("overwrite", tr("Sobrescribir (autorizo reemplazar archivos existentes)"))):
            self.conflict.addItem(v, k)
        f.addRow(tr("Si el archivo ya existe"), self.conflict)
        lay.addWidget(g)
        self.folder_tpl.textChanged.connect(self._preview)
        self.file_tpl.textChanged.connect(self._preview)

        # ---- audio
        g = QGroupBox(tr("Audio y descargas"))
        f = QFormLayout(g)
        self.fmt = QComboBox()
        from ...config import FORMATS
        for k, (_ext, desc) in FORMATS.items():
            self.fmt.addItem(tr(desc), k)
        f.addRow(tr("Formato predeterminado"), self.fmt)
        self.alt = QComboBox()
        for k, v in (("ask", tr("Avisar y pedir autorización")), ("original", tr("Guardar el mejor audio original (sin convertir)")),
                     ("none", tr("No descargar si no hay OPUS"))):
            self.alt.addItem(v, k)
        f.addRow(tr("Si no hay pista OPUS"), self.alt)
        self.conc = QSpinBox()
        self.conc.setRange(1, 8)
        self.conc.setButtonSymbols(QSpinBox.PlusMinus)
        f.addRow(tr("Descargas simultáneas"), self.conc)
        lay.addWidget(g)

        # ---- metadatos
        g = QGroupBox(tr("Metadatos y carátulas"))
        f = QFormLayout(g)
        self.mconf = QComboBox()
        for k, v in (("medium", tr("Media (recomendado)")), ("high", tr("Alta (más estricto)"))):
            self.mconf.addItem(v, k)
        f.addRow(tr("Confianza mínima de metadatos"), self.mconf)
        self.auto_cover = QCheckBox(tr("Descargar carátulas automáticamente"))
        f.addRow("", self.auto_cover)
        self.discogs = QLineEdit()
        self.discogs.setEchoMode(QLineEdit.Password)
        self.discogs.setPlaceholderText(tr("Opcional — token personal de Discogs"))
        f.addRow("Discogs", self.discogs)
        self.contact = QLineEdit()
        self.contact.setPlaceholderText(tr("Opcional — contacto que MusicBrainz verá en el User-Agent"))
        f.addRow(tr("Contacto (opcional)"), self.contact)
        lay.addWidget(g)

        # ---- letras
        g = QGroupBox(tr("Letras (LRCLIB)"))
        f = QFormLayout(g)
        self.auto_lyrics = QCheckBox(tr("Buscar letras automáticamente"))
        self.prefer_synced = QCheckBox(tr("Priorizar letras sincronizadas (LRC)"))
        self.embed = QCheckBox(tr("Incrustar la letra dentro del archivo (sin afectar al audio)"))
        self.ext_lrc = QCheckBox(tr("Guardar además un archivo .lrc externo"))
        self.lconf = QComboBox()
        for k, v in (("high", tr("Alta (recomendado)")), ("medium", tr("Media"))):
            self.lconf.addItem(v, k)
        f.addRow("", self.auto_lyrics)
        f.addRow("", self.prefer_synced)
        f.addRow("", self.embed)
        f.addRow("", self.ext_lrc)
        f.addRow(tr("Confianza mínima de letras"), self.lconf)
        lay.addWidget(g)

        # ---- interfaz
        g = QGroupBox(tr("Interfaz"))
        f = QFormLayout(g)
        self.lang = QComboBox()
        for l in i18n.available_languages():
            self.lang.addItem(l, l)
        self.accent = QComboBox()
        for n, c in ACCENTS.items():
            self.accent.addItem(n, c)
        f.addRow(tr("Idioma (requiere reiniciar)"), self.lang)
        f.addRow(tr("Color de acento"), self.accent)
        lay.addWidget(g)

        # ---- dependencias
        g = QGroupBox(tr("Dependencias y mantenimiento"))
        v = QVBoxLayout(g)
        self.versions = QLabel()
        self.versions.setTextFormat(Qt.RichText)
        self.versions.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.versions)
        r = QHBoxLayout()
        self.b_upd = QPushButton(theme.icon("refresh", size=16), tr("Actualizar yt-dlp"))
        self.b_upd.clicked.connect(self._update_ytdlp)
        b_logs = QPushButton(tr("Abrir carpeta de registros"))
        b_logs.clicked.connect(lambda: os.startfile(str(logs_dir())))
        b_data = QPushButton(tr("Abrir carpeta de datos"))
        b_data.clicked.connect(lambda: os.startfile(str(data_dir())))
        r.addWidget(self.b_upd)
        r.addWidget(b_logs)
        r.addWidget(b_data)
        r.addStretch()
        v.addLayout(r)
        lay.addWidget(g)
        lay.addStretch()

        bar = QHBoxLayout()
        bar.addStretch()
        self.status = QLabel("")
        b_save = QPushButton(tr("Guardar cambios"))
        b_save.setObjectName("primary")
        b_save.clicked.connect(self.save)
        bar.addWidget(self.status)
        bar.addWidget(b_save)
        outer.addLayout(bar)
        self.load()

    # ------------------------------------------------------------
    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, tr("Carpeta de destino"), self.out.text())
        if d:
            self.out.setText(d)

    def _preview(self):
        for tpl in (self.folder_tpl.text(), self.file_tpl.text()):
            e = organizer.validate_template(tpl)
            if e:
                self.tpl_prev.setStyleSheet(f"color:{theme.ERR}")
                self.tpl_prev.setText(e)
                return
        md = TrackMetadata(title="Hello", artist="Adele", artists=["Adele"], album="25", album_artist="Adele",
                           track_no=1, disc_no=1, disc_total=1, year=2015)
        p = organizer.target_path(__import__("pathlib").Path(self.out.text() or "Music"), self.folder_tpl.text(),
                                  self.file_tpl.text(), md, SourceTrack(), ".opus")
        self.tpl_prev.setStyleSheet(f"color:{theme.MUTED}")
        self.tpl_prev.setText(tr("Ejemplo: ") + str(p))

    def load(self):
        c = self.cfg
        self.out.setText(c.output_dir)
        self.folder_tpl.setText(c.folder_template)
        self.file_tpl.setText(c.file_template)
        for cb, val in ((self.conflict, c.on_conflict), (self.alt, c.alt_format), (self.mconf, c.min_conf_metadata),
                        (self.lconf, c.min_conf_lyrics), (self.fmt, c.audio_format), (self.lang, c.language), (self.accent, c.theme_accent)):
            i = cb.findData(val)
            cb.setCurrentIndex(max(i, 0))
        self.conc.setValue(c.concurrent_downloads)
        self.auto_cover.setChecked(c.auto_cover)
        self.auto_lyrics.setChecked(c.auto_lyrics)
        self.prefer_synced.setChecked(c.prefer_synced)
        self.embed.setChecked(c.embed_lyrics)
        self.ext_lrc.setChecked(c.external_lrc)
        self.discogs.setText(c.discogs_token)
        self.contact.setText(c.contact)
        self._preview()
        self._versions()

    def save(self):
        for tpl in (self.folder_tpl.text(), self.file_tpl.text()):
            e = organizer.validate_template(tpl)
            if e:
                QMessageBox.warning(self, tr("Plantilla no válida"), e)
                return
        c = self.cfg
        c.output_dir = self.out.text().strip() or c.output_dir
        c.folder_template, c.file_template = self.folder_tpl.text().strip(), self.file_tpl.text().strip()
        c.on_conflict = self.conflict.currentData()
        c.alt_format = self.alt.currentData()
        c.concurrent_downloads = self.conc.value()
        c.min_conf_metadata = self.mconf.currentData()
        c.min_conf_lyrics = self.lconf.currentData()
        c.auto_cover, c.auto_lyrics = self.auto_cover.isChecked(), self.auto_lyrics.isChecked()
        c.prefer_synced, c.embed_lyrics = self.prefer_synced.isChecked(), self.embed.isChecked()
        c.external_lrc = self.ext_lrc.isChecked()
        c.audio_format = self.fmt.currentData()
        c.discogs_token, c.contact = self.discogs.text().strip(), self.contact.text().strip()
        c.language, c.theme_accent = self.lang.currentData(), self.accent.currentData()
        save_settings(c)
        self.status.setStyleSheet(f"color:{theme.OK}")
        self.status.setText(tr("Guardado ✓") + "  ")
        self.saved.emit()

    def _versions(self):
        import mutagen
        import PySide6
        rows = [
            ("Music Downloader", __version__), ("Python", platform.python_version()),
            ("PySide6", PySide6.__version__), ("yt-dlp", ytdlp_loader.ytdlp_version()),
            ("yt-dlp-ejs", ytdlp_loader.ejs_version()), ("Mutagen", mutagen.version_string),
            ("FFmpeg", tools.version_line(tools.ffmpeg()).replace("ffmpeg version ", "")[:48]),
            ("FFprobe", tools.version_line(tools.ffprobe()).replace("ffprobe version ", "")[:48]),
            ("Deno (JS)", tools.deno_version()),
        ]
        self.versions.setText("<table cellspacing='4'>" + "".join(
            f"<tr><td style='color:{theme.MUTED}'>{k}&nbsp;&nbsp;</td><td>{v}</td></tr>" for k, v in rows) + "</table>")

    def _update_ytdlp(self):
        self.b_upd.setEnabled(False)
        self.b_upd.setText(tr("Actualizando…"))

        def ok(msg):
            self.b_upd.setEnabled(True)
            self.b_upd.setText(tr("Actualizar yt-dlp"))
            QMessageBox.information(self, "yt-dlp", tr("Actualizado: ") + str(msg) + "\n" + tr("Reinicia la aplicación para usar la nueva versión."))

        def err(m):
            self.b_upd.setEnabled(True)
            self.b_upd.setText(tr("Actualizar yt-dlp"))
            QMessageBox.warning(self, "yt-dlp", tr("No se pudo actualizar: ") + m)

        run_async(ytdlp_loader.update_packages, ok, err)
