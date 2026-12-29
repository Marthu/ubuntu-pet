"""酸奶碗和勺子：两个透明小窗口。按住勺子拖动去㧟酸奶，喂到猫嘴边；右键收起。"""

from collections.abc import Callable

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QRadialGradient,
    QRegion,
)
from PySide6.QtWidgets import QWidget

from ..core.feeding import SpoonFeeding

IDLE_CLOSE_MS = 120_000

FLAGS = (
    Qt.WindowType.Tool
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.WindowDoesNotAcceptFocus
    | Qt.WindowType.NoDropShadowWindowHint
)


class _Prop(QWidget):
    """可以拖动的透明小道具。"""

    grabbed = Signal()
    moved = Signal()
    released = Signal()
    dismissed = Signal()

    def __init__(self, title: str):
        super().__init__(None, FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(title)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._grip: QPoint | None = None
        self.place = QPoint()  # 期望位置；窗口管理器可能延迟或限制实际移动

    @property
    def held(self) -> bool:
        return self._grip is not None

    def put(self, pos: QPoint):
        self.place = pos
        self.move(pos)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.dismissed.emit()
        elif event.button() == Qt.MouseButton.LeftButton:
            self._grip = event.globalPosition().toPoint() - self.place
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.grabbed.emit()

    def mouseMoveEvent(self, event):
        if self._grip is not None:
            self.put(event.globalPosition().toPoint() - self._grip)
            self.moved.emit()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._grip is not None:
            self.let_go()
            self.released.emit()

    def let_go(self):
        self._grip = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)


class BowlWindow(_Prop):
    def __init__(self):
        super().__init__("酸奶碗")
        self.level = 1.0

    def set_width(self, width: int):
        self.setFixedSize(width, round(width * 0.68))

    def opening(self) -> QRectF:
        w, h = self.width(), self.height()
        return QRectF(w * 0.05, h * 0.10, w * 0.90, h * 0.42)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        rim = self.opening()
        mid = rim.center().y()

        body = QPainterPath(QPointF(rim.left(), mid))
        body.cubicTo(w * 0.09, h * 0.80, w * 0.27, h * 0.95, w * 0.36, h * 0.95)
        body.lineTo(w * 0.64, h * 0.95)
        body.cubicTo(w * 0.73, h * 0.95, w * 0.91, h * 0.80, rim.right(), mid)
        body.closeSubpath()
        glaze = QLinearGradient(0, 0, w, 0)
        glaze.setColorAt(0.0, QColor("#6f9fc8"))
        glaze.setColorAt(0.35, QColor("#b9d7ee"))
        glaze.setColorAt(1.0, QColor("#5c8bb5"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glaze)
        p.drawPath(body)
        p.setBrush(QColor("#dcebf7"))
        p.drawEllipse(rim)

        inner = rim.adjusted(w * 0.035, h * 0.035, -w * 0.035, -h * 0.035)
        p.setBrush(QColor("#8fb2cf"))
        p.drawEllipse(inner)
        if self.level <= 0:
            return
        # 酸奶越少，液面越低越小；超出碗口的部分被前沿挡住
        clip = QPainterPath()
        clip.addEllipse(inner)
        p.setClipPath(clip)
        used = 1.0 - self.level
        surface = inner.adjusted(w * 0.16 * used, 0, -w * 0.16 * used, 0).translated(0, inner.height() * 0.5 * used)
        cream = QRadialGradient(surface.center(), surface.width() / 2)
        cream.setColorAt(0.0, QColor("#ffffff"))
        cream.setColorAt(1.0, QColor("#f3ead9"))
        p.setBrush(cream)
        p.drawEllipse(surface)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(214, 200, 176, 150), max(1.0, w * 0.015)))
        swirl = surface.adjusted(
            surface.width() * 0.24, surface.height() * 0.24, -surface.width() * 0.24, -surface.height() * 0.24
        )
        p.drawArc(swirl, 30 * 16, 250 * 16)


class SpoonWindow(_Prop):
    def __init__(self):
        super().__init__("酸奶勺")
        self.loaded = False
        self.direction = 1  # 1：勺头朝左、柄朝右上；-1：镜像

    def setup(self, size: int, direction: int):
        self.direction = direction
        self.setFixedSize(size, size)
        # 比画出来的勺子宽一圈，好按住，也不会裁到边缘
        stroker = QPainterPathStroker()
        stroker.setWidth(max(16.0, size * 0.20))
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        line = QPainterPath(self.tip())
        line.lineTo(self._handle_end())
        area = stroker.createStroke(line)
        head = QPainterPath()
        head.addEllipse(self.tip(), size * 0.20, size * 0.20)
        self.setMask(QRegion(area.united(head).toFillPolygon().toPolygon()))

    def _x(self, u: float) -> float:
        return self.width() * (u if self.direction > 0 else 1.0 - u)

    def tip(self) -> QPointF:
        return QPointF(self._x(0.22), self.height() * 0.78)

    def _handle_end(self) -> QPointF:
        return QPointF(self._x(0.90), self.height() * 0.10)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s, tip = self.width(), self.tip()
        for color, width in (("#8d6238", 0.075), ("#c99a62", 0.05)):
            p.setPen(QPen(QColor(color), s * width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(tip, self._handle_end())
        p.setPen(QPen(QColor("#8d6238"), s * 0.018))
        p.setBrush(QColor("#c99a62"))
        p.drawEllipse(tip, s * 0.155, s * 0.115)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#a87843"))
        p.drawEllipse(tip, s * 0.115, s * 0.075)
        if self.loaded:
            top = tip - QPointF(0, s * 0.035)
            p.setPen(QPen(QColor("#e2d6c0"), s * 0.012))
            p.setBrush(QColor("#fffdf8"))
            p.drawEllipse(top, s * 0.125, s * 0.095)
            p.drawEllipse(top - QPointF(s * 0.015, s * 0.06), s * 0.065, s * 0.05)


class YogurtTable(QObject):
    """一次喂酸奶的过程，管理碗、勺子和规则。"""

    eaten = Signal(bool)  # 参数：整碗是否吃完
    scooped = Signal()
    closed = Signal()

    def __init__(self, mouth: Callable[[], tuple[float, float] | None]):
        super().__init__()
        self._mouth = mouth
        self._reach = 20.0
        self._screen = QRect()
        self.active = False
        self.rules = SpoonFeeding()
        self.bowl = BowlWindow()
        self.spoon = SpoonWindow()
        self.spoon.grabbed.connect(self._touch)
        self.spoon.moved.connect(self._spoon_moved)
        self.spoon.released.connect(self._spoon_released)
        self.bowl.grabbed.connect(self._touch)
        self.bowl.moved.connect(self._rest_spoon)
        for prop in (self.bowl, self.spoon):
            prop.dismissed.connect(self.close)
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(IDLE_CLOSE_MS)
        self._idle.timeout.connect(self._idle_timeout)

    def open(self, pet: QRect, facing: int, screen: QRect) -> int:
        """把碗摆在猫面前；那一侧放不下就换另一侧。返回碗在猫的哪一侧。"""
        side = pet.width()
        self.rules = SpoonFeeding()
        self._screen = screen
        self._reach = max(16.0, side * 0.14)
        self.bowl.set_width(round(side * 0.72))
        width = self.bowl.width()

        def left_for(direction: int) -> int:
            return round(pet.x() + side * 0.98) if direction > 0 else round(pet.x() + side * 0.02) - width

        def fits(direction: int) -> bool:
            return screen.left() <= left_for(direction) and left_for(direction) + width <= screen.right() + 1

        direction = facing if fits(facing) or not fits(-facing) else -facing
        x = max(screen.left(), min(left_for(direction), screen.right() + 1 - width))
        y = pet.y() + side - self.bowl.height()
        self.bowl.put(QPoint(x, max(screen.top(), min(y, screen.bottom() + 1 - self.bowl.height()))))
        self.spoon.setup(round(side * 0.62), direction)
        self._rest_spoon()
        self._refresh()
        self.active = True
        self.bowl.show()
        self.spoon.show()
        self.spoon.raise_()
        self._touch()
        return direction

    def close(self):
        if not self.active:
            return
        self.active = False
        self._idle.stop()
        for prop in (self.spoon, self.bowl):
            prop.let_go()
            prop.hide()
        self.closed.emit()

    def tip(self) -> QPointF:
        return QPointF(self.spoon.place) + self.spoon.tip()

    def _touch(self):
        self._idle.start()

    def _idle_timeout(self):
        if self.spoon.held or self.bowl.held:
            self._touch()
        else:
            self.close()

    def _rest_spoon(self):
        """勺子放在碗的外侧；那边没地方就悬在碗的正上方。"""
        bowl = QRectF(self.bowl.geometry())
        bowl.moveTopLeft(QPointF(self.bowl.place))
        size = self.spoon.width()
        gap = size * 0.24
        x = bowl.right() + gap if self.spoon.direction > 0 else bowl.left() - gap
        spot = QPointF(x, bowl.bottom() - size * 0.16) - self.spoon.tip()
        if not self._screen.left() <= spot.x() <= self._screen.right() + 1 - size:
            spot = QPointF(bowl.center().x(), bowl.top() - size * 0.16) - self.spoon.tip()
            spot.setX(max(self._screen.left(), min(spot.x(), self._screen.right() + 1 - size)))
        self.spoon.put(spot.toPoint())

    def _refresh(self):
        self.bowl.level = self.rules.level
        self.spoon.loaded = self.rules.loaded
        self.bowl.update()
        self.spoon.update()

    def _spoon_moved(self):
        tip = self.tip()
        rim = self.bowl.opening().translated(QPointF(self.bowl.place))
        box = (rim.left(), rim.top(), rim.right(), rim.bottom())
        event = self.rules.move((tip.x(), tip.y()), box, self._mouth(), self._reach)
        if event is None:
            return
        self._refresh()
        if event == "scooped":
            self.scooped.emit()
            return
        finished = self.rules.finished
        self.eaten.emit(finished)
        if finished:
            self.close()

    def _spoon_released(self):
        self.rules.put_down()
        self._refresh()
        self._rest_spoon()
        self._touch()
