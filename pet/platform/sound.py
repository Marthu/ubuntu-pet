"""轻量级合成音效引擎：纯 Python 生成柔和 WAV 并通过 paplay/aplay 异步播放，零外部依赖。"""

import math
import shutil
import struct
import subprocess
import tempfile
import time
import wave
from pathlib import Path

RATE = 22050


def _write_wav(path: Path, samples: list[float]):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        frames = bytearray()
        for s in samples:
            v = max(-32767, min(32767, int(s * 32767)))
            frames.extend(struct.pack("<h", v))
        wf.writeframes(bytes(frames))


def _tone(freq0: float, freq1: float, dur: float, amp: float = 0.22, harmonic: float = 0.25) -> list[float]:
    n = int(RATE * dur)
    out = []
    phase = 0.0
    for i in range(n):
        u = i / max(1, n - 1)
        freq = freq0 + (freq1 - freq0) * u
        phase += 2.0 * math.pi * freq / RATE
        # 柔和的起音和收尾包络，避免爆音
        env = math.sin(math.pi * min(1.0, u / 0.12) * 0.5) if u < 0.12 else (1.0 - u) ** 1.3
        val = (math.sin(phase) + harmonic * math.sin(2.0 * phase)) * env * amp
        out.append(val)
    return out


def _purr(dur: float = 0.36, amp: float = 0.14) -> list[float]:
    """低沉轻柔的呼噜声。"""
    n = int(RATE * dur)
    out = []
    for i in range(n):
        t = i / RATE
        u = i / max(1, n - 1)
        env = math.sin(math.pi * u)
        mod = 0.55 + 0.45 * math.sin(2.0 * math.pi * 24.0 * t)
        carrier = math.sin(2.0 * math.pi * 115.0 * t) + 0.4 * math.sin(2.0 * math.pi * 230.0 * t)
        out.append(carrier * mod * env * amp)
    return out


def _chime() -> list[float]:
    """番茄钟 / 休息提醒的温柔双音叮咚。"""
    n1 = _tone(659.25, 659.25, 0.18, amp=0.20, harmonic=0.15)
    gap = [0.0] * int(RATE * 0.04)
    n2 = _tone(880.0, 880.0, 0.30, amp=0.22, harmonic=0.15)
    return n1 + gap + n2


def _feed_sound() -> list[float]:
    """轻快上升双音（投喂开心音效）。"""
    return _tone(520.0, 680.0, 0.09, amp=0.18) + [0.0] * int(RATE * 0.03) + _tone(700.0, 920.0, 0.14, amp=0.20)


def _meow_sound() -> list[float]:
    """轻柔上升再微降的小猫叫声。"""
    part1 = _tone(580.0, 820.0, 0.11, amp=0.18, harmonic=0.30)
    part2 = _tone(820.0, 640.0, 0.15, amp=0.16, harmonic=0.22)
    return part1 + part2


class SoundPlayer:
    """异步音效播放器。系统无音频后端或静音时安全静默跳过。"""

    MIN_INTERVAL = 0.35

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._cmd = shutil.which("paplay") or shutil.which("aplay")
        self._dir: Path | None = None
        self._files: dict[str, Path] = {}
        self._last_play = 0.0
        self._build_cache()

    def _build_cache(self):
        try:
            d = Path(tempfile.mkdtemp(prefix="desktop_pet_sfx_"))
            self._dir = d
            builders = {
                "meow": _meow_sound,
                "purr": _purr,
                "feed": _feed_sound,
                "chime": _chime,
            }
            for name, fn in builders.items():
                p = d / f"{name}.wav"
                _write_wav(p, fn())
                self._files[name] = p
        except OSError:
            self._files.clear()

    @property
    def available(self) -> bool:
        return bool(self._cmd and self._files)

    def play(self, name: str):
        if not self.enabled or not self._cmd:
            return
        path = self._files.get(name)
        if not path or not path.exists():
            return
        now = time.monotonic()
        if now - self._last_play < self.MIN_INTERVAL:
            return
        self._last_play = now
        try:
            subprocess.Popen(
                [self._cmd, str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass

    def close(self):
        if self._dir and self._dir.exists():
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None
