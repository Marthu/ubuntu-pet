"""桌面宠物主控制器：编排状态机、视图、窗口联动、光标互动、粒子特效、音效与陪伴系统。"""

import datetime
import random
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QRegion
from PySide6.QtWidgets import QApplication

from .config import Settings, load_life, save_life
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
from .core.motion import DragTrail, PlayArea
from .core.reminders import ReminderBook
from .life_controller import LifeController
from .platform.geometry import Rect, active_window_class, has_fullscreen_window
from .platform.link import PetGeometry, WindowLink
from .platform.sound import SoundPlayer
from .platform.x11 import X11WindowTracker
from .ui.animation import SKIN_ERRORS, SpriteSet
from .ui.bubble import Bubble
from .ui.desk import prop_rect
from .ui.effects import ParticleOverlay
from .ui.window import PetWindow
from .ui.yarn import YarnToy
from .ui.yogurt import YogurtTable

TICK_MS = {State.FALL: 16, State.JUMP: 16, State.WALK: 33, State.REACT: 33, State.DRAG: 50}
TICK_MS_STILL = 80
WINDOW_POLL_MS = 120  # 趴在窗口上但窗口没动
FOLLOW_POLL_MS = 33  # 窗口正在移动
BG_POLL_MS = 1000
AUTOSAVE_SEC = 60.0
THROW_SPEED = 700.0
LICK_SEC = 1.3
YARN_RUN_SPEED = 3.4  # 相对散步速度的倍数
CHAT_INTERVAL = (75.0, 165.0)
JUMP_INTERVAL = (22.0, 48.0)


class PetController(QObject):
    """应用核心控制器，让视图、核心逻辑与平台能力彼此解耦。"""

    menu_requested = Signal(QPoint)
    sprites_changed = Signal(object)
    status_changed = Signal()
    notified = Signal(str)  # 宠物不可见时，把提醒交给系统通知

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
        self.yogurt = YogurtTable(self._mouth_pos)
        self.yarn = YarnToy(self._yarn_area)
        self._yarn_floor = 0.0
        self._lick_until = 0.0
        self.sound = SoundPlayer(enabled=settings.sound_enabled)
        self.tracker = X11WindowTracker()
        self.cursor = CursorController()
        self.sysmon = SystemMonitor()
        self.life = LifeController(self, load_life(settings))
        self.companion = CompanionTracker(
            affection=self.life.model.affection,
            feeds=self.life.model.feeds,
            first_seen=self.life.model.first_seen,
            reminder_minutes=settings.reminder_minutes,
        )

        self.reminders = ReminderBook.load(settings.reminders)
        self._missed: list[str] = []
        self._drag_trail = DragTrail()
        self._last_follow = 0.0
        self._last_bg = self._last_save = time.monotonic()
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
            self._bounds(), x, y, react_time=sprites.clip_for("react").duration, gravity=settings.gravity
        )
        self.link = WindowLink(self.behavior, self._list_windows, self._geometry)
        self._apply_mode()
        self.life.apply_condition()
        self.window.setWindowOpacity(settings.opacity / 100)
        self.window.set_click_through(settings.click_through)

        self.yogurt.scooped.connect(lambda: self.say("啊——张嘴等着啦", ms=1500))
        self.yogurt.eaten.connect(self._on_yogurt_eaten)
        self.yogurt.closed.connect(self._on_toy_closed)
        self.yarn.closed.connect(self._on_toy_closed)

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
        if self.link.anchor is not None:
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

    # ---- 窗口联动 ----

    def _list_windows(self):
        if not self.tracker.available:
            return []
        ignore = {int(self.window.winId())}
        for aux in (self.bubble, self.effects, self.yogurt.bowl, self.yogurt.spoon, self.yarn.window, self.life.tag):
            if aux.internalWinId():
                ignore.add(int(aux.winId()))
        return self.tracker.list_windows(ignore, self._screen.devicePixelRatio())

    def _geometry(self) -> PetGeometry:
        return PetGeometry(
            side=self.side,
            seam=self.sprites.seam_for(self.side),
            top_pad=self.sprites.top_pad_for(self.side),
            screen=self._screen_rect(),
            bounds=self._bounds(),
        )

    def _poll_window(self):
        now = time.monotonic()
        if self.link.poll():
            self._last_follow = now
        interval = FOLLOW_POLL_MS if now - self._last_follow < 1.0 else WINDOW_POLL_MS
        if self._win_timer.interval() != interval:
            self._win_timer.setInterval(interval)
        self._sync()

    def try_window_jump(self, force_announce: bool = False) -> bool:
        """跳到附近窗口的顶边。force_announce 表示用户主动点的，跳不了要说明原因。"""
        focus = self.companion.pomodoro_phase == "focus"
        if not force_announce and (not self.settings.window_jump or focus or self.life.busy or self.life.sick):
            return False
        reason = ""
        if not (self.settings.window_snap and self.tracker.available):
            reason = "先在“窗口互动”里打开吸附，我才能跳哦"
        elif self.behavior.state in (State.DRAG, State.FALL, State.JUMP):
            reason = "等我站稳再跳～"
        elif self.life.busy:
            reason = "正忙着呢，忙完再跳～"
        elif self.life.sick:
            reason = "身体不舒服，跳不动…"
        elif not self.link.jump():
            reason = "附近没有可跳上去的悬浮窗口哦～"
        if reason:
            if force_announce:
                self.say(reason, ms=2200)
            return False
        if force_announce or random.random() < 0.45:
            self.say(self.companion.lines.pick(JUMP_LINES), ms=1800)
        self._sync()
        return True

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
        elapsed, self._last_bg = now - self._last_bg, now
        events = self.companion.tick(elapsed)
        self.life.tick(min(elapsed, 5.0))  # 休眠或卡住的时间不算
        for ev in events:
            if ev.kind == "pomodoro_focus_done":
                coins = self.life.on_focus_end(completed=True)
                if coins:
                    ev.message += f"\n元宝 +{coins}"
                if self.window.isVisible():
                    self.behavior.celebrate()
                    self.emit_particles("star", 6)
        due = self.reminders.pop_due(datetime.datetime.now())
        self.notify([ev.message for ev in events] + due)
        if prev_pomo != "off" or events:
            self.status_changed.emit()
        if due or now - self._last_save >= AUTOSAVE_SEC:
            self.save()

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

        self.link.after_update(prev_y)

        working = self.life.busy and not self.playing
        if self.yogurt.active:
            self._wait_for_spoon()
        elif self.yarn.active:
            self._chase_yarn()
        elif working:
            self.behavior.since_interaction = 0.0  # 上课打工时不自己睡着
            self._update_cursor_play(now, "still")  # 能摸，但不追鼠标也不避让
        else:
            self._update_cursor_play(now, self.settings.mode)

        # 睡觉时定时飘出柔和的 Zzz 粒子
        if self.behavior.state is State.SLEEP:
            self._zzz_in -= dt
            if self._zzz_in <= 0:
                self._zzz_in = random.uniform(1.6, 2.4)
                self.emit_particles("zzz", 1)

        idle = self.behavior.state is State.IDLE and not self.playing
        if idle and self.companion.pomodoro_phase != "focus":
            self._chat_in -= dt
            if self._chat_in <= 0:
                stats = self.life.model.stats
                self.say(self.life.chatter() if working else self.companion.lines.random_chat(
                    self._active_app, hungry=stats.hungry, sick=self.life.sick, uncomfortable=stats.uncomfortable,
                    bored=stats.bored,
                ))
            if self.settings.mode == "free" and self.settings.window_jump and not working:
                self._jump_in -= dt
                if self._jump_in <= 0:
                    self._jump_in = random.uniform(*JUMP_INTERVAL)
                    self.try_window_jump()

        self._sync()

    def _update_cursor_play(self, now: float, mode: str):
        """光标互动：抚摸、追鼠标、靠近避让。"""
        cur = QCursor.pos()
        vis = self.pet_visual_rect()
        act = self.cursor.update(
            self.behavior,
            mode,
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
                self.life.model.stats.change(mood=1)
                self.say(self.companion.pet())
                self.status_changed.emit()
            elif act.kind == "chase_caught":
                self.sound.play("meow")
                self.emit_particles("star", 4)
                self.companion.on_interact(1)
                self.say(self.companion.lines.pick(CHASE_CAUGHT_LINES))
                self.status_changed.emit()

    def _sync(self):
        b = self.behavior
        name = b.state.value
        pos, draw_dy = self._window_pos_and_dy()
        if pos != self.window.pos():
            self.window.move(pos)
            if self.life.tag.isVisible():
                self.life.follow_tag()
            if self.bubble.isVisible():
                self.bubble.follow(self._bubble_anchor(), self._screen.availableGeometry())

        prop = self.life.prop()
        mask_key = (name, b.facing, self.side, draw_dy, prop)
        if mask_key != self._shown_mask:
            self._shown_mask = mask_key
            mask = self.sprites.mask(name, b.facing, self.side)
            if prop:
                mask = mask.united(QRegion(prop_rect(self.side, b.facing)))
            self.window.apply_mask(mask.translated(0, draw_dy) if draw_dy else mask)
        self.window.set_prop((prop, b.facing) if prop else None)

        licking = b.state is State.IDLE and time.monotonic() < self._lick_until
        self.window.set_licking(QPointF(*self._mouth_ratio()) if licking else None)

        clip = self.sprites.clip_for(name)
        waiting = (self.yogurt.active or prop is not None) and b.state is State.IDLE  # 脸别转开
        index = self.sprites.waiting_index(b.elapsed) if waiting else clip.index_at(b.elapsed)
        frame = (name, b.facing, self.side, draw_dy, index)
        if frame != self._shown_frame:
            self._shown_frame = frame
            self.window.render_frame(clip.frames(b.facing)[frame[-1]], self.sprites.smooth, draw_dy)

        if self.link.anchor is not None and self.window.isVisible():
            if not self._win_timer.isActive():
                self._win_timer.start(FOLLOW_POLL_MS)
        elif self._win_timer.isActive():
            self._win_timer.stop()

        interval = TICK_MS.get(b.state, TICK_MS_STILL)
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)

    def say(self, text: str, ms: int = 2600):
        self._chat_in = random.uniform(*CHAT_INTERVAL)
        if self.window.isVisible():
            self.bubble.say(text, self._bubble_anchor(), self._screen.availableGeometry(), ms=ms)

    def _bubble_anchor(self) -> QRect:
        """气泡摆在进度牌上面，不互相挡住。"""
        rect = self.pet_visual_rect()
        if self.life.tag.isVisible():
            rect.setTop(rect.top() - self.life.tag.height() - 2)
        return rect

    def notify(self, messages: list[str]):
        """重要提醒：宠物可见时用气泡，隐藏时发系统通知，并在重新出现时补说一遍。"""
        if not messages:
            return
        if self.window.isVisible():
            self.sound.play("chime")
            self.say("\n".join(messages), ms=6000)
        else:
            self._missed = (self._missed + messages)[-3:]
            self.notified.emit("\n".join(messages))

    def emit_particles(self, kind: str, count: int = 4):
        if self.window.isVisible():
            self.effects.burst(kind, self.pet_visual_rect(), self._screen.availableGeometry(), count=count)

    # ---- 视图交互事件处理 ----

    def _on_visibility_changed(self, shown: bool):
        if shown:
            self._last_tick = time.monotonic()
            self._timer.start()
            if self.link.anchor is not None:
                self._poll_window()  # 隐藏期间窗口可能已移动或关闭
            self.life.refresh_tag()
            missed, self._missed = self._missed, []
            self.notify(missed)
        else:
            self._timer.stop()
            self._win_timer.stop()
            self.bubble.hide()
            self.effects.clear()
            self.life.tag.hide()
            self._put_away_toys()
            self.link.cancel_jump()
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
        self.link.start_drag()
        self.behavior.start_drag()
        self._drag_trail.clear()
        self.bubble.hide()
        self.effects.clear()
        self._sync()

    def _on_drag_move(self, pos: QPoint):
        self._drag_trail.add(time.monotonic(), pos.x(), pos.y())
        self.behavior.drag_to(pos.x() - self.side // 2, pos.y() - round(self.side * self.sprites.drag_anchor_y))
        self._sync()

    def _on_drag_end(self):
        self._screen = self._screen_at(self.behavior.x, self.behavior.y)
        vx, vy = self._drag_trail.velocity(time.monotonic()) if self.settings.gravity else (0.0, 0.0)
        thrown = (vx * vx + vy * vy) ** 0.5 >= THROW_SPEED
        if self.settings.window_snap and self.tracker.available:
            if thrown:
                self.link.prepare_fall()  # 用力甩出去时不就近吸附，但仍可落在窗口上
            elif self.link.snap():
                if self.link.anchor.is_side:
                    self.say(self.companion.lines.pick(CLING_LINES))
                self._sync()
                return
        self.behavior.set_bounds(self._bounds())
        self.behavior.release(vx, vy)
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

    @property
    def user_hidden(self) -> bool:
        return self._user_hidden

    def set_user_hidden(self, hidden: bool):
        self._user_hidden = hidden
        if hidden:
            self.window.hide()
        elif not self._fullscreen_hidden:
            self.window.show()
        self.status_changed.emit()

    def use_item(self, item: str):
        """从菜单里投喂或使用仓库里的东西。"""
        if self._user_hidden:
            self.set_user_hidden(False)
        error = self.life.use(item)
        if error:
            self.say(error, ms=2600)

    # ---- 道具：同一时间只拿出一样 ----

    @property
    def playing(self) -> bool:
        return self.yogurt.active or self.yarn.active

    def _put_away_toys(self):
        self.yogurt.close()
        self.yarn.close()

    def _on_toy_closed(self):
        self._apply_mode()
        self.life.refresh_tag()
        self.status_changed.emit()
        self.save()

    def _prepare_toy(self, unsteady: str) -> QRect | None:
        """拿出道具前让小猫现身、站好、醒来。返回它站定后的位置，暂时不行则返回 None。"""
        if self._user_hidden:
            self.set_user_hidden(False)
        if not self.window.isVisible():
            return None
        if self.behavior.state in (State.DRAG, State.FALL, State.JUMP):
            self.say(unsteady, ms=2000)
            return None
        self._put_away_toys()
        if self.link.anchor is not None and self.link.anchor.is_side:
            self.link.detach()
        self.behavior.wake()
        pet = self.pet_rect()
        if self.behavior.state is State.FALL:
            pet.moveTop(round(self.behavior.bounds.ground))  # 开着重力从窗口边下来，道具放在落点旁
        return pet

    # ---- 喂酸奶 ----

    def toggle_yogurt(self) -> str | None:
        """端出酸奶碗和勺子，再点一次收起。端不出来时返回原因。"""
        if self.yogurt.active:
            self.yogurt.close()
            return None
        servings = self.life.model.yogurt_servings()
        error = self.life.model.use_blocked("yogurt") if servings else "仓库里没有酸奶了，去商店买一碗吧"
        if error:
            self.say(error, ms=2600)
            return error
        pet = self._prepare_toy("等我站稳再吃～")
        if pet is None:
            return "现在不方便端出来"
        self.behavior.facing = self.yogurt.open(
            pet, self.behavior.facing, self._screen.availableGeometry(), servings
        )
        self._apply_mode()
        self.say("按住勺子㧟一勺，喂到我嘴边～", ms=5000)
        self.status_changed.emit()
        self.life.refresh_tag()
        self._sync()
        return None

    def _mouth_ratio(self) -> tuple[float, float]:
        x, y = self.sprites.mouth
        return (x if self.behavior.facing > 0 else 1.0 - x), y

    def _mouth_pos(self) -> tuple[float, float] | None:
        """嘴在屏幕上的位置；没站好时喂不了。"""
        if self.behavior.state is not State.IDLE:
            return None
        x, y = self._mouth_ratio()
        return self.behavior.x + x * self.side, self.behavior.y + y * self.side

    def _wait_for_spoon(self):
        """等着被喂：不走开、不睡着，脸朝着勺子。"""
        b = self.behavior
        b.since_interaction = 0.0
        if b.state is State.IDLE and self.yogurt.spoon.held:
            dx = self.yogurt.tip().x() - (b.x + self.side / 2)
            if abs(dx) > self.side * 0.25:
                b.facing = 1 if dx > 0 else -1

    def _on_yogurt_eaten(self, finished: bool):
        self.life.model.eat_spoon()
        self.sound.play("feed")
        self.say(self.companion.eat_yogurt(finished), ms=3000 if finished else 1500)
        self.emit_particles("heart", 6 if finished else 2)
        if finished:
            self.behavior.celebrate()
        else:
            self._lick_until = time.monotonic() + LICK_SEC
        self.status_changed.emit()
        self._sync()

    # ---- 毛线球 ----

    def toggle_yarn(self):
        """拿出毛线球，再点一次收起。"""
        if self.yarn.active:
            self.yarn.close()
            return
        pet = self._prepare_toy("等我站稳再玩～")
        if pet is None:
            return
        self._yarn_floor = pet.y() + self.side
        self.yarn.open(pet, self.behavior.facing)
        self._apply_mode()
        self.say("把毛线球甩出去，我去追～", ms=5000)
        self.status_changed.emit()
        self.life.refresh_tag()
        self._sync()

    def _yarn_area(self) -> PlayArea:
        """球和小猫在同一个平面上玩：脚下是窗口顶边就不会滚出窗口。"""
        b = self.behavior
        if b.state in (State.IDLE, State.WALK, State.REACT):
            self._yarn_floor = b.y + self.side
        return PlayArea(b.bounds.left, self._screen.availableGeometry().top(), b.bounds.right + self.side, self._yarn_floor)

    def _chase_yarn(self):
        b = self.behavior
        b.since_interaction = 0.0
        if b.state not in (State.IDLE, State.WALK):
            return
        if self.yarn.held and b.state is State.WALK:
            b.set_walking_enabled(False)  # 追到一半球被拿起来了，停下来看着
        center = b.x + self.side / 2
        dx = self.yarn.ball.x - center
        if self.life.sick and self.yarn.chase.chasing:
            self.yarn.chase.chasing = False
            self.say("头晕晕的，追不动了…", ms=2200)
        event = self.yarn.pet_step(center, self.side)
        if event == "run":
            b.walk_to(self.yarn.ball.x - self.side / 2, speed_mult=YARN_RUN_SPEED)
        elif event == "caught":
            self.sound.play("meow")
            b.celebrate()
            self.emit_particles("star", 4)
            self.say(self.companion.catch_yarn(), ms=1800)
            self.life.model.stats.change(energy=-1, mood=2)
            self.status_changed.emit()
        elif b.state is State.IDLE and abs(dx) > self.side * 0.25:
            b.facing = 1 if dx > 0 else -1

    def toggle_nap(self):
        self._put_away_toys()
        if self.behavior.state is State.SLEEP:
            self.behavior.wake()
            self.say(self.companion.lines.pick(WAKE_LINES))
        else:
            if self.link.anchor is not None and self.link.anchor.is_side:
                self.link.detach()  # 扒在侧边没法睡；趴在顶边可以原地睡
            self.behavior.nap()
            asleep = self.behavior.state is State.SLEEP
            self.say("好困呀，小睡一会儿…" if asleep else "等我站稳再睡～", ms=2000)
        self.status_changed.emit()
        self._sync()

    def recenter(self):
        """一键召回到主屏幕中下方，防止多屏或角落里找不到。"""
        if self._user_hidden:
            self.set_user_hidden(False)
        self._put_away_toys()
        self.link.cancel()
        self._screen = QGuiApplication.primaryScreen()
        area = self._screen.availableGeometry()
        x, y = area.center().x() - self.side // 2, area.bottom() + 1 - self.side
        self.behavior.land_on(x, y, self._bounds())
        self.emit_particles("star", 4)
        self.say("我回来啦～")
        self._sync()
        self.save()

    def start_pomodoro(self, focus: int, rest: int):
        self.companion.start_pomodoro(focus, rest)
        self.sound.play("chime")
        self.life.on_focus_start()
        self.say(f"{focus} 分钟番茄钟开始！我安静陪你专注～", ms=3200)
        self.status_changed.emit()

    def cancel_pomodoro(self):
        self.companion.cancel_pomodoro()
        self.life.on_focus_end(completed=False)
        self.say("番茄钟已取消", ms=2000)
        self.status_changed.emit()

    def add_reminder_in(self, minutes: int, message: str):
        self._reminder_added(self.reminders.add_in(minutes, message, datetime.datetime.now()))

    def add_reminder_at(self, at: datetime.time, message: str, daily: bool):
        self._reminder_added(self.reminders.add_at(at, message, daily, datetime.datetime.now()))

    def _reminder_added(self, reminder):
        self.say(f"记住啦！{reminder.label(datetime.datetime.now())}", ms=3200)
        self.save()

    def remove_reminder(self, reminder):
        self.reminders.remove(reminder)
        self.save()

    def set_reminder_minutes(self, minutes: int):
        self.settings.reminder_minutes = minutes
        self.companion.set_reminder_minutes(minutes)
        self.save()

    def set_mode(self, mode: str):
        self.settings.mode = mode
        self.cursor.reset()
        self._apply_mode()
        self._sync()
        self.save()

    def _apply_mode(self):
        self.behavior.set_walking_enabled(self.settings.mode == "free" and not self.playing and not self.life.busy)
        self.behavior.auto_wake = self.settings.mode != "still"

    def _resize_keeping_feet(self, new_side: int):
        self._put_away_toys()
        old = self.side
        self.side = new_side
        self.behavior.x += (old - self.side) / 2
        self.behavior.y += old - self.side
        self.window.setFixedSize(self.side, self.side)
        if self.link.anchor is not None:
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
            try:
                self._skin_cache[sid] = SpriteSet(self._skin_paths[sid])
            except SKIN_ERRORS as e:
                print(f"外观 {sid} 加载失败：{e}", file=sys.stderr)
                self.say("这套外观的素材有问题，换不上…")
                self.sprites_changed.emit(self.sprites)  # 让菜单勾选回到当前外观
                return
        sprites = self._skin_cache[sid]
        self.sprites = sprites
        self.settings.skin = sprites.id
        self.behavior.react_time = sprites.clip_for("react").duration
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
            self.link.prepare_fall()
        self._sync()
        self.save()

    def set_window_snap(self, enabled: bool):
        self.settings.window_snap = enabled
        if not enabled:
            self.link.cancel()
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

    def set_opacity(self, percent: int):
        self.settings.opacity = percent
        self.window.setWindowOpacity(percent / 100)
        self.save()

    def set_click_through(self, enabled: bool):
        self.settings.click_through = enabled
        self.window.set_click_through(enabled)
        self.status_changed.emit()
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
        self.settings.reminders = self.reminders.dump()
        self.settings.save()
        model = self.life.model
        model.affection, model.feeds = self.companion.affection, self.companion.feeds
        save_life(model)
        self._last_save = time.monotonic()

    def shutdown(self):
        self._put_away_toys()
        self.life.tag.hide()
        self._bg_timer.stop()
        self._timer.stop()
        self._win_timer.stop()
        self.effects.clear()
        self.save()
        self.tracker.close()
        self.sound.close()
