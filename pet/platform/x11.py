"""X11 窗口查询：用系统自带的 libX11.so.6（ctypes），不依赖外部包，也不起子进程。"""

import ctypes

from .geometry import Rect, WindowInfo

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
        # 窗口类名和类型创建后基本不变，按窗口缓存，减少 X11 往返。值为 (是否跳过, 类名)。
        self._static: dict[int, tuple[bool, str]] = {}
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

        self._static = {w: v for w, v in self._static.items() if w in wids}
        result: list[WindowInfo] = []
        attrs = _XWindowAttributes()
        rx, ry, child = ctypes.c_int(), ctypes.c_int(), ctypes.c_ulong()

        for wid in wids:
            if wid in ignore:
                continue
            wdesk = self._get_ulongs(wid, "_NET_WM_DESKTOP", _XA_CARDINAL, 1)
            if wdesk and wdesk[0] not in (desktop, 0xFFFFFFFF):
                continue
            if wid not in self._static:
                wtypes = self._get_ulongs(wid, "_NET_WM_WINDOW_TYPE", _XA_ATOM, 16)
                self._static[wid] = (any(t in self._skip_types for t in wtypes), self._get_wm_class(wid))
            skip, wm_class = self._static[wid]
            if skip:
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
                    wm_class=wm_class,
                    is_active=(wid == active_wid),
                    is_fullscreen=(fs_atom in states),
                )
            )
        return result
