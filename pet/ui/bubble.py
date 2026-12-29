"""宠物头顶的文字气泡：带指向小三角、长文本自动换行和平滑淡出，鼠标完全穿透。"""

import time

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygon
from PySide6.QtWidgets import QWidget


class Bubble(QWidget):
    PAD_X = 12
    PAD_Y = 8
    TAIL = 7
    GAP = 6
    MAX_WIDTH = 230
    FADE_MS = 350

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("桌面宠物气泡")

        self.text = ""
        self._tail_on_top = False
        self._tail_x = 40
        self._hide_at = 0.0
        self._fade_start = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._step_fade)

    def say(self, text: str, pet: QRect, screen: QRect, ms: int = 2600):
        self.text = text
        metrics = self.fontMetrics()
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter)
        bounds = metrics.boundingRect(QRect(0, 0, self.MAX_WIDTH, 200), flags, text)
        w = max(48, bounds.width() + 2 * self.PAD_X + 4)
        h = max(24, bounds.height() + 2 * self.PAD_Y) + self.TAIL
        self.resize(w, h)

        now = time.monotonic()
        self._hide_at = now + ms / 1000.0
        self._fade_start = max(now, self._hide_at - self.FADE_MS / 1000.0)
        self.setWindowOpacity(1.0)
        self.follow(pet, screen)
        self.show()
        self.update()
        self._timer.start()

    def follow(self, pet: QRect, screen: QRect):
        x = pet.center().x() - self.width() // 2
        y = pet.top() - self.height() - self.GAP
        self._tail_on_top = False
        if y < screen.top():
            y = pet.bottom() + self.GAP
            self._tail_on_top = True
        x = max(screen.left(), min(x, screen.right() + 1 - self.width()))
        y = max(screen.top(), min(y, screen.bottom() + 1 - self.height()))
        self._tail_x = max(16, min(self.width() - 16, pet.center().x() - x))
        self.move(x, y)

    def _step_fade(self):
        now = time.monotonic()
        if now >= self._hide_at:
            self._timer.stop()
            self.hide()
            self.setWindowOpacity(1.0)
            return
        if now >= self._fade_start:
            alpha = max(0.0, (self._hide_at - now) / (self.FADE_MS / 1000.0))
            self.setWindowOpacity(alpha)

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()
        self.setWindowOpacity(1.0)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.TAIL
        body = (
            QRect(1, t, self.width() - 2, self.height() - t - 1)
            if self._tail_on_top
            else QRect(1, 1, self.width() - 2, self.height() - t - 1)
        )

        # 圆角主体 + 指向小三角合并绘制，保证描边连续。
        path = QPainterPath()
        path.addRoundedRect(body.toRectF(), 9.0, 9.0)
        tx = self._tail_x
        if self._tail_on_top:
            tri = QPolygon([QPoint(tx - 6, t + 1), QPoint(tx, 1), QPoint(tx + 6, t + 1)])
        else:
            by = body.bottom()
            tri = QPolygon([QPoint(tx - 6, by), QPoint(tx, self.height() - 1), QPoint(tx + 6, by)])
        tri_path = QPainterPath()
        tri_path.addPolygon(tri)
        shape = path.united(tri_path)

        p.setPen(QPen(QColor("#4a2c2a"), 1.8))
        p.setBrush(QColor("#fffaf0"))
        p.drawPath(shape)

        p.setPen(QColor("#3a2422"))
        text_rect = body.adjusted(self.PAD_X - 2, self.PAD_Y - 2, -(self.PAD_X - 2), -(self.PAD_Y - 2))
        p.drawText(text_rect, int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter), self.text)
