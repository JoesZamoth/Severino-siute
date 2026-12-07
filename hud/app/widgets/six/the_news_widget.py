"""Widget 1: edição mais recente do the news, manchetes e resumos."""

import html

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout

from ...theme import AMBER, CYAN, MUTED, RED, TEXT
from ..cards import HudCard
from .shared import StatusPill, hlabel


class TheNewsWidget(HudCard):
    """Card do Resumo Matinal; o globo é aberto fora do mosaico."""

    globe_requested = Signal()

    def __init__(self, parent=None):
        super().__init__("01 · THE NEWS", "BEEHIIV · EDIÇÃO MAIS RECENTE · 30 MIN",
                         AMBER, parent)
        self.widget_key = "the_news"
        self.news_data = {}

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(5)
        self.edition_label = hlabel("EDIÇÃO —", 9, AMBER, True)
        self.source_pill = StatusPill("BEEHIIV", AMBER)
        header.addWidget(self.edition_label, 1)
        header.addWidget(self.source_pill, 0)
        self.globe_button = QPushButton("🌐 GLOBO")
        self.globe_button.setToolTip("Abre mapa + globo no HoloOverlay")
        self.globe_button.clicked.connect(self.globe_requested.emit)
        header.addWidget(self.globe_button, 0)
        self.body.addLayout(header)

        self.summary_label = hlabel("Resumo da edição…", 8, TEXT, wrap=True)
        self.summary_label.setToolTip("Resumo da edição mais recente")
        self.body.addWidget(self.summary_label, 1)

        self.topics = hlabel("Carregando manchetes…", 8, CYAN, wrap=True)
        self.body.addWidget(self.topics, 3)

        self.meta = hlabel("AGUARDANDO BEEHIIV…", 7, MUTED, wrap=True)
        self.body.addWidget(self.meta)

    def set_news(self, data):
        self.news_data = data or {}
        data = self.news_data
        edition = str(data.get("edition") or "THE NEWS")
        published = str(data.get("published") or "")
        self.edition_label.setText(("EDIÇÃO %s · %s" % (edition, published)).strip())

        summary = str(data.get("summary") or data.get("intro") or "")
        self.summary_label.setText(html.escape(summary[:340]) or "Sem resumo disponível.")

        highlights = list(data.get("highlights") or [])
        if not highlights:
            highlights = [{
                "section": str(item.get("source", "THE NEWS")),
                "title": str(item.get("title", "")),
                "summary": str(item.get("summary", "")),
            } for item in data.get("items", [])]

        lines = []
        for topic in highlights[:4]:
            section = html.escape(str(topic.get("section", "THE NEWS"))[:18])
            title = html.escape(str(topic.get("title", ""))[:100])
            detail = html.escape(str(topic.get("summary", ""))[:150])
            lines.append("<span style='color:%s'>▸ %s</span> %s" % (CYAN, section, title))
            if detail:
                lines.append("<span style='color:%s'>　%s</span>" % (MUTED, detail))
        if not lines:
            error = html.escape(str(data.get("error", "sem edição disponível"))[:140])
            lines.append("<span style='color:%s'>%s</span>" % (RED, error))
        self.topics.setText("<br>".join(lines))

        cached = bool(data.get("cached"))
        self.source_pill.set_status("CACHE" if cached else "BEEHIIV",
                                    MUTED if cached else AMBER)
        count = len(highlights) or len(data.get("items", []))
        self.meta.setText("%s · %s tópico(s) · %s%s" % (
            "BEEHIIV" if not data.get("demo") else "DEMO",
            count, data.get("updated", "—"), " · CACHE" if cached else ""))
        subtitle = "BEEHIIV · EDIÇÃO %s · 30 MIN" % edition[:12]
        self.card_subtitle = subtitle
        self.subtitle_label.setText(subtitle)

    def describe(self):
        values = super().describe()
        return values
