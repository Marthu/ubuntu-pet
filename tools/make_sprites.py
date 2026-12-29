"""生成占位像素小猫素材：每个动画一张横向排列的 PNG，外加 animations.json。

用法：.venv/bin/python -E tools/make_sprites.py
"""

import json
from pathlib import Path

from PySide6.QtGui import QColor, QImage

SIZE = 32
OUT = Path(__file__).resolve().parent.parent / "assets" / "cat"

OUTLINE = "#4a2c2a"
FUR = "#f5a54a"
STRIPE = "#d97b29"
CREAM = "#ffe9c9"
PINK = "#f28b94"
WHITE = "#ffffff"
HEART = "#e8455a"
BLUE = "#7fa8d8"


class Layer:
    """稀疏像素层，坐标到颜色。"""

    def __init__(self):
        self.px = {}

    def rect(self, x0, y0, x1, y1, color):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.px[x, y] = color

    def round_rect(self, x0, y0, x1, y1, color, r=2):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                dx = min(x - x0, x1 - x)
                dy = min(y - y0, y1 - y)
                if dx + dy >= r:
                    self.px[x, y] = color

    def dots(self, points, color):
        for p in points:
            self.px[p] = color

    def outlined(self):
        out = Layer()
        for x, y in self.px:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                out.px[x + dx, y + dy] = OUTLINE
        out.px.update(self.px)
        return out


def compose(*layers):
    img = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    img.fill(0)
    for layer in layers:
        for (x, y), color in layer.px.items():
            if 0 <= x < SIZE and 0 <= y < SIZE:
                img.setPixelColor(x, y, QColor(color))
    return img


def head(x, y, eyes="open"):
    """15x12 的头，(x, y) 是脸部左上角，耳朵再往上 4 格。"""
    h = Layer()
    for ex in (x + 1, x + 10):
        h.rect(ex, y - 2, ex + 3, y + 1, FUR)
        h.rect(ex + 1, y - 3, ex + 2, y - 3, FUR)
        h.rect(ex + 1, y - 1, ex + 2, y, PINK)
    h.round_rect(x, y, x + 14, y + 11, FUR, 3)
    h.rect(x + 7, y, x + 7, y + 2, STRIPE)
    h.rect(x + 5, y, x + 5, y + 1, STRIPE)
    h.rect(x + 9, y, x + 9, y + 1, STRIPE)
    h.round_rect(x + 5, y + 7, x + 11, y + 10, CREAM, 1)
    h = h.outlined()

    left, right, top = x + 4, x + 11, y + 4
    if eyes == "open":
        for ex in (left, right):
            h.rect(ex, top, ex + 1, top + 2, OUTLINE)
            h.px[ex, top] = WHITE
    elif eyes == "wide":
        for ex in (left, right):
            h.rect(ex - 1, top - 1, ex + 1, top + 2, WHITE)
            h.rect(ex, top, ex, top + 1, OUTLINE)
    elif eyes == "closed":
        for ex in (left, right):
            h.rect(ex - 1, top + 2, ex + 1, top + 2, OUTLINE)
    elif eyes == "happy":
        for ex in (left, right):
            h.dots([(ex - 1, top + 2), (ex, top + 1), (ex + 1, top + 2)], OUTLINE)
    h.px[x + 8, y + 7] = PINK
    h.dots([(x + 7, y + 8), (x + 9, y + 8)], OUTLINE)
    h.dots([(x + 2, y + 8), (x + 13, y + 8)], PINK)
    return h


def tail(points):
    t = Layer()
    for i, (x, y) in enumerate(points):
        color = STRIPE if i >= len(points) - 2 else FUR
        t.rect(x, y, x + 1, y + 1, color)
    return t.outlined()


def body(dy=0):
    b = Layer()
    b.round_rect(5, 18 + dy, 21, 26 + dy, FUR, 2)
    b.rect(8, 18 + dy, 8, 21 + dy, STRIPE)
    b.rect(11, 18 + dy, 11, 21 + dy, STRIPE)
    b.rect(9, 26 + dy, 18, 26 + dy, CREAM)
    return b.outlined()


def leg(x, y0, y1):
    p = Layer()
    p.rect(x, y0, x + 2, y1, FUR)
    p.rect(x, y1, x + 2, y1, CREAM)
    return p.outlined()


TAILS = [
    [(4, 20), (3, 18), (2, 16), (2, 14), (3, 12)],
    [(4, 20), (3, 18), (2, 16), (1, 14), (1, 12)],
]


def stand(head_dy=0, eyes="open", tail_i=0, body_dy=0, feet=((6, 30), (10, 30), (15, 30), (19, 30)), extra=None):
    # 先画远侧的腿，再画近侧的腿和身体，头最后画。
    legs = [leg(x, 25 + body_dy, y) for x, y in feet]
    tail_points = [(x, y + body_dy) for x, y in TAILS[tail_i]]
    layers = [tail(tail_points), *legs, body(body_dy)]
    # 让腿和身体连在一起：去掉身体底边与腿相交处的描边。
    joint = Layer()
    for x, _ in feet:
        joint.rect(x, 26 + body_dy, x + 2, 27 + body_dy, FUR)
    layers += [joint, head(15, 8 + head_dy + body_dy, eyes)]
    if extra:
        layers.append(extra)
    return compose(*layers)


def heart(x, y):
    h = Layer()
    h.dots([(x, y), (x + 1, y), (x + 3, y), (x + 4, y)], HEART)
    h.rect(x, y + 1, x + 4, y + 1, HEART)
    h.rect(x + 1, y + 2, x + 3, y + 2, HEART)
    h.px[x + 2, y + 3] = HEART
    return h


def sleep(breath, z):
    b = Layer()
    b.round_rect(2, 19 - breath, 24, 30, FUR, 4)
    b.rect(7, 19 - breath, 7, 22, STRIPE)
    b.rect(10, 19 - breath, 10, 22, STRIPE)
    t = Layer()
    t.rect(4, 28, 14, 30, FUR)
    t.rect(13, 28, 15, 30, STRIPE)
    zz = Layer()
    x, y = z
    zz.rect(x, y - 1, x + 3, y - 1, BLUE)
    zz.dots([(x + 2, y), (x + 1, y + 1)], BLUE)
    zz.rect(x, y + 2, x + 3, y + 2, BLUE)
    return compose(b.outlined(), t.outlined(), head(15, 19, "closed"), zz)


def hang(swing, eyes, arms_up=False):
    """被拎起或下落时的正面姿势。"""
    b = Layer()
    b.round_rect(11, 15, 20, 26, FUR, 2)
    b.round_rect(13, 17, 18, 25, CREAM, 1)
    if arms_up:
        paws = [leg(6, 13, 17), leg(23, 13, 17), leg(9 - swing, 25, 29), leg(20 + swing, 25, 29)]
    else:
        paws = [leg(8, 17, 21), leg(21, 17, 21), leg(11 + swing, 25, 30), leg(18 + swing, 25, 30)]
    t = tail([(21, 24), (23 + swing, 25), (25 + swing, 26), (26 + swing, 27)])
    return compose(t, *paws, b.outlined(), head(8, 5, eyes))


def cling(peek_dx=0, eyes="open"):
    """从左侧竖直边探出头和两只爪子扒着，x=4 是贴边竖线。"""
    b = Layer()
    b.round_rect(4, 14, 12 + peek_dx, 26, FUR, 2)
    b.rect(4, 18, 8, 18, STRIPE)
    b.rect(4, 21, 8, 21, STRIPE)
    paws = Layer()
    paws.rect(1, 13, 5, 16, FUR)
    paws.rect(1, 14, 3, 15, CREAM)
    paws.rect(1, 21, 5, 24, FUR)
    paws.rect(1, 22, 3, 23, CREAM)
    return compose(b.outlined(), head(6 + peek_dx, 9, eyes), paws.outlined())


ANIMATIONS = {
    "idle": (3, [
        stand(), stand(), stand(head_dy=1, tail_i=1), stand(head_dy=1, tail_i=1),
        stand(), stand(eyes="closed"), stand(head_dy=1, tail_i=1), stand(head_dy=1, tail_i=1),
    ]),
    "walk": (8, [
        stand(tail_i=0, feet=((5, 30), (11, 29), (14, 29), (20, 30))),
        stand(tail_i=0, body_dy=-1, feet=((7, 30), (9, 30), (16, 30), (18, 30))),
        stand(tail_i=1, feet=((8, 29), (8, 30), (17, 30), (17, 29))),
        stand(tail_i=1, body_dy=-1, feet=((7, 30), (10, 30), (15, 30), (19, 30))),
    ]),
    "sleep": (1, [sleep(0, (25, 12)), sleep(1, (27, 9))]),
    "drag": (4, [hang(-1, "wide"), hang(0, "wide"), hang(1, "wide"), hang(0, "wide")]),
    "fall": (8, [hang(0, "wide", arms_up=True), hang(1, "wide", arms_up=True)]),
    "react": (6, [
        stand(eyes="happy", head_dy=1),
        stand(eyes="happy", body_dy=-3, tail_i=1, feet=((6, 27), (10, 27), (15, 27), (19, 27)), extra=heart(5, 6)),
        stand(eyes="happy", head_dy=1, extra=heart(5, 4)),
        stand(eyes="happy", body_dy=-3, tail_i=1, feet=((6, 27), (10, 27), (15, 27), (19, 27)), extra=heart(5, 2)),
        stand(eyes="happy", extra=heart(5, 1)),
        stand(eyes="happy"),
    ]),
    "cling": (3, [
        cling(0, "open"), cling(0, "open"), cling(1, "open"), cling(1, "open"),
        cling(1, "closed"), cling(0, "open"),
    ]),
    "jump": (8, [
        stand(head_dy=1, body_dy=0, feet=((6, 30), (10, 30), (15, 30), (19, 30))),
        stand(body_dy=-4, tail_i=1, feet=((5, 26), (9, 27), (16, 25), (20, 25))),
        stand(body_dy=-5, tail_i=1, feet=((4, 25), (8, 26), (17, 24), (21, 24))),
        stand(body_dy=-2, tail_i=0, feet=((6, 28), (10, 28), (16, 28), (20, 28))),
    ]),
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {"name": "像素橘猫", "frame_size": SIZE, "cling_seam_x": 4 / SIZE, "mouth": [0.735, 0.52], "animations": {}}
    for name, (fps, frames) in ANIMATIONS.items():
        sheet = QImage(SIZE * len(frames), SIZE, QImage.Format.Format_ARGB32)
        sheet.fill(0)
        for i, frame in enumerate(frames):
            for y in range(SIZE):
                for x in range(SIZE):
                    sheet.setPixel(i * SIZE + x, y, frame.pixel(x, y))
        path = OUT / f"{name}.png"
        if not sheet.save(str(path)):
            raise SystemExit(f"保存失败：{path}")
        meta["animations"][name] = {"file": path.name, "fps": fps}
    (OUT / "animations.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"已生成 {len(ANIMATIONS)} 组动画：{OUT}")


if __name__ == "__main__":
    main()
