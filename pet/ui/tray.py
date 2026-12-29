"""托盘图标与分级菜单。右键点宠物和点击托盘弹出同一个菜单。"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ..config import MODES, REMINDER_OPTIONS, SCALES, autostart_enabled, set_autostart
from ..controller import PetController
from ..core.behavior import State
from .animation import SpriteSet


class Tray:
    def __init__(self, controller: PetController):
        self.ctrl = controller
        self.menu = QMenu()

        # 顶部只读状态栏
        self.status_action = self.menu.addAction("")
        self.status_action.setEnabled(False)
        self.menu.addSeparator()

        # 投喂与快捷动作
        feed_menu = self.menu.addMenu("投喂零食")
        feed_menu.addAction("小鱼干（+22 饱食）").triggered.connect(lambda: controller.feed_pet("fish"))
        feed_menu.addAction("豪华猫罐头（+45 饱食）").triggered.connect(lambda: controller.feed_pet("can"))

        action_menu = self.menu.addMenu("快捷动作")
        action_menu.addAction("跳到隔壁窗口").triggered.connect(lambda: controller.try_window_jump(force_announce=True))
        self.nap_action = action_menu.addAction("哄睡 / 打个盹")
        self.nap_action.triggered.connect(controller.toggle_nap)
        action_menu.addAction("召回到屏幕中央").triggered.connect(controller.recenter)

        self.toggle = self.menu.addAction("隐藏")
        self.toggle.triggered.connect(lambda: controller.set_user_hidden(not controller._user_hidden))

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
        self.pomo_action = focus_menu.addAction("开始番茄钟（25 分钟）")
        self.pomo_action.triggered.connect(controller.toggle_pomodoro)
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
        if len(controller.skins) > 1:
            skin_menu = self.menu.addMenu("外观")
            self.skin_group = QActionGroup(self.menu)
            for sid, label, _ in controller.skins:
                act = self._checkable(label, sid == controller.sprites.id)
                act.triggered.connect(lambda _=False, s=sid: controller.switch_skin(s))
                self.skin_group.addAction(act)
                skin_menu.addAction(act)

        sizes = self.menu.addMenu("大小")
        self.size_group = QActionGroup(self.menu)
        for scale, label in SCALES.items():
            act = self._checkable(label, scale == controller.scale)
            act.triggered.connect(lambda _=False, s=scale: controller.set_scale(s))
            self.size_group.addAction(act)
            sizes.addAction(act)

        pref_menu = self.menu.addMenu("偏好设置")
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
        controller.sprites_changed.connect(self._update_icon)
        controller.status_changed.connect(self._refresh_status)

        self.icon = QSystemTrayIcon(self._make_icon(controller.sprites))
        self.icon.setContextMenu(self.menu)
        self._refresh_status()
        self.icon.show()

    def _make_icon(self, sprites: SpriteSet) -> QIcon:
        mode = Qt.TransformationMode.SmoothTransformation if sprites.smooth else Qt.TransformationMode.FastTransformation
        pm = QPixmap.fromImage(sprites.clips["idle"].right[0]).scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, mode)
        return QIcon(pm)

    def _update_icon(self, sprites: SpriteSet):
        self.icon.setIcon(self._make_icon(sprites))

    def _refresh_status(self, *_):
        c = self.ctrl
        sleeping = c.behavior.state is State.SLEEP
        summary = c.companion.status_summary(c.sprites.name, sleeping=sleeping)
        self.status_action.setText(summary)
        self.toggle.setText("显示" if c._user_hidden else "隐藏")
        self.nap_action.setText("叫醒小猫" if sleeping else "哄睡 / 打个盹")
        if c.companion.pomodoro_phase == "off":
            self.pomo_action.setText("开始番茄钟（25 分钟）")
        else:
            self.pomo_action.setText(f"取消番茄钟（{c.companion.pomodoro_label()}）")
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
