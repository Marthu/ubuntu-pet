"""养成面板：状态、学校、打工、游乐、商店、仓库六个页签。控件只建一次，之后原地刷新。"""

import datetime
from functools import partial

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..controller import PetController
from ..core.life import catalog as C
from ..core.life.stats import HAPPY_BONUS, HAPPY_LINE, SICK_NAMES
from .icons import icon, pixmap

TABS = ("状态", "学校", "打工", "游乐", "商店", "仓库")
KINDS = {"food": "食物", "comfort": "舒适用品", "medicine": "药品"}
BARS = (("satiety", "饱食"), ("comfort", "舒适"), ("health", "健康"), ("energy", "精力"), ("mood", "心情"))
BAR_COLORS = {"satiety": "#f2a154", "comfort": "#62b6cb", "health": "#e87a7a", "energy": "#e9c03f", "mood": "#b58be0"}

# 固定用浅色暖调，不跟随系统主题，深色主题下也看得清
STYLE = """
QWidget { color: #4a3b32; }
Panel { background: #fff8ee; }
QToolTip { color: #4a3b32; background: #fffdf8; border: 1px solid #e6d5bf; }
QScrollArea, #page { background: transparent; border: none; }
#head { background: #ffe9cc; border-radius: 12px; }
#title { font-weight: bold; }
#coins { font-weight: bold; color: #9a6700; background: #fff8e1; border-radius: 10px; padding: 4px 10px; }
#hint { color: #8a7768; }
#card { background: #ffffff; border: 1px solid #f0e2cf; border-radius: 10px; }
QTabWidget::pane { border: none; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; padding: 7px 9px; border-radius: 9px; margin: 4px 2px; }
QTabBar::tab:hover { background: #fdeeda; }
QTabBar::tab:selected { background: #f7a94b; color: #ffffff; font-weight: bold; }
QPushButton { background: #ffe3bd; border: none; border-radius: 9px; padding: 6px 12px; }
QPushButton:hover { background: #ffd49c; }
QPushButton:pressed { background: #f7bd74; }
QPushButton:disabled { background: #f3eee7; color: #b8aca0; }
QProgressBar { background: #f3e9dc; border: none; border-radius: 8px; min-height: 17px; max-height: 17px; text-align: center; }
QProgressBar::chunk { background: #f7bd74; border-radius: 8px; }
QListWidget { background: #ffffff; border: 1px solid #f0e2cf; border-radius: 10px; padding: 6px; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #e6d2b8; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def effects_text(item: C.Item | C.Play) -> str:
    parts = [
        f"{name} {value:+d}"
        for name, key in (
            ("心情", "mood"), ("饱食", "satiety"), ("舒适", "comfort"), ("精力", "energy"), ("健康", "health")
        )
        if (value := getattr(item, key, 0))
    ]
    if getattr(item, "cures", 0):
        parts.append("治小病" if item.cures == 1 else "什么病都能治")
    return "，".join(parts)


def requirement_text(job: C.Job) -> str:
    if not job.requires:
        return "无要求"
    return "、".join(f"{C.ABILITIES[a]}·{C.STAGES[level - 1].name}" for a, level in job.requires.items())


def _bar(maximum: int = 100, text: str = "%v") -> QProgressBar:
    bar = QProgressBar()
    bar.setRange(0, maximum)
    bar.setFormat(text)
    bar.setMinimumWidth(120)
    return bar


def _icon(key: str, size: int = 22) -> QLabel:
    label = QLabel()
    label.setPixmap(pixmap(key, size))
    return label


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


def _page() -> QWidget:
    page = QWidget()
    page.setObjectName("page")
    return page


def _card() -> tuple[QFrame, QGridLayout]:
    card = QFrame()
    card.setObjectName("card")
    grid = QGridLayout(card)
    grid.setContentsMargins(12, 10, 12, 10)
    return card, grid


def _section(key: str, text: str = "") -> tuple[QHBoxLayout, QLabel]:
    """卡片上方带图标的小标题。"""
    row = QHBoxLayout()
    label = QLabel(text)
    label.setObjectName("title")
    row.addWidget(_icon(key, 20))
    row.addWidget(label, 1)
    return row, label


def _button(text: str, slot) -> QPushButton:
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.clicked.connect(lambda _=False: slot())
    return button


def _scrolled(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(content)
    area.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    return area


class Panel(QWidget):
    def __init__(self, ctrl: PetController):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.ctrl = ctrl
        self.setWindowTitle("养成面板")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.resize(600, 760)

        layout = QVBoxLayout(self)
        banner = QFrame()
        banner.setObjectName("head")
        head = QHBoxLayout(banner)
        self.avatar = QLabel()
        self._avatar_of = ""
        self.title = QLabel()
        self.title.setObjectName("title")
        self.coins = QLabel()
        self.coins.setObjectName("coins")
        info = QVBoxLayout()
        now = QHBoxLayout()
        info.addWidget(self.title)
        info.addLayout(now)
        head.addWidget(self.avatar)
        head.addLayout(info, 1)
        head.addWidget(_icon("coins", 24))
        head.addWidget(self.coins, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(banner)

        self.activity = QLabel()
        self.activity_bar = _bar(1000, "")
        self.stop_button = _button("结束", ctrl.life.stop)
        now.addWidget(self.activity, 1)
        now.addWidget(self.activity_bar, 1)
        now.addWidget(self.stop_button)

        self.tabs = QTabWidget()
        self.tabs.setIconSize(QSize(20, 20))
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.tabBar().setUsesScrollButtons(False)
        for name, build in zip(
            TABS, (self._status_tab, self._school_tab, self._work_tab, self._play_tab, self._shop_tab, self._bag_tab)
        ):
            self.tabs.addTab(_scrolled(build()), icon(name), name)
        layout.addWidget(self.tabs, 1)

        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self.tabs.currentChanged.connect(self.refresh)
        ctrl.status_changed.connect(self.refresh)

    def open(self, tab: str = "状态"):
        self.tabs.setCurrentIndex(TABS.index(tab))
        self.message.clear()
        self.show()
        self.raise_()
        self.activateWindow()
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def _do(self, action, ok: str = ""):
        """执行一个操作，把结果写在底部。"""
        error = action()
        self.message.setStyleSheet("color: #c0392b;" if error else "color: #2e7d32;")
        self.message.setText(error or ok)
        self.refresh()

    # ---- 页签 ----

    def _status_tab(self) -> QWidget:
        page = _page()
        box = QVBoxLayout(page)
        card, grid = _card()
        self.stat_bars = {}
        for row, (key, name) in enumerate(BARS):
            grid.addWidget(_icon(key), row, 0)
            grid.addWidget(QLabel(name), row, 1)
            bar = self.stat_bars[key] = _bar()
            bar.setStyleSheet(f"QProgressBar::chunk {{ background: {BAR_COLORS[key]}; }}")
            grid.addWidget(bar, row, 2)
        grid.setColumnStretch(2, 1)
        box.addWidget(card)
        self.health_label = _hint("")
        box.addWidget(self.health_label)

        abilities = QHBoxLayout()
        self.ability_labels = {}
        for key, name in C.ABILITIES.items():
            card, inner = _card()
            label = self.ability_labels[key] = QLabel()
            inner.addWidget(_icon(key, 32), 0, 0, 2, 1)
            inner.addWidget(QLabel(name), 0, 1)
            inner.addWidget(label, 1, 1)
            inner.setColumnStretch(1, 1)
            abilities.addWidget(card, 1)
        box.addLayout(abilities)

        row = QHBoxLayout()
        self.bond = QLabel()
        row.addWidget(_icon("affection"))
        self.sign_button = _button("", lambda: self._do(self.ctrl.life.sign_in, "签到成功"))
        row.addWidget(self.bond, 1)
        self.sign_button.setIcon(icon("sign"))
        row.addWidget(self.sign_button)
        box.addLayout(row)

        box.addLayout(_section("diary", "成长日记")[0])
        self.diary = QListWidget()
        self.diary.setMinimumHeight(120)
        box.addWidget(self.diary, 1)
        self._diary_shown: list = []
        return page

    def _school_tab(self) -> QWidget:
        page = _page()
        box = QVBoxLayout(page)
        hint = _hint(
            f"每节课 {C.LESSON_SEC // 60} 分钟。同一类的三门课都学完，才能毕业升学。"
            f"同一门课一天上超过 {C.FATIGUE_FREE_LESSONS} 节会学得慢一些。"
        )
        box.addWidget(hint)
        self.school_titles, self.course_rows = {}, {}
        for ability in C.ABILITIES:
            group, grid = _card()
            courses = [c for c, v in C.COURSES.items() if v.ability == ability]
            for row, course in enumerate(courses):
                bar = _bar(1, "%v / %m 节")
                info = QLabel()
                one = _button("上一节", partial(self._start_class, course, False))
                many = _button("连续上", partial(self._start_class, course, True))
                cells = (_icon(course), QLabel(C.COURSES[course].name), bar, info, one, many)
                for column, cell in enumerate(cells):
                    grid.addWidget(cell, row, column)
                self.course_rows[course] = (bar, info, one, many)
            grid.setColumnStretch(2, 1)
            head, self.school_titles[ability] = _section(ability)
            box.addLayout(head)
            box.addWidget(group)
        box.addStretch(1)
        return page

    def _start_class(self, course: str, continuous: bool):
        self._do(partial(self.ctrl.life.start_class, course, continuous), "开始上课")

    def _work_tab(self) -> QWidget:
        page = _page()
        box = QVBoxLayout(page)
        box.addWidget(_hint(f"每班 {C.SHIFT_SEC // 60} 分钟，提前下班按时间结算；对应能力越高工资越高。"))
        card, grid = _card()
        box.addWidget(card)
        box.addStretch(1)
        self.job_rows = {}
        for row, (key, job) in enumerate(C.JOBS.items()):
            wage = QLabel()
            button = _button("去打工", lambda k=key: self._do(partial(self.ctrl.life.start_work, k), "出门打工啦"))
            for column, cell in enumerate((_icon(key), QLabel(job.name), _hint(requirement_text(job)), wage, button)):
                grid.addWidget(cell, row, column)
            self.job_rows[key] = (wage, button)
        grid.setColumnStretch(2, 1)
        return page

    def _play_tab(self) -> QWidget:
        page = _page()
        box = QVBoxLayout(page)
        box.addWidget(_hint(
            f"玩耍能让心情变好。心情到 {HAPPY_LINE:.0f} 以上，学习和挣钱快 {HAPPY_BONUS - 1:.0%}。"
            "提前回来不退门票，已经玩到的部分算数。"
        ))
        self.play_rows = {}
        for key, play in C.PLAYS.items():
            card, grid = _card()
            name = QLabel()
            button = _button("去玩", partial(self._start_play, key))
            grid.addWidget(_icon(key, 32), 0, 0, 2, 1)
            grid.addWidget(name, 0, 1)
            extra = f"，可能带回 1–{max(C.FISHING_CATCH)} 条小鱼干" if key == "fishing" else ""
            grid.addWidget(_hint(effects_text(play) + extra), 1, 1)
            price = f"{play.price} 元宝" if play.price else "免费"
            grid.addWidget(QLabel(f"{play.minutes} 分钟 · {price}"), 0, 2, 2, 1)
            grid.addWidget(button, 0, 3, 2, 1)
            grid.setColumnStretch(1, 1)
            box.addWidget(card)
            self.play_rows[key] = (name, button)
        box.addStretch(1)
        return page

    def _start_play(self, play: str):
        self._do(partial(self.ctrl.life.start_play, play), "出发啦，玩得开心～")

    def _shop_tab(self) -> QWidget:
        page = _page()
        box = QVBoxLayout(page)
        self.shop_rows = {}
        for kind, label in KINDS.items():
            group, grid = _card()
            box.addLayout(_section(kind, label)[0])
            items = [(k, v) for k, v in C.ITEMS.items() if v.kind == kind]
            for row, (key, item) in enumerate(items):
                owned = QLabel()
                one = _button("买 1", partial(self._buy, key, 1))
                five = _button("买 5", partial(self._buy, key, 5))
                price = QLabel(f"{item.price} 元宝")
                cells = (_icon(key), QLabel(item.name), _hint(effects_text(item)), price, owned, one, five)
                for column, cell in enumerate(cells):
                    grid.addWidget(cell, row, column)
                self.shop_rows[key] = (owned, one, five)
            grid.setColumnStretch(2, 1)
            box.addWidget(group)
        box.addStretch(1)
        return page

    def _buy(self, item: str, count: int):
        self._do(partial(self.ctrl.life.buy, item, count), f"买了 {count} 份{C.ITEMS[item].name}，放进仓库了")

    def _bag_tab(self) -> QWidget:
        page = _page()
        box = QVBoxLayout(page)
        self.bag_rows = {}
        for key, item in C.ITEMS.items():
            row = QFrame()
            row.setObjectName("card")
            line = QHBoxLayout(row)
            count = QLabel()
            button = _button("喂" if item.kind == "food" else "使用", partial(self._use, key))
            line.addWidget(_icon(key, 28))
            line.addWidget(QLabel(item.name))
            line.addWidget(_hint(effects_text(item)), 1)
            line.addWidget(count)
            line.addWidget(button)
            box.addWidget(row)
            self.bag_rows[key] = (row, count, button)
        self.bag_empty = QLabel("仓库空空的，去商店看看吧")
        box.addWidget(self.bag_empty)
        box.addStretch(1)
        return page

    def _use(self, item: str):
        self._do(partial(self.ctrl.life.use, item))

    # ---- 刷新 ----

    def refresh(self, *_):
        if not self.isVisible():
            return
        ctrl, life = self.ctrl, self.ctrl.life
        model = life.model
        self.title.setText(f"{ctrl.sprites.name} · {model.title()} · 相伴 {ctrl.companion.days_together} 天")
        self.coins.setText(f"元宝 {model.coins}")
        self._refresh_avatar()
        self.activity.setText(life.activity_detail())
        fraction, _ = model.progress()
        self.activity_bar.setValue(round(fraction * 1000))
        self.activity_bar.setVisible(life.busy)
        self.stop_button.setVisible(life.busy)
        (
            self._refresh_status, self._refresh_school, self._refresh_work,
            self._refresh_play, self._refresh_shop, self._refresh_bag,
        )[self.tabs.currentIndex()]()

    def _refresh_avatar(self):
        sprites = self.ctrl.sprites
        if sprites.id == self._avatar_of:
            return
        self._avatar_of = sprites.id
        mode = Qt.TransformationMode.SmoothTransformation if sprites.smooth else Qt.TransformationMode.FastTransformation
        pm = QPixmap.fromImage(sprites.clips["idle"].right[0]).scaled(112, 112, Qt.AspectRatioMode.KeepAspectRatio, mode)
        pm.setDevicePixelRatio(2)
        self.avatar.setPixmap(pm)

    def _refresh_status(self):
        model = self.ctrl.life.model
        stats = model.stats
        for key, _ in BARS:
            self.stat_bars[key].setValue(round(getattr(stats, key)))
        self.health_label.setText(
            ("身体很好" + ("，心情也好，学习和挣钱更快" if stats.happy else "，有点闷，带它出去玩玩吧" if stats.bored else ""))
            if not stats.sick
            else f"{SICK_NAMES[stats.sick]}中：做什么效率只有 {stats.efficiency:.0%}，去仓库或商店找药"
        )
        for key, label in self.ability_labels.items():
            label.setText(f"<b>{model.abilities[key]}</b> · {model.diploma_label(key)}")
        self.bond.setText(f"亲密度 {self.ctrl.companion.affection}　投喂 {self.ctrl.companion.feeds} 次")
        model.roll_day(datetime.date.today())
        self.sign_button.setText("今日已签到" if model.signed else f"每日签到 +{C.SIGN_IN_COINS}")
        self.sign_button.setEnabled(not model.signed)
        if model.diary != self._diary_shown:
            self._diary_shown = [list(entry) for entry in model.diary]
            self.diary.clear()
            self.diary.addItems([f"{day}　{text}" for day, text in reversed(model.diary)])

    def _refresh_school(self):
        model = self.ctrl.life.model
        act = model.activity
        for ability, title in self.school_titles.items():
            title.setText(f"{C.ABILITIES[ability]}（{model.abilities[ability]}） · {model.diploma_label(ability)}")
        for course, (bar, info, one, many) in self.course_rows.items():
            stage = model.stage_of(course)
            if stage is None:
                bar.setRange(0, 1)
                bar.setValue(1)
                bar.setFormat("全部毕业")
                info.setText("")
            else:
                bar.setRange(0, stage.lessons)
                bar.setValue(model.lessons[course])
                bar.setFormat(f"{stage.name} %v / %m 节")
                fee = f"学费 {stage.tuition}" if stage.tuition else "免费"
                if course in model.partial and stage.tuition:
                    fee = "学费已交"
                info.setText(f"+{stage.gain} · {fee}")
            running = act is not None and act.kind == "class" and act.key == course
            blocked = model.class_blocked(course)
            for button in (one, many):
                button.setEnabled(not running and blocked is None)
                button.setToolTip("" if running else blocked or "")
            one.setText("上课中" if running else "上一节")

    def _refresh_work(self):
        model = self.ctrl.life.model
        act = model.activity
        for key, (wage, button) in self.job_rows.items():
            wage.setText(f"{model.wage(key)} 元宝/小时")
            running = act is not None and act.kind == "work" and act.key == key
            blocked = model.job_blocked(key)
            button.setEnabled(not running and blocked is None)
            button.setText("打工中" if running else "去打工")
            button.setToolTip("" if running else blocked or "")

    def _refresh_play(self):
        model = self.ctrl.life.model
        act = model.activity
        for key, (name, button) in self.play_rows.items():
            times = f"　去过 {model.plays[key]} 次" if model.plays[key] else ""
            name.setText(f"<b>{C.PLAYS[key].name}</b>{times}")
            running = act is not None and act.kind == "play" and act.key == key
            blocked = model.play_blocked(key)
            button.setEnabled(not running and blocked is None)
            button.setText("正在玩" if running else "去玩")
            button.setToolTip("" if running else blocked or "")

    def _refresh_shop(self):
        model = self.ctrl.life.model
        for key, (owned, one, five) in self.shop_rows.items():
            owned.setText(f"有 {model.count(key)}")
            one.setEnabled(model.coins >= C.ITEMS[key].price)
            five.setEnabled(model.coins >= C.ITEMS[key].price * 5)

    def _refresh_bag(self):
        model = self.ctrl.life.model
        shown = 0
        for key, (row, count, button) in self.bag_rows.items():
            have = model.count(key)
            opened = key == "yogurt" and model.yogurt_left
            row.setVisible(bool(have or opened))
            shown += row.isVisibleTo(row.parentWidget())
            count.setText(f"×{have}" + (f"（开封的还剩 {model.yogurt_left} 勺）" if opened else ""))
            if key == "yogurt":
                button.setText("收起碗" if self.ctrl.yogurt.active else "端出来喂")
        self.bag_empty.setVisible(not shown)
