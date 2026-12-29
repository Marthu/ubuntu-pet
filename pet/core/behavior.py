"""宠物的状态机与物理移动，不依赖 Qt。坐标是窗口左上角的逻辑像素。"""

import random
from dataclasses import dataclass
from enum import Enum


class State(Enum):
    IDLE = "idle"
    WALK = "walk"
    SLEEP = "sleep"
    REACT = "react"
    DRAG = "drag"
    FALL = "fall"
    CLING = "cling"
    JUMP = "jump"


@dataclass
class Bounds:
    """左上角坐标允许的范围，ground 是站在地面时的 y。"""

    left: float
    right: float
    ground: float
    top: float = 0


class Behavior:
    WALK_SPEED = 60.0
    GRAVITY = 2400.0
    MAX_FALL_SPEED = 1600.0
    IDLE_RANGE = (3.0, 9.0)
    MIN_WALK = 40.0
    SLEEP_AFTER = 180.0
    NAP_RANGE = (150.0, 360.0)
    MAX_THROW = 1500.0
    MIN_THROW = 250.0

    def __init__(self, bounds: Bounds, x: float, y: float, react_time: float = 1.0, rng=None, gravity=False):
        self.rng = rng or random.Random()
        self.react_time = react_time
        self.walking_enabled = True
        self.auto_wake = True  # 睡够了自己醒；原地休息模式下关闭
        self.sleep_after = self.SLEEP_AFTER
        self.speed_scale = 1.0  # 生病时走得慢
        self.gravity = gravity  # 关闭时停在松手的高度，打开时落到地面
        self.facing = 1
        self.x, self.y = x, y
        self.fall_speed = 0.0
        self.throw_vx = 0.0
        self.since_interaction = 0.0
        self.target_x = x
        self._walk_speed_mult = 1.0
        self._jump_start = (x, y)
        self._jump_end = (x, y)
        self._jump_bounds = bounds
        self._jump_duration = 0.5
        self._jump_arc = 70.0
        self.just_landed_jump = False

        self.set_bounds(bounds)
        self._enter(State.FALL if gravity and self.y < bounds.ground else State.IDLE)

    def _enter(self, state: State):
        self.state = state
        self.elapsed = 0.0
        if state is State.IDLE:
            self.idle_time = self.rng.uniform(*self.IDLE_RANGE)
            self._walk_speed_mult = 1.0
        elif state is State.SLEEP:
            self.nap_time = self.rng.uniform(*self.NAP_RANGE)
        elif state is State.FALL:
            self.fall_speed = 0.0
            self.throw_vx = 0.0

    def set_bounds(self, bounds: Bounds):
        """屏幕或大小变化时调用。拖动、扒边或跳跃中不改位置，脱离后再修正。"""
        self.bounds = bounds
        if getattr(self, "state", None) in (State.DRAG, State.CLING, State.JUMP):
            return
        self._clamp()
        self.target_x = min(max(self.target_x, bounds.left), bounds.right)
        if getattr(self, "state", None) not in (None, State.FALL):
            self._fall_if_needed()

    def _fall_if_needed(self):
        if self.gravity and self.y < self.bounds.ground:
            self._enter(State.FALL)

    def _clamp(self):
        self.x = min(max(self.x, self.bounds.left), self.bounds.right)
        self.y = min(max(self.y, self.bounds.top), self.bounds.ground)

    def set_walking_enabled(self, enabled: bool):
        self.walking_enabled = enabled
        if not enabled and self.state is State.WALK:
            self._enter(State.IDLE)

    def set_gravity(self, enabled: bool):
        self.gravity = enabled
        if self.state in (State.DRAG, State.CLING, State.JUMP):
            return
        if enabled:
            self._fall_if_needed()
        elif self.state is State.FALL:
            self._enter(State.IDLE)

    def cling(self, x: float, y: float, facing: int):
        self.since_interaction = 0.0
        self.x, self.y = x, y
        self.facing = 1 if facing >= 0 else -1
        self._enter(State.CLING)

    def uncling(self):
        if self.state is not State.CLING:
            return
        self._clamp()
        self._enter(State.FALL if self.gravity and self.y < self.bounds.ground else State.IDLE)

    def land_on(self, x: float, y: float, bounds: Bounds):
        """落到某个支撑面（如窗口顶边）上并恢复待机。"""
        self.since_interaction = 0.0
        self.bounds = bounds
        self.x, self.y = x, y
        self.target_x = x
        self._clamp()
        self._enter(State.IDLE)

    def jump_to(self, target_x: float, target_y: float, new_bounds: Bounds, duration: float = 0.52, arc: float = 65.0):
        """沿平滑抛物线跳到另一个支撑面（例如相邻窗口顶边）。"""
        self._jump_start = (self.x, self.y)
        self._jump_end = (target_x, target_y)
        self._jump_bounds = new_bounds
        self._jump_duration = max(0.2, duration)
        self._jump_arc = max(25.0, arc)
        self.just_landed_jump = False
        if abs(target_x - self.x) > 1.0:
            self.facing = 1 if target_x > self.x else -1
        self._enter(State.JUMP)

    def cancel_jump(self, bounds: Bounds):
        """跳跃途中被打断：停在当前位置并恢复到给定范围。"""
        if self.state is State.JUMP:
            self._enter(State.IDLE)
            self.set_bounds(bounds)

    def walk_to(self, target_x: float, speed_mult: float = 1.0):
        """主动走到指定水平位置（供追鼠标/避让模式使用）。"""
        if self.state not in (State.IDLE, State.WALK, State.SLEEP):
            return
        tx = min(max(target_x, self.bounds.left), self.bounds.right)
        if abs(tx - self.x) < 4.0:
            return
        self.since_interaction = 0.0
        self.target_x = tx
        self.facing = 1 if tx > self.x else -1
        self._walk_speed_mult = max(0.5, speed_mult)
        if self.state is not State.WALK:
            self._enter(State.WALK)

    def nap(self):
        """手动哄睡。"""
        if self.state in (State.IDLE, State.WALK, State.REACT):
            self._enter(State.SLEEP)

    def wake(self):
        """手动叫醒。"""
        self.since_interaction = 0.0
        if self.state is State.SLEEP:
            self._enter(State.IDLE)

    def celebrate(self):
        """抚摸、投喂、抓到鼠标或番茄钟完成时的开心反应。"""
        self.since_interaction = 0.0
        if self.state in (State.IDLE, State.WALK, State.SLEEP):
            self._enter(State.REACT)

    def click(self):
        self.since_interaction = 0.0
        if self.state is State.SLEEP:
            self._enter(State.IDLE)
        elif self.state in (State.IDLE, State.WALK):
            self._enter(State.REACT)

    def start_drag(self):
        self.since_interaction = 0.0
        self._enter(State.DRAG)

    def drag_to(self, x: float, y: float):
        if self.state is State.DRAG:
            self.x, self.y = x, y

    def release(self, vx: float = 0.0, vy: float = 0.0):
        """松手。开启重力时带着松手速度飞出去，否则停在原地。"""
        if self.state is not State.DRAG:
            return
        self.since_interaction = 0.0
        self._clamp()
        self._enter(State.FALL if self.gravity else State.IDLE)
        if self.gravity and (vx * vx + vy * vy) ** 0.5 >= self.MIN_THROW:
            self.throw_vx = min(max(vx, -self.MAX_THROW), self.MAX_THROW)
            self.fall_speed = min(max(vy, -self.MAX_THROW), self.MAX_FALL_SPEED)
            if abs(self.throw_vx) > 1.0:
                self.facing = 1 if self.throw_vx > 0 else -1

    def update(self, dt: float):
        self.just_landed_jump = False
        self.elapsed += dt
        self.since_interaction += dt
        if self.state is State.IDLE:
            if self.since_interaction >= self.sleep_after:
                self._enter(State.SLEEP)
            elif self.elapsed >= self.idle_time:
                self._start_walk()
        elif self.state is State.SLEEP:
            if self.auto_wake and self.elapsed >= self.nap_time:
                self.wake()
        elif self.state is State.WALK:
            self._walk(dt)
        elif self.state is State.REACT:
            if self.elapsed >= self.react_time:
                self._enter(State.IDLE)
        elif self.state is State.FALL:
            self._fall(dt)
        elif self.state is State.JUMP:
            self._jump()

    def _start_walk(self):
        b = self.bounds
        spans = []
        if self.x - self.MIN_WALK >= b.left:
            spans.append((b.left, self.x - self.MIN_WALK))
        if self.x + self.MIN_WALK <= b.right:
            spans.append((self.x + self.MIN_WALK, b.right))
        if not self.walking_enabled or not spans:
            self._enter(State.IDLE)
            return
        self.target_x = self.rng.uniform(*self.rng.choice(spans))
        self.facing = 1 if self.target_x > self.x else -1
        self._walk_speed_mult = 1.0
        self._enter(State.WALK)

    def _walk(self, dt: float):
        step = self.WALK_SPEED * self._walk_speed_mult * self.speed_scale * dt
        if abs(self.target_x - self.x) <= step:
            self.x = self.target_x
            self._enter(State.IDLE)
        else:
            self.x += step * self.facing

    def _fall(self, dt: float):
        self.fall_speed = min(self.fall_speed + self.GRAVITY * dt, self.MAX_FALL_SPEED)
        self.y += self.fall_speed * dt
        if self.y < self.bounds.top:
            self.y = self.bounds.top
            self.fall_speed = max(0.0, self.fall_speed)
        if self.throw_vx:
            self.x += self.throw_vx * dt
            if not self.bounds.left <= self.x <= self.bounds.right:  # 撞到屏幕边弹回
                self.x = min(max(self.x, self.bounds.left), self.bounds.right)
                self.throw_vx *= -0.5
                self.facing = -self.facing
        if self.y >= self.bounds.ground:
            self.y = self.bounds.ground
            self._enter(State.IDLE)

    def _jump(self):
        u = min(1.0, self.elapsed / self._jump_duration)
        x0, y0 = self._jump_start
        x1, y1 = self._jump_end
        self.x = x0 + (x1 - x0) * u
        self.y = y0 + (y1 - y0) * u - 4.0 * self._jump_arc * u * (1.0 - u)
        if u >= 1.0:
            self.bounds = self._jump_bounds
            self.x, self.y = x1, y1
            self.target_x = x1
            self._clamp()
            self.just_landed_jump = True
            self._enter(State.IDLE)
