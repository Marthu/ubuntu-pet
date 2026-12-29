"""宠物与其他窗口的联动：吸附、跟随、下落着陆、跨窗口跳跃。

不依赖 Qt；窗口列表和几何信息由外部传入，可以用假数据做单元测试。
"""

from collections.abc import Callable
from dataclasses import dataclass

from ..core.behavior import Behavior, Bounds, State
from .geometry import (
    Anchor,
    AnchorState,
    Rect,
    WindowInfo,
    find_jump_target,
    find_landing_top,
    find_snap_anchor,
    resolve_anchor,
)


@dataclass(frozen=True)
class PetGeometry:
    side: int
    seam: int  # 扒窗时爪子越过窗口边的宽度
    top_pad: int  # 画面顶部透明留白
    screen: Rect  # 当前屏幕可用区
    bounds: Bounds  # 没有附着窗口时的活动范围


class WindowLink:
    def __init__(
        self,
        behavior: Behavior,
        list_windows: Callable[[], list[WindowInfo]],
        geometry: Callable[[], PetGeometry],
    ):
        self.behavior = behavior
        self.anchor: Anchor | None = None
        self._list_windows = list_windows
        self._geometry = geometry
        self._win_left = 0.0
        self._pending_jump: Anchor | None = None
        self._fall_windows: list[WindowInfo] = []

    def _resolve(self, windows: list[WindowInfo], anchor: Anchor) -> AnchorState | None:
        g = self._geometry()
        return resolve_anchor(windows, anchor, g.side, g.seam, g.screen, g.top_pad)

    def _top_bounds(self, top_bounds: tuple[float, float, float]) -> Bounds:
        left, right, ground = top_bounds
        return Bounds(left, right, ground, min(self._geometry().screen.top, ground))

    def _attach(self, windows: list[WindowInfo], anchor: Anchor, facing: int) -> bool:
        pose = self._resolve(windows, anchor)
        if pose is None:
            return False
        self.anchor = anchor
        self._win_left = next(w.rect.left for w in windows if w.wid == anchor.wid)
        self._fall_windows = []
        if anchor.is_side:
            self.behavior.cling(pose.x, pose.y, facing)
        else:
            self.behavior.land_on(pose.x, pose.y, self._top_bounds(pose.top_bounds))
        return True

    def detach(self):
        """离开当前窗口，恢复屏幕范围。"""
        if self.anchor is None:
            return
        self.anchor = None
        self.behavior.set_bounds(self._geometry().bounds)
        self.behavior.uncling()

    def cancel(self):
        """中断一切联动，包括正在进行的跳跃（召回或关闭吸附时）。"""
        self.detach()
        self.cancel_jump()

    def cancel_jump(self):
        if self._pending_jump is not None:
            self._pending_jump = None
            self.behavior.cancel_jump(self._geometry().bounds)

    def start_drag(self):
        self._pending_jump = None
        self.detach()

    def snap(self) -> bool:
        """松手时吸附到最近的窗口边。没吸上时记下窗口，供下落途中着陆。"""
        g, b = self._geometry(), self.behavior
        windows = self._list_windows()
        hit = find_snap_anchor(windows, b.x, b.y, g.side, g.seam, g.screen, top_pad=g.top_pad)
        if hit is not None and self._attach(windows, hit[0], hit[3]):
            return True
        self._fall_windows = windows
        return False

    def prepare_fall(self):
        self._fall_windows = self._list_windows()

    def poll(self) -> bool:
        """跟随附着的窗口，返回这次位置是否有变化。"""
        b = self.behavior
        if self.anchor is None or b.state in (State.DRAG, State.JUMP):
            return False
        windows = self._list_windows()
        pose = self._resolve(windows, self.anchor)
        if pose is None:
            self.detach()
            self._fall_windows = windows if b.state is State.FALL else []
            return True
        win = next(w for w in windows if w.wid == self.anchor.wid)
        dx, dy = pose.x - b.x, pose.y - b.y
        b.x, b.y = pose.x, pose.y
        if self.anchor.is_side:
            b.facing = pose.facing
            self.anchor.offset = b.y - win.rect.top
        else:
            b.bounds = self._top_bounds(pose.top_bounds)
            b.target_x = min(max(b.target_x + dx, b.bounds.left), b.bounds.right)
            self._win_left = win.rect.left
            self.anchor.offset = b.x - win.rect.left
        return abs(dx) > 0.5 or abs(dy) > 0.5

    def jump(self) -> bool:
        """跳到附近另一个窗口的顶边。没有合适目标时返回 False。"""
        g, b = self._geometry(), self.behavior
        windows = self._list_windows()
        current = self.anchor.wid if self.anchor else None
        target = find_jump_target(windows, current, b.x, b.y, g.side, g.screen, g.top_pad)
        if target is None:
            return False
        anchor, x, y, top_bounds, _ = target
        dist = abs(x - b.x)
        self.anchor = None
        self._pending_jump = anchor
        b.jump_to(
            x,
            y,
            self._top_bounds(top_bounds),
            duration=min(0.65, max(0.42, 0.35 + dist / 800.0)),
            arc=min(105.0, max(55.0, dist * 0.28)),
        )
        return True

    def after_update(self, prev_y: float):
        """每次 behavior.update() 之后调用：处理跳跃落地、窗口上走动和下落着陆。"""
        b = self.behavior
        if b.just_landed_jump and self._pending_jump is not None:
            anchor, self._pending_jump = self._pending_jump, None
            if not self._attach(self._list_windows(), anchor, b.facing):
                b.set_bounds(self._geometry().bounds)
        elif self.anchor is not None and not self.anchor.is_side:
            self.anchor.offset = b.x - self._win_left
        elif b.state is State.FALL and self._fall_windows:
            g = self._geometry()
            hit = find_landing_top(self._fall_windows, b.x, prev_y, b.y, g.side, g.screen, g.top_pad)
            if hit is not None:
                self._attach(self._fall_windows, hit[0], b.facing)
