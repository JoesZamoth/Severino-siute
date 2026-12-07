"""Mesa tática: cards espalhados com tamanho proporcional à importância."""

import math
import random

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme import GREEN


class MosaicSurface(QWidget):
    """Colunas weighting + jitter determinístico, sem sobreposição.

    O peso define a área do card: quanto maior o peso, maior o card. O seed
    embaralha colunas, ordem interna, deslocamento e escala, produzindo uma
    distribuição irregular mas reprodutível.
    """

    def __init__(self, parent=None, seed=7, gap=8, jitter=11):
        super().__init__(parent)
        self.seed = int(seed)
        self.gap = max(2, int(gap))
        self.jitter = max(0, int(jitter))
        self.cards = []
        # Colunas fixas do MODO COMANDO: esquerda / centro / direita.
        # Sem este mapa, o seed embaralha os cards como no mosaico legado.
        self.column_map = {}
        self.column_count = 3
        self.column_weights = [1.0, 1.0, 1.0]
        self.focus_key = None
        self.hover_key = None
        self._hover_active_key = None
        self._pulse = 0.0
        self._hover_progress = 0.0
        self._hover_target = 0.0
        self.setMinimumSize(720, 420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(60)
        self.anim_timer.timeout.connect(self._animate_hover)
        self.anim_timer.start()
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(40)
        self._resize_timer.timeout.connect(lambda: self.relayout())

    def add_card(self, widget, key, weight):
        widget.setParent(self)
        widget.setMinimumHeight(70)
        widget.setProperty("mosaic_key", str(key))
        widget.setAccessibleName(str(key))
        for child in widget.findChildren(QWidget):
            child.installEventFilter(self)
        widget.installEventFilter(self)
        widget.show()
        self.cards.append({
            "widget": widget, "key": str(key), "weight": float(weight),
            "base_geometry": QRect(),
        })

    def set_columns(self, mapping, count=3, weights=None):
        """Fixa cards por coluna; `None` restaura o mosaico embaralhado."""
        self.column_map = ({str(k): int(v) for k, v in mapping.items()}
                           if mapping else {})
        self.column_count = max(1, int(count or 3))
        self.column_weights = [float(weight) for weight in
                               (weights or [1.0] * self.column_count)]
        while len(self.column_weights) < self.column_count:
            self.column_weights.append(1.0)
        self.relayout()

    def set_focus(self, key):
        self.focus_key = str(key) if key else None
        self.update()

    def set_pulse(self, value):
        """0..1: controla a intensidade do destaque do card em foco."""
        self._pulse = 0.0 if value <= 0 else 1.0 if value >= 1 else float(value)
        self.update()

    def _key_of(self, widget):
        node = widget
        while node is not None:
            key = node.property("mosaic_key")
            if key:
                return str(key)
            node = node.parentWidget()
        return None

    def eventFilter(self, obj, event):
        key = self._key_of(obj)
        if key:
            if event.type() == QEvent.Enter:
                self.hover_key = key
                self._hover_active_key = key
                self._hover_target = 1.0
                next((card for card in self.cards if card["key"] == key), {}).get("widget", self).raise_()
            elif event.type() == QEvent.Leave:
                related = getattr(event, "relatedTo", lambda: None)()
                entered = self._key_of(related) if related is not None else None
                card = next((item for item in self.cards if item["key"] == key), None)
                inside = bool(card and card["widget"].geometry().contains(
                    self.mapFromGlobal(QCursor.pos())
                ))
                if entered != key and not inside:
                    self.hover_key = None
                    self._hover_target = 0.0
        return super().eventFilter(obj, event)

    def _animate_hover(self):
        if abs(self._hover_progress - self._hover_target) < 0.01:
            return
        step = 0.2 if self._hover_target > self._hover_progress else -0.25
        self._hover_progress = max(0.0, min(1.0, self._hover_progress + step))
        self._apply_hover()

    def _apply_hover(self):
        if self._hover_progress <= 0.001:
            for card in self.cards:
                card["widget"].setGeometry(card["base_geometry"])
            self._hover_active_key = None
            return
        if not self._hover_active_key:
            return
        card = next((item for item in self.cards if item["key"] == self._hover_active_key), None)
        if card is None:
            return
        base = card["base_geometry"]
        if base.isEmpty():
            return
        factor = 1.0 + 0.14 * self._hover_progress
        width = int(base.width() * factor)
        height = int(base.height() * factor)
        x = base.center().x() - width // 2
        y = base.center().y() - height // 2
        x = max(0, min(x, self.width() - width))
        y = max(0, min(y, self.height() - height))
        card["widget"].setGeometry(x, y, width, height)
        card["widget"].raise_()

    def describe_all(self):
        """Todo o conteúdo legível dos cards, para o S.E.V.E.R.I.N.O. ler."""
        result = []
        for card in self.cards:
            widget = card["widget"]
            item = {
                "key": card["key"],
                "title": getattr(widget, "card_title", widget.accessibleName()),
                "subtitle": getattr(widget, "card_subtitle", ""),
                "texts": widget.describe() if hasattr(widget, "describe") else [],
                "geometry": [
                    widget.geometry().x(), widget.geometry().y(),
                    widget.geometry().width(), widget.geometry().height(),
                ],
            }
            result.append(item)
        return result

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.focus_key:
            return
        target = next((card for card in self.cards if card["key"] == self.focus_key), None)
        if target is None:
            return
        rect = target["widget"].geometry().adjusted(-3, -3, 3, 3)
        intensity = 0.5 + 0.5 * math.sin(self._pulse * 2 * math.pi)
        color = QColor(GREEN)
        color.setAlpha(int(80 + 150 * intensity))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(color, 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect)
        tick = 12
        painter.setPen(QPen(QColor(GREEN), 3))
        for x, y, sx, sy in (
            (rect.left(), rect.top(), 1, 1), (rect.right(), rect.top(), -1, 1),
            (rect.left(), rect.bottom(), 1, -1), (rect.right(), rect.bottom(), -1, -1),
        ):
            painter.drawLine(x, y, x + sx * tick, y)
            painter.drawLine(x, y, x, y + sy * tick)

    def sizeHint(self):
        return QSize(1600, 760)

    def minimumSizeHint(self):
        return self.minimumSize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_timer.start(40)

    def relayout(self, seed=None):
        if seed is not None:
            self.seed = int(seed)
        if not self.cards:
            return
        rng = random.Random(self.seed)
        if self.column_map:
            # Grade rígida de 3 colunas: a ordem interna é a de criação.
            columns = self.column_count
            buckets = [[] for _ in range(columns)]
            for card in self.cards:
                index = self.column_map.get(card["key"])
                if index is not None and 0 <= index < columns:
                    buckets[index].append((card, card["weight"]))
            totals = list(self.column_weights[:columns])
        else:
            ranked = []
            for card in self.cards:
                # Variação pequena o bastante para não trocar a ordem de prioridade.
                ranked.append((card, card["weight"] * rng.uniform(0.97, 1.03)))
            ranked.sort(key=lambda pair: (-pair[1], pair[0]["key"]))

            columns = max(1, min(3, len(ranked)))
            buckets = [[] for _ in range(columns)]
            totals = [0.0] * columns
            for card, weight in ranked:
                index = min(range(columns), key=lambda i: (totals[i], rng.random()))
                buckets[index].append((card, weight))
                totals[index] += weight
            rng.shuffle(buckets)
            for bucket in buckets:
                rng.shuffle(bucket)

        usable_w = max(1, self.width() - 2 * self.gap)
        usable_h = max(1, self.height() - 2 * self.gap)
        total_weight = sum(totals) or 1.0
        x = float(self.gap)
        for column_index, bucket in enumerate(buckets):
            last_column = column_index == len(buckets) - 1
            column_w = usable_w * totals[column_index] / total_weight
            if last_column:
                column_w = usable_w - (x - self.gap)
            subtotal = sum(weight for _, weight in bucket) or 1.0
            y = float(self.gap)
            for item_index, (card, weight) in enumerate(bucket):
                last_item = item_index == len(bucket) - 1
                cell_h = usable_h * weight / subtotal
                if last_item:
                    cell_h = usable_h - (y - self.gap)
                self._place(card, x, y, column_w, cell_h, rng)
                y += cell_h
            x += column_w
        self._apply_hover()

    def _place(self, card, x, y, width, height, rng):
        widget = card["widget"]
        inner = self.gap
        usable_w = max(24.0, width - 2 * inner)
        usable_h = max(24.0, height - 2 * inner)
        scale = rng.uniform(0.94, 1.0)
        final_w = usable_w * scale
        final_h = usable_h * scale
        slack_x = max(0.0, usable_w - final_w)
        slack_y = max(0.0, usable_h - final_h)
        shift_x = max(0.0, min(slack_x, slack_x / 2.0 + rng.randint(-self.jitter, self.jitter)))
        shift_y = max(0.0, min(slack_y, slack_y / 2.0 + rng.randint(-self.jitter, self.jitter)))
        geometry = QRect(
            int(x + inner + shift_x), int(y + inner + shift_y),
            int(final_w), int(final_h),
        )
        card["base_geometry"] = geometry
        widget.setGeometry(geometry)
