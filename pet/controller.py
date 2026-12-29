"""桌面宠物主控制器：编排状态机、视图、窗口联动、光标互动、粒子特效、音效与陪伴系统。"""

import random
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication

from .config import Settings
from .core.behavior import Behavior, Bounds, State
from .core.companion import (
    CHASE_CAUGHT_LINES,
    CLICK_LINES,
    CLING_LINES,
    JUMP_LINES,
    WAKE_LINES,
    CompanionTracker,
    SystemMonitor,
)
from .core.cursor import CursorController
from .platform.sound import SoundPlayer
from .platform.windows import (
    Anchor,
    Rect,
    X11WindowTracker,
    active_window_class,
    find_jump_target,
    find_landing_top,
    find_snap_anchor,
    has_fullscreen_window,
    resolve_anchor,
)
from .ui.animation import SpriteSet
from .ui.bubble import Bubble
from .ui.effects import ParticleOverlay
from .ui.window import PetWindow

TICK_MS = {State.FALL: 16, State.JUMP: 16, State.WALK: 33, State.REACT: 33, State.DRAG: 50}
TICK_MS_STILL = 80
WINDOW_POLL_MS = 50
BG_POLL_MS = 1000
CHAT_INTERVAL = (75.0, 165.0)
JUMP_INTERVAL = (22.0, 48.0)


class PetController(QObject):
    """应用核心控制器，让视图、核心逻辑与平台能力彼此解耦。"""

    menu_requested = Signal(QPoint)
    sprites_changed = Signal(object)
    status_changed = Signal()

    def __init__(self, sprites: SpriteSet, settings: Settings, skins: list[tuple[str, str, Path]] | None = None):
        super().__init__()
        self.sprites = sprites
        self.settings = settings
        self.skins = skins or []
        self._skin_cache: dict[str, SpriteSet] = {sprites.id: sprites}
        self._skin_paths: dict[str, Path] = {sid: path for sid, _, path in self.skins}

        self.scale = settings.scale
        self.side = sprites.side_for(self.scale)
        self.window = PetWindow(self.side)
        self.bubble = Bubble()
        self.effects = ParticleOverlay()
        self.effects.enabled = settings.effects_enabled
        self.sound = SoundPlayer(enabled=settings.sound_enabled)
        self.tracker = X11WindowTracker()
        self.cursor = CursorController()
        self.sysmon = SystemMonitor()
        self.companion = CompanionTracker(
            affection=settings.affection,
            feeds=settings.feeds,
            hunger=settings.hunger,
            energy=settings.energy,
            first_seen=settings.first_seen,
            reminder_minutes=settings.reminder_minutes,
        )
        self.settings.first_seen = self.companion.first_seen

        self._anchor: Anchor | None = None
        self._anchor_win_left = 0.0
        self._pending_jump: tuple[Anchor, float] | None = None
        self._fall_windows: list = []
        self._active_app = ""

        self._user_hidden = False
        self._fullscreen_hidden = False
        self._shown_frame = None
        self._shown_mask = None
        self._chat_in = random.uniform(*CHAT_INTERVAL)
        self._jump_in = random.uniform(*JUMP_INTERVAL)
        self._zzz_in = 1.5
        self._sys_sample_ticks = 0

        self._screen = QGuiApplication.primaryScreen()
        if settings.x is None:
            area = self._screen.availableGeometry()
            x, y = area.center().x() - self.side // 2, area.bottom() + 1 - self.side
        else:
            x, y = settings.x, settings.y
            self._screen = self._screen_at(x, y)
        self.behavior = Behavior(
            self._bounds(), x, y, react_time=sprites.clips["react"].duration, gravity=settings.gravity
        )
        self.behavior.set_walking_enabled(settings.mode == "free")

        # 绑定视图信号
        self.window.left_clicked.connect(self._on_left_click)
        self.window.double_clicked.connect(self._on_double_click)
        self.window.drag_started.connect(self._on_drag_start)
        self.window.drag_moved.connect(self._on_drag_move)
        self.window.drag_ended.connect(self._on_drag_end)
        self.window.menu_requested.connect(self.menu_requested.emit)
        self.window.files_dropped.connect(self._on_files_dropped)
        self.window.visibility_changed.connect(self._on_visibility_changed)

        # 监听多屏与可用区域变化
        for screen in QGuiApplication.screens():
            self._watch_screen(screen)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._watch_screen)
        app.screenAdded.connect(self._refresh_bounds)
        app.screenRemoved.connect(self._refresh_bounds)

        # 定时器
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._last_tick = time.monotonic()

        self._win_timer = QTimer(self)
        self._win_timer.timeout.connect(self._poll_window)

        self._bg_timer = QTimer(self)
        self._bg_timer.timeout.connect(self._bg_poll)
        self._bg_timer.start(BG_POLL_MS)

        self._sync()

    # ---- 几何与坐标 ----

    def _watch_screen(self, screen):
        screen.availableGeometryChanged.connect(self._refresh_bounds)

    def _screen_at(self, x: float, y: float):
        center = QPoint(round(x) + self.side // 2, round(y) + self.side // 2)
        return QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()

    def _screen_rect(self) -> Rect:
        area = self._screen.availableGeometry()
        return Rect(area.left(), area.top(), area.right() + 1, area.bottom() + 1)

    def _full_screen_rect(self) -> Rect:
        geo = self._screen.geometry()
        return Rect(geo.left(), geo.top(), geo.right() + 1, geo.bottom() + 1)

    def _bounds(self) -> Bounds:
        area = self._screen.availableGeometry()
        return Bounds(area.left(), area.right() + 1 - self.side, area.bottom() + 1 - self.side, area.top())

    def _refresh_bounds(self, *_):
        self._screen = self._screen_at(self.behavior.x, self.behavior.y)
        if self._anchor is not None:
            self._poll_window()
        else:
            self.behavior.set_bounds(self._bounds())
            self._sync()

    def pet_rect(self) -> QRect:
        return QRect(round(self.behavior.x), round(self.behavior.y), self.side, self.side)

    def pet_visual_rect(self) -> QRect:
        r = self.pet_rect()
        st = self.behavior.state
        if st in (State.IDLE, State.WALK, State.REACT, State.JUMP):
            pad = self.sprites.top_pad_for(self.side)
            return QRect(r.x(), r.y() + pad, r.width(), max(1, r.height() - pad))
        if st is State.SLEEP:
            pad = max(self.sprites.top_pad_for(self.side), int(self.side * 0.45))
            return QRect(r.x(), r.y() + pad, r.width(), max(1, r.height() - pad))
        return r

    def _window_pos_and_dy(self) -> tuple[QPoint, int]:
        x, y = round(self.behavior.x), round(self.behavior.y)
        top_limit = self._screen.availableGeometry().top()
        if y < top_limit:
            return QPoint(x, top_limit), y - top_limit
        return QPoint(x, y), 0

    # ---- X11 窗口联动 ----

    def _list_windows(self):
        if not self.tracker.available:
            return []
        ignore = {int(self.window.winId())}
        for aux in (self.bubble, self.effects):
            if aux.internalWinId():
                ignore.add(int(aux.winId()))
        return self.tracker.list_windows(ignore, self._screen.devicePixelRatio())

    def _attach(self, anchor: Anchor, x: float, y: float, facing: int, win_left: float, top_bounds=None):
        self._anchor = anchor
        self._anchor_win_left = win_left
        if anchor.edge == "top":
            left, right, ground = top_bounds
            min_top = min(self._screen.availableGeometry().top(), ground)
            self.behavior.land_on(x, y, Bounds(left, right, ground, min_top))
        else:
            self.behavior.cling(x, y, facing)
        if self.window.isVisible():
            self._win_timer.start(WINDOW_POLL_MS)

    def _detach(self):
        if self._anchor is None:
            return
        self._anchor = None
        self._win_timer.stop()
        self.behavior.set_bounds(self._bounds())
        if self.behavior.state is State.CLING:
            self.behavior.uncling()

    def _poll_window(self):
        if self._anchor is None or self.behavior.state in (State.DRAG, State.JUMP):
            return
        wins = self._list_windows()
        top_pad = self.sprites.top_pad_for(self.side)
        resolved = resolve_anchor(
            wins, self._anchor, self.side, self.sprites.seam_for(self.side), self._screen_rect(), top_pad
        )
        if resolved is None:
            self._detach()
            if self.behavior.state is State.FALL:
                self._fall_windows = wins
            self._sync()
            return
        win = next(w for w in wins if w.wid == self._anchor.wid)
        if resolved.edge == "top":
            left, right, ground = resolved.top_bounds
            dx = resolved.x - self.behavior.x
            min_top = min(self._screen.availableGeometry().top(), ground)
            self.behavior.bounds = Bounds(left, right, ground, min_top)
            self.behavior.x = resolved.x
            self.behavior.y = resolved.y
            self.behavior.target_x = min(max(self.behavior.target_x + dx, left), right)
            self._anchor_win_left = win.rect.left
            self._anchor.offset = self.behavior.x - win.rect.left
        else:
            self.behavior.x = resolved.x
            self.behavior.y = resolved.y
            self.behavior.facing = resolved.facing
            self._anchor.offset = self.behavior.y - win.rect.top
        self._sync()

    def try_window_jump(self, force_announce: bool = False) -> bool:
        """尝试向附近另一个可见窗口的顶边发起抛物线跳跃。"""
        if not (self.settings.window_snap and self.tracker.available):
            return False
        if not force_announce and (not self.settings.window_jump or self.companion.pomodoro_phase == "focus"):
            return False
        if self.behavior.state not in (State.IDLE, State.WALK, State.SLEEP):
            return False
        wins = self._list_windows()
        cur_wid = self._anchor.wid if self._anchor is not None else None
        top_pad = self.sprites.top_pad_for(self.side)
        target = find_jump_target(wins, cur_wid, self.behavior.x, self.behavior.y, self.side, self._screen_rect(), top_pad)
        if target is None:
            if force_announce:
                self.say("附近没有可跳上去的悬浮窗口哦～", ms=2200)
            return False
        anchor, land_x, land_y, top_bounds, win_left = target
        left, right, ground = top_bounds
        min_top = min(self._screen.availableGeometry().top(), ground)
        new_bounds = Bounds(left, right, ground, min_top)
        dist = abs(land_x - self.behavior.x)
        arc = min(105.0, max(55.0, dist * 0.28))
        duration = min(0.65, max(0.42, 0.35 + dist / 800.0))

        self._anchor = None
        self._win_timer.stop()
        self._pending_jump = (anchor, win_left)
        self.behavior.jump_to(land_x, land_y, new_bounds, duration=duration, arc=arc)
        if force_announce or random.random() < 0.45:
            self.say(self.companion.lines.pick(JUMP_LINES), ms=1800)
        return True

    def _finish_jump_landing(self):
        if self._pending_jump is None:
            return
        anchor, _ = self._pending_jump
        self._pending_jump = None
        wins = self._list_windows()
        top_pad = self.sprites.top_pad_for(self.side)
        resolved = resolve_anchor(wins, anchor, self.side, self.sprites.seam_for(self.side), self._screen_rect(), top_pad)
        if resolved is not None:
            win = next(w for w in wins if w.wid == anchor.wid)
            self._attach(anchor, resolved.x, resolved.y, self.behavior.facing, win.rect.left, resolved.top_bounds)
        else:
            self.behavior.set_bounds(self._bounds())

    # ---- 主循环与后台轮询 ----

    def _bg_poll(self):
        now = time.monotonic()
        if self.tracker.available:
            wins = self._list_windows()
            self._active_app = active_window_class(wins)
            is_fs = self.settings.fullscreen_hide and has_fullscreen_window(wins, self._full_screen_rect())
            if is_fs and not self._fullscreen_hidden:
                self._fullscreen_hidden = True
                if self.window.isVisible():
                    self.window.hide()
            elif not is_fs and self._fullscreen_hidden:
                self._fullscreen_hidden = False
                if not self._user_hidden:
                    self.window.show()

        st = self.behavior.state
        prev_pomo = self.companion.pomodoro_phase
        events = self.companion.tick(
            BG_POLL_MS / 1000.0,
            sleeping=(st is State.SLEEP),
            active=(st in (State.WALK, State.JUMP, State.REACT)),
        )
        for ev in events:
            if self.window.isVisible():
                self.sound.play("chime")
                if ev.kind == "pomodoro_focus_done":
                    self.behavior.celebrate()
                    self.emit_particles("star", 6)
                    self.say(ev.message, ms=4500)
                else:
                    self.say(ev.message, ms=4000)
        if prev_pomo != "off" or events:
            self.status_changed.emit()

        self._sys_sample_ticks += 1
        if self._sys_sample_ticks >= 5:
            self._sys_sample_ticks = 0
            msg = self.sysmon.sample(now)
            if msg and self.window.isVisible() and self.companion.pomodoro_phase != "focus" and st is State.IDLE:
                self.say(msg, ms=3500)

    def _tick(self):
        now = time.monotonic()
        dt = min(now - self._last_tick, 0.25)
        self._last_tick = now
        prev_y = self.behavior.y
        self.behavior.update(dt)

        if self.behavior.just_landed_jump:
            self._finish_jump_landing()
        elif self._anchor is not None and self._anchor.edge == "top":
            self._anchor.offset = self.behavior.x - self._anchor_win_left
        elif self.behavior.state is State.FALL and self.settings.window_snap and self._fall_windows:
            top_pad = self.sprites.top_pad_for(self.side)
            hit = find_landing_top(
                self._fall_windows, self.behavior.x, prev_y, self.behavior.y, self.side, self._screen_rect(), top_pad
            )
            if hit is not None:
                anchor, sx, sy = hit
                resolved = resolve_anchor(
                    self._fall_windows, anchor, self.side, self.sprites.seam_for(self.side), self._screen_rect(), top_pad
                )
                if resolved is not None:
                    win = next(w for w in self._fall_windows if w.wid == anchor.wid)
                    self._fall_windows = []
                    self._attach(anchor, sx, sy, self.behavior.facing, win.rect.left, resolved.top_bounds)

        # 光标互动（抚摸 / 追鼠标 / 靠近避让）
        cur = QCursor.pos()
        vis = self.pet_visual_rect()
        act = self.cursor.update(
            self.behavior,
            self.settings.mode,
            cur.x(),
            cur.y(),
            (vis.left(), vis.top(), vis.right(), vis.bottom()),
            self.side,
            now,
            buttons_down=(QApplication.mouseButtons() != Qt.MouseButton.NoButton),
        )
        if act is not None:
            if act.kind == "pet":
                self.sound.play("purr")
                self.emit_particles("heart", 4)
                self.say(self.companion.pet())
                self.status_changed.emit()
            elif act.kind == "chase_caught":
                self.sound.play("meow")
                self.emit_particles("star", 4)
                self.companion.on_interact(1)
                self.say(self.companion.lines.pick(CHASE_CAUGHT_LINES))
                self.status_changed.emit()

        # 睡觉时定时飘出柔和的 Zzz 粒子
        if self.behavior.state is State.SLEEP:
            self._zzz_in -= dt
            if self._zzz_in <= 0:
                self._zzz_in = random.uniform(1.6, 2.4)
                self.emit_particles("zzz", 1)

        if self.behavior.state is State.IDLE and self.companion.pomodoro_phase != "focus":
            self._chat_in -= dt
            if self._chat_in <= 0:
                self.say(self.companion.lines.random_chat(self._active_app, hungry=self.companion.is_hungry))
            if self.settings.mode == "free" and self.settings.window_jump:
                self._jump_in -= dt
                if self._jump_in <= 0:
                    self._jump_in = random.uniform(*JUMP_INTERVAL)
                    self.try_window_jump()

        self._sync()

    def _sync(self):
        b = self.behavior
        name = b.state.value
        pos, draw_dy = self._window_pos_and_dy()
        if pos != self.window.pos():
            self.window.move(pos)
            if self.bubble.isVisible():
                self.bubble.follow(self.pet_visual_rect(), self._screen.availableGeometry())

        mask_key = (name, b.facing, self.side, draw_dy)
        if mask_key != self._shown_mask:
            self._shown_mask = mask_key
            mask = self.sprites.mask(name, b.facing, self.side)
            self.window.apply_mask(mask.translated(0, draw_dy) if draw_dy else mask)

        clip = self.sprites.clip_for(name)
        frame = (*mask_key, clip.index_at(b.elapsed))
        if frame != self._shown_frame:
            self._shown_frame = frame
            self.window.render_frame(clip.frames(b.facing)[frame[-1]], self.sprites.smooth, draw_dy)

        interval = TICK_MS.get(b.state, TICK_MS_STILL)
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)

    def say(self, text: str, ms: int = 2600):
        self._chat_in = random.uniform(*CHAT_INTERVAL)
        if self.window.isVisible():
            self.bubble.say(text, self.pet_visual_rect(), self._screen.availableGeometry(), ms=ms)

    def emit_particles(self, kind: str, count: int = 4):
        if self.window.isVisible():
            self.effects.burst(kind, self.pet_visual_rect(), self._screen.availableGeometry(), count=count)

    # ---- 视图交互事件处理 ----

    def _on_visibility_changed(self, shown: bool):
        if shown:
            self._last_tick = time.monotonic()
            self._timer.start()
            if self._anchor is not None:
                self._win_timer.start(WINDOW_POLL_MS)
        else:
            self._timer.stop()
            self._win_timer.stop()
            self.bubble.hide()
            self.effects.clear()
            self._pending_jump = None
            self._detach()
            self.behavior.release()
        self.status_changed.emit()

    def _on_left_click(self):
        state = self.behavior.state
        self.behavior.click()
        self.companion.on_interact(1)
        self.status_changed.emit()
        if state is State.CLING:
            self.sound.play("meow")
            self.emit_particles("heart", 2)
            self.say(self.companion.lines.pick(CLING_LINES))
        elif state is State.SLEEP:
            self.say(self.companion.lines.pick(WAKE_LINES))
        else:
            self.sound.play("meow")
            self.emit_particles("heart", 3)
            self.say(self.companion.lines.pick(CLICK_LINES))
        self._sync()

    def _on_double_click(self):
        # 双击小猫：给一点小零食惊喜，或在有相邻窗口时开心互动
        self.behavior.celebrate()
        self.sound.play("feed")
        self.emit_particles("star", 5)
        self.companion.on_interact(2)
        self.say("喵呜！双倍开心～")
        self.status_changed.emit()
        self._sync()

    def _on_drag_start(self):
        self._pending_jump = None
        self._detach()
        self.behavior.start_drag()
        self.bubble.hide()
        self.effects.clear()
        self._sync()

    def _on_drag_move(self, pos: QPoint):
        self.behavior.drag_to(pos.x() - self.side // 2, pos.y() - round(self.side * self.sprites.drag_anchor_y))
        self._sync()

    def _on_drag_end(self):
        self._screen = self._screen_at(self.behavior.x, self.behavior.y)
        if self.settings.window_snap and self.tracker.available:
            wins = self._list_windows()
            top_pad = self.sprites.top_pad_for(self.side)
            snap = find_snap_anchor(
                wins, self.behavior.x, self.behavior.y, self.side,
                self.sprites.seam_for(self.side), self._screen_rect(), top_pad=top_pad,
            )
            if snap is not None:
                anchor, sx, sy, facing = snap
                resolved = resolve_anchor(
                    wins, anchor, self.side, self.sprites.seam_for(self.side), self._screen_rect(), top_pad
                )
                if resolved is not None:
                    win = next(w for w in wins if w.wid == anchor.wid)
                    self._attach(anchor, resolved.x, resolved.y, facing, win.rect.left, resolved.top_bounds)
                    if anchor.is_side:
                        self.say(self.companion.lines.pick(CLING_LINES))
                    self._sync()
                    return
            self._fall_windows = wins
        self.behavior.set_bounds(self._bounds())
        self.behavior.release()
        self._sync()

    def _on_files_dropped(self, paths: list[str]):
        self.behavior.celebrate()
        self.sound.play("meow")
        self.emit_particles("star", 4)
        self.say(self.companion.react_to_files(paths), ms=3600)
        self.status_changed.emit()
        self._sync()

    # ---- 菜单与外部命令 ----

    def show(self):
        self.window.show()

    def set_user_hidden(self, hidden: bool):
        self._user_hidden = hidden
        if hidden:
            self.window.hide()
        elif not self._fullscreen_hidden:
            self.window.show()
        self.status_changed.emit()

    def feed_pet(self, kind: str = "fish"):
        if self._user_hidden:
            self.set_user_hidden(False)
        self.behavior.celebrate()
        self.sound.play("feed")
        self.emit_particles("star" if kind == "can" else "heart", 6 if kind == "can" else 4)
        self.say(self.companion.feed(kind), ms=3000)
        self.status_changed.emit()
        self.save()

    def toggle_nap(self):
        if self.behavior.state is State.SLEEP:
            self.behavior.wake()
            self.say(self.companion.lines.pick(WAKE_LINES))
        else:
            self._detach()
            self.behavior.nap()
            self.say("好困呀，小睡一会儿…", ms=2000)
        self.status_changed.emit()
        self._sync()

    def recenter(self):
        """一键召回到主屏幕中下方，防止多屏或角落里找不到。"""
        if self._user_hidden:
            self.set_user_hidden(False)
        self._detach()
        self._screen = QGuiApplication.primaryScreen()
        area = self._screen.availableGeometry()
        self.behavior.bounds = self._bounds()
        self.behavior.x = area.center().x() - self.side // 2
        self.behavior.y = area.bottom() + 1 - self.side
        self.behavior.target_x = self.behavior.x
        self.behavior._enter(State.IDLE)
        self.emit_particles("star", 4)
        self.say("我回来啦～")
        self._sync()
        self.save()

    def toggle_pomodoro(self):
        if self.companion.pomodoro_phase == "off":
            self.companion.start_pomodoro()
            self.sound.play("chime")
            self.say("25 分钟番茄钟开始！我安静陪你专注～", ms=3200)
        else:
            self.companion.cancel_pomodoro()
            self.say("番茄钟已取消", ms=2000)
        self.status_changed.emit()

    def set_reminder_minutes(self, minutes: int):
        self.settings.reminder_minutes = minutes
        self.companion.set_reminder_minutes(minutes)
        self.save()

    def set_mode(self, mode: str):
        self.settings.mode = mode
        self.cursor.reset()
        self.behavior.set_walking_enabled(mode == "free")
        self._sync()
        self.save()

    def _resize_keeping_feet(self, new_side: int):
        old = self.side
        self.side = new_side
        self.behavior.x += (old - self.side) / 2
        self.behavior.y += old - self.side
        self.window.setFixedSize(self.side, self.side)
        if self._anchor is not None:
            self._poll_window()
        else:
            self.behavior.set_bounds(self._bounds())

    def set_scale(self, scale: int):
        if scale == self.scale:
            return
        self.scale = self.settings.scale = scale
        self._resize_keeping_feet(self.sprites.side_for(scale))
        self._sync()
        self.save()

    def switch_skin(self, sid: str):
        if sid == self.sprites.id or sid not in self._skin_paths:
            return
        if sid not in self._skin_cache:
            self._skin_cache[sid] = SpriteSet(self._skin_paths[sid])
        sprites = self._skin_cache[sid]
        self.sprites = sprites
        self.settings.skin = sprites.id
        self.behavior.react_time = sprites.clips["react"].duration
        self._shown_mask = None
        self._shown_frame = None
        self._resize_keeping_feet(sprites.side_for(self.scale))
        self._sync()
        self.sprites_changed.emit(sprites)
        self.status_changed.emit()
        self.save()

    def set_gravity(self, enabled: bool):
        self.settings.gravity = enabled
        self.behavior.set_gravity(enabled)
        if self.behavior.state is State.FALL and self.settings.window_snap:
            self._fall_windows = self._list_windows()
        self._sync()
        self.save()

    def set_window_snap(self, enabled: bool):
        self.settings.window_snap = enabled
        if not enabled:
            self._detach()
        self._sync()
        self.save()

    def set_window_jump(self, enabled: bool):
        self.settings.window_jump = enabled
        self.save()

    def set_fullscreen_hide(self, enabled: bool):
        self.settings.fullscreen_hide = enabled
        if not enabled and self._fullscreen_hidden:
            self._fullscreen_hidden = False
            if not self._user_hidden:
                self.window.show()
        self.save()

    def set_sound_enabled(self, enabled: bool):
        self.settings.sound_enabled = enabled
        self.sound.enabled = enabled
        self.save()

    def set_effects_enabled(self, enabled: bool):
        self.settings.effects_enabled = enabled
        self.effects.enabled = enabled
        if not enabled:
            self.effects.clear()
        self.save()

    def save(self):
        pos = self.pet_rect().topLeft()
        self.settings.x, self.settings.y = pos.x(), pos.y()
        self.settings.affection = self.companion.affection
        self.settings.feeds = self.companion.feeds
        self.settings.hunger = self.companion.hunger_int
        self.settings.energy = self.companion.energy_int
        self.settings.first_seen = self.companion.first_seen
        self.settings.save()

    def shutdown(self):
        self._bg_timer.stop()
        self._timer.stop()
        self._win_timer.stop()
        self.effects.clear()
        self.save()
        self.tracker.close()
        self.sound.close()
