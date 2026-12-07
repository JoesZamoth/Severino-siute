"""Globo holográfico 2.5D (QWebEngineView + Globe.gl local) com fly_to tático.

O WebEngine é criado 1200 ms após o boot (QTimer.singleShot) para que a HUD
apareça na hora com os caches. A página e as bibliotecas são locais — sem CDN
em tempo de execução. Se WebGL falhar, o widget degrada para painel textual
com a mesma API pública. A sobreposição de destaque é o HoloOverlay.
"""

import json
import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..isolation import web_profile
from ..theme import MUTED, mono

PAGE = Path(__file__).resolve().parent.parent / "web" / "holo_globe.html"


class _GlobePlaceholder(QLabel):
    """Texto legível até o WebEngine assumir (ou caso ele falhe)."""

    INITIAL_TEXT = "HOLO GLOBE 2.5D\nINICIALIZANDO NÚCLEO WEBGL…"

    def __init__(self, parent=None):
        super().__init__(self.INITIAL_TEXT, parent)
        self.setFont(mono(9))
        self.setStyleSheet("color: %s; background: #060B16;" % MUTED)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.last_target = {}

    def fly_to(self, lat, lon, label="", details="", alert_level="info"):
        self.last_target = {
            "lat": lat, "lng": lon, "label": label,
            "details": details, "level": alert_level,
        }
        self.setText("ALVO // %s\nLAT %.4f · LON %.4f\n%s" % (
            label or "—", float(lat or 0), float(lon or 0), details or ""))

    def set_active(self, _active=True):
        return None

    def reset(self):
        self.last_target = {}
        self.setText(self.INITIAL_TEXT)

    def describe(self):
        if not self.last_target:
            return ["HOLO GLOBE 2.5D · AGUARDANDO NÚCLEO WEBGL"]
        target = self.last_target
        return ["ALVO %s · LAT %s · LON %s" % (
            target.get("label", "—"), target.get("lat", "—"), target.get("lng", "—"))]


class HoloGlobe(QWidget):
    """Globo com fly_to(), pino pulsante, tooltip e rotação em repouso."""

    target_changed = Signal(dict)
    expand_requested = Signal()

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self._last = {}
        self._targets = []
        self._listening = False
        self._ready = False
        self._pending = None
        self._pending_reset = False
        self._wanted_active = True
        self.setObjectName("holoGlobe")
        self.setStyleSheet("background: #060B16;")
        self.view = None
        self.placeholder = _GlobePlaceholder(self)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(self.placeholder, 1)
        self.setMinimumSize(220, 180)

        delay = int(config.get("globe.init_delay_ms", 1200))
        QTimer.singleShot(max(0, delay), self._ensure_view)

    def _ensure_view(self):
        if self.view is not None or not bool(self.config.get("globe.enabled", True)):
            return
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            return
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings

            view = QWebEngineView(self)
            try:
                profile = web_profile(self)
                if profile is not None:
                    view.setPage(QWebEnginePage(profile, view))
            except Exception:
                pass
            settings = view.page().settings()
            settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
            settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
            try:
                settings.setAttribute(QWebEngineSettings.WebGLEnabled, True)
            except Exception:
                pass
            view.loadFinished.connect(self._on_loaded)
            self._layout.replaceWidget(self.placeholder, view)
            self.placeholder.setParent(None)
            self.placeholder.deleteLater()
            self.view = view
            view.setUrl(QUrl.fromLocalFile(str(PAGE)))
        except Exception as exc:
            self.placeholder.setText(
                "HOLO GLOBE // WEBGL INDISPONÍVEL\n%s" % type(exc).__name__)

    def _on_loaded(self, ok):
        self._ready = bool(ok)
        if self._ready and self._pending_reset:
            self._pending_reset = False
            self.view.page().runJavaScript(
                "window.severinoReset && window.severinoReset();")
        if self._ready and self._pending:
            pending, self._pending = self._pending, None
            self._inject(*pending)
        if self._ready:
            self.set_active(self._wanted_active)
            if self._targets:
                self.show_targets(self._targets)
            if self._listening:
                self.set_listening(True)

    def _inject(self, lat, lon, label, details, level):
        if self.view is None:
            return
        args = json.dumps(
            [float(lat), float(lon), str(label), str(details), str(level)],
            ensure_ascii=False)
        self.view.page().runJavaScript("window.severinoFly && window.severinoFly(...%s);" % args)

    def show_targets(self, targets):
        """Pinos + arcos animados Petrópolis -> cada alvo, sem mover a câmera.

        ``targets``: lista de ``{"lat", "lon"/"lng", "label", "level"}``.
        Desligado quando ``sci_fi.globe_arcs`` é False (só o fly_to vale).
        """
        cleaned = []
        for item in (targets or [])[:6]:
            if not isinstance(item, dict):
                continue
            try:
                cleaned.append({
                    "lat": float(item.get("lat", 0)),
                    "lng": float(item.get("lng", item.get("lon", 0))),
                    "label": str(item.get("label", "ALVO"))[:40],
                    "level": str(item.get("level", "info")).lower(),
                })
            except (TypeError, ValueError):
                continue
        self._targets = cleaned
        if not bool(self.config.get("sci_fi.globe_arcs", True)):
            return
        if self.view is not None and self._ready:
            args = json.dumps(cleaned, ensure_ascii=False)
            self.view.page().runJavaScript(
                "window.severinoTargets && window.severinoTargets(%s);" % args)

    def set_listening(self, active=True):
        """Anel laranja pulsante no globo enquanto o microfone escuta."""
        self._listening = bool(active)
        if self.view is not None and self._ready:
            self.view.page().runJavaScript(
                "window.severinoListen && window.severinoListen(%s);"
                % ("true" if active else "false"))

    def fly_to(self, lat, lon, label="", details="", alert_level="info"):
        """Gira/aproxima a câmera até (lat, lon) e mostra pino + tooltip."""
        level = str(alert_level or "info").lower()
        if level not in ("info", "ok", "warn", "crit"):
            level = "info"
        target = {
            "lat": float(lat or 0), "lng": float(lon or 0),
            "label": str(label or "ALVO")[:80],
            "details": str(details or "")[:400], "level": level,
            "updated": datetime.now().strftime("%H:%M:%S"),
        }
        self._last = target
        if self.view is not None and self._ready:
            self._inject(lat, lon, target["label"], target["details"], level)
        elif self.view is not None:
            self._pending = (lat, lon, target["label"], target["details"], level)
        else:
            self.placeholder.fly_to(lat, lon, target["label"], target["details"], level)
            self._pending = (lat, lon, target["label"], target["details"], level)
        self.target_changed.emit(target)

    def reset(self):
        """Volta ao estado inicial: sem alvo, câmera em Petrópolis e rotação padrão."""
        self._last = {}
        self._targets = []
        self._pending = None
        if self.view is None:
            self.placeholder.reset()
            self.target_changed.emit({})
            return
        script = "window.severinoReset && window.severinoReset();"
        if self._ready:
            self.view.page().runJavaScript(script)
        else:
            # A página ainda não injetou o API: aplica o reset no loadFinished.
            self._pending_reset = True
        self.target_changed.emit({})

    def set_active(self, active=True):
        """Pausa/retoma WebGL quando a aba MODO COMANDO não está visível."""
        self._wanted_active = bool(active)
        if self.view is not None and self._ready:
            self.view.page().runJavaScript(
                "window.severinoActive && window.severinoActive(%s);"
                % ("true" if active else "false"))

    def last_target(self):
        return dict(self._last)

    def describe(self):
        if self.view is None and hasattr(self.placeholder, "describe"):
            return self.placeholder.describe()
        if not self._last:
            lines = ["HOLO GLOBE 2.5D · GLOBE.GL LOCAL · AGUARDANDO ALVO"]
            if self._targets:
                lines.append("%d ALVOS COM ARCO · BASE PETRÓPOLIS" % len(self._targets))
            return lines
        return ["HOLO GLOBE · ALVO %s · LAT %.4f · LON %.4f · %s" % (
            self._last["label"], self._last["lat"], self._last["lng"],
            self._last["details"][:120])]

    def stop(self):
        if self.view is not None:
            try:
                self.view.page().runJavaScript(
                    "window.severinoActive && window.severinoActive(false);")
                self.view.stop()
            except Exception:
                pass

    def mouseDoubleClickEvent(self, event):
        self.expand_requested.emit()
        super().mouseDoubleClickEvent(event)

