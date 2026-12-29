"""轻量级透明点击穿透粒子特效层（飘爱心、金色星星、睡觉 Zzz）。

仅在有粒子活跃时才显示并启动定时器，平时零 CPU 消耗。
"""

import math
import random
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPolygonF
from PySide6.QtWidgets import QWidget


@dataclass
class Particle:
    kind: str  # "heart" | "star" | "zzz"
    x: float
    y: float
    vx: float
    vy: float
    size: float
    age: float
    lifetime: float
    color: QColor
    wobble: float = 0.0
    label: str = "Z"


class ParticleOverlay(QWidget):
    WIDTH = 200
    HEIGHT = 140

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
        self.setWindowTitle("桌面宠物特效")
        self.setFixedSize(self.WIDTH, self.HEIGHT)

        self.enabled = True
        self._particles: list[Particle] = []
        self._last_t = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def _anchor(self, pet_visual: QRect, screen: QRect):
        x = pet_visual.center().x() - self.WIDTH // 2
        y = pet_visual.top() - self.HEIGHT + 36
        x = max(screen.left(), min(x, screen.right() + 1 - self.WIDTH))
        y = max(screen.top(), min(y, screen.bottom() + 1 - self.HEIGHT))
        self.move(x, y)

    def burst(self, kind: str, pet_visual: QRect, screen: QRect, count: int = 4):
        if not self.enabled:
            return
        self._anchor(pet_visual, screen)
        cx, cy = self.WIDTH / 2, self.HEIGHT - 28
        for _ in range(count):
            if kind == "heart":
                color = QColor(random.choice(["#ff5a79", "#ff758f", "#f28b94"]))
                p = Particle(
                    kind="heart",
                    x=cx + random.uniform(-34, 34),
                    y=cy + random.uniform(-10, 8),
                    vx=random.uniform(-18, 18),
                    vy=random.uniform(-68, -42),
                    size=random.uniform(7.5, 11.5),
                    age=0.0,
                    lifetime=random.uniform(0.95, 1.35),
                    color=color,
                    wobble=random.uniform(0, 6.28),
                )
            elif kind == "star":
                color = QColor(random.choice(["#ffd166", "#ffb703", "#ffe599"]))
                p = Particle(
                    kind="star",
                    x=cx + random.uniform(-42, 42),
                    y=cy + random.uniform(-14, 10),
                    vx=random.uniform(-28, 28),
                    vy=random.uniform(-80, -45),
                    size=random.uniform(6.5, 10.5),
                    age=0.0,
                    lifetime=random.uniform(0.85, 1.25),
                    color=color,
                    wobble=random.uniform(0, 6.28),
                )
            else:
                color = QColor(random.choice(["#7fa8d8", "#90b8e8"]))
                p = Particle(
                    kind="zzz",
                    x=cx + random.uniform(6, 26),
                    y=cy + random.uniform(-6, 4),
                    vx=random.uniform(8, 16),
                    vy=random.uniform(-36, -24),
                    size=random.uniform(11.0, 16.0),
                    age=0.0,
                    lifetime=random.uniform(1.4, 1.9),
                    color=color,
                    wobble=random.uniform(0, 6.28),
                    label=random.choice(["Z", "z"]),
                )
            self._particles.append(p)
        # 限制上限，防止狂点堆积过多粒子
        if len(self._particles) > 28:
            self._particles = self._particles[-28:]
        if not self.isVisible():
            self._last_t = time.monotonic()
            self.show()
            self._timer.start()
        self.update()

    def clear(self):
        self._particles.clear()
        self._timer.stop()
        self.hide()

    def _tick(self):
        now = time.monotonic()
        dt = min(now - self._last_t, 0.1)
        self._last_t = now
        alive = []
        for p in self._particles:
            p.age += dt
            if p.age < p.lifetime:
                p.x += (p.vx + math.sin(p.age * 5.0 + p.wobble) * 14.0) * dt
                p.y += p.vy * dt
                p.vy *= 0.985
                alive.append(p)
        self._particles = alive
        if not alive:
            self._timer.stop()
            self.hide()
        else:
            self.update()

    def _draw_heart(self, painter: QPainter, x: float, y: float, s: float):
        path = QPainterPath()
        path.moveTo(x, y + s * 0.35)
        path.cubicTo(x - s, y - s * 0.35, x - s * 0.55, y - s * 1.15, x, y - s * 0.4)
        path.cubicTo(x + s * 0.55, y - s * 1.15, x + s, y - s * 0.35, x, y + s * 0.35)
        painter.drawPath(path)

    def _draw_star(self, painter: QPainter, x: float, y: float, r: float):
        pts = []
        for i in range(10):
            ang = math.pi * i / 5.0 - math.pi / 2.0
            rad = r if i % 2 == 0 else r * 0.45
            pts.append(QPointF(x + rad * math.cos(ang), y + rad * math.sin(ang)))
        painter.drawPolygon(QPolygonF(pts))

    def paintEvent(self, _event):
        if not self._particles:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for pt in self._particles:
            u = pt.age / pt.lifetime
            alpha = min(1.0, u / 0.15) if u < 0.15 else max(0.0, 1.0 - (u - 0.55) / 0.45) if u > 0.55 else 1.0
            c = QColor(pt.color)
            c.setAlphaF(max(0.0, min(1.0, alpha)))
            if pt.kind == "heart":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                self._draw_heart(p, pt.x, pt.y, pt.size)
            elif pt.kind == "star":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                self._draw_star(p, pt.x, pt.y, pt.size)
            else:
                p.setPen(c)
                font = QFont("Sans", max(8, int(pt.size)))
                font.setBold(True)
                p.setFont(font)
                p.drawText(QPointF(pt.x, pt.y), pt.label)
