"""精简后的纯视图窗口：只负责透明置顶绘制、点击穿透遮罩、鼠标与文件拖放事件转发。"""

from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from .desk import draw_prop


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
        self._licking: QPointF | None = None
        self._prop: tuple[str, int] | None = None
        self._press_pos: QPoint | None = None
        self._dragging = False

    def render_frame(self, image: QImage, smooth: bool, draw_dy: int = 0):
        self._image = image
        self._smooth = smooth
        self._draw_dy = draw_dy
        self.update()

    def set_licking(self, mouth: QPointF | None):
        """在嘴边画上酸奶和舌头；mouth 是占画面的比例，None 表示擦干净。"""
        if mouth != self._licking:
            self._licking = mouth
            self.update()

    def set_prop(self, prop: tuple[str, int] | None):
        """身前的道具：(种类, 朝向)；None 表示没有。"""
        if prop != self._prop:
            self._prop = prop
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
        if self._prop is not None:
            kind, facing = self._prop
            draw_prop(p, kind, self.width(), facing, self._draw_dy)
        if self._licking is not None:
            s = self.width()
            m = QPointF(self._licking.x() * s, self._licking.y() * s + self._draw_dy)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#f07f8f"))
            p.drawEllipse(m + QPointF(0, s * 0.012), s * 0.014, s * 0.020)
            p.setBrush(QColor("#fffdf8"))
            for dx, dy, r in ((-0.022, -0.002, 0.012), (0.024, 0.002, 0.010), (-0.008, 0.030, 0.008)):
                p.drawEllipse(m + QPointF(dx * s, dy * s), r * s, r * s * 0.8)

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
