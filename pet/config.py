"""用户设置（~/.config/desktop_pet/settings.json）与开机自启文件。"""

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
SETTINGS_FILE = CONFIG_HOME / "desktop_pet" / "settings.json"
AUTOSTART_FILE = CONFIG_HOME / "autostart" / "desktop-pet.desktop"
MAIN_FILE = Path(__file__).resolve().parent.parent / "main.py"

SCALES = {2: "小", 3: "中", 4: "大"}
MODES = {
    "free": "自由散步",
    "chase": "追鼠标（逗猫）",
    "dodge": "靠近自动避让",
    "still": "原地休息",
}
REMINDER_OPTIONS = {
    0: "关闭",
    30: "每 30 分钟",
    45: "每 45 分钟",
    60: "每 60 分钟",
}


@dataclass
class Settings:
    x: int | None = None
    y: int | None = None
    scale: int = 3
    mode: str = "free"
    gravity: bool = False
    window_snap: bool = True
    window_jump: bool = True
    fullscreen_hide: bool = True
    sound_enabled: bool = True
    effects_enabled: bool = True
    reminder_minutes: int = 0
    skin: str = "golden_cat"
    affection: int = 0
    feeds: int = 0
    hunger: int = 85
    energy: int = 90
    first_seen: str = ""

    @property
    def walking(self) -> bool:
        return self.mode != "still"

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as e:
            print(f"设置文件无法读取，使用默认设置：{e}", file=sys.stderr)
            return cls()
        s = cls()
        if not isinstance(data, dict):
            return s
        if type(data.get("x")) is int and type(data.get("y")) is int:
            s.x, s.y = data["x"], data["y"]
        if data.get("scale") in SCALES:
            s.scale = data["scale"]
        if data.get("mode") in MODES:
            s.mode = data["mode"]
        elif isinstance(data.get("walking"), bool) and not data["walking"]:
            s.mode = "still"
        for flag in ("gravity", "window_snap", "window_jump", "fullscreen_hide", "sound_enabled", "effects_enabled"):
            if isinstance(data.get(flag), bool):
                setattr(s, flag, data[flag])
        if data.get("reminder_minutes") in REMINDER_OPTIONS:
            s.reminder_minutes = data["reminder_minutes"]
        if isinstance(data.get("skin"), str) and data["skin"]:
            s.skin = data["skin"]
        for key in ("affection", "feeds"):
            if type(data.get(key)) is int and data[key] >= 0:
                setattr(s, key, data[key])
        for key in ("hunger", "energy"):
            if type(data.get(key)) is int and 0 <= data[key] <= 100:
                setattr(s, key, data[key])
        if isinstance(data.get("first_seen"), str):
            s.first_seen = data["first_seen"]
        return s

    def save(self):
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = SETTINGS_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp.replace(SETTINGS_FILE)
        except OSError as e:
            print(f"设置保存失败：{e}", file=sys.stderr)


def autostart_enabled() -> bool:
    return AUTOSTART_FILE.exists()


def set_autostart(enabled: bool):
    if not enabled:
        AUTOSTART_FILE.unlink(missing_ok=True)
        return
    AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
    # -E 忽略 PYTHONPATH，避免 ROS 等环境的包混进来。
    AUTOSTART_FILE.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=桌面宠物\n"
        f'Exec="{sys.executable}" -E "{MAIN_FILE}"\n'
        "X-GNOME-Autostart-Delay=5\n",
        encoding="utf-8",
    )
