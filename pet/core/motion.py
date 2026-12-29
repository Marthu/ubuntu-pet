"""拖拽松手速度与毛线球的滚动、弹跳，不依赖 Qt。"""

import math
from collections import deque
from dataclasses import dataclass


class DragTrail:
    """记录拖拽轨迹，算出松手前约 0.1 秒的平均速度；停顿后再松手视为没有甩。"""

    WINDOW_SEC = 0.1

    def __init__(self):
        self._points: deque[tuple[float, float, float]] = deque(maxlen=12)

    def clear(self):
        self._points.clear()

    def add(self, now: float, x: float, y: float):
        self._points.append((now, x, y))

    def velocity(self, now: float) -> tuple[float, float]:
        recent = [p for p in self._points if now - p[0] <= self.WINDOW_SEC]
        if len(recent) < 2 or recent[-1][0] - recent[0][0] < 0.01:
            return 0.0, 0.0
        (t0, x0, y0), (t1, x1, y1) = recent[0], recent[-1]
        return (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)


@dataclass(frozen=True)
class PlayArea:
    """球能到达的范围，floor 是小猫脚下的高度。"""

    left: float
    top: float
    right: float
    floor: float


class RollingBall:
    """x、y 是球心。"""

    GRAVITY = 1800.0
    MAX_SPEED = 1500.0
    FLOOR_BOUNCE = 0.55
    WALL_BOUNCE = 0.6
    FRICTION = 240.0
    MIN_BOUNCE = 90.0  # 落地速度低于它就不再弹起

    def __init__(self, radius: float):
        self.radius = radius
        self.x = self.y = 0.0
        self.vx = self.vy = 0.0
        self.angle = 0.0  # 度
        self.age = 0.0  # 松手后经过的时间

    def clamp(self, x: float, y: float, area: PlayArea) -> tuple[float, float]:
        r = self.radius
        return (
            max(area.left + r, min(x, area.right - r)),
            max(area.top + r, min(y, area.floor - r)),
        )

    def throw(self, vx: float, vy: float):
        limit = self.MAX_SPEED
        self.vx = max(-limit, min(vx, limit))
        self.vy = max(-limit, min(vy, limit))
        self.age = 0.0

    def stop(self):
        self.vx = self.vy = 0.0

    def on_floor(self, area: PlayArea) -> bool:
        return self.y >= area.floor - self.radius - 0.5

    def resting(self, area: PlayArea) -> bool:
        return self.on_floor(area) and self.vx == 0 and self.vy == 0

    def update(self, dt: float, area: PlayArea):
        self.age += dt
        if not self.on_floor(area) or self.vy < 0:
            self.vy += self.GRAVITY * dt
        before = self.x
        want_x, want_y = self.x + self.vx * dt, self.y + self.vy * dt
        self.x, self.y = self.clamp(want_x, want_y, area)
        if self.x != want_x:
            self.vx *= -self.WALL_BOUNCE
        if want_y < self.y:  # 顶到上沿
            self.vy = max(0.0, self.vy)
        elif self.on_floor(area) and self.vy >= 0:
            self.y = area.floor - self.radius
            self.vy = -self.vy * self.FLOOR_BOUNCE if self.vy > self.MIN_BOUNCE else 0.0
            slow = self.FRICTION * dt
            self.vx = 0.0 if abs(self.vx) <= slow else self.vx - math.copysign(slow, self.vx)
        self.angle = (self.angle + math.degrees((self.x - before) / self.radius)) % 360


class YarnChase:
    """小猫追球的规则：松手后追，球慢下来且够得着时扑住，然后等下一次。"""

    CATCH_SPEED = 380.0
    HEAD_START = 0.45  # 刚松手的球不会立刻被扑住

    def __init__(self):
        self.chasing = False

    def thrown(self):
        self.chasing = True

    def grabbed(self):
        self.chasing = False

    def step(self, ball: RollingBall, pet_center: float, side: float, area: PlayArea) -> str | None:
        """返回 "run"（追过去）、"caught"（扑住了）或 None。"""
        if not self.chasing:
            return None
        low = ball.y >= area.floor - side * 0.6
        # 球贴着墙时小猫的中心到不了球心，所以够得着的距离取半个身位
        near = abs(ball.x - pet_center) <= side * 0.5
        if near and low and abs(ball.vx) <= self.CATCH_SPEED and ball.age >= self.HEAD_START:
            self.chasing = False
            return "caught"
        return None if near else "run"
