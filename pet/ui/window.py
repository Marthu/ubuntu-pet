"""精简后的纯视图窗口：只负责透明置顶绘制、点击穿透遮罩、鼠标与文件拖放事件转发。"""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QImage, QPainter, QRegion
from PySide6.QtWidgets import QApplication, QWidget


class PetWindow(QWidget):
    left_clicked = Signal()
    double_clicked = Signal()
    drag_started = Signal()
    drag_moved = Signal(QPoint)
    drag_ended = Signal()
    menu_requested = Signal(QPoint)
    files_dropped = Signal(list)
    visibility_changed = Signal(bool)

    def __init__(self, side: int):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAcceptDrops(True)
        self.setWindowTitle("桌面宠物")
        self.setFixedSize(side, side)

        self._image: QImage | None = None
        self._smooth = False
        self._draw_dy = 0
        self._press_pos: QPoint | None = None
        self._dragging = False

    def render_frame(self, image: QImage, smooth: bool, draw_dy: int = 0):
        self._image = image
        self._smooth = smooth
        self._draw_dy = draw_dy
        self.update()

    def apply_mask(self, region: QRegion):
        self.setMask(region)

    def set_click_through(self, enabled: bool):
        """鼠标完全穿透。直接改原生窗口标志，避免 QWidget.setWindowFlag 重建窗口造成闪烁。"""
        self.winId()  # 确保原生窗口已创建
        self.windowHandle().setFlag(Qt.WindowType.WindowTransparentForInput, enabled)

    def paintEvent(self, _event):
        if self._image is None:
            return
        p = QPainter(self)
        if self._smooth:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        target = self.rect().translated(0, self._draw_dy) if self._draw_dy else self.rect()
        p.drawImage(target, self._image)

    def showEvent(self, event):
        super().showEvent(event)
        self.visibility_changed.emit(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self._press_pos = None
        self._dragging = False
        self.visibility_changed.emit(False)

    # ---- 鼠标与拖拽 ----

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._dragging = False
        elif event.button() == Qt.MouseButton.RightButton and self._press_pos is None:
            self.menu_requested.emit(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if self._press_pos is None:
            return
        pos = event.globalPosition().toPoint()
        if not self._dragging:
            if (pos - self._press_pos).manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            self.drag_started.emit()
        self.drag_moved.emit(pos)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        was_dragging = self._dragging
        self._press_pos = None
        self._dragging = False
        if was_dragging:
            self.drag_ended.emit()
        else:
            self.left_clicked.emit()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = None
            self._dragging = False
            self.double_clicked.emit()

    # ---- 文件拖放互动（只读取文件名，绝不改动用户文件）----

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        paths = [u.toLocalFile() for u in urls if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
