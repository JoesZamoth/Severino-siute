"""Widget 3: clima, trânsito na Serra, data/progresso do dia e Foco Hoje."""

import html
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from ...modules.clock_weather import date_extenso, weather_text
from ...modules.tasks import TaskStore
from ...theme import AMBER, CYAN, GREEN, MUTED, RED, TEXT
from ..cards import HudCard
from .shared import TaskRow, hlabel


class DailyWidget(HudCard):
    """Cotidiano de Petrópolis: tudo em um card, sem cards legados duplicados."""

    task_changed = Signal(object)

    def __init__(self, config, parent=None):
        super().__init__("03 · COTIDIANO", "PETRÓPOLIS/RJ · CLIMA + TRÂNSITO + FOCO",
                         CYAN, parent)
        self.widget_key = "daily"
        self.config = config
        self.store = TaskStore()
        self.now = datetime.now()
        self.weather = {}
        self.traffic = {}

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.date_label = hlabel("", 8, CYAN, True)
        self.weather_pill = hlabel("CLIMA —", 8, TEXT)
        head.addWidget(self.date_label, 1)
        head.addWidget(self.weather_pill, 0)
        self.body.addLayout(head)

        self.weather_big = hlabel("CLIMA —", 13, CYAN, True)
        self.weather_detail = hlabel("Consultando Open-Meteo…", 8, TEXT, wrap=True)
        self.rain_label = hlabel("CHUVA 6H: —", 8, AMBER, wrap=True)
        self.body.addWidget(self.weather_big)
        self.body.addWidget(self.weather_detail)
        self.body.addWidget(self.rain_label)

        self.day_bar = QProgressBar()
        self.day_bar.setRange(0, 1000)
        self.day_bar.setFormat("PROGRESSO DO DIA %p%")
        self.day_bar.setFixedHeight(14)
        self.day_bar.setStyleSheet(
            "QProgressBar{border:1px solid #17405A;background:#060B16;"
            "font-family:'JetBrains Mono';font-size:7px;color:#00F3FF;}"
            "QProgressBar::chunk{background:#00F3FF;}")
        self.body.addWidget(self.day_bar)

        self.traffic_label = hlabel("TRÂNSITO: consultando BR-040…", 7, AMBER, wrap=True)
        self.body.addWidget(self.traffic_label)
        self.brief_label = hlabel("", 7, MUTED, wrap=True)
        self.body.addWidget(self.brief_label)

        task_head = QHBoxLayout()
        task_head.setContentsMargins(0, 0, 0, 0)
        task_head.addWidget(hlabel("FOCO HOJE", 8, GREEN, True), 1)
        self.task_input = QLineEdit()
        self.task_input.setPlaceholderText("nova tarefa + Enter")
        self.task_input.returnPressed.connect(self._add_task)
        task_head.addWidget(self.task_input, 2)
        add = QPushButton("+")
        add.setFixedWidth(26)
        add.setToolTip("Adicionar tarefa")
        add.clicked.connect(self._add_task)
        task_head.addWidget(add, 0)
        self.body.addLayout(task_head)

        self.task_host = QWidget()
        self.task_rows = QVBoxLayout(self.task_host)
        self.task_rows.setContentsMargins(0, 0, 0, 0)
        self.task_rows.setSpacing(2)
        self.body.addWidget(self.task_host, 1)

        self.set_clock(self.now)
        self.set_tasks(self.store.load())

    def _add_task(self):
        text = self.task_input.text().strip()
        if not text:
            return
        self.task_input.clear()
        self.set_tasks(self.store.add(text))
        self.task_changed.emit({"action": "add", "text": text})

    def _toggle_task(self, task_id, done):
        self.set_tasks(self.store.toggle(task_id))
        self.task_changed.emit({"action": "done" if done else "open", "id": task_id})

    def _remove_task(self, task_id):
        self.set_tasks(self.store.remove(task_id))
        self.task_changed.emit({"action": "remove", "id": task_id})

    def set_tasks(self, items):
        while self.task_rows.count():
            item = self.task_rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for task in (items or [])[:8]:
            row = TaskRow(task)
            row.toggled.connect(self._toggle_task)
            row.removed.connect(self._remove_task)
            self.task_rows.addWidget(row)
        if not items:
            self.task_rows.addWidget(hlabel("nenhuma tarefa · use o campo acima", 7, MUTED))

    def set_clock(self, now):
        self.now = now or datetime.now()
        self.date_label.setText(date_extenso(self.now))
        start = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        elapsed = (self.now - start).total_seconds() / 86400.0
        self.day_bar.setValue(int(max(0.0, min(1.0, elapsed)) * 1000))

    def set_weather(self, data):
        self.weather = data or {}
        if not self.weather.get("ok"):
            self.weather_big.setText("CLIMA INDISPONÍVEL")
            self.weather_detail.setText(str(self.weather.get("error", "sem dados"))[:120])
            self.weather_pill.setText("CLIMA OFF")
            return
        current = self.weather.get("current", {})
        temp = current.get("temperature_2m", "?")
        feels = current.get("apparent_temperature", "?")
        wind = current.get("wind_speed_10m", "?")
        humidity = current.get("relative_humidity_2m", "?")
        condition = weather_text(current.get("weather_code"))
        suffix = " · CACHE" if self.weather.get("cached") else ""
        self.weather_big.setText("%s°C · %s%s" % (temp, condition, suffix))
        self.weather_detail.setText(
            "%s · sensação %s°C · umidade %s%% · vento %s km/h"
            % (self.weather.get("city", "Petrópolis, RJ"), feels, humidity, wind))
        rain = [int(value or 0) for value in self.weather.get("rain_next", [])]
        peak = max(rain) if rain else 0
        alert = peak > 70
        self.rain_label.setText("CHUVA 6H: pico %d%%  %s%s" % (
            peak, " / ".join("%d%%" % value for value in rain),
            "  ⚠ ALTO" if alert else ""))
        self.rain_label.setStyleSheet("color: %s; background: transparent;" % (
            RED if alert else AMBER))
        self.weather_pill.setText("CHUVA %d%%" % peak)
        self.weather_pill.setStyleSheet("color: %s; background: transparent;" % (
            RED if alert else TEXT))

    def set_traffic(self, data):
        self.traffic = data or {}
        items = list(self.traffic.get("items") or [])[:2]
        if items:
            lines = []
            for item in items:
                category = html.escape(str(item.get("category", "TRÂNSITO"))[:14])
                title = html.escape(str(item.get("title", ""))[:88])
                color = RED if category == "INTERDIÇÃO" else AMBER
                lines.append("<span style='color:%s'>▸ %s</span> %s" % (color, category, title))
            self.traffic_label.setText("<br>".join(lines))
        else:
            self.traffic_label.setText("<span style='color:%s'>TRÂNSITO: %s</span>" % (
                MUTED, html.escape(str(self.traffic.get(
                    "error", "sem alertas nas últimas 6h"))[:100])))

    def set_brief(self, text):
        self.brief_label.setText(str(text or "")[:180])

    def describe(self):
        return super().describe()
