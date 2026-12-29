"""可以用鼠标拖动的桌面小道具（酸奶碗、勺子、毛线球）的公共窗口。"""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QWidget

IDLE_CLOSE_MS = 120_000  # 放着不动多久后自动收起

FLAGS = (
    Qt.WindowType.Tool
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.WindowDoesNotAcceptFocus
    | Qt.WindowType.NoDropShadowWindowHint
)


class Prop(QWidget):
    """可以拖动的透明小道具。"""

    grabbed = Signal()
    moved = Signal()
    released = Signal()
    dismissed = Signal()

    def __init__(self, title: str):
        super().__init__(None, FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(title)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._grip: QPoint | None = None
        self.place = QPoint()  # 期望位置；窗口管理器可能延迟或限制实际移动

    @property
    def held(self) -> bool:
        return self._grip is not None

    def put(self, pos: QPoint):
        self.place = pos
        self.move(pos)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.dismissed.emit()
        elif event.button() == Qt.MouseButton.LeftButton:
            self._grip = event.globalPosition().toPoint() - self.place
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.grabbed.emit()

    def mouseMoveEvent(self, event):
        if self._grip is not None:
            self.put(event.globalPosition().toPoint() - self._grip)
            self.moved.emit()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._grip is not None:
            self.let_go()
            self.released.emit()

    def let_go(self):
        self._grip = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
