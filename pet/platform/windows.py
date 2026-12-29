"""X11 窗口检测与边缘吸附几何。

使用系统自带的 libX11.so.6（ctypes），不依赖外部包，也不起子进程。
返回按 Z 轴从底到顶排列的可见窗口（逻辑像素），并预留了焦点、类名与全屏状态供后续扩展。
"""

import ctypes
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
    """判断当前桌面是否存在全屏应用（视频/游戏/PPT 演示）。"""
    for win in windows:
        if win.is_fullscreen:
            return True
        if (
            win.rect.left <= full_screen.left + 2
            and win.rect.top <= full_screen.top + 2
            and win.rect.right >= full_screen.right - 2
            and win.rect.bottom >= full_screen.bottom - 2
        ):
            return True
    return False


def active_window_class(windows: list[WindowInfo]) -> str:
    for win in reversed(windows):
        if win.is_active and win.wm_class:
            return win.wm_class
    return ""


# ---- X11 查询实现（ctypes libX11）----

_IsViewable = 2
_AnyPropertyType = 0
_XA_CARDINAL = 6
_XA_STRING = 31
_XA_WINDOW = 33
_XA_ATOM = 4


class _XWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("border_width", ctypes.c_int),
        ("depth", ctypes.c_int),
        ("visual", ctypes.c_void_p),
        ("root", ctypes.c_ulong),
        ("c_class", ctypes.c_int),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int),
        ("map_state", ctypes.c_int),
        ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("screen", ctypes.c_void_p),
    ]


_XErrorHandler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


class X11WindowTracker:
    """轻量级 X11 窗口跟踪器。不可用时安全退化为空列表。"""

    def __init__(self):
        self._lib = None
        self._dpy = None
        self._root = 0
        self._atoms: dict[str, int] = {}
        try:
            lib = ctypes.CDLL("libX11.so.6")
        except OSError:
            return
        self._bind(lib)
        # 防止窗口在查询间隙关闭触发 BadWindow 导致进程退出。
        self._err_cb = _XErrorHandler(lambda _dpy, _ev: 0)
        lib.XSetErrorHandler(self._err_cb)
        dpy = lib.XOpenDisplay(None)
        if not dpy:
            return
        self._lib = lib
        self._dpy = dpy
        self._root = lib.XDefaultRootWindow(dpy)
        for name in (
            "_NET_CLIENT_LIST_STACKING",
            "_NET_CURRENT_DESKTOP",
            "_NET_WM_DESKTOP",
            "_NET_ACTIVE_WINDOW",
            "_NET_WM_STATE",
            "_NET_WM_STATE_HIDDEN",
            "_NET_WM_STATE_SHADED",
            "_NET_WM_STATE_FULLSCREEN",
            "_NET_WM_WINDOW_TYPE",
            "_NET_WM_WINDOW_TYPE_DESKTOP",
            "_NET_WM_WINDOW_TYPE_DOCK",
            "_NET_WM_WINDOW_TYPE_SPLASH",
            "_NET_WM_WINDOW_TYPE_NOTIFICATION",
            "_NET_WM_WINDOW_TYPE_UTILITY",
            "_NET_WM_WINDOW_TYPE_TOOLTIP",
            "_NET_WM_WINDOW_TYPE_MENU",
            "_NET_WM_WINDOW_TYPE_DROPDOWN_MENU",
            "_NET_WM_WINDOW_TYPE_POPUP_MENU",
            "_NET_FRAME_EXTENTS",
            "_GTK_FRAME_EXTENTS",
            "WM_CLASS",
        ):
            self._atoms[name] = lib.XInternAtom(dpy, name.encode(), False)
        self._skip_types = {
            self._atoms["_NET_WM_WINDOW_TYPE_DESKTOP"],
            self._atoms["_NET_WM_WINDOW_TYPE_DOCK"],
            self._atoms["_NET_WM_WINDOW_TYPE_SPLASH"],
            self._atoms["_NET_WM_WINDOW_TYPE_NOTIFICATION"],
            self._atoms["_NET_WM_WINDOW_TYPE_UTILITY"],
            self._atoms["_NET_WM_WINDOW_TYPE_TOOLTIP"],
            self._atoms["_NET_WM_WINDOW_TYPE_MENU"],
            self._atoms["_NET_WM_WINDOW_TYPE_DROPDOWN_MENU"],
            self._atoms["_NET_WM_WINDOW_TYPE_POPUP_MENU"],
        }

    def _bind(self, lib):
        c_vp, c_ul, c_l, c_i = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long, ctypes.c_int
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XOpenDisplay.restype = c_vp
        lib.XCloseDisplay.argtypes = [c_vp]
        lib.XDefaultRootWindow.argtypes = [c_vp]
        lib.XDefaultRootWindow.restype = c_ul
        lib.XInternAtom.argtypes = [c_vp, ctypes.c_char_p, c_i]
        lib.XInternAtom.restype = c_ul
        lib.XSetErrorHandler.argtypes = [_XErrorHandler]
        lib.XSetErrorHandler.restype = c_vp
        lib.XFree.argtypes = [c_vp]
        lib.XGetWindowAttributes.argtypes = [c_vp, c_ul, ctypes.POINTER(_XWindowAttributes)]
        lib.XGetWindowAttributes.restype = c_i
        lib.XTranslateCoordinates.argtypes = [
            c_vp, c_ul, c_ul, c_i, c_i, ctypes.POINTER(c_i), ctypes.POINTER(c_i), ctypes.POINTER(c_ul),
        ]
        lib.XTranslateCoordinates.restype = c_i
        lib.XGetWindowProperty.argtypes = [
            c_vp, c_ul, c_ul, c_l, c_l, c_i, c_ul,
            ctypes.POINTER(c_ul), ctypes.POINTER(c_i), ctypes.POINTER(c_ul),
            ctypes.POINTER(c_ul), ctypes.POINTER(c_vp),
        ]
        lib.XGetWindowProperty.restype = c_i

    @property
    def available(self) -> bool:
        return self._dpy is not None

    def close(self):
        if self._dpy and self._lib:
            self._lib.XCloseDisplay(self._dpy)
            self._dpy = None

    def _get_ulongs(self, wid: int, prop_name: str, prop_type: int = _AnyPropertyType, max_items: int = 256) -> list[int]:
        actual_type = ctypes.c_ulong()
        actual_fmt = ctypes.c_int()
        nitems = ctypes.c_ulong()
        bytes_after = ctypes.c_ulong()
        data = ctypes.c_void_p()
        rc = self._lib.XGetWindowProperty(
            self._dpy, wid, self._atoms[prop_name], 0, max_items, False, prop_type,
            ctypes.byref(actual_type), ctypes.byref(actual_fmt),
            ctypes.byref(nitems), ctypes.byref(bytes_after), ctypes.byref(data),
        )
        if rc != 0 or not data.value:
            return []
        try:
            if actual_fmt.value != 32 or nitems.value == 0:
                return []
            arr = ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))
            return [arr[i] for i in range(nitems.value)]
        finally:
            self._lib.XFree(data)

    def _get_wm_class(self, wid: int) -> str:
        actual_type = ctypes.c_ulong()
        actual_fmt = ctypes.c_int()
        nitems = ctypes.c_ulong()
        bytes_after = ctypes.c_ulong()
        data = ctypes.c_void_p()
        rc = self._lib.XGetWindowProperty(
            self._dpy, wid, self._atoms["WM_CLASS"], 0, 64, False, _XA_STRING,
            ctypes.byref(actual_type), ctypes.byref(actual_fmt),
            ctypes.byref(nitems), ctypes.byref(bytes_after), ctypes.byref(data),
        )
        if rc != 0 or not data.value:
            return ""
        try:
            raw = ctypes.string_at(data.value, nitems.value)
            parts = [p.decode("utf-8", errors="ignore") for p in raw.split(b"\x00") if p]
            return parts[-1] if parts else ""
        finally:
            self._lib.XFree(data)

    def list_windows(self, ignore_wids: set[int] | None = None, dpr: float = 1.0) -> list[WindowInfo]:
        if not self._dpy:
            return []
        ignore = ignore_wids or set()
        cur_desk = self._get_ulongs(self._root, "_NET_CURRENT_DESKTOP", _XA_CARDINAL, 1)
        desktop = cur_desk[0] if cur_desk else 0
        active_list = self._get_ulongs(self._root, "_NET_ACTIVE_WINDOW", _XA_WINDOW, 1)
        active_wid = active_list[0] if active_list else 0
        wids = self._get_ulongs(self._root, "_NET_CLIENT_LIST_STACKING", _XA_WINDOW, 512)

        hidden_atom = self._atoms["_NET_WM_STATE_HIDDEN"]
        shaded_atom = self._atoms["_NET_WM_STATE_SHADED"]
        fs_atom = self._atoms["_NET_WM_STATE_FULLSCREEN"]

        result: list[WindowInfo] = []
        attrs = _XWindowAttributes()
        rx, ry, child = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong()

        for wid in wids:
            if wid in ignore:
                continue
            wdesk = self._get_ulongs(wid, "_NET_WM_DESKTOP", _XA_CARDINAL, 1)
            if wdesk and wdesk[0] not in (desktop, 0xFFFFFFFF):
                continue
            wtypes = self._get_ulongs(wid, "_NET_WM_WINDOW_TYPE", _XA_ATOM, 16)
            if any(t in self._skip_types for t in wtypes):
                continue
            states = set(self._get_ulongs(wid, "_NET_WM_STATE", _XA_ATOM, 32))
            if hidden_atom in states or shaded_atom in states:
                continue
            if not self._lib.XGetWindowAttributes(self._dpy, wid, ctypes.byref(attrs)):
                continue
            if attrs.map_state != _IsViewable or attrs.width <= 1 or attrs.height <= 1:
                continue
            if not self._lib.XTranslateCoordinates(
                self._dpy, wid, self._root, 0, 0, ctypes.byref(rx), ctypes.byref(ry), ctypes.byref(child)
            ):
                continue

            left, top = float(rx.value), float(ry.value)
            right, bottom = left + attrs.width, top + attrs.height

            # 服务端装饰（标题栏）位于客户区外侧；GTK 客户端阴影位于客户区内侧。
            gtk_ext = self._get_ulongs(wid, "_GTK_FRAME_EXTENTS", _XA_CARDINAL, 4)
            if len(gtk_ext) == 4:
                left += gtk_ext[0]
                right -= gtk_ext[1]
                top += gtk_ext[2]
                bottom -= gtk_ext[3]
            else:
                net_ext = self._get_ulongs(wid, "_NET_FRAME_EXTENTS", _XA_CARDINAL, 4)
                if len(net_ext) == 4:
                    left -= net_ext[0]
                    right += net_ext[1]
                    top -= net_ext[2]
                    bottom += net_ext[3]

            if right <= left or bottom <= top:
                continue
            inv = 1.0 / dpr if dpr > 0 else 1.0
            result.append(
                WindowInfo(
                    wid=wid,
                    rect=Rect(left * inv, top * inv, right * inv, bottom * inv),
                    wm_class=self._get_wm_class(wid),
                    is_active=(wid == active_wid),
                    is_fullscreen=(fs_atom in states),
                )
            )
        return result
