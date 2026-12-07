"""Widget 4: player nativo via SMTC, com capa, progresso e controles."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QProgressBar, QPushButton, QVBoxLayout

from ...modules.spotify_smtc import has_spotify_session, open_spotify_desktop
from ...theme import CYAN, GREEN, MUTED, RED, TEXT
from ..cards import HudCard
from .shared import AlbumArt, StatusPill, clock_text, hlabel


class SpotifyWidget(HudCard):
    """Nunca bloqueia a interface: comandos são enviados ao poller."""

    command_requested = Signal(str)

    def __init__(self, config, parent=None):
        super().__init__("04 · SPOTIFY", "WINDOWS MEDIA CONTROL · NATIVO", GREEN, parent)
        self.widget_key = "spotify"
        self.config = config
        self.data = {}
        self._art_key = None

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        self.art = AlbumArt()
        top.addWidget(self.art, 0)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        self.track = hlabel("SPOTIFY", 9, CYAN, True, wrap=True)
        self.artist = hlabel("SMTC · detectando sessão…", 8, TEXT, wrap=True)
        self.status = StatusPill("AGUARDANDO", MUTED)
        info.addWidget(self.track)
        info.addWidget(self.artist)
        info.addWidget(self.status)
        info.addStretch(1)
        top.addLayout(info, 1)
        self.body.addLayout(top, 1)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("00:00 / 00:00")
        self.progress.setFixedHeight(14)
        self.progress.setStyleSheet(
            "QProgressBar{border:1px solid #17405A;background:#060B16;"
            "font-family:'JetBrains Mono';font-size:7px;color:#00FF88;}"
            "QProgressBar::chunk{background:#00FF88;}")
        self.body.addWidget(self.progress)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(5)
        self.prev_button = QPushButton("⏮")
        self.play_button = QPushButton("▶")
        self.next_button = QPushButton("⏭")
        for button in (self.prev_button, self.play_button, self.next_button):
            button.setFixedHeight(26)
            button.setEnabled(False)
        self.prev_button.clicked.connect(lambda: self.command_requested.emit("previous"))
        self.play_button.clicked.connect(self._toggle_play)
        self.next_button.clicked.connect(lambda: self.command_requested.emit("next"))
        controls.addWidget(self.prev_button, 1)
        controls.addWidget(self.play_button, 1)
        controls.addWidget(self.next_button, 1)
        self.open_button = QPushButton("ABRIR SPOTIFY")
        self.open_button.setToolTip("Abre o Spotify via spotify:")
        self.open_button.clicked.connect(self._open_spotify)
        controls.addWidget(self.open_button, 2)
        self.body.addLayout(controls)

    def _toggle_play(self):
        if not has_spotify_session():
            self._open_spotify()
            return
        playing = bool((self.data or {}).get("playing"))
        self.command_requested.emit("pause" if playing else "play")

    def _open_spotify(self):
        open_spotify_desktop()

    def set_spotify(self, data):
        self.data = data or {}
        data = self.data
        fallback = bool(data.get("fallback"))
        title = str(data.get("title") or "SPOTIFY")
        artist = str(data.get("artist") or "—")
        self.track.setText(title[:90])
        self.artist.setText(artist[:110])

        if fallback:
            self.status.set_status("ABRIR PLAYER", MUTED if data.get("available") else RED)
            self.play_button.setText("▶")
            self.progress.setFormat("PLAYER NÃO DETECTADO · SPOTIFY:")
            self.progress.setValue(0)
            for button in (self.prev_button, self.play_button, self.next_button):
                button.setEnabled(False)
        else:
            playing = bool(data.get("playing"))
            self.status.set_status("TOCANDO" if playing else "PAUSADO",
                                   GREEN if playing else AMBER)
            self.play_button.setText("⏸" if playing else "▶")
            for button in (self.prev_button, self.play_button, self.next_button):
                button.setEnabled(True)
            position = float(data.get("position") or 0)
            duration = float(data.get("duration") or 0)
            self.progress.setFormat("%s / %s" % (
                clock_text(position), clock_text(duration)))
            self.progress.setValue(int(1000 * position / duration) if duration > 0 else 0)

        art = data.get("artwork") or b""
        key = hash(art) if art else None
        if key != self._art_key:
            self._art_key = key
            self.art.set_art(art)
        subtitle = "SMTC · %s" % (str(data.get("source", ""))[:26] or "NATIVO")
        self.card_subtitle = subtitle
        self.subtitle_label.setText(subtitle)

    def describe(self):
        return super().describe()
