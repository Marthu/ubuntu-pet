"""新建提醒的小窗口。"""

import datetime

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QRadioButton,
    QSpinBox,
    QTimeEdit,
)

from ..core.reminders import MAX_MESSAGE


class ReminderDialog(QDialog):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("新建提醒")

        self.message = QLineEdit()
        self.message.setMaxLength(MAX_MESSAGE)
        self.message.setPlaceholderText("例如：开会、收衣服、喝水")

        self.use_countdown = QRadioButton("倒计时")
        self.use_countdown.setChecked(True)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 24 * 60)
        self.minutes.setValue(10)
        self.minutes.setSuffix(" 分钟后")

        self.use_clock = QRadioButton("指定时刻")
        self.time = QTimeEdit(QTime.currentTime().addSecs(3600))
        self.time.setDisplayFormat("HH:mm")
        self.daily = QCheckBox("每天重复")

        clock_row = QHBoxLayout()
        clock_row.addWidget(self.time)
        clock_row.addWidget(self.daily)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("添加")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form = QFormLayout(self)
        form.addRow("内容", self.message)
        form.addRow(self.use_countdown, self.minutes)
        form.addRow(self.use_clock, clock_row)
        form.addRow(buttons)

        self.use_countdown.toggled.connect(self._sync_enabled)
        self._sync_enabled()

    def _sync_enabled(self, *_):
        countdown = self.use_countdown.isChecked()
        self.minutes.setEnabled(countdown)
        self.time.setEnabled(not countdown)
        self.daily.setEnabled(not countdown)

    def clock_time(self) -> datetime.time:
        t = self.time.time()
        return datetime.time(t.hour(), t.minute())
