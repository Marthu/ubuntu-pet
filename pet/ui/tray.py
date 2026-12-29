"""托盘图标与分级菜单。右键点宠物和点击托盘弹出同一个菜单。"""

import datetime
import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ..config import MODES, OPACITIES, REMINDER_OPTIONS, SCALES, USER_SKINS_DIR, autostart_enabled, set_autostart
from ..controller import PetController
from ..core.behavior import State
from ..core.life import catalog as C
from .animation import SpriteSet
from .icons import icon
from .panel import Panel
from .reminder_dialog import ReminderDialog


class Tray:
    def __init__(self, controller: PetController):
        self.ctrl = controller
        self.menu = QMenu()
        self.panel = Panel(controller)

        # 顶部只读状态栏
        self.status_action = self.menu.addAction("")
        self.status_action.setEnabled(False)
        self.menu.addSeparator()

        self.menu.addAction(icon("状态"), "养成面板…").triggered.connect(lambda: self.panel.open())
        self.stop_action = self.menu.addAction("")
        self.stop_action.triggered.connect(controller.life.stop)

        # 投喂与快捷动作：投喂列出仓库里的食物
        feed_menu = self.menu.addMenu(icon("satiety"), "投喂零食")
        self.food_actions = {}
        for key, item in C.ITEMS.items():
            if item.kind == "food":
                act = feed_menu.addAction(icon(key), item.name)
                act.triggered.connect(lambda _=False, k=key: controller.use_item(k))
                self.food_actions[key] = act
        feed_menu.addSeparator()
        feed_menu.addAction(icon("商店"), "去商店买…").triggered.connect(lambda: self.panel.open("商店"))

        play_menu = self.menu.addMenu(icon("游乐"), "出去玩")
        self.play_actions = {}
        for key, play in C.PLAYS.items():
            price = f"{play.price} 元宝" if play.price else "免费"
            act = play_menu.addAction(icon(key), f"{play.name}（{play.minutes} 分钟，{price}）")
            act.triggered.connect(lambda _=False, k=key: self._start_play(k))
            self.play_actions[key] = act

        action_menu = self.menu.addMenu("快捷动作")
        action_menu.addAction("跳到隔壁窗口").triggered.connect(lambda: controller.try_window_jump(force_announce=True))
        self.yarn_action = action_menu.addAction("玩毛线球")
        self.yarn_action.triggered.connect(controller.toggle_yarn)
        self.nap_action = action_menu.addAction("哄睡 / 打个盹")
        self.nap_action.triggered.connect(controller.toggle_nap)
        action_menu.addAction("召回到屏幕中央").triggered.connect(controller.recenter)

        self.toggle = self.menu.addAction("隐藏")
        self.toggle.triggered.connect(lambda: controller.set_user_hidden(not controller.user_hidden))

        # 互动模式
        mode_menu = self.menu.addMenu("互动模式")
        self.mode_group = QActionGroup(self.menu)
        for key, label in MODES.items():
            act = self._checkable(label, key == controller.settings.mode)
            act.triggered.connect(lambda _=False, m=key: controller.set_mode(m))
            self.mode_group.addAction(act)
            mode_menu.addAction(act)

        # 专注与提醒
        focus_menu = self.menu.addMenu("专注与提醒")
        self.pomo_starts = []
        for focus, rest in ((25, 5), (50, 10)):
            act = focus_menu.addAction(f"开始番茄钟（{focus} + {rest} 分钟）")
            act.triggered.connect(lambda _=False, f=focus, r=rest: controller.start_pomodoro(f, r))
            self.pomo_starts.append(act)
        self.pomo_cancel = focus_menu.addAction("取消番茄钟")
        self.pomo_cancel.triggered.connect(controller.cancel_pomodoro)
        focus_menu.addSeparator()
        focus_menu.addAction("新建提醒…").triggered.connect(self._new_reminder)
        self.reminder_menu = focus_menu.addMenu("待办提醒")
        self.reminder_menu.aboutToShow.connect(self._fill_reminders)
        focus_menu.addSeparator()
        self.reminder_group = QActionGroup(self.menu)
        for mins, label in REMINDER_OPTIONS.items():
            act = self._checkable(f"休息提醒：{label}", mins == controller.settings.reminder_minutes)
            act.triggered.connect(lambda _=False, m=mins: controller.set_reminder_minutes(m))
            self.reminder_group.addAction(act)
            focus_menu.addAction(act)

        # 窗口互动
        win_menu = self.menu.addMenu("窗口互动")
        self.window_snap = self._checkable("吸附窗口边缘", controller.settings.window_snap)
        self.window_snap.toggled.connect(controller.set_window_snap)
        win_menu.addAction(self.window_snap)

        self.window_jump = self._checkable("跨窗口跳跃", controller.settings.window_jump)
        self.window_jump.toggled.connect(controller.set_window_jump)
        win_menu.addAction(self.window_jump)

        self.fullscreen_hide = self._checkable("全屏时自动隐藏", controller.settings.fullscreen_hide)
        self.fullscreen_hide.toggled.connect(controller.set_fullscreen_hide)
        win_menu.addAction(self.fullscreen_hide)

        self.gravity = self._checkable("松手后落到底部", controller.settings.gravity)
        self.gravity.toggled.connect(controller.set_gravity)
        win_menu.addAction(self.gravity)

        # 表现与偏好
        skin_menu = self.menu.addMenu("外观")
        self.skin_group = QActionGroup(self.menu)
        self.skin_actions = {}
        for sid, label, _ in controller.skins:
            act = self._checkable(label, sid == controller.sprites.id)
            act.triggered.connect(lambda _=False, s=sid: controller.switch_skin(s))
            self.skin_group.addAction(act)
            self.skin_actions[sid] = act
            skin_menu.addAction(act)
        skin_menu.addSeparator()
        skin_menu.addAction("打开自定义外观文件夹（重启生效）").triggered.connect(self._open_skins)

        sizes = self.menu.addMenu("大小")
        self.size_group = QActionGroup(self.menu)
        for scale, label in SCALES.items():
            act = self._checkable(label, scale == controller.scale)
            act.triggered.connect(lambda _=False, s=scale: controller.set_scale(s))
            self.size_group.addAction(act)
            sizes.addAction(act)

        opacity_menu = self.menu.addMenu("透明度")
        self.opacity_group = QActionGroup(self.menu)
        for percent, label in OPACITIES.items():
            act = self._checkable(label, percent == controller.settings.opacity)
            act.triggered.connect(lambda _=False, p=percent: controller.set_opacity(p))
            self.opacity_group.addAction(act)
            opacity_menu.addAction(act)

        pref_menu = self.menu.addMenu("偏好设置")
        self.click_through = self._checkable("鼠标穿透（从托盘关闭）", controller.settings.click_through)
        self.click_through.triggered.connect(controller.set_click_through)
        pref_menu.addAction(self.click_through)

        self.sound_action = self._checkable("柔和音效提示", controller.settings.sound_enabled)
        self.sound_action.toggled.connect(controller.set_sound_enabled)
        pref_menu.addAction(self.sound_action)

        self.effects_action = self._checkable("飘爱心 / Zzz 特效", controller.settings.effects_enabled)
        self.effects_action.toggled.connect(controller.set_effects_enabled)
        pref_menu.addAction(self.effects_action)

        self.autostart = self._checkable("开机自启", autostart_enabled())
        self.autostart.toggled.connect(self._set_autostart)
        pref_menu.addAction(self.autostart)

        self.menu.addSeparator()
        self.menu.addAction("退出").triggered.connect(QApplication.quit)

        controller.menu_requested.connect(self._popup)
        controller.sprites_changed.connect(self._on_sprites_changed)
        controller.notified.connect(self._notify)
        self.menu.aboutToShow.connect(self._refresh_status)
        controller.status_changed.connect(self._refresh_status)

        self.icon = QSystemTrayIcon(self._make_icon(controller.sprites))
        self.icon.setContextMenu(self.menu)
        self._refresh_status()
        self.icon.show()

    def _make_icon(self, sprites: SpriteSet) -> QIcon:
        mode = Qt.TransformationMode.SmoothTransformation if sprites.smooth else Qt.TransformationMode.FastTransformation
        pm = QPixmap.fromImage(sprites.clips["idle"].right[0]).scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, mode)
        return QIcon(pm)

    def _on_sprites_changed(self, sprites: SpriteSet):
        self.icon.setIcon(self._make_icon(sprites))
        if sprites.id in self.skin_actions:
            self.skin_actions[sprites.id].setChecked(True)

    def _notify(self, text: str):
        self.icon.showMessage("桌面宠物提醒", text, self.icon.icon(), 10000)

    def _start_play(self, play: str):
        error = self.ctrl.life.start_play(play)
        if error:
            self.ctrl.say(error)

    def _new_reminder(self):
        dialog = ReminderDialog()
        if dialog.exec():
            if dialog.use_countdown.isChecked():
                self.ctrl.add_reminder_in(dialog.minutes.value(), dialog.message.text())
            else:
                self.ctrl.add_reminder_at(dialog.clock_time(), dialog.message.text(), dialog.daily.isChecked())

    def _fill_reminders(self):
        self.reminder_menu.clear()
        now = datetime.datetime.now()
        for reminder in self.ctrl.reminders.items:
            act = self.reminder_menu.addAction(f"删除：{reminder.label(now)}")
            act.triggered.connect(lambda _=False, r=reminder: self.ctrl.remove_reminder(r))
        if not self.ctrl.reminders.items:
            self.reminder_menu.addAction("（还没有提醒）").setEnabled(False)

    def _open_skins(self):
        try:
            USER_SKINS_DIR.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"无法创建外观文件夹：{e}", file=sys.stderr)
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(USER_SKINS_DIR)))

    def _refresh_status(self, *_):
        c = self.ctrl
        sleeping = c.behavior.state is State.SLEEP
        model = c.life.model
        stats = model.stats
        if c.life.busy:
            summary = f"{c.sprites.name} · {c.life.activity_detail()}"
        elif c.companion.pomodoro_phase != "off":
            summary = f"{c.sprites.name} · {c.companion.pomodoro_label()}"
        else:
            mood = c.companion.mood(sleeping, stats.hungry, stats.tired, c.life.sick, stats.bored)
            summary = (
                f"{c.sprites.name} · {mood} · 饱食 {stats.satiety:.0f} · 舒适 {stats.comfort:.0f}"
                f" · 健康 {stats.health:.0f} · 心情 {stats.mood:.0f} · 元宝 {model.coins}"
            )
        self.status_action.setText(summary)
        self.stop_action.setVisible(c.life.busy)
        if c.life.busy:
            self.stop_action.setText({"work": "结束打工", "class": "结束上课", "play": "不玩了，回家"}[model.activity.kind])
        for key, act in self.food_actions.items():
            item, have = C.ITEMS[key], model.count(key)
            if key == "yogurt":
                text = "收起酸奶碗" if c.yogurt.active else f"酸奶（自己动手喂）×{have}"
                act.setEnabled(c.yogurt.active or bool(have or model.yogurt_left))
            else:
                text = f"{item.name} ×{have}（+{item.satiety} 饱食）"
                act.setEnabled(have > 0)
            act.setText(text)
        for key, act in self.play_actions.items():
            act.setEnabled(model.play_blocked(key) is None)
        self.toggle.setText("显示" if c.user_hidden else "隐藏")
        self.nap_action.setText("叫醒小猫" if sleeping else "哄睡 / 打个盹")
        self.yarn_action.setText("收起毛线球" if c.yarn.active else "玩毛线球")
        running = c.companion.pomodoro_phase != "off"
        for act in self.pomo_starts:
            act.setVisible(not running)
        self.pomo_cancel.setVisible(running)
        self.pomo_cancel.setText(f"取消番茄钟（{c.companion.pomodoro_label()}）")
        self.click_through.setChecked(c.settings.click_through)
        # 没有托盘时开启穿透就再也点不到菜单了
        self.click_through.setEnabled(c.settings.click_through or QSystemTrayIcon.isSystemTrayAvailable())
        if hasattr(self, "icon"):
            self.icon.setToolTip(summary)

    def _checkable(self, text: str, checked: bool) -> QAction:
        action = QAction(text, self.menu)
        action.setCheckable(True)
        action.setChecked(checked)
        return action

    def _popup(self, pos):
        self._refresh_status()
        self.toggle.setEnabled(QSystemTrayIcon.isSystemTrayAvailable())
        self.menu.popup(pos)

    def _set_autostart(self, enabled: bool):
        try:
            set_autostart(enabled)
        except OSError as e:
            print(f"开机自启设置失败：{e}", file=sys.stderr)
            self.ctrl.say("开机自启设置失败")
            self.autostart.blockSignals(True)
            self.autostart.setChecked(autostart_enabled())
            self.autostart.blockSignals(False)
