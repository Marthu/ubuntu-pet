"""界面小图标：用系统的彩色 emoji 字体画，没有这个字体时不显示图标。"""

from functools import lru_cache

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFont, QFontDatabase, QIcon, QImage, QPainter, QPixmap

FONT = "Noto Color Emoji"  # Ubuntu 桌面版自带
SIZE = 128

# 键是 catalog 里的 id、状态名或页签名
EMOJI = {
    "状态": "🐾", "学校": "🎒", "打工": "💼", "游乐": "🎡", "商店": "🛒", "仓库": "📦",
    "coins": "💰", "sign": "📅", "diary": "📔", "affection": "💕",
    "satiety": "🍖", "comfort": "🛁", "health": "❤️", "energy": "⚡", "mood": "😊",
    "int": "🧠", "str": "💪", "cha": "✨",
    "food": "🍽️", "medicine": "🏥",
    "chinese": "📖", "math": "📐", "science": "🔬", "pe": "⚽", "martial": "🥋", "craft": "✂️",
    "music": "🎵", "art": "🎨", "manners": "🎩",
    "bricks": "🧱", "flyers": "📄", "florist": "💐", "carpenter": "🔨", "reporter": "📰", "guard": "👮",
    "actor": "🎭", "gardener": "🌱", "coach": "🏅", "singer": "🎤", "paralegal": "⚖️", "editor": "📝",
    "architect": "🏛️", "conductor": "🎼",
    "sunbathe": "🌞", "park": "🌳", "fishing": "🎣", "games": "🎮", "picnic": "🧺", "movie": "🎬",
    "spa": "♨️", "amusement": "🎡", "beach": "🏖️",
    "milk": "🥛", "fish": "🐟", "yogurt": "🥣", "can": "🥫", "comb": "🎀", "blanket": "🧣", "bath": "🧴",
    "paste": "🍯", "cold_medicine": "💊", "special_medicine": "💉",
}


@lru_cache(maxsize=None)
def emoji_image(key: str) -> QImage | None:
    if key not in EMOJI or FONT not in QFontDatabase.families():
        return None
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    font = QFont(FONT)
    font.setPixelSize(round(SIZE * 0.8))
    p = QPainter(image)
    p.setFont(font)
    p.drawText(QRect(0, 0, SIZE, SIZE), Qt.AlignmentFlag.AlignCenter, EMOJI[key])
    p.end()
    return image


def pixmap(key: str, size: int, ratio: float = 2.0) -> QPixmap:
    image = emoji_image(key)
    if image is None:
        return QPixmap()
    side = round(size * ratio)
    scaled = image.scaled(
        side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    pm = QPixmap.fromImage(scaled)
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(key: str) -> QIcon:
    image = emoji_image(key)
    return QIcon() if image is None else QIcon(QPixmap.fromImage(image))
