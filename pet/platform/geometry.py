"""窗口边缘吸附、遮挡、落脚与跳跃的纯几何计算，不依赖 Qt / X11。"""

from dataclasses import dataclass

# ---- 窗口与吸附数据结构（纯几何，不依赖 Qt / X11，便于单元测试）----


@dataclass(frozen=True)
class Rect:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top

    def contains(self, x: float, y: float, margin: float = 0.0) -> bool:
        return (self.left + margin) <= x <= (self.right - margin) and (self.top + margin) <= y <= (self.bottom - margin)


@dataclass(frozen=True)
class WindowInfo:
    wid: int
    rect: Rect
    wm_class: str = ""
    is_active: bool = False
    is_fullscreen: bool = False


@dataclass
class Anchor:
    """宠物当前附着的窗口边。

    edge:
      - "top": 站在窗口顶边上，offset = pet.x - win.left
      - "left_in" / "left_out": 扒在窗口左边（内侧探头朝右 / 外侧探头朝左），offset = pet.y - win.top
      - "right_in" / "right_out": 扒在窗口右边（内侧探头朝左 / 外侧探头朝右），offset = pet.y - win.top
    """

    wid: int
    edge: str
    offset: float

    @property
    def is_side(self) -> bool:
        return self.edge != "top"


SNAP_DISTANCE = 52.0
TOP_SNAP_ABOVE = 48.0
TOP_SNAP_BELOW = 64.0
MIN_EDGE_RATIO = 0.55
TOP_ROOM_SLACK = 8.0


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if hi < lo else min(max(val, lo), hi)


def is_point_occluded(windows: list[WindowInfo], index: int, x: float, y: float) -> bool:
    """检查窗口列表中 index 之上的窗口是否盖住了 (x, y)。"""
    for above in windows[index + 1 :]:
        if above.rect.contains(x, y, margin=2.0):
            return True
    return False


def _top_bounds_for(win: WindowInfo, side: float, screen: Rect, top_pad: float = 0.0) -> tuple[float, float, float] | None:
    """计算站在窗口顶边时的 (left, right, y)，空间不够返回 None。"""
    r = win.rect
    if r.width < side * MIN_EDGE_RATIO:
        return None
    y = r.top - side
    # 只需要猫的可见头顶（y + top_pad）不撞进系统顶栏即可，画布顶部的透明留白可在绘制时抵消。
    if y + top_pad < screen.top - TOP_ROOM_SLACK or r.top > screen.bottom:
        return None
    left = max(screen.left, r.left)
    right = min(screen.right - side, r.right - side)
    if right < left - 4.0:
        return None
    if right < left:
        left = right = (left + right) / 2
    return left, right, y


def _side_pose(edge: str, win: WindowInfo, y: float, side: float, seam: float, screen: Rect) -> tuple[int, float, float] | None:
    """计算扒在窗口左右边时的 (facing, x, y)，空间不够返回 None。"""
    r = win.rect
    if r.height < side * MIN_EDGE_RATIO:
        return None
    if edge == "left_in":
        facing, x = 1, r.left - seam
    elif edge == "left_out":
        facing, x = -1, r.left - side + seam
        if x < screen.left - seam:
            return None
    elif edge == "right_in":
        facing, x = -1, r.right - side + seam
    elif edge == "right_out":
        facing, x = 1, r.right - seam
        if x + side > screen.right + seam:
            return None
    else:
        return None
    # 贴边爪子允许轻微跨出屏幕可用区（最多 seam），但主体不能跑出屏幕。
    if x < screen.left - seam - 2 or x + side > screen.right + seam + 2:
        return None
    y_min = max(screen.top, r.top)
    y_max = min(screen.bottom - side, r.bottom - side)
    if y_max < y_min - 4.0:
        return None
    ny = _clamp(y, y_min, max(y_min, y_max))
    return facing, x, ny


def find_snap_anchor(
    windows: list[WindowInfo],
    x: float,
    y: float,
    side: float,
    seam: float,
    screen: Rect,
    snap_dist: float = SNAP_DISTANCE,
    top_pad: float = 0.0,
) -> tuple[Anchor, float, float, int] | None:
    """松手时从所有未被遮挡的窗口边里选最近的一条。返回 (Anchor, x, y, facing)。"""
    cx = x + side / 2
    cy = y + side / 2
    # 收集所有可见候选边：(距离, -层级, Anchor, sx, sy, facing)，优先距离近、同距离优先上层窗口。
    candidates: list[tuple[float, int, Anchor, float, float, int]] = []

    for idx in range(len(windows) - 1, -1, -1):
        win = windows[idx]
        r = win.rect

        # 1. 顶边站立（允许脚底略高于顶边或垂进标题栏内）
        tb = _top_bounds_for(win, side, screen, top_pad)
        if tb is not None and (r.left - 16) <= cx <= (r.right + 16):
            delta = (y + side) - r.top
            if -TOP_SNAP_ABOVE <= delta <= TOP_SNAP_BELOW:
                left, right, sy = tb
                sx = _clamp(x, left, right)
                contact_x = _clamp(sx + side / 2, r.left + 4, r.right - 4)
                if not is_point_occluded(windows, idx, contact_x, r.top + 4):
                    candidates.append((abs(delta), -idx, Anchor(win.wid, "top", sx - r.left), sx, sy, 1))

        # 2. 左边 / 右边扒着（以猫中心 cx 及左右边综合测距，消除拖到窗口边正上方时的盲区）
        if r.top <= cy <= r.bottom:
            d_left = min(abs(cx - r.left), abs((x + seam) - r.left), abs((x + side - seam) - r.left))
            if d_left <= snap_dist and not is_point_occluded(windows, idx, r.left + 4, _clamp(cy, r.top + 4, r.bottom - 4)):
                edges = ("left_out", "left_in") if cx < r.left else ("left_in",)
                for edge in edges:
                    pose = _side_pose(edge, win, y, side, seam, screen)
                    if pose is not None:
                        facing, sx, sy = pose
                        candidates.append((d_left, -idx, Anchor(win.wid, edge, sy - r.top), sx, sy, facing))
                        break

            d_right = min(abs(cx - r.right), abs((x + side - seam) - r.right), abs((x + seam) - r.right))
            if d_right <= snap_dist and not is_point_occluded(windows, idx, r.right - 4, _clamp(cy, r.top + 4, r.bottom - 4)):
                edges = ("right_out", "right_in") if cx > r.right else ("right_in",)
                for edge in edges:
                    pose = _side_pose(edge, win, y, side, seam, screen)
                    if pose is not None:
                        facing, sx, sy = pose
                        candidates.append((d_right, -idx, Anchor(win.wid, edge, sy - r.top), sx, sy, facing))
                        break

    if not candidates:
        return None
    _, _, anchor, sx, sy, facing = min(candidates, key=lambda c: (c[0], c[1]))
    return anchor, sx, sy, facing


def find_landing_top(
    windows: list[WindowInfo],
    x: float,
    prev_y: float,
    new_y: float,
    side: float,
    screen: Rect,
    top_pad: float = 0.0,
) -> tuple[Anchor, float, float] | None:
    """开启重力下落时，检测脚底是否落到了某个可见窗口的顶边上。"""
    cx = x + side / 2
    for idx in range(len(windows) - 1, -1, -1):
        win = windows[idx]
        r = win.rect
        if not (r.left <= cx <= r.right):
            continue
        if prev_y + side <= r.top + 6 and new_y + side >= r.top:
            tb = _top_bounds_for(win, side, screen, top_pad)
            if tb is None:
                continue
            left, right, sy = tb
            sx = _clamp(x, left, right)
            if not is_point_occluded(windows, idx, _clamp(sx + side / 2, r.left + 4, r.right - 4), r.top + 4):
                return Anchor(win.wid, "top", sx - r.left), sx, sy
    return None


@dataclass(frozen=True)
class AnchorState:
    edge: str
    x: float
    y: float
    facing: int | None = None
    top_bounds: tuple[float, float, float] | None = None  # (left, right, ground)


def resolve_anchor(
    windows: list[WindowInfo],
    anchor: Anchor,
    side: float,
    seam: float,
    screen: Rect,
    top_pad: float = 0.0,
) -> AnchorState | None:
    """根据最新窗口列表刷新吸附位置；窗口关闭、最小化、变太小或被挡住时返回 None。"""
    idx = next((i for i, w in enumerate(windows) if w.wid == anchor.wid), None)
    if idx is None:
        return None
    win = windows[idx]
    r = win.rect

    if anchor.edge == "top":
        tb = _top_bounds_for(win, side, screen, top_pad)
        if tb is None:
            return None
        left, right, sy = tb
        sx = _clamp(r.left + anchor.offset, left, right)
        contact_x = _clamp(sx + side / 2, r.left + 4, r.right - 4)
        if is_point_occluded(windows, idx, contact_x, r.top + 4):
            return None
        return AnchorState("top", sx, sy, top_bounds=tb)

    pose = _side_pose(anchor.edge, win, r.top + anchor.offset, side, seam, screen)
    if pose is None:
        return None
    facing, sx, sy = pose
    contact_x = r.left + 4 if anchor.edge.startswith("left") else r.right - 4
    contact_y = _clamp(sy + side / 2, r.top + 4, r.bottom - 4)
    if is_point_occluded(windows, idx, contact_x, contact_y):
        return None
    return AnchorState(anchor.edge, sx, sy, facing=facing)


def find_jump_target(
    windows: list[WindowInfo],
    current_wid: int | None,
    x: float,
    y: float,
    side: float,
    screen: Rect,
    top_pad: float = 0.0,
    max_dx: float = 340.0,
    max_dy: float = 260.0,
) -> tuple[Anchor, float, float, tuple[float, float, float], float] | None:
    """寻找附近可跳上去的另一个可见窗口顶边。

    返回 (Anchor, land_x, land_y, top_bounds, win_left) 或 None。
    """
    candidates: list[tuple[float, Anchor, float, float, tuple[float, float, float], float]] = []
    for idx in range(len(windows) - 1, -1, -1):
        win = windows[idx]
        if win.wid == current_wid:
            continue
        tb = _top_bounds_for(win, side, screen, top_pad)
        if tb is None:
            continue
        left, right, land_y = tb
        dy = land_y - y
        if abs(dy) > max_dy:
            continue
        # 选目标窗口顶边上离当前位置最近的可落脚点，并稍微往里缩一点避免踩空。
        inset = min(24.0, max(0.0, (right - left) / 4))
        land_x = _clamp(x, left + inset, right - inset)
        dx = abs(land_x - x)
        # 距离太近（几乎垂直重叠）或太远都不跳。
        if dx < 36.0 and abs(dy) < 40.0:
            continue
        if dx > max_dx:
            continue
        contact_x = _clamp(land_x + side / 2, win.rect.left + 4, win.rect.right - 4)
        if is_point_occluded(windows, idx, contact_x, win.rect.top + 4):
            continue
        dist = (dx * dx + dy * dy) ** 0.5
        candidates.append((dist, Anchor(win.wid, "top", land_x - win.rect.left), land_x, land_y, tb, win.rect.left))

    if not candidates:
        return None
    _, anchor, land_x, land_y, tb, win_left = min(candidates, key=lambda c: c[0])
    return anchor, land_x, land_y, tb, win_left


def has_fullscreen_window(windows: list[WindowInfo], full_screen: Rect) -> bool:
    """full_screen 这块屏幕上，最上层的窗口是否为全屏应用（视频/游戏/PPT 演示）。

    其他显示器上的全屏、以及已经被别的窗口盖住的全屏都不算。
    """
    cx = (full_screen.left + full_screen.right) / 2
    cy = (full_screen.top + full_screen.bottom) / 2
    for win in reversed(windows):
        r = win.rect
        if not r.contains(cx, cy):
            continue
        covers = (
            r.left <= full_screen.left + 2
            and r.top <= full_screen.top + 2
            and r.right >= full_screen.right - 2
            and r.bottom >= full_screen.bottom - 2
        )
        return win.is_fullscreen or covers
    return False


def active_window_class(windows: list[WindowInfo]) -> str:
    for win in reversed(windows):
        if win.is_active and win.wm_class:
            return win.wm_class
    return ""
