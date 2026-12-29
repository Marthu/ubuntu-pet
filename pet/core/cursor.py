"""光标交互策略：抚摸、追鼠标、靠近自动避让（纯逻辑，零 Qt 依赖）。"""

from dataclasses import dataclass

from .behavior import Behavior, State
from .companion import PettingDetector


@dataclass(frozen=True)
class CursorAction:
    kind: str  # "pet" | "chase_caught" | "dodge"


class CursorController:
    """根据当前互动模式和光标坐标驱动行为，并返回需要表现的事件。"""

    def __init__(self, petting: PettingDetector | None = None):
        self.petting = petting or PettingDetector()
        self._chasing = False
        self._chase_react_until = 0.0
        self._dodge_cooldown = 0.0

    def reset(self):
        self.petting.reset()
        self._chasing = False

    def update(
        self,
        behavior: Behavior,
        mode: str,
        cursor_x: float,
        cursor_y: float,
        vis_rect: tuple[float, float, float, float],  # (left, top, right, bottom)
        side: float,
        now: float,
        buttons_down: bool = False,
    ) -> CursorAction | None:
        st = behavior.state
        if st in (State.DRAG, State.FALL, State.JUMP) or buttons_down:
            self.petting.reset()
            return None

        vl, vt, vr, vb = vis_rect
        vcx, vcy = (vl + vr) / 2, (vt + vb) / 2
        inside = (vl <= cursor_x <= vr) and (vt <= cursor_y <= vb)

        # 1. 抚摸（摸头）：除避让模式外，在可见猫身内来回轻扫触发开心反应
        if mode != "dodge":
            if self.petting.feed(cursor_x, inside, now):
                behavior.celebrate()
                return CursorAction("pet")

        # 2. 追鼠标（逗猫模式）
        if mode == "chase" and st in (State.IDLE, State.WALK):
            pet_cx = behavior.x + side / 2
            dx = cursor_x - pet_cx
            dy = abs(cursor_y - vcy)
            if dy <= 280:
                if abs(dx) <= 34:
                    if self._chasing and now >= self._chase_react_until:
                        self._chasing = False
                        self._chase_react_until = now + 5.0
                        behavior.celebrate()
                        return CursorAction("chase_caught")
                elif abs(dx) <= 440:
                    self._chasing = True
                    behavior.walk_to(cursor_x - side / 2, speed_mult=1.55)
                else:
                    self._chasing = False
            else:
                self._chasing = False

        # 3. 靠近自动避让（工作不挡按钮）
        elif mode == "dodge" and st in (State.IDLE, State.WALK, State.SLEEP):
            near = (vl - 18 <= cursor_x <= vr + 18) and (vt - 18 <= cursor_y <= vb + 18)
            if near and now >= self._dodge_cooldown:
                b = behavior.bounds
                step = side + 36
                pref = -1 if cursor_x >= vcx else 1
                room_pref = (behavior.x - b.left) if pref < 0 else (b.right - behavior.x)
                room_alt = (b.right - behavior.x) if pref < 0 else (behavior.x - b.left)
                direction = pref if room_pref >= 55 or room_pref >= room_alt else -pref
                behavior.walk_to(behavior.x + direction * step, speed_mult=2.4)
                self._dodge_cooldown = now + 0.6
                return CursorAction("dodge")

        return None
