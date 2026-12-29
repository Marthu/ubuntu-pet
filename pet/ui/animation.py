"""加载精灵图、计算点击遮罩，并发现 assets/ 下的所有外观。"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBitmap, QImage, QPainter, QRegion


@dataclass
class Clip:
    fps: float
    right: list[QImage]
    left: list[QImage]

    @property
    def duration(self) -> float:
        return len(self.right) / self.fps

    def frames(self, facing: int) -> list[QImage]:
        return self.right if facing > 0 else self.left

    def index_at(self, elapsed: float) -> int:
        return int(elapsed * self.fps) % len(self.right)


class SpriteSet:
    def __init__(self, folder: Path):
        meta = json.loads((folder / "animations.json").read_text(encoding="utf-8"))
        self.id: str = folder.name
        self.name: str = meta.get("name", folder.name)
        self.frame_size: int = meta["frame_size"]
        self.base_size: int = meta.get("base_size", self.frame_size)
        self.smooth: bool = bool(meta.get("smooth", False))
        self.drag_anchor_y: float = float(meta.get("drag_anchor_y", 0.25))
        self.cling_seam_x: float = float(meta.get("cling_seam_x", 0.125))
        mouth_x, mouth_y = meta.get("mouth", (0.75, 0.55))  # 待机朝右时嘴的位置
        self.mouth: tuple[float, float] = (float(mouth_x), float(mouth_y))
        self._mouth_frames = int(meta.get("mouth_frames", 0))
        self.clips: dict[str, Clip] = {}
        self._masks: dict[tuple[str, int, int], QRegion] = {}
        for name, info in meta["animations"].items():
            self.clips[name] = self._load(folder / info["file"], info["fps"])
        if "idle" not in self.clips:
            raise ValueError(f"外观缺少 idle 动画：{folder}")
        self.idle_top_pad: float = self._measure_top_pad(self.clips["idle"].right[0])

    def _measure_top_pad(self, img: QImage) -> float:
        """测量待机帧顶部纯透明留白占整帧高度的比例，用于判断高处窗口顶边能否站下。"""
        h, w = img.height(), img.width()
        for y in range(h):
            for x in range(w):
                if img.pixelColor(x, y).alpha() >= 24:
                    return y / h
        return 0.0

    def side_for(self, scale: int) -> int:
        return self.base_size * scale

    def seam_for(self, side: int) -> int:
        return round(side * self.cling_seam_x)

    def top_pad_for(self, side: int) -> int:
        return int(side * self.idle_top_pad)

    def waiting_index(self, elapsed: float) -> int:
        """等着被喂时的待机帧：只在开头嘴没有偏离 mouth 的几帧里来回播放。"""
        clip = self.clips["idle"]
        n = min(self._mouth_frames, len(clip.right))
        if n <= 1:
            return 0 if n == 1 else clip.index_at(elapsed)
        step = int(elapsed * clip.fps) % (2 * n - 2)
        return min(step, 2 * n - 2 - step)

    def _load(self, path: Path, fps: float) -> Clip:
        size = self.frame_size
        if fps <= 0:
            raise ValueError(f"fps 必须大于 0：{path}")
        sheet = QImage(str(path))
        if sheet.isNull():
            raise FileNotFoundError(f"无法读取素材：{path}")
        if sheet.height() != size or sheet.width() < size or sheet.width() % size:
            raise ValueError(f"素材尺寸应为 {size} 的整数倍宽、{size} 高：{path}")
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)
        right = [sheet.copy(x, 0, size, size) for x in range(0, sheet.width(), size)]
        left = [frame.flipped(Qt.Orientation.Horizontal) for frame in right]
        return Clip(fps, right, left)

    def clip_for(self, name: str) -> Clip:
        if name in self.clips:
            return self.clips[name]
        if name == "jump" and "react" in self.clips:
            return self.clips["react"]
        return self.clips["idle"]

    def mask(self, name: str, facing: int, side: int) -> QRegion:
        """整组动画共用的不透明区域。用 Qt 原生位图生成，像素图和高清图都很快。"""
        clip = self.clip_for(name)
        key = (name if name in self.clips else ("react" if name == "jump" else "idle"), facing, side)
        if key not in self._masks:
            combined = QImage(side, side, QImage.Format.Format_ARGB32)
            combined.fill(0)
            p = QPainter(combined)
            if self.smooth:
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            for frame in clip.frames(facing):
                p.drawImage(combined.rect(), frame)
            p.end()
            self._masks[key] = QRegion(QBitmap.fromImage(combined.createAlphaMask()))
        return self._masks[key]


def discover_skins(*roots: Path) -> list[tuple[str, str, Path]]:
    """扫描各目录下带 animations.json 的外观，返回 (id, 显示名, 路径)。

    写坏的外观会跳过并提示；同名时以先扫描到的（内置）为准。
    """
    skins: dict[str, tuple[str, str, Path]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for folder in sorted(root.iterdir()):
            meta_file = folder / "animations.json"
            if folder.name in skins or not meta_file.is_file():
                continue
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                skins[folder.name] = (folder.name, str(meta.get("name", folder.name)), folder)
            except (OSError, ValueError, AttributeError) as e:
                print(f"跳过无法读取的外观 {folder}：{e}", file=sys.stderr)
    return list(skins.values())


# 加载外观时可能遇到的全部错误（缺文件、尺寸不对、字段缺失或类型错误）。
SKIN_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError)
