"""FlowLayout simples: cards fluem e quebram linha sem sobreposição.

Usado nas faixas laterais do MODO COMANDO. Diferente do mosaico antigo, não
move widgets com setGeometry: o próprio layout calcula as posições e o
QScrollArea transparente cuida do excesso vertical.
"""

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout


class FlowLayout(QLayout):
    """Layout horizontal que quebra linha quando a largura acaba."""

    def __init__(self, parent=None, margin=0, spacing=8):
        super().__init__(parent)
        self._items = []
        self._spacing = max(0, int(spacing))
        self._size_cache = {}
        self.setContentsMargins(margin, margin, margin, margin)

    def refresh(self):
        """Recalcula os hints após mudança real (conteúdo/escala), não a cada arranjo."""
        self._size_cache = {}
        self.invalidate()

    def _item_size(self, item):
        key = id(item)
        size = self._size_cache.get(key)
        if size is None:
            size = item.sizeHint()
            self._size_cache[key] = size
        return size

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientations(Qt.Horizontal | Qt.Vertical)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        margins = self.contentsMargins()
        size = QSize(margins.left() + margins.right(),
                     margins.top() + margins.bottom())
        for item in self._items:
            size = size.expandedTo(self._item_size(item))
        return size

    def _arrange(self, rect, apply=True):
        margins = self.contentsMargins()
        left = rect.x() + margins.left()
        right = rect.right() - margins.right()
        top = rect.y() + margins.top()
        x, y = left, top
        line_height = 0
        for item in self._items:
            hint = self._item_size(item)
            width = hint.width()
            height = hint.height()
            next_x = x + width
            if next_x > right and x > left:
                x = left
                y += line_height + self._spacing
                line_height = 0
                next_x = x + width
            if apply:
                item.setGeometry(QRect(QPoint(x, y), QSize(width, height)))
            x = next_x + self._spacing
            line_height = max(line_height, height)
        total = (y - top) + line_height
        return total + margins.top() + margins.bottom()
