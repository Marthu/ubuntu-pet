"""生成 README 用的预览图：.venv/bin/python -E tools/make_preview.py"""

import ctypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    ctypes.CDLL("libxcb-cursor.so.0", mode=ctypes.RTLD_GLOBAL)
except OSError:
    ctypes.CDLL(str(ROOT / "vendor" / "libxcb-cursor.so.0"), mode=ctypes.RTLD_GLOBAL)

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from pet.ui.animation import SpriteSet
from pet.ui.bubble import Bubble

W, H, SIDE, SCALE = 860, 250, 144, 2
SHOTS = [
    ("golden_cat", "idle", "记住啦！15:00 开会"),
    ("golden_cat", "walk", ""),
    ("golden_cat", "react", "咕噜咕噜～"),
    ("golden_cat", "sleep", ""),
    ("cat", "idle", "喵！"),
]

app = QApplication([])
canvas = QImage(W * SCALE, H * SCALE, QImage.Format.Format_ARGB32)
canvas.setDevicePixelRatio(SCALE)
canvas.fill(QColor("#2b303b"))
p = QPainter(canvas)
step = W // len(SHOTS)
for i, (skin, clip, text) in enumerate(SHOTS):
    sprites = SpriteSet(ROOT / "assets" / skin)
    rect = QRect(i * step + (step - SIDE) // 2, H - SIDE - 20, SIDE, SIDE)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, sprites.smooth)
    p.drawImage(rect, sprites.clips[clip].right[0])
    if text:
        bubble = Bubble()
        top = rect.adjusted(0, sprites.top_pad_for(SIDE), 0, 0)
        bubble.say(text, top, QRect(0, 0, W, H))
        bubble.follow(top, QRect(0, 0, W, H))
        p.drawPixmap(top.center().x() - bubble.width() // 2, top.top() - bubble.height() - 6, bubble.grab())
        bubble.hide()
p.end()
out = ROOT / "docs" / "preview.png"
out.parent.mkdir(exist_ok=True)
canvas.save(str(out))
print(out)
