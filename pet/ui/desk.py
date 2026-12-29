"""上课、打工和游玩时的桌面表现：画在小猫身前的道具，以及头顶的进度牌。"""

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .icons import emoji_image

# 道具画在边长为 1 的正方形里（小猫朝右），只占身前下半部分
PROP_AREA = QRectF(0.40, 0.58, 0.60, 0.42)


def prop_rect(side: int, facing: int) -> QRect:
    """道具在宠物窗口里占的区域，要并进点击遮罩，否则画出来会被裁掉。"""
    left = PROP_AREA.left() if facing > 0 else 1.0 - PROP_AREA.right()
    return QRectF(left * side, PROP_AREA.top() * side, PROP_AREA.width() * side, PROP_AREA.height() * side).toAlignedRect()


def _box(p: QPainter, color: str, x: float, y: float, w: float, h: float, round_: float = 0.008):
    p.setPen(QPen(QColor(0, 0, 0, 90), 0.006))
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(x, y, w, h), round_, round_)


def _desk(p: QPainter):
    for x in (0.46, 0.92):
        _box(p, "#8a5a34", x, 0.80, 0.035, 0.19)
    _box(p, "#b9824f", 0.47, 0.80, 0.47, 0.11)
    _box(p, "#d29c63", 0.43, 0.755, 0.55, 0.05)


def _book(p: QPainter):
    p.setPen(QPen(QColor("#5b6b8c"), 0.008))
    p.setBrush(QColor("#fdfbf4"))
    for side in (-1, 1):
        p.drawPolygon(QPolygonF([
            QPointF(0.75, 0.755), QPointF(0.75 + side * 0.12, 0.745),
            QPointF(0.75 + side * 0.13, 0.685), QPointF(0.75, 0.705),
        ]))
    p.setPen(QPen(QColor("#a9b4c8"), 0.005))
    for y in (0.718, 0.733):
        p.drawLine(QPointF(0.66, y), QPointF(0.73, y + 0.004))
        p.drawLine(QPointF(0.77, y + 0.004), QPointF(0.84, y))


def _laptop(p: QPainter):
    _box(p, "#9aa3ad", 0.66, 0.735, 0.24, 0.022)
    p.setPen(QPen(QColor("#6b737d"), 0.008))
    p.setBrush(QColor("#c6ccd3"))
    p.drawPolygon(QPolygonF([
        QPointF(0.80, 0.737), QPointF(0.90, 0.737), QPointF(0.95, 0.60), QPointF(0.85, 0.60),
    ]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#fdfdfd"))
    p.drawEllipse(QPointF(0.875, 0.668), 0.014, 0.014)


def _bricks(p: QPainter):
    for row, (start, count) in enumerate(((0.52, 3), (0.59, 2), (0.66, 1))):
        for i in range(count):
            _box(p, "#c4603f" if (row + i) % 2 else "#d2714c", start + i * 0.145, 0.915 - row * 0.078, 0.14, 0.075)


def _flowers(p: QPainter):
    for x, color in ((0.56, "#f4728c"), (0.72, "#f7c548"), (0.88, "#9b7fe0")):
        p.setPen(QPen(QColor("#4f8a45"), 0.014))
        p.drawLine(QPointF(x, 0.90), QPointF(x, 0.76))
        p.setPen(QPen(QColor(0, 0, 0, 70), 0.005))
        p.setBrush(QColor(color))
        for dx, dy in ((0, -0.034), (0.033, -0.008), (0.020, 0.030), (-0.020, 0.030), (-0.033, -0.008)):
            p.drawEllipse(QPointF(x + dx, 0.75 + dy), 0.026, 0.026)
        p.setBrush(QColor("#fff3b0"))
        p.drawEllipse(QPointF(x, 0.75), 0.022, 0.022)
        p.setBrush(QColor("#c8774a"))
        p.drawPolygon(QPolygonF([
            QPointF(x - 0.065, 0.875), QPointF(x + 0.065, 0.875), QPointF(x + 0.048, 0.99), QPointF(x - 0.048, 0.99),
        ]))


def _flyers(p: QPainter):
    # 一摞传单，加一张刚抽出来的
    for i in range(4):
        _box(p, "#e9e4d6" if i % 2 else "#fdfbf4", 0.56 + i % 2 * 0.012, 0.93 - i * 0.028, 0.24, 0.030)
    p.save()
    p.translate(0.84, 0.80)
    p.rotate(14)
    _box(p, "#fdfbf4", -0.075, -0.09, 0.15, 0.19)
    _box(p, "#e8705a", -0.055, -0.068, 0.11, 0.045)
    p.setPen(QPen(QColor("#a9b4c8"), 0.009))
    for y in (0.005, 0.033, 0.061):
        p.drawLine(QPointF(-0.052, y), QPointF(0.052, y))
    p.restore()


PAINTERS = {
    "book": (_desk, _book),
    "laptop": (_desk, _laptop),
    "bricks": (_bricks,),
    "flowers": (_flowers,),
    "flyers": (_flyers,),
}


def draw_prop(p: QPainter, kind: str, side: int, facing: int, dy: int = 0):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(0, dy)
    p.scale(side, side)
    if facing < 0:
        p.translate(1, 0)
        p.scale(-1, 1)
    image = None if kind in PAINTERS else emoji_image(kind)
    if image is not None:  # 游乐道具直接用图标
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(0.60, 0.61, 0.38, 0.38), image)
    else:
        for paint in PAINTERS.get(kind, (_flowers,)):
            paint(p)
    p.restore()


class StatusTag(QWidget):
    """头顶的小牌子：在做什么、进度条；生病时变成红色。鼠标穿透。"""

    PAD = 8
    BAR = 5

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("桌面宠物进度")
        font = self.font()
        font.setPointSizeF(max(7.0, font.pointSizeF() - 1.5))
        self.setFont(font)
        self.text = ""
        self.fraction: float | None = None
        self.alert = False

    def set_content(self, text: str, fraction: float | None = None, alert: bool = False):
        if (text, fraction, alert) == (self.text, self.fraction, self.alert):
            return
        self.text, self.fraction, self.alert = text, fraction, alert
        metrics = self.fontMetrics()
        width = max(96 if fraction is not None else 0, metrics.horizontalAdvance(text) + 2 * self.PAD + 4)
        height = metrics.height() + 8 + (self.BAR + 3 if fraction is not None else 0)
        self.resize(width, height)
        self.update()

    def follow(self, pet: QRect, screen: QRect):
        x = max(screen.left(), min(pet.center().x() - self.width() // 2, screen.right() + 1 - self.width()))
        y = pet.top() - self.height() - 2
        if y < screen.top():
            y = pet.bottom() + 2
        self.move(x, y)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        edge = QColor("#c0392b" if self.alert else "#4a2c2a")
        p.setPen(QPen(edge, 1.4))
        p.setBrush(QColor("#fdecea" if self.alert else "#fffaf0"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        p.setPen(edge)
        line = QRect(0, 3, self.width(), self.fontMetrics().height() + 2)
        p.drawText(line, Qt.AlignmentFlag.AlignCenter, self.text)
        if self.fraction is not None:
            bar = QRectF(self.PAD, line.bottom() + 2, self.width() - 2 * self.PAD, self.BAR)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#e8ddd0"))
            p.drawRoundedRect(bar, 2.5, 2.5)
            p.setBrush(QColor("#6fbf73"))
            bar.setWidth(bar.width() * max(0.0, min(1.0, self.fraction)))
            p.drawRoundedRect(bar, 2.5, 2.5)
