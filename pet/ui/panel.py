"""养成面板：状态、学校、打工、商店、仓库五个页签。控件只建一次，之后原地刷新。"""

import datetime
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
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
from ..core.life.stats import SICK_NAMES

TABS = ("状态", "学校", "打工", "商店", "仓库")
KINDS = {"food": "食物", "comfort": "舒适用品", "medicine": "药品"}
BARS = (("satiety", "饱食"), ("comfort", "舒适"), ("health", "健康"), ("energy", "精力"))


def effects_text(item: C.Item) -> str:
    parts = [
        f"{name} +{value}"
        for name, value in (("饱食", item.satiety), ("舒适", item.comfort), ("精力", item.energy), ("健康", item.health))
        if value
    ]
    if item.cures:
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
    return area


class Panel(QWidget):
    def __init__(self, ctrl: PetController):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.ctrl = ctrl
        self.setWindowTitle("养成面板")
        self.resize(560, 720)

        layout = QVBoxLayout(self)
        head = QHBoxLayout()
        self.title = QLabel()
        self.coins = QLabel()
        self.coins.setStyleSheet("font-weight: bold; color: #b8860b;")
        head.addWidget(self.title, 1)
        head.addWidget(self.coins)
        layout.addLayout(head)

        now = QHBoxLayout()
        self.activity = QLabel()
        self.activity_bar = _bar(1000, "")
        self.stop_button = _button("结束", ctrl.life.stop)
        now.addWidget(self.activity, 1)
        now.addWidget(self.activity_bar, 1)
        now.addWidget(self.stop_button)
        layout.addLayout(now)

        self.tabs = QTabWidget()
        for name, build in zip(
            TABS, (self._status_tab, self._school_tab, self._work_tab, self._shop_tab, self._bag_tab)
        ):
            self.tabs.addTab(_scrolled(build()), name)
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
        page = QWidget()
        box = QVBoxLayout(page)
        grid = QGridLayout()
        self.stat_bars = {}
        for row, (key, name) in enumerate(BARS):
            grid.addWidget(QLabel(name), row, 0)
            self.stat_bars[key] = _bar()
            grid.addWidget(self.stat_bars[key], row, 1)
        box.addLayout(grid)
        self.health_label = QLabel()
        box.addWidget(self.health_label)

        abilities = QGroupBox("能力")
        inner = QGridLayout(abilities)
        self.ability_labels = {}
        for row, (key, name) in enumerate(C.ABILITIES.items()):
            inner.addWidget(QLabel(name), row, 0)
            self.ability_labels[key] = QLabel()
            inner.addWidget(self.ability_labels[key], row, 1)
        inner.setColumnStretch(1, 1)
        box.addWidget(abilities)

        row = QHBoxLayout()
        self.bond = QLabel()
        self.sign_button = _button("", lambda: self._do(self.ctrl.life.sign_in, "签到成功"))
        row.addWidget(self.bond, 1)
        row.addWidget(self.sign_button)
        box.addLayout(row)

        box.addWidget(QLabel("成长日记"))
        self.diary = QListWidget()
        self.diary.setMinimumHeight(120)
        box.addWidget(self.diary, 1)
        self._diary_shown: list = []
        return page

    def _school_tab(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        hint = QLabel(
            f"每节课 {C.LESSON_SEC // 60} 分钟。同一类的三门课都学完，才能毕业升学。"
            f"同一门课一天上超过 {C.FATIGUE_FREE_LESSONS} 节会学得慢一些。"
        )
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.school_groups, self.course_rows = {}, {}
        for ability in C.ABILITIES:
            group = QGroupBox()
            grid = QGridLayout(group)
            courses = [c for c, v in C.COURSES.items() if v.ability == ability]
            for row, course in enumerate(courses):
                bar = _bar(1, "%v / %m 节")
                info = QLabel()
                one = _button("上一节", partial(self._start_class, course, False))
                many = _button("连续上", partial(self._start_class, course, True))
                grid.addWidget(QLabel(C.COURSES[course].name), row, 0)
                grid.addWidget(bar, row, 1)
                grid.addWidget(info, row, 2)
                grid.addWidget(one, row, 3)
                grid.addWidget(many, row, 4)
                self.course_rows[course] = (bar, info, one, many)
            grid.setColumnStretch(1, 1)
            self.school_groups[ability] = group
            box.addWidget(group)
        box.addStretch(1)
        return page

    def _start_class(self, course: str, continuous: bool):
        self._do(partial(self.ctrl.life.start_class, course, continuous), "开始上课")

    def _work_tab(self) -> QWidget:
        page = QWidget()
        grid = QGridLayout(page)
        hint = QLabel(f"每班 {C.SHIFT_SEC // 60} 分钟，提前下班按时间结算；对应能力越高工资越高。")
        hint.setWordWrap(True)
        grid.addWidget(hint, 0, 0, 1, 4)
        self.job_rows = {}
        for row, (key, job) in enumerate(C.JOBS.items(), start=1):
            wage = QLabel()
            button = _button("去打工", lambda k=key: self._do(partial(self.ctrl.life.start_work, k), "出门打工啦"))
            grid.addWidget(QLabel(job.name), row, 0)
            grid.addWidget(QLabel(requirement_text(job)), row, 1)
            grid.addWidget(wage, row, 2)
            grid.addWidget(button, row, 3)
            self.job_rows[key] = (wage, button)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(len(C.JOBS) + 1, 1)
        return page

    def _shop_tab(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        self.shop_rows = {}
        for kind, label in KINDS.items():
            group = QGroupBox(label)
            grid = QGridLayout(group)
            items = [(k, v) for k, v in C.ITEMS.items() if v.kind == kind]
            for row, (key, item) in enumerate(items):
                owned = QLabel()
                one = _button("买 1", partial(self._buy, key, 1))
                five = _button("买 5", partial(self._buy, key, 5))
                grid.addWidget(QLabel(item.name), row, 0)
                grid.addWidget(QLabel(effects_text(item)), row, 1)
                grid.addWidget(QLabel(f"{item.price} 元宝"), row, 2)
                grid.addWidget(owned, row, 3)
                grid.addWidget(one, row, 4)
                grid.addWidget(five, row, 5)
                self.shop_rows[key] = (owned, one, five)
            grid.setColumnStretch(1, 1)
            box.addWidget(group)
        box.addStretch(1)
        return page

    def _buy(self, item: str, count: int):
        self._do(partial(self.ctrl.life.buy, item, count), f"买了 {count} 份{C.ITEMS[item].name}，放进仓库了")

    def _bag_tab(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        self.bag_rows = {}
        for key, item in C.ITEMS.items():
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            count = QLabel()
            button = _button("喂" if item.kind == "food" else "使用", partial(self._use, key))
            line.addWidget(QLabel(item.name))
            line.addWidget(QLabel(effects_text(item)), 1)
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
        self.activity.setText(life.activity_detail())
        fraction, _ = model.progress()
        self.activity_bar.setValue(round(fraction * 1000))
        self.activity_bar.setVisible(life.busy)
        self.stop_button.setVisible(life.busy)
        (
            self._refresh_status, self._refresh_school, self._refresh_work, self._refresh_shop, self._refresh_bag
        )[self.tabs.currentIndex()]()

    def _refresh_status(self):
        model = self.ctrl.life.model
        stats = model.stats
        for key, _ in BARS:
            self.stat_bars[key].setValue(round(getattr(stats, key)))
        self.health_label.setText(
            "身体很好" if not stats.sick
            else f"{SICK_NAMES[stats.sick]}中：做什么效率只有 {stats.efficiency:.0%}，去仓库或商店找药"
        )
        for key, label in self.ability_labels.items():
            label.setText(f"{model.abilities[key]}（{model.diploma_label(key)}）")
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
        for ability, group in self.school_groups.items():
            group.setTitle(f"{C.ABILITIES[ability]}（{model.abilities[ability]}） · {model.diploma_label(ability)}")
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
