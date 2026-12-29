"""真实 X11 桌面自测：.venv/bin/python -E tests/e2e_x11.py

会短暂显示一只测试宠物和两个小窗口。使用临时配置目录，不影响正在运行的宠物和它的存档；
鼠标与拖放是 Qt 合成事件，不会移动真实光标。
"""

import ctypes
import json
import os
import resource
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="desktop_pet_e2e_"))
os.environ["XDG_CONFIG_HOME"] = str(TMP / "config")
os.environ["XDG_DATA_HOME"] = str(TMP / "data")
try:
    ctypes.CDLL("libxcb-cursor.so.0", mode=ctypes.RTLD_GLOBAL)
except OSError:
    ctypes.CDLL(str(ROOT / "vendor" / "libxcb-cursor.so.0"), mode=ctypes.RTLD_GLOBAL)

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from pet.config import USER_SKINS_DIR, Settings, load_life
from pet.controller import PetController
from pet.core.behavior import State
from pet.core.life import catalog as C
from pet.ui.animation import SpriteSet, discover_skins
from pet.ui.reminder_dialog import ReminderDialog
from pet.ui.tray import Tray

L = Qt.MouseButton.LeftButton
NONE = Qt.MouseButton.NoButton


def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def mouse(kind, pos, button=L, buttons=L, w=None):
    w = w or ctrl.window
    local = QPointF(w.mapFromGlobal(pos))
    app.sendEvent(w, QMouseEvent(kind, local, QPointF(pos), button, buttons, Qt.KeyboardModifier.NoModifier))


def drag(points, step=0.012):
    mouse(QEvent.Type.MouseButtonPress, points[0])
    for p in points[1:]:
        mouse(QEvent.Type.MouseMove, p, NONE)
        time.sleep(step)
    mouse(QEvent.Type.MouseButtonRelease, points[-1], L, NONE)


def drag_pet_to(x, y):
    """把宠物左上角拖到 (x, y)，停顿一下再松手。"""
    grip = QPoint(ctrl.side // 2, round(ctrl.side * ctrl.sprites.drag_anchor_y))
    start = ctrl.window.pos() + grip
    end = QPoint(round(x), round(y)) + grip
    mouse(QEvent.Type.MouseButtonPress, start)
    mouse(QEvent.Type.MouseMove, start + QPoint(40, 40), NONE)
    mouse(QEvent.Type.MouseMove, end, NONE)
    time.sleep(0.15)
    mouse(QEvent.Type.MouseButtonRelease, end, L, NONE)


def input_rect_count():
    """直接问 X 服务器：宠物窗口还有几块区域会接收鼠标。"""
    xext, x11 = ctypes.CDLL("libXext.so.6"), ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    f = xext.XShapeGetRectangles
    f.restype = ctypes.c_void_p
    f.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
    dpy = x11.XOpenDisplay(None)
    n, order = ctypes.c_int(), ctypes.c_int()
    f(dpy, int(ctrl.window.winId()), 2, ctypes.byref(n), ctypes.byref(order))
    x11.XCloseDisplay(dpy)
    return n.value


def cpu_percent(sec):
    a, t = resource.getrusage(resource.RUSAGE_SELF), time.monotonic()
    end = t + sec
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    b = resource.getrusage(resource.RUSAGE_SELF)
    return (b.ru_utime + b.ru_stime - a.ru_utime - a.ru_stime) / (time.monotonic() - t) * 100


def shot(name):
    """设置 E2E_SHOTS 目录时，把测试窗口按屏幕位置合成截图，方便人工检查外观。"""
    folder = os.environ.get("E2E_SHOTS")
    if not folder:
        return
    layers = (ctrl.window, ctrl.yogurt.bowl, ctrl.yogurt.spoon, ctrl.yarn.window, ctrl.life.tag, ctrl.effects, ctrl.bubble)
    layers = [w for w in layers if w.isVisible()]
    area = layers[0].geometry()
    for w in layers:
        area = area.united(w.geometry())
    canvas = QImage(area.size() * 2, QImage.Format.Format_ARGB32)
    canvas.setDevicePixelRatio(2)
    canvas.fill(QColor("#2b303b"))
    p = QPainter(canvas)
    for w in layers:
        p.drawPixmap(w.pos() - area.topLeft(), w.grab())
    p.end()
    canvas.save(str(Path(folder) / f"{name}.png"))


def info(widget):
    return next(w for w in ctrl._list_windows() if w.wid == int(widget.winId()))


def make_window(x, y):
    w = QWidget(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    w.setGeometry(x, y, 360, 260)
    w.show()
    return w


def check_skins():
    for sid, _, _ in ctrl.skins:
        if sid == "broken":
            continue
        ctrl.switch_skin(sid)
        for scale in (2, 3, 4):
            ctrl.set_scale(scale)
            for state in State:
                ctrl.behavior._enter(state)
                ctrl._sync()
                assert not ctrl.window.mask().isEmpty(), (sid, scale, state)
    assert "mycat" in ctrl._skin_paths, "用户外观没有被发现"
    ctrl.switch_skin("golden_cat")
    ctrl.switch_skin("broken")
    assert ctrl.sprites.id == "golden_cat" and tray.skin_actions["golden_cat"].isChecked()
    ctrl.set_scale(3)
    ctrl.recenter()


def check_mouse_and_drop():
    center = ctrl.window.geometry().center()
    mouse(QEvent.Type.MouseButtonPress, center)
    mouse(QEvent.Type.MouseButtonRelease, center, L, NONE)
    assert ctrl.behavior.state is State.REACT and ctrl.bubble.isVisible() and ctrl.effects.isVisible()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile("/tmp/example.py")])
    args = (Qt.DropAction.CopyAction, mime, L, Qt.KeyboardModifier.NoModifier)
    enter = QDragEnterEvent(QPoint(50, 80), *args)  # QDropEvent 用浮点坐标，这个仍是整数
    app.sendEvent(ctrl.window, enter)
    assert enter.isAccepted()
    app.sendEvent(ctrl.window, QDropEvent(QPointF(50, 80), *args))
    assert "example.py" in ctrl.bubble.text


def check_window_link():
    w1, w2 = make_window(260, 420), make_window(740, 380)
    pump(0.5)
    # 仍然真实查询 X11，但只保留测试窗口，避免结果取决于用户当时开了哪些窗口
    own = {int(w1.winId()), int(w2.winId())}
    ctrl.link._list_windows = lambda: [w for w in ctrl._list_windows() if w.wid in own]
    r = info(w1).rect
    drag_pet_to(r.left + 80, r.top - ctrl.side + 6)
    assert ctrl.link.anchor and (ctrl.link.anchor.wid, ctrl.link.anchor.edge) == (int(w1.winId()), "top"), ctrl.link.anchor

    ctrl.toggle_nap()
    x, y = ctrl.behavior.x, ctrl.behavior.y
    w1.move(w1.x() + 50, w1.y() + 30)
    pump(0.5)
    assert ctrl.behavior.state is State.SLEEP, "移动窗口不应该吵醒它"
    assert abs(ctrl.behavior.x - x - 50) <= 4 and abs(ctrl.behavior.y - y - 30) <= 4

    ctrl.window.hide()
    w1.move(w1.x() - 30, w1.y())
    pump(0.3)
    ctrl.window.show()
    pump(0.2)
    assert ctrl.link.anchor and abs(ctrl.behavior.x - x - 20) <= 4, "重新显示后应回到窗口上"
    ctrl.toggle_nap()

    ctrl.set_mode("still")
    ctrl.bubble.hide()
    ctrl.effects.clear()
    pump(1.2)
    print(f"      趴在窗口上静止时 CPU {cpu_percent(4):.2f}%")
    # 后面保持原地模式：随机散步会让起跳距离不确定

    ctrl.set_window_snap(False)
    assert not ctrl.try_window_jump(True) and "吸附" in ctrl.bubble.text
    ctrl.set_window_snap(True)
    r = info(w1).rect
    drag_pet_to(r.right - ctrl.side, r.top - ctrl.side + 6)
    assert ctrl.link.anchor and ctrl.link.anchor.wid == int(w1.winId()), (ctrl.link.anchor, ctrl.behavior.state)
    assert ctrl.try_window_jump(True), ctrl.bubble.text
    pump(1.0)
    landed = ctrl.link.anchor
    assert landed and landed.wid == int(w2.winId()), (landed, own, ctrl.behavior.state, ctrl.link._list_windows())

    assert ctrl.try_window_jump(True), ctrl.bubble.text
    pump(0.1)
    assert ctrl.behavior.state is State.JUMP
    ctrl.window.hide()
    ctrl.window.show()
    pump(0.8)
    assert ctrl.link.anchor is None and ctrl.behavior.bounds == ctrl._bounds(), "跳跃中隐藏后范围没恢复"

    r = info(w1).rect
    drag_pet_to(r.left - ctrl.side // 2 + 6, r.top + 80)
    assert ctrl.behavior.state is State.CLING, ctrl.link.anchor
    w1.close()
    w2.close()
    pump(0.5)
    assert ctrl.link.anchor is None


def check_throw():
    ctrl.recenter()
    ctrl.set_gravity(True)
    start = ctrl.window.geometry().center()
    drag([start + QPoint(-14 * i, -14 * i) for i in range(12)])
    assert ctrl.behavior.state is State.FALL and ctrl.behavior.throw_vx < 0, (ctrl.behavior.state, ctrl.behavior.throw_vx)
    pump(2.5)
    assert ctrl.behavior.state is not State.FALL
    ctrl.set_gravity(False)


def check_visibility_options():
    assert input_rect_count() > 0
    ctrl.set_click_through(True)
    ctrl._shown_mask = None  # 强制重设遮罩，确认不会把穿透冲掉
    ctrl._sync()
    pump(0.2)
    assert input_rect_count() == 0 and ctrl.window.isVisible(), input_rect_count()
    ctrl.set_click_through(False)
    pump(0.2)
    assert input_rect_count() > 0
    ctrl.set_opacity(60)
    assert abs(ctrl.window.windowOpacity() - 0.6) < 0.01
    ctrl.set_opacity(100)


def check_reminders():
    dialog = ReminderDialog()
    dialog.use_clock.setChecked(True)
    assert dialog.time.isEnabled() and not dialog.minutes.isEnabled()
    ctrl.add_reminder_in(1, "收衣服")
    saved = json.loads((TMP / "config/desktop_pet/settings.json").read_text(encoding="utf-8"))
    assert saved["reminders"][0]["message"] == "收衣服"
    tray._fill_reminders()
    assert "收衣服" in tray.reminder_menu.actions()[0].text()

    sent = []
    ctrl.notified.disconnect()  # 自测时不弹真实系统通知
    ctrl.notified.connect(sent.append)
    ctrl.set_user_hidden(True)
    due = ctrl.reminders.items[0]
    ctrl.reminders.items[0] = type(due)(due.due.replace(year=2020), due.message)
    ctrl.start_pomodoro(0, 5)
    ctrl._bg_poll()
    assert sent and "收衣服" in sent[0] and "番茄钟完成" in sent[0], sent
    ctrl.set_user_hidden(False)
    assert "收衣服" in ctrl.bubble.text, "重新出现后应补说错过的提醒"
    ctrl.cancel_pomodoro()


def check_yogurt():
    for skin, facing in (("golden_cat", 1), ("golden_cat", -1), ("cat", 1), ("cat", -1)):
        ctrl.switch_skin(skin)
        ctrl.recenter()
        ctrl.behavior.facing = facing
        ctrl.life.model.inventory["yogurt"] = 3
        ctrl.life.model.stats.satiety = 40
        feeds, love = ctrl.companion.feeds, ctrl.companion.affection
        ctrl.toggle_nap()
        ctrl.toggle_yogurt()  # 睡着时也会醒来吃
        table = ctrl.yogurt
        assert table.active and table.spoon.isVisible() and ctrl.behavior.state is State.IDLE
        pump(0.3)

        def spoon_to(x, y, steps=12):
            here = table.tip()
            for i in range(1, steps + 1):
                at = here + (QPointF(x, y) - here) * (i / steps)
                pos = (at - table.spoon.tip()).toPoint() + grip
                mouse(QEvent.Type.MouseMove, pos, NONE, w=table.spoon)
                pump(0.012)

        grip = (table.spoon.tip() + QPointF(20 * table.spoon.direction, -20)).toPoint()
        mouse(QEvent.Type.MouseButtonPress, table.spoon.place + grip, w=table.spoon)
        mouth = ctrl._mouth_pos()
        shot(f"yogurt_open_{skin}_{facing}")
        spoon_to(table.tip().x(), mouth[1] - 40)  # 从碗上方绕过去
        spoon_to(*mouth)
        assert table.rules.servings == 6, "空勺子不能喂"
        for left in range(5, -1, -1):
            rim = table.bowl.opening().translated(QPointF(table.bowl.place))
            spoon_to(rim.left() + 12, rim.center().y())
            spoon_to(rim.right() - 12, rim.center().y())
            assert table.rules.loaded and table.spoon.loaded
            if left == 3:
                shot(f"yogurt_scoop_{skin}_{facing}")
            assert ctrl.behavior.facing == facing
            spoon_to(*mouth)
            assert table.rules.servings == left, (left, table.rules.servings, ctrl.behavior.state)
            if left == 3:
                pump(0.1)
                shot(f"yogurt_eat_{skin}_{facing}")
        assert not table.active and not table.bowl.isVisible() and ctrl.behavior.state is State.REACT
        assert ctrl.companion.feeds == feeds + 1 and ctrl.companion.affection >= love + 9
        pump(2)

    ctrl.switch_skin("golden_cat")
    ctrl.recenter()
    ctrl.life.model.inventory["yogurt"] = 3
    ctrl.life.model.stats.satiety = 40
    ctrl.toggle_yogurt()
    bowl, spoon = ctrl.yogurt.bowl, ctrl.yogurt.spoon
    screen = ctrl._screen.availableGeometry()
    assert not {int(bowl.winId()), int(spoon.winId())} & {w.wid for w in ctrl.tracker.list_windows()}, "道具不能当成窗口来吸附"
    # 把碗推到屏幕两侧，勺子仍要留在屏幕里，而且不能泡在碗里
    for x in (screen.left(), screen.right() + 1 - bowl.width()):
        start = bowl.place + QPoint(20, 40)
        mouse(QEvent.Type.MouseButtonPress, start, w=bowl)
        mouse(QEvent.Type.MouseMove, QPoint(x, bowl.place.y()) + QPoint(20, 40), NONE, w=bowl)
        mouse(QEvent.Type.MouseButtonRelease, QPoint(x, bowl.place.y()) + QPoint(20, 40), L, NONE, w=bowl)
        assert screen.contains(spoon.place) and screen.contains(spoon.place + QPoint(spoon.width() - 1, spoon.height() - 1))
        assert not bowl.opening().translated(QPointF(bowl.place)).contains(ctrl.yogurt.tip())
    ctrl.yogurt._idle.start(100)
    pump(0.3)
    assert not ctrl.yogurt.active, "放着不动应自动收起"
    ctrl.yogurt._idle.setInterval(120_000)

    ctrl.toggle_yogurt()
    w = ctrl.yogurt.bowl
    mouse(QEvent.Type.MouseButtonPress, w.place + QPoint(20, 40), Qt.MouseButton.RightButton, w=w)
    assert not ctrl.yogurt.active
    ctrl.toggle_yogurt()
    ctrl.window.hide()
    assert not ctrl.yogurt.bowl.isVisible() and not ctrl.yogurt.spoon.isVisible()
    ctrl.window.show()


def throw_ball(dx, dy=-8):
    ball = ctrl.yarn.window
    start = ball.place + QPoint(ball.width() // 2, ball.height() // 2)
    mouse(QEvent.Type.MouseButtonPress, start, w=ball)
    for i in range(1, 9):
        mouse(QEvent.Type.MouseMove, start + QPoint(dx * i, dy * i), NONE, w=ball)
        time.sleep(0.012)
    mouse(QEvent.Type.MouseButtonRelease, start + QPoint(dx * 8, dy * 8), L, NONE, w=ball)


def wait_catch(limit=15):
    grabs = []
    ctrl.yarn.window.grabbed.connect(lambda: grabs.append(QApplication.mouseButtons()))
    end = time.monotonic() + limit
    while ctrl.yarn.chase.chasing and time.monotonic() < end:
        pump(0.05)
    assert not grabs, "测试期间真实鼠标点到了毛线球，请重跑"
    assert not ctrl.yarn.chase.chasing and ctrl.behavior.state is State.REACT, (ctrl.behavior.state, ctrl.behavior.x, ctrl.yarn.ball.x)


def check_yarn():
    for skin in ("golden_cat", "cat"):
        ctrl.switch_skin(skin)
        ctrl.recenter()
        ctrl.behavior.facing = 1
        ctrl.toggle_yogurt()
        ctrl.toggle_yarn()
        assert ctrl.yarn.active and not ctrl.yogurt.active, "一次只拿出一样道具"
        pump(1.5)
        assert not ctrl.yarn._timer.isActive(), "球停下后不应继续刷新"
        shot(f"yarn_open_{skin}")
        for dx in (5, -5, 16):  # 前两次轻甩；最后一次猛甩，会撞墙弹回来
            love, x = ctrl.companion.affection, ctrl.behavior.x
            throw_ball(dx)
            pump(0.4)
            shot(f"yarn_run_{skin}_{dx}")
            wait_catch()
            shot(f"yarn_catch_{skin}_{dx}")
            assert ctrl.companion.affection == love + 2
            assert abs(ctrl.yarn.ball.x - ctrl.behavior.x - ctrl.side / 2) <= ctrl.side / 2
            assert abs(dx) > 5 or (ctrl.behavior.x - x) * dx > 0, (skin, dx, x, ctrl.behavior.x)
            pump(1.5)

    ctrl.switch_skin("golden_cat")
    assert not ctrl.yarn.active, "换外观时应收起道具"
    w1 = make_window(500, 420)
    w1.resize(700, 260)
    pump(0.5)
    ctrl.link._list_windows = lambda: [w for w in ctrl._list_windows() if w.wid == int(w1.winId())]
    r = info(w1).rect
    drag_pet_to(r.left + 100, r.top - ctrl.side + 6)
    assert ctrl.link.anchor
    ctrl.toggle_yarn()
    throw_ball(16)
    wait_catch()
    ball = ctrl.yarn.ball
    assert ctrl.link.anchor and r.left <= ball.x <= r.right
    pump(1.5)
    w1.move(w1.x() - 60, w1.y() + 50)
    pump(1.5)
    r = info(w1).rect
    assert abs(ball.y + ball.radius - ctrl.behavior.y - ctrl.side) < 2 and r.left <= ball.x <= r.right, "球应跟着窗口落到新的高度"
    w1.close()
    pump(0.5)
    ball_window = ctrl.yarn.window
    assert int(ball_window.winId()) not in {w.wid for w in ctrl.tracker.list_windows()}
    mouse(QEvent.Type.MouseButtonPress, ball_window.place + QPoint(20, 20), Qt.MouseButton.RightButton, w=ball_window)
    assert not ctrl.yarn.active and not ball_window.isVisible()
    ctrl.toggle_yarn()
    ctrl.window.hide()
    assert not ctrl.yarn.active
    ctrl.window.show()


def panel_shot(name):
    folder = os.environ.get("E2E_SHOTS")
    if folder:
        pump(0.2)
        tray.panel.grab().save(str(Path(folder) / f"panel_{name}.png"))


def check_panel_and_shop():
    model = ctrl.life.model
    model.coins, model.stats.satiety, model.stats.comfort = 200, 40, 40
    model.inventory.update(fish=2, can=0, yogurt=1)
    panel = tray.panel
    for i, tab in enumerate(("状态", "学校", "打工", "游乐", "商店", "仓库")):
        panel.open(tab)
        panel_shot(f"{i}")
    panel.open("仓库")
    assert panel.bag_rows["fish"][0].isVisible() and not panel.bag_rows["can"][0].isVisible()
    panel.open("商店")
    panel.shop_rows["can"][1].click()
    panel.shop_rows["bath"][1].click()
    assert (model.count("can"), model.count("bath"), model.coins) == (1, 1, 200 - 16 - 10), panel.message.text()
    panel.open("仓库")
    panel.bag_rows["can"][2].click()
    panel.bag_rows["bath"][2].click()
    assert model.count("can") == 0 and model.stats.satiety > 80 and model.stats.comfort > 75
    assert not panel.bag_rows["can"][0].isVisible()

    tray._refresh_status()
    assert tray.food_actions["fish"].isEnabled() and not tray.food_actions["can"].isEnabled()
    model.stats.satiety = 40
    tray.food_actions["fish"].trigger()
    assert model.count("fish") == 1 and abs(model.stats.satiety - 60) < 1

    ctrl.recenter()
    model.stats.satiety = 40
    for close in (lambda: panel.bag_rows["yogurt"][2].click(), tray.food_actions["yogurt"].trigger):
        panel.open("仓库")
        panel.bag_rows["yogurt"][2].click()
        assert ctrl.yogurt.active and panel.bag_rows["yogurt"][2].text() == "收起碗", panel.message.text()
        tray._refresh_status()
        assert tray.food_actions["yogurt"].text() == "收起酸奶碗"
        close()
        assert not ctrl.yogurt.active and model.count("yogurt") == 1, "没吃就收起，不扣库存"

    panel.open("状态")
    coins = model.coins
    panel.sign_button.click()
    assert model.coins == coins + C.SIGN_IN_COINS and not panel.sign_button.isEnabled()
    panel.hide()


def check_study_and_work():
    model = ctrl.life.model
    stats = model.stats
    for skin in ("golden_cat", "cat"):
        ctrl.switch_skin(skin)
        ctrl.recenter()
        stats.satiety = stats.comfort = stats.energy = stats.health = 90
        model.today_lessons.clear()
        tray.panel.open("学校")
        tray.panel.course_rows["math"][2].click()
        assert ctrl.life.busy, tray.panel.message.text()
        tray.panel.hide()
        ctrl.bubble.hide()
        pump(1.5)
        assert ctrl.life.prop() == "book" and ctrl.life.tag.isVisible() and "数学" in ctrl.life.tag.text
        shot(f"class_{skin}")
        x = ctrl.behavior.x
        pump(2)
        assert ctrl.behavior.x == x and model.partial["math"] > 2, "上课时不能走开，进度要往前走"

        center = ctrl.window.geometry().center()
        mouse(QEvent.Type.MouseButtonPress, center)
        mouse(QEvent.Type.MouseButtonRelease, center, L, NONE)
        assert ctrl.behavior.state is State.REACT and ctrl.life.busy
        pump(1.5)
        drag_pet_to(ctrl.behavior.x - 200, ctrl.behavior.y - 150)
        pump(0.3)
        assert ctrl.life.busy and ctrl.life.prop() == "book" and ctrl.window.mask().contains(
            QPoint(round(ctrl.side * 0.7), round(ctrl.side * 0.82)))
        ctrl.recenter()

        partial = model.partial["math"]
        ctrl.toggle_yarn()
        pump(1.5)
        assert ctrl.life.prop() is None and "暂停" in ctrl.life.tag.text and model.partial["math"] - partial < 1.2
        ctrl.toggle_yarn()
        ctrl.toggle_nap()
        partial = model.partial["math"]
        pump(1.5)
        assert ctrl.behavior.state is State.SLEEP and model.partial["math"] == partial
        ctrl.toggle_nap()

        ctrl.set_user_hidden(True)
        partial = model.partial["math"]
        pump(2.2)
        assert model.partial["math"] > partial and not ctrl.life.tag.isVisible(), "隐藏后照常计时"
        ctrl.set_user_hidden(False)
        assert ctrl.life.tag.isVisible()

        lessons, ability = model.lessons["math"], model.abilities["int"]
        ctrl.life.tick(C.LESSON_SEC)
        assert not ctrl.life.busy and (model.lessons["math"], model.abilities["int"]) == (lessons + 1, ability + 5)
        pump(1.5)
        assert ctrl.life.prop() is None and not ctrl.life.tag.isVisible()

        for job, diplomas in (("bricks", 0), ("flyers", 0), ("reporter", 1)):
            model.diplomas.update(int=diplomas)
            stats.satiety = stats.comfort = stats.energy = 90
            tray.panel.open("打工")
            tray.panel.job_rows[job][1].click()
            assert ctrl.life.busy, tray.panel.message.text()
            tray.panel.hide()
            ctrl.bubble.hide()
            ctrl.effects.clear()
            pump(1.3)
            shot(f"work_{job}_{skin}")
            coins = model.coins
            ctrl.life.tick(C.SHIFT_SEC)
            assert not ctrl.life.busy and model.coins >= coins + 19 and "下班" in ctrl.bubble.text
        model.diplomas.update(int=0)
        pump(1.5)

    ctrl.switch_skin("golden_cat")
    ctrl.recenter()
    ctrl.life.start_class("art")
    ctrl.set_mode("still")
    pump(1.5)
    print(f"      上课时 CPU {cpu_percent(4):.2f}%")
    ctrl.set_mode("free")
    ctrl.save()
    saved = load_life(ctrl.settings)
    assert saved.activity and saved.activity.key == "art" and saved.coins == model.coins
    tray._refresh_status()
    assert tray.stop_action.isVisible()
    tray.stop_action.trigger()
    assert not ctrl.life.busy

    ctrl.start_pomodoro(25, 5)
    assert ctrl.life.busy and model.activity.auto
    ctrl.cancel_pomodoro()
    assert not ctrl.life.busy
    coins = model.coins
    ctrl.start_pomodoro(0, 5)
    ctrl._bg_poll()
    assert model.coins == coins + C.POMODORO_COINS and not ctrl.life.busy and "元宝" in ctrl.bubble.text
    ctrl.cancel_pomodoro()


def check_play():
    model = ctrl.life.model
    stats = model.stats
    for skin in ("cat", "golden_cat"):
        ctrl.switch_skin(skin)
        ctrl.recenter()
        for key, play in C.PLAYS.items():
            stats.satiety = stats.comfort = stats.energy = stats.health = 80
            stats.mood, model.coins = 0, 100
            affection, times = ctrl.companion.affection, model.plays[key]
            tray.panel.open("游乐")
            tray.panel.play_rows[key][1].click()
            panel_shot("playing")
            assert ctrl.life.prop() == key and model.coins == 100 - play.price, tray.panel.message.text()
            tray.panel.hide()
            ctrl.bubble.hide()
            ctrl.effects.clear()
            pump(1.2)
            assert play.name in ctrl.life.tag.text and not ctrl.behavior.walking_enabled
            shot(f"play_{key}_{skin}")
            ctrl.life.tick(play.minutes * 60)
            assert not ctrl.life.busy and "回来啦" in ctrl.bubble.text and model.plays[key] == times + 1
            assert stats.mood >= play.mood - 0.1 and ctrl.companion.affection == affection + play.affection
            pump(1.2)
    tray._refresh_status()
    tray.play_actions["park"].trigger()
    assert model.activity.key == "park"
    ctrl.save()
    assert load_life(ctrl.settings).activity.key == "park"
    tray._refresh_status()
    assert "回家" in tray.stop_action.text()
    tray.stop_action.trigger()
    assert not ctrl.life.busy
    model.coins = 0
    tray._refresh_status()
    assert not tray.play_actions["beach"].isEnabled() and tray.play_actions["sunbathe"].isEnabled()


def check_sickness():
    model = ctrl.life.model
    stats = model.stats
    ctrl.recenter()
    stats.sick, stats.health, stats.satiety, stats.comfort = 2, 30, 60, 60
    ctrl.life.apply_condition()
    ctrl.life.refresh_tag()
    ctrl.bubble.hide()
    pump(0.3)
    shot("sick")
    assert ctrl.behavior.speed_scale == 0.5 and "特效药" in ctrl.life.tag.text
    assert not ctrl.try_window_jump(True) and "不舒服" in ctrl.bubble.text
    ctrl.toggle_yarn()
    pump(1.0)
    x = ctrl.behavior.x
    throw_ball(8)
    pump(1.5)
    assert ctrl.behavior.x == x, "生病时不追球"
    ctrl.toggle_yarn()
    model.coins = 100
    assert ctrl.life.buy("special_medicine") is None and ctrl.life.use("special_medicine") is None
    pump(0.3)
    assert stats.sick == 0 and ctrl.behavior.speed_scale == 1.0 and not ctrl.life.tag.isVisible()


def check_shutdown():
    ctrl.recenter()
    ctrl.set_mode("still")
    pump(3)
    print(f"      桌面上静止时 CPU {cpu_percent(4):.2f}%")
    sounds = ctrl.sound._dir
    ctrl.shutdown()
    assert not sounds.exists()


app = QApplication([])
app.setQuitOnLastWindowClosed(False)
shutil.copytree(ROOT / "assets" / "cat", USER_SKINS_DIR / "mycat")
(USER_SKINS_DIR / "broken").mkdir()
(USER_SKINS_DIR / "broken" / "animations.json").write_text('{"name": "坏的"}', encoding="utf-8")
(USER_SKINS_DIR / "garbage").mkdir()
(USER_SKINS_DIR / "garbage" / "animations.json").write_text("{oops", encoding="utf-8")

ctrl = PetController(
    SpriteSet(ROOT / "assets" / "golden_cat"), Settings(), discover_skins(ROOT / "assets", USER_SKINS_DIR)
)
tray = Tray(ctrl)
ctrl.show()
pump(0.3)
try:
    for name, check in list(globals().items()):
        if name.startswith("check_"):
            check()
            print(f"[通过] {name[6:]}")
finally:
    shutil.rmtree(TMP, ignore_errors=True)
