"""陪伴与轻养成系统：抚摸识别、情境台词、拖拽文件反馈、番茄钟、提醒、饱食/精力与系统负载。

全部纯 Python 实现，不依赖 Qt，方便单元测试。
"""

import datetime
import random
from dataclasses import dataclass
from pathlib import Path

# ---- 抚摸（摸头）检测 ----


class PettingDetector:
    """检测鼠标在宠物可见区域内来回轻抚（无需按键），触发咕噜开心反应。"""

    MIN_STROKE = 10.0
    REVERSALS_NEEDED = 3
    WINDOW_SEC = 1.6
    COOLDOWN_SEC = 4.0

    def __init__(self):
        self._last_x: float | None = None
        self._anchor_x: float | None = None
        self._dir: int = 0
        self._reversals: list[float] = []
        self._cooldown_until: float = 0.0

    def reset(self):
        self._last_x = None
        self._anchor_x = None
        self._dir = 0
        self._reversals.clear()

    def feed(self, x: float, inside: bool, now: float) -> bool:
        if not inside:
            self.reset()
            return False
        if now < self._cooldown_until:
            self._last_x = x
            return False
        if self._anchor_x is None:
            self._anchor_x = x
            self._last_x = x
            return False
        dx = x - self._anchor_x
        if abs(dx) < self.MIN_STROKE:
            self._last_x = x
            return False
        new_dir = 1 if dx > 0 else -1
        if self._dir != 0 and new_dir != self._dir:
            self._reversals = [t for t in self._reversals if now - t <= self.WINDOW_SEC]
            self._reversals.append(now)
            if len(self._reversals) >= self.REVERSALS_NEEDED:
                self.reset()
                self._cooldown_until = now + self.COOLDOWN_SEC
                return True
        self._dir = new_dir
        self._anchor_x = x
        self._last_x = x
        return False


# ---- 系统 CPU/内存 轻感知（直接读 /proc，零外部依赖）----


class SystemMonitor:
    """按需采样 Linux /proc/stat 与 /proc/meminfo，高负载持续时给出一次轻提示。"""

    CPU_HIGH_THRESHOLD = 80.0
    STREAK_NEEDED = 3
    COOLDOWN_SEC = 900.0

    def __init__(self):
        self._prev: tuple[int, int] | None = None
        self._high_streak = 0
        self._cooldown_until = 0.0
        self.cpu_percent: float = 0.0
        self.mem_percent: float = 0.0

    @staticmethod
    def _read_cpu_totals() -> tuple[int, int] | None:
        try:
            with open("/proc/stat", "r", encoding="utf-8") as f:
                parts = f.readline().split()
            if len(parts) < 5 or parts[0] != "cpu":
                return None
            nums = [int(x) for x in parts[1:]]
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
            return idle, sum(nums)
        except OSError:
            return None

    @staticmethod
    def _read_mem_percent() -> float:
        try:
            info = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    k, *rest = line.split()
                    if k in ("MemTotal:", "MemAvailable:") and rest:
                        info[k] = int(rest[0])
                    if len(info) == 2:
                        break
            total = info.get("MemTotal:", 0)
            avail = info.get("MemAvailable:", total)
            return max(0.0, min(100.0, (total - avail) * 100.0 / total)) if total > 0 else 0.0
        except OSError:
            return 0.0

    def sample(self, now: float, cpu_override: float | None = None) -> str | None:
        if cpu_override is not None:
            self.cpu_percent = cpu_override
        else:
            cur = self._read_cpu_totals()
            self.mem_percent = self._read_mem_percent()
            if cur is None:
                return None
            if self._prev is None:
                self._prev = cur
                return None
            d_idle = cur[0] - self._prev[0]
            d_total = cur[1] - self._prev[1]
            self._prev = cur
            if d_total <= 0:
                return None
            self.cpu_percent = max(0.0, min(100.0, (1.0 - d_idle / d_total) * 100.0))

        if self.cpu_percent >= self.CPU_HIGH_THRESHOLD:
            self._high_streak += 1
        else:
            self._high_streak = 0

        if self._high_streak >= self.STREAK_NEEDED and now >= self._cooldown_until:
            self._high_streak = 0
            self._cooldown_until = now + self.COOLDOWN_SEC
            return "电脑好忙呀，风扇呼呼转～"
        return None


# ---- 台词库与场景分类 ----

APP_KEYWORDS = {
    "code": ("cursor", "code", "terminal", "konsole", "alacritty", "kitty", "pycharm", "idea", "nvim", "vim", "tmux", "terminator"),
    "chat": ("wechat", "feishu", "lark", "slack", "telegram", "discord", "qq", "dingtalk"),
    "browser": ("chrome", "chromium", "firefox", "edge", "brave"),
    "doc": ("evince", "okular", "libreoffice", "wps", "obsidian", "notion"),
}

APP_LINES = {
    "code": ["写代码辛苦啦～", "别忘提交代码哦", "这个 bug 一定能解掉！", "我帮你盯着终端呢", "歇会儿再 debug 吧"],
    "chat": ["有人找你聊天吗？", "回完消息陪我玩会儿～", "滴滴滴，好热闹呀"],
    "browser": ["在看什么有趣的呀？", "让我也凑过来瞄一眼～", "逛累了记得歇歇眼睛"],
    "doc": ["看资料好认真！", "我安静趴着不打扰你"],
}

TIME_LINES = {
    "morning": ["早上好呀！今天元气满满～", "新的一天开始啦，喵～"],
    "noon": ["快到午饭时间啦，别饿着！", "中午记得吃顿好的哦"],
    "afternoon": ["下午茶时间到～伸个懒腰吧", "有点困的话喝口水提提神"],
    "night": ["夜深啦，早点休息哦", "熬夜对眼睛不好，喵～"],
}

GENERAL_LINES = ["喵～", "今天也要加油哦", "记得休息一下眼睛", "陪你一会儿", "好想晒太阳", "随时可以摸摸我哦"]
CLICK_LINES = ["喵！", "嘿嘿", "再摸摸～", "好舒服", "最喜欢你啦"]
WAKE_LINES = ["唔…醒了", "哈欠～"]
CLING_LINES = ["偷偷看你～", "抓紧啦！", "在忙什么呢？", "这里视野真好", "陪你一起看"]
PET_LINES = ["咕噜咕噜～", "摸头最舒服啦～", "呼噜呼噜，别停～", "最喜欢你摸我啦！"]
FEED_FISH_LINES = ["嗷呜～小鱼干真香！", "咔嚓咔嚓，酥脆小鱼干！", "谢谢投喂！再来一条～"]
FEED_CAN_LINES = ["哇！是豪华猫罐头！", "太丰盛啦，幸福到转圈～", "吃得饱饱的，最喜欢你了！"]
YOGURT_LINES = ["吧唧吧唧～", "酸酸甜甜！", "再来一勺～", "啊——", "好滑好香～"]
YARN_LINES = ["抓到毛线球啦！", "再扔一次，再扔一次！", "嘿咻，扑住了～", "这个球归我啦！"]
HUNGRY_LINES = ["肚子咕噜噜叫了，想吃小鱼干～", "有点饿啦，能喂点零食吗？"]
CHASE_CAUGHT_LINES = ["抓到光标啦！", "喵！抓住你了～", "嘿嘿，追上啦！"]
JUMP_LINES = ["起飞！", "跳过来啦～", "换个窗台晒太阳"]
REMINDER_LINES = ["站起来伸个懒腰、喝口水吧～", "连续看屏幕很久啦，眺望远方 20 秒吧～", "活动一下肩膀和脖子哦，喵～"]

FILE_GROUPS = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"},
    "code": {".py", ".c", ".cpp", ".h", ".hpp", ".rs", ".go", ".js", ".ts", ".tsx", ".sh", ".yaml", ".yml", ".json"},
    "doc": {".pdf", ".md", ".txt", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx"},
    "media": {".mp4", ".mkv", ".mov", ".avi", ".mp3", ".wav", ".flac", ".ogg"},
    "archive": {".zip", ".tar", ".gz", ".xz", ".7z", ".rar"},
}

FILE_REACTIONS = {
    "image": "「{name}」好看呀，是给我看的吗？",
    "code": "收到「{name}」，祝这份代码零 bug！",
    "doc": "「{name}」好多字呀，我看得都犯困了…",
    "media": "「{name}」好像很有趣，一起看嘛？",
    "archive": "「{name}」鼓鼓囊囊的，里面藏着小鱼干吗？",
    "other": "嗅嗅「{name}」…这是什么宝贝呀？",
}


def classify_app(wm_class: str) -> str | None:
    low = (wm_class or "").lower()
    if not low:
        return None
    for cat, words in APP_KEYWORDS.items():
        if any(w in low for w in words):
            return cat
    return None


def classify_file(path_str: str) -> str:
    ext = Path(path_str).suffix.lower()
    for cat, exts in FILE_GROUPS.items():
        if ext in exts:
            return cat
    return "other"


def time_bucket(hour: int, minute: int = 0) -> str | None:
    hm = hour * 60 + minute
    if 360 <= hm < 570:
        return "morning"
    if 690 <= hm < 810:
        return "noon"
    if 900 <= hm < 1050:
        return "afternoon"
    if hm >= 1350 or hm < 300:
        return "night"
    return None


class ContextLines:
    """结合当前应用与时段挑台词，并避免连续重复。"""

    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self._recent: list[str] = []

    def pick(self, pool: list[str]) -> str:
        fresh = [line for line in pool if line not in self._recent]
        choice = self.rng.choice(fresh or pool)
        self._recent.append(choice)
        if len(self._recent) > 4:
            self._recent.pop(0)
        return choice

    def random_chat(self, wm_class: str = "", now: datetime.datetime | None = None, hungry: bool = False) -> str:
        if hungry and self.rng.random() < 0.45:
            return self.pick(HUNGRY_LINES)
        now = now or datetime.datetime.now()
        cat = classify_app(wm_class)
        tb = time_bucket(now.hour, now.minute)
        pools = [GENERAL_LINES]
        if cat:
            pools.extend([APP_LINES[cat], APP_LINES[cat]])
        if tb:
            pools.append(TIME_LINES[tb])
        return self.pick(self.rng.choice(pools))


# ---- 番茄钟 + 健康提醒 + 轻养成（饱食/精力/亲密度）----


@dataclass
class CompanionEvent:
    kind: str  # "pomodoro_focus_done" | "pomodoro_break_done" | "health_reminder"
    message: str


class CompanionTracker:
    """管理番茄钟、定时休息提醒与轻度养成状态（绝不惩罚或饿死）。"""

    def __init__(
        self,
        affection: int = 0,
        feeds: int = 0,
        hunger: int = 85,
        energy: int = 90,
        first_seen: str = "",
        reminder_minutes: int = 0,
        today: datetime.date | None = None,
        rng=None,
    ):
        self.affection = max(0, affection)
        self.feeds = max(0, feeds)
        self.hunger = float(max(0, min(100, hunger)))
        self.energy = float(max(0, min(100, energy)))
        now_day = today or datetime.date.today()
        self.first_seen = first_seen or now_day.isoformat()
        self.reminder_minutes = reminder_minutes
        self._reminder_elapsed = 0.0
        self._mood_boost_until = 0.0
        self._clock = 0.0
        self.lines = ContextLines(rng)

        self.pomodoro_phase = "off"
        self.pomodoro_remaining = 0.0
        self._break_seconds = 300.0

    @property
    def hunger_int(self) -> int:
        return int(round(self.hunger))

    @property
    def energy_int(self) -> int:
        return int(round(self.energy))

    @property
    def is_hungry(self) -> bool:
        return self.hunger < 30.0

    @property
    def is_tired(self) -> bool:
        return self.energy < 40.0

    @property
    def days_together(self) -> int:
        try:
            start = datetime.date.fromisoformat(self.first_seen)
            return max(1, (datetime.date.today() - start).days + 1)
        except ValueError:
            return 1

    def set_reminder_minutes(self, minutes: int):
        self.reminder_minutes = max(0, minutes)
        self._reminder_elapsed = 0.0

    def start_pomodoro(self, focus_minutes: float = 25.0, break_minutes: float = 5.0):
        self.pomodoro_phase = "focus"
        self.pomodoro_remaining = focus_minutes * 60.0
        self._break_seconds = break_minutes * 60.0

    def cancel_pomodoro(self):
        self.pomodoro_phase = "off"
        self.pomodoro_remaining = 0.0

    def pomodoro_label(self) -> str:
        if self.pomodoro_phase == "off":
            return ""
        secs = max(0, int(round(self.pomodoro_remaining)))
        m, s = divmod(secs, 60)
        tag = "专注中" if self.pomodoro_phase == "focus" else "休息中"
        return f"{tag} {m:02d}:{s:02d}"

    def on_interact(self, points: int = 1):
        self.affection += points
        self._mood_boost_until = self._clock + 300.0

    def feed(self, kind: str = "fish") -> str:
        self.feeds += 1
        if kind == "can":
            self.hunger = min(100.0, self.hunger + 45.0)
            self.energy = min(100.0, self.energy + 15.0)
            self.on_interact(6)
            return self.lines.pick(FEED_CAN_LINES)
        self.hunger = min(100.0, self.hunger + 22.0)
        self.energy = min(100.0, self.energy + 6.0)
        self.on_interact(3)
        return self.lines.pick(FEED_FISH_LINES)

    def eat_yogurt(self, finished: bool) -> str:
        """吃到一勺酸奶。整碗吃完才算一次投喂。"""
        self.hunger = min(100.0, self.hunger + 5.0)
        self.energy = min(100.0, self.energy + 1.0)
        self.on_interact(1)
        if not finished:
            return self.lines.pick(YOGURT_LINES)
        self.feeds += 1
        self.on_interact(3)
        return "一整碗都吃光啦，你喂的最好吃！"

    def catch_yarn(self) -> str:
        """扑到毛线球：更亲近，也消耗一点精力。"""
        self.energy = max(20.0, self.energy - 1.0)
        self.on_interact(2)
        return self.lines.pick(YARN_LINES)

    def pet(self) -> str:
        self.on_interact(2)
        return self.lines.pick(PET_LINES)

    def react_to_files(self, paths: list[str]) -> str:
        if not paths:
            return "嗯？什么也没有呀"
        first = Path(paths[0])
        name = first.name
        if len(name) > 16:
            name = name[:14] + "…"
        cat = classify_file(paths[0])
        self.on_interact(2)
        if len(paths) > 1:
            return f"哇，一次给我看 {len(paths)} 个文件！先看看「{name}」～"
        return FILE_REACTIONS[cat].format(name=name)

    def mood(self, sleeping: bool = False) -> str:
        if self.pomodoro_phase == "focus":
            return "专心陪你"
        if sleeping:
            return "打盹中"
        if self.is_hungry:
            return "有点饿"
        if self.is_tired:
            return "有点困"
        if self._clock < self._mood_boost_until:
            return "超开心"
        if self.affection >= 30:
            return "很粘你"
        return "放松"

    def status_summary(self, skin_name: str, sleeping: bool = False) -> str:
        pomo = self.pomodoro_label()
        if pomo:
            return f"{skin_name} · {pomo}"
        return f"{skin_name} · {self.mood(sleeping)} · 饱食 {self.hunger_int}% · 精力 {self.energy_int}% · 亲密度 {self.affection}"

    def tick(self, dt: float, sleeping: bool = False, active: bool = False) -> list[CompanionEvent]:
        self._clock += dt
        # 温和的饱食与精力变化：约 2 小时从 100 降到 30，睡觉快速恢复精力。
        self.hunger = max(10.0, self.hunger - dt * (0.6 / 60.0))
        if sleeping:
            self.energy = min(100.0, self.energy + dt * (4.0 / 60.0))
        elif active:
            self.energy = max(20.0, self.energy - dt * (1.2 / 60.0))
        else:
            self.energy = max(20.0, self.energy - dt * (0.3 / 60.0))

        events: list[CompanionEvent] = []
        if self.pomodoro_phase != "off":
            self.pomodoro_remaining -= dt
            if self.pomodoro_remaining <= 0:
                if self.pomodoro_phase == "focus":
                    self.pomodoro_phase = "break"
                    self.pomodoro_remaining = self._break_seconds
                    self.on_interact(5)
                    events.append(CompanionEvent("pomodoro_focus_done", f"番茄钟完成！休息 {self._break_seconds / 60:g} 分钟吧～"))
                else:
                    self.pomodoro_phase = "off"
                    self.pomodoro_remaining = 0.0
                    events.append(CompanionEvent("pomodoro_break_done", "休息结束，准备开始下一轮吗？"))

        if self.reminder_minutes > 0 and self.pomodoro_phase != "focus":
            self._reminder_elapsed += dt
            if self._reminder_elapsed >= self.reminder_minutes * 60.0:
                self._reminder_elapsed = 0.0
                events.append(CompanionEvent("health_reminder", self.lines.pick(REMINDER_LINES)))

        return events
