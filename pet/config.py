"""用户设置、养成存档（~/.config/desktop_pet/）与开机自启文件。"""

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .core.life.life import Life

CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
SETTINGS_FILE = CONFIG_HOME / "desktop_pet" / "settings.json"
PET_FILE = CONFIG_HOME / "desktop_pet" / "pet.json"
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
USER_SKINS_DIR = DATA_HOME / "desktop_pet" / "skins"
AUTOSTART_FILE = CONFIG_HOME / "autostart" / "desktop-pet.desktop"
MAIN_FILE = Path(__file__).resolve().parent.parent / "main.py"

SCALES = {2: "小", 3: "中", 4: "大"}
MODES = {
    "free": "自由散步",
    "chase": "追鼠标（逗猫）",
    "dodge": "靠近自动避让",
    "still": "原地休息",
}
OPACITIES = {100: "不透明", 80: "80%", 60: "60%", 40: "40%"}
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
    sound_enabled: bool = False
    effects_enabled: bool = True
    click_through: bool = False
    opacity: int = 100
    reminder_minutes: int = 0
    reminders: list[dict] = field(default_factory=list)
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
            try:  # 留一份备份，避免下次保存时把养成进度和提醒彻底覆盖掉
                SETTINGS_FILE.replace(SETTINGS_FILE.with_suffix(".broken"))
            except OSError:
                pass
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
        for flag in (
            "gravity", "window_snap", "window_jump", "fullscreen_hide",
            "sound_enabled", "effects_enabled", "click_through",
        ):
            if isinstance(data.get(flag), bool):
                setattr(s, flag, data[flag])
        if data.get("reminder_minutes") in REMINDER_OPTIONS:
            s.reminder_minutes = data["reminder_minutes"]
        if data.get("opacity") in OPACITIES:
            s.opacity = data["opacity"]
        if isinstance(data.get("reminders"), list):
            s.reminders = data["reminders"]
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
        _write_json(SETTINGS_FILE, asdict(self), "设置")


def _write_json(path: Path, data: dict, what: str):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        print(f"{what}保存失败：{e}", file=sys.stderr)


def _backup_broken(path: Path, error: Exception, what: str):
    print(f"{what}无法读取，从头开始：{error}", file=sys.stderr)
    try:
        path.replace(path.with_suffix(".broken"))
    except OSError:
        pass


def load_life(settings: Settings) -> Life:
    """读取养成进度。还没有存档时，从旧版设置里接过饱食、精力、亲密度和投喂次数。"""
    try:
        data = json.loads(PET_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("格式不对")
        return Life.from_dict(data)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        _backup_broken(PET_FILE, e, "养成存档")
    life = Life()
    life.stats.satiety, life.stats.energy = float(settings.hunger), float(settings.energy)
    life.affection, life.feeds = settings.affection, settings.feeds
    life.first_seen = settings.first_seen or life.first_seen
    life.note("来到了你身边")
    return life


def save_life(life: Life):
    _write_json(PET_FILE, life.to_dict(), "养成进度")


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
