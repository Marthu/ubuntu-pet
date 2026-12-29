"""毛线球：按住拖动，甩出去会滚动和反弹；右键收起。"""

import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient, QRegion

from ..core.motion import DragTrail, PlayArea, RollingBall, YarnChase
from .prop import IDLE_CLOSE_MS, Prop

FRAME_MS = 16


class BallWindow(Prop):
    def __init__(self):
        super().__init__("毛线球")
        self.angle = 0.0
        self.limit: Callable[[QPoint], QPoint] = lambda pos: pos

    def set_diameter(self, size: int):
        self.setFixedSize(size, size)
        self.setMask(QRegion(0, 0, size, size, QRegion.RegionType.Ellipse))

    def put(self, pos: QPoint):
        super().put(self.limit(pos))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        ball = QRectF(s * 0.04, s * 0.04, s * 0.92, s * 0.92)
        shade = QRadialGradient(QPointF(s * 0.38, s * 0.32), s * 0.7)
        shade.setColorAt(0.0, QColor("#ff9aa8"))
        shade.setColorAt(1.0, QColor("#cf4560"))
        p.setPen(QPen(QColor("#a93650"), s * 0.03))
        p.setBrush(shade)
        p.drawEllipse(ball)

        clip = QPainterPath()
        clip.addEllipse(ball.adjusted(s * 0.03, s * 0.03, -s * 0.03, -s * 0.03))
        p.setClipPath(clip)
        p.translate(s / 2, s / 2)
        p.rotate(self.angle)
        p.setBrush(Qt.BrushStyle.NoBrush)
        # 三组不同方向的线圈，转起来能看出滚动
        for turn, color in ((0, "#ffc2cb"), (62, "#b93c57"), (124, "#ffb0bc")):
            p.save()
            p.rotate(turn)
            p.setPen(QPen(QColor(color), s * 0.028))
            for offset in (-0.24, -0.12, 0.0, 0.12, 0.24):
                p.drawArc(QRectF(-s * 0.55, s * (offset - 0.12), s * 1.1, s * 0.34), 20 * 16, 140 * 16)
            p.restore()


class YarnToy(QObject):
    """一次玩毛线球的过程，管理球的窗口、物理和追球规则。"""

    closed = Signal()

    def __init__(self, area: Callable[[], PlayArea]):
        super().__init__()
        self._area = area
        self.active = False
        self.ball = RollingBall(20.0)
        self.chase = YarnChase()
        self.window = BallWindow()
        self.window.limit = self._limit
        self._trail = DragTrail()
        self.window.grabbed.connect(self._grabbed)
        self.window.moved.connect(self._dragged)
        self.window.released.connect(self._released)
        self.window.dismissed.connect(self.close)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._step)
        self._last = 0.0
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(IDLE_CLOSE_MS)
        self._idle.timeout.connect(self._idle_timeout)

    @property
    def held(self) -> bool:
        return self.window.held

    def open(self, pet: QRect, facing: int):
        """球从小猫面前落下来。"""
        size = max(24, round(pet.width() * 0.30))
        self.window.set_diameter(size)
        self.ball = RollingBall(size / 2)
        self.chase = YarnChase()
        self.ball.x, self.ball.y = self.ball.clamp(
            pet.center().x() + facing * pet.width() * 0.85, pet.center().y(), self._area()
        )
        self.active = True
        self._show_ball()
        self.window.show()
        self.window.raise_()
        self._run()
        self._idle.start()

    def close(self):
        if not self.active:
            return
        self.active = False
        self._timer.stop()
        self._idle.stop()
        self.window.let_go()
        self.window.hide()
        self.closed.emit()

    def pet_step(self, pet_center: float, side: float) -> str | None:
        """小猫每次更新时调用。脚下的窗口移动后，球也要跟着动。"""
        area = self._area()
        if not self.held and not self._timer.isActive():
            if not self.ball.resting(area) or self.ball.clamp(self.ball.x, self.ball.y, area) != (self.ball.x, self.ball.y):
                self._run()
        event = self.chase.step(self.ball, pet_center, side, area)
        if event == "caught":
            self.ball.stop()
        return event

    def _limit(self, pos: QPoint) -> QPoint:
        r = self.ball.radius
        x, y = self.ball.clamp(pos.x() + r, pos.y() + r, self._area())
        return QPoint(round(x - r), round(y - r))

    def _show_ball(self):
        r = self.ball.radius
        self.window.put(QPoint(round(self.ball.x - r), round(self.ball.y - r)))
        if self.window.angle != self.ball.angle:
            self.window.angle = self.ball.angle
            self.window.update()

    def _run(self):
        self._last = time.monotonic()
        self._timer.start()

    def _step(self):
        now = time.monotonic()
        dt, self._last = min(now - self._last, 0.05), now
        area = self._area()
        self.ball.update(dt, area)
        self._show_ball()
        if self.ball.resting(area):
            self._timer.stop()

    def _grabbed(self):
        self._timer.stop()
        self._idle.start()
        self.ball.stop()
        self.chase.grabbed()
        self._trail.clear()

    def _dragged(self):
        self.ball.x = self.window.place.x() + self.ball.radius
        self.ball.y = self.window.place.y() + self.ball.radius
        self._trail.add(time.monotonic(), self.ball.x, self.ball.y)

    def _released(self):
        self.ball.throw(*self._trail.velocity(time.monotonic()))
        self.chase.thrown()
        self._idle.start()
        self._run()

    def _idle_timeout(self):
        if self.held or self.chase.chasing:
            self._idle.start()
        else:
            self.close()
