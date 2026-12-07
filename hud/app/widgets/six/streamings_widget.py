"""Widget 5: Top 5 em alta no Brasil (TMDB com fallback RSS)."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QVBoxLayout

from ...theme import AMBER, CYAN, MUTED
from ..cards import HudCard
from .shared import PosterTile, hlabel


class StreamingsWidget(HudCard):
    """Cada linha abre a busca do título no navegador padrão."""

    def __init__(self, config, parent=None):
        super().__init__("05 · STREAMINGS", "TOP 5 BRASIL · TMDB / RSS · 6 H",
                         AMBER, parent)
        self.widget_key = "streamings"
        self.config = config
        self.data = {}
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(3)
        self.body.addLayout(self.rows, 1)
        self.meta = hlabel("AGUARDANDO TMDB / RSS…", 7, MUTED, wrap=True)
        self.body.addWidget(self.meta)

    def set_streamings(self, data):
        self.data = data or {}
        while self.rows.count():
            item = self.rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        items = list(self.data.get("items") or [])[:5]
        for item in items:
            tile = PosterTile(item)
            tile.clicked.connect(self._open)
            self.rows.addWidget(tile, 1)
        if not items:
            self.rows.addWidget(hlabel(
                str(self.data.get("error", "sem top 5 disponível"))[:140], 8, MUTED, wrap=True))
        mode = str(self.data.get("mode", "—")).upper()
        self.meta.setText("%s · %s item(s) · %s%s" % (
            mode, len(items), self.data.get("updated", "—"),
            " · CACHE" if self.data.get("cached") else ""))
        subtitle = "TOP 5 BRASIL · %s · 6 H" % mode
        self.card_subtitle = subtitle
        self.subtitle_label.setText(subtitle)

    def _open(self, link):
        if str(link or "").startswith("http"):
            QDesktopServices.openUrl(QUrl(str(link)))

    def describe(self):
        return super().describe()
