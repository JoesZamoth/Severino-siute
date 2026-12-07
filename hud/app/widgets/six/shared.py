"""Peças visuais compartilhadas pelos seis widgets (mesmo estilo sci-fi)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget,
)

from ...theme import CYAN, GREEN, MUTED, RED, TEXT, mono


def hlabel(text="", size=10, color=TEXT, bold=False, wrap=False):
    item = QLabel(text)
    item.setFont(mono(size, bold))
    item.setStyleSheet("color: %s; background: transparent;" % color)
    item.setWordWrap(wrap)
    return item


def clock_text(seconds):
    try:
        value = max(0.0, float(seconds or 0))
    except (TypeError, ValueError):
        value = 0.0
    return "%02d:%02d" % (int(value // 60), int(value % 60))


class StatusPill(QLabel):
    """Etiqueta pequena: URGENTE, AO VIVO, CACHE, etc."""

    def __init__(self, text="", color=CYAN, parent=None):
        super().__init__(text, parent)
        self.setFont(mono(9, True))
        self.set_status(text, color)

    def set_status(self, text, color=CYAN):
        self.setText(text)
        self.setStyleSheet(
            "color:%s;background:rgba(6,11,22,0.85);border:1px solid %s;"
            "padding:1px 4px;" % (color, color))


class TaskRow(QWidget):
    """Uma tarefa: concluir e remover com um clique."""

    toggled = Signal(str, bool)
    removed = Signal(str)

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self.task_id = str(task.get("id", ""))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.check = QCheckBox()
        self.check.setChecked(bool(task.get("done")))
        self.check.setToolTip("Concluir / reabrir")
        self.check.stateChanged.connect(self._on_state)
        self.text = hlabel(str(task.get("text", ""))[:120], 10,
                           MUTED if task.get("done") else TEXT, wrap=True)
        self.text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.remove = QPushButton("×")
        self.remove.setFixedWidth(22)
        self.remove.setToolTip("Remover tarefa")
        self.remove.clicked.connect(lambda: self.removed.emit(self.task_id))
        row.addWidget(self.check, 0, Qt.AlignTop)
        row.addWidget(self.text, 1)
        row.addWidget(self.remove, 0, Qt.AlignTop)

    def _on_state(self, state):
        self.toggled.emit(self.task_id, int(state) == int(Qt.Checked))

    def set_done(self, done):
        self.check.blockSignals(True)
        self.check.setChecked(bool(done))
        self.check.blockSignals(False)
        self.text.setStyleSheet("color: %s; background: transparent;" % (
            MUTED if done else TEXT))


class PosterTile(QFrame):
    """Miniatura clicável de filme/série."""

    clicked = Signal(str)

    def __init__(self, item, parent=None):
        super().__init__(parent)
        self.link = str(item.get("link", ""))
        self.setObjectName("posterTile")
        self.setStyleSheet(
            "#posterTile{background:rgba(6,11,22,0.86);border:1px solid #17405A;}"
            "#posterTile:hover{border:1px solid #00F3FF;}")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Abrir busca: %s" % item.get("title", ""))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(6)

        self.poster = QLabel()
        self.poster.setFixedSize(44, 62)
        self.poster.setScaledContents(True)
        self.poster.setStyleSheet("background:#0A1424;border:1px solid #17405A;")
        self._load_poster(str(item.get("poster", "") or ""))
        layout.addWidget(self.poster, 0, Qt.AlignTop)

        info = QLabel()
        info.setFont(mono(9))
        info.setWordWrap(True)
        title = str(item.get("title", "sem título"))[:52]
        rating = item.get("rating") or 0
        try:
            rating_text = "★ %.1f" % float(rating) if rating else "★ —"
        except (TypeError, ValueError):
            rating_text = "★ —"
        meta = "%s · %s · %s" % (
            str(item.get("kind", "FILME")), rating_text, str(item.get("platform", "—")))
        info.setText("<span style='color:%s'>%s</span><br><span style='color:%s'>%s</span>" % (
            CYAN, title, GREEN if rating else MUTED, meta))
        layout.addWidget(info, 1)

    def _load_poster(self, path):
        if not path:
            self.poster.setText("SEM\nPOSTER")
            self.poster.setAlignment(Qt.AlignCenter)
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.poster.setText("SEM\nPOSTER")
            self.poster.setAlignment(Qt.AlignCenter)
        else:
            self.poster.setPixmap(pixmap)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.link:
            self.clicked.emit(self.link)
        super().mousePressEvent(event)


class AlbumArt(QLabel):
    """Capa do player; aceita bytes do SMTC e converte na thread da UI."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(74, 74)
        self.setScaledContents(True)
        self.setStyleSheet("background:#0A1424;border:1px solid #17405A;")
        self.setAlignment(Qt.AlignCenter)
        self.setText("SEM\nCAPA")

    def set_art(self, data):
        if not data:
            self.setPixmap(QPixmap())
            self.setText("SEM\nCAPA")
            return
        pixmap = QPixmap()
        pixmap.loadFromData(bytes(data))
        if pixmap.isNull():
            self.setText("SEM\nCAPA")
        else:
            self.setPixmap(pixmap)
