"""Widget 2: cotações com sparklines + manchetes urgentes de geopolítica/mercado."""

import html

from PySide6.QtWidgets import QHBoxLayout

from ...modules.clock_weather import market_status
from ...modules.market import DEFAULT_SYMBOLS
from ...theme import AMBER, CYAN, GREEN, MUTED, RED, TEXT
from ..cards import HudCard
from ..mini_charts import MiniSpark
from .shared import hlabel


class MarketLawsWidget(HudCard):
    """Bolsa, leis e última hora em um único card."""

    def __init__(self, config, parent=None):
        super().__init__("02 · LEIS E BOLSA", "YAHOO + GOOGLE NEWS · 5 MIN · SPARKLINES",
                         GREEN, parent)
        self.widget_key = "market_laws"
        self.config = config
        self.market_data = {}
        self.law_data = {}
        self.breaking_data = {}
        self.now = None

        self.quotes = hlabel("B3: — · NYSE: —", 8, TEXT, wrap=True)
        self.body.addWidget(self.quotes)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.market_charts = {}
        palette = (GREEN, CYAN, AMBER, CYAN)
        for index, spec in enumerate(
                config.get("market.symbols", DEFAULT_SYMBOLS) or DEFAULT_SYMBOLS):
            spark = MiniSpark(str(spec.get("label", "?")), palette[index % len(palette)])
            self.market_charts[str(spec.get("key", ""))] = spark
            row.addWidget(spark, 1)
        self.body.addLayout(row, 0)

        self.breaking = hlabel("URGENTE: consultando manchetes…", 7, RED, wrap=True)
        self.breaking.setToolTip("Geopolítica, economia, mercado e legislação")
        self.body.addWidget(self.breaking, 1)

        self.meta = hlabel("YAHOO FINANCE + RSS · consultando…", 7, MUTED, wrap=True)
        self.body.addWidget(self.meta)

    def set_clock(self, now):
        self.now = now
        self._refresh_quotes()

    def _refresh_quotes(self):
        lines = []
        if self.now is not None:
            b3, b3_detail = market_status("b3", self.config, self.now)
            nyse, nyse_detail = market_status("nyse", self.config, self.now)
            lines.append("<span style='color:%s'>B3 %s</span> · %s" % (
                GREEN if b3 == "ABERTO" else MUTED, b3, b3_detail))
            lines.append("<span style='color:%s'>NYSE %s</span> · %s" % (
                GREEN if nyse == "ABERTO" else MUTED, nyse, nyse_detail))
        quotes = []
        for item in (self.market_data or {}).get("items", []):
            try:
                change = float(item.get("change_pct"))
                color = GREEN if change >= 0 else RED
                tail = "%+.2f%%" % change
            except (TypeError, ValueError):
                color, tail = MUTED, "—"
            quotes.append("<span style='color:%s'>%s %s %s</span>" % (
                color, item.get("label", ""), item.get("price_text", "—"), tail))
        lines.append(" · ".join(quotes) if quotes else "Cotações: consultando…")
        self.quotes.setText("<br>".join(lines))

    def set_market(self, data):
        self.market_data = data or {}
        for item in self.market_data.get("items", []):
            spark = self.market_charts.get(str(item.get("key", "")))
            if spark is not None:
                spark.set_series(item.get("series"), item.get("change_pct"))
        self._refresh_meta()
        self._refresh_quotes()

    def set_laws(self, data):
        self.law_data = data or {}
        self._refresh_meta()

    def set_breaking(self, data):
        self.breaking_data = data or {}
        items = list(self.breaking_data.get("items") or [])[:3]
        if items:
            lines = []
            tips = []
            for item in items:
                minutes = item.get("minutes_ago")
                urgent = minutes is not None and int(minutes) <= 60
                color = RED if urgent else AMBER
                tag = "URGENTE" if urgent else str(item.get("label", "AGORA"))
                age = " · %d MIN" % int(minutes) if minutes is not None else ""
                title = html.escape(str(item.get("title", ""))[:92])
                lines.append("<span style='color:%s'>▓ %s%s</span> %s" % (
                    color, tag, age, title))
                tips.append("%s · %s: %s" % (
                    item.get("label", ""), item.get("published", ""),
                    item.get("summary", "")))
            self.breaking.setText("<br>".join(lines))
            self.breaking.setToolTip("\n".join(tips))
        else:
            self.breaking.setText("<span style='color:%s'>URGENTE: %s</span>" % (
                MUTED, html.escape(str(self.breaking_data.get(
                    "error", "nenhuma manchete recente"))[:110])))
        self._refresh_meta()

    def _refresh_meta(self):
        parts = []
        market = self.market_data or {}
        laws = self.law_data or {}
        breaking = self.breaking_data or {}
        if market.get("updated"):
            parts.append("BOLSA %s%s" % (
                market["updated"], " · CACHE" if market.get("cached") else ""))
        if laws.get("items") is not None:
            parts.append("LEIS %s" % len(laws.get("items", [])))
        if breaking.get("items") is not None:
            parts.append("ÚLTIMA HORA %s%s" % (
                len(breaking.get("items", [])),
                " · CACHE" if breaking.get("cached") else ""))
        self.meta.setText(" · ".join(parts) or "YAHOO FINANCE + RSS · consultando…")

    def describe(self):
        return super().describe()
