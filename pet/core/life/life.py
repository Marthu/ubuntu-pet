"""养成进度：能力、学历、元宝、仓库、当前在做的事和成长日记。

所有操作把要告诉玩家的事记进 events，由调用方用 drain() 取走。
"""

import datetime
import math
import random
from dataclasses import asdict, dataclass

from . import catalog as C
from .stats import SICK_NAMES, Stats


@dataclass(frozen=True)
class Event:
    kind: str  # lesson / course / graduate / paid / played / stopped / sick / cured
    text: str


@dataclass
class Activity:
    kind: str  # class / work / play
    key: str  # 课程、工作或游乐的 id
    continuous: bool = False  # 下课后接着上下一节
    auto: bool = False  # 跟着番茄钟开始的，番茄钟结束时一起结束
    done: float = 0.0  # 打工或游玩已经过的秒数
    earned: float = 0.0  # 打工已挣到的元宝


def _num(value, default, low=0.0, high=math.inf):
    if type(value) not in (int, float) or not math.isfinite(value):
        return default
    return min(max(value, low), high)


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


class Life:
    def __init__(self, rng=None, today: datetime.date | None = None):
        self.rng = rng or random.Random()
        today = today or datetime.date.today()
        self.stats = Stats()
        self.coins = C.START_COINS
        self.abilities = {a: 0 for a in C.ABILITIES}
        self.diplomas = {a: 0 for a in C.ABILITIES}  # 已毕业到第几阶段
        self.lessons = {c: 0 for c in C.COURSES}  # 当前阶段已上的节数
        self.partial: dict[str, float] = {}  # 上到一半的课（学费已交）
        self.inventory = dict(C.START_ITEMS)
        self.yogurt_left = 0  # 开封酸奶还剩几勺
        self.activity: Activity | None = None
        self.last_course = ""
        self.worked = False
        self.plays = {p: 0 for p in C.PLAYS}  # 每个地方玩过几次
        self.affection = 0
        self.feeds = 0
        self.first_seen = today.isoformat()
        self.day = today.isoformat()
        self.signed = False
        self.pomodoros = 0
        self.today_lessons: dict[str, int] = {}
        self.diary: list[list[str]] = []
        self.events: list[Event] = []

    # ---- 存档 ----

    def to_dict(self) -> dict:
        data = {
            key: getattr(self, key)
            for key in (
                "coins", "abilities", "diplomas", "lessons", "partial", "inventory", "yogurt_left", "last_course",
                "worked", "plays", "affection", "feeds", "first_seen", "day", "signed", "pomodoros", "today_lessons", "diary",
            )
        }
        data["version"] = 1
        data["stats"] = asdict(self.stats)
        data["activity"] = asdict(self.activity) if self.activity and not self.activity.auto else None
        return data

    @classmethod
    def from_dict(cls, data: dict, rng=None, today: datetime.date | None = None) -> "Life":
        """读存档；缺失或不合法的字段用默认值，不让一个坏字段毁掉整个进度。"""
        life = cls(rng, today)
        data = _dict(data)
        stats = _dict(data.get("stats"))
        for key in ("satiety", "comfort", "health", "energy", "mood"):
            setattr(life.stats, key, float(_num(stats.get(key), getattr(life.stats, key), 0, 100)))
        life.stats.sick = int(_num(stats.get("sick"), 0, 0, 2))
        for key in ("coins", "affection", "feeds"):
            setattr(life, key, int(_num(data.get(key), getattr(life, key))))
        life.yogurt_left = int(_num(data.get("yogurt_left"), 0, 0, C.YOGURT_SPOONS))
        for p in C.PLAYS:
            life.plays[p] = int(_num(_dict(data.get("plays")).get(p), 0))
        for a in C.ABILITIES:
            life.abilities[a] = int(_num(_dict(data.get("abilities")).get(a), 0))
            life.diplomas[a] = int(_num(_dict(data.get("diplomas")).get(a), 0, 0, len(C.STAGES)))
        for c, course in C.COURSES.items():
            stage = life.diplomas[course.ability]
            limit = C.STAGES[stage].lessons if stage < len(C.STAGES) else 0
            life.lessons[c] = int(_num(_dict(data.get("lessons")).get(c), 0, 0, limit))
        life.partial = {
            c: float(_num(v, 0, 0, C.LESSON_SEC)) for c, v in _dict(data.get("partial")).items() if c in C.COURSES
        }
        if isinstance(data.get("inventory"), dict):
            life.inventory = {k: int(_num(v, 0)) for k, v in data["inventory"].items() if k in C.ITEMS}
        for key in ("last_course", "first_seen", "day"):
            if isinstance(data.get(key), str) and data[key]:
                setattr(life, key, data[key])
        for key in ("worked", "signed"):
            if isinstance(data.get(key), bool):
                setattr(life, key, data[key])
        life.pomodoros = int(_num(data.get("pomodoros"), 0))
        life.today_lessons = {
            c: int(_num(v, 0)) for c, v in _dict(data.get("today_lessons")).items() if c in C.COURSES
        }
        diary = data.get("diary")
        if isinstance(diary, list):
            life.diary = [
                [str(e[0]), str(e[1])] for e in diary if isinstance(e, list) and len(e) == 2
            ][-C.DIARY_LIMIT:]
        life._restore_activity(_dict(data.get("activity")))
        return life

    def _restore_activity(self, saved: dict):
        kind, key = saved.get("kind"), saved.get("key")
        if kind == "class" and key in C.COURSES and key in self.partial:
            self.activity = Activity(kind, key, continuous=saved.get("continuous") is True)
        elif kind == "work" and key in C.JOBS:
            self.activity = Activity(
                kind, key, done=_num(saved.get("done"), 0.0, 0, C.SHIFT_SEC), earned=_num(saved.get("earned"), 0.0)
            )
        elif kind == "play" and key in C.PLAYS:
            self.activity = Activity(kind, key, done=_num(saved.get("done"), 0.0, 0, C.PLAYS[key].minutes * 60))

    # ---- 日记与事件 ----

    def drain(self) -> list[Event]:
        events, self.events = self.events, []
        return events

    def note(self, text: str):
        self.diary.append([self.day, text])
        del self.diary[: -C.DIARY_LIMIT]

    def _emit(self, kind: str, text: str, diary: bool = False):
        self.events.append(Event(kind, text))
        if diary:
            self.note(text)

    def roll_day(self, today: datetime.date):
        if today.isoformat() != self.day:
            self.day = today.isoformat()
            self.signed = False
            self.pomodoros = 0
            self.today_lessons = {}

    # ---- 称号与学历 ----

    def diploma_label(self, ability: str) -> str:
        level = self.diplomas[ability]
        return f"{C.STAGES[level - 1].name}毕业" if level else "还没毕业"

    def title(self) -> str:
        top = len(C.STAGES)
        masters = {"int": "小博士", "str": "运动健将", "cha": "小艺术家"}
        done = [a for a in C.ABILITIES if self.diplomas[a] == top]
        if len(done) == len(C.ABILITIES):
            return "全能学霸"
        if done:
            return "、".join(masters[a] for a in done)
        best = max(self.diplomas.values())
        return f"{C.STAGES[best - 1].name}毕业生" if best else "还没上学"

    # ---- 上课 ----

    def stage_of(self, course: str) -> C.Stage | None:
        level = self.diplomas[C.COURSES[course].ability]
        return C.STAGES[level] if level < len(C.STAGES) else None

    def fatigue(self, course: str) -> float:
        extra = self.today_lessons.get(course, 0) - C.FATIGUE_FREE_LESSONS
        if extra < 0:
            return 1.0
        return C.FATIGUE_EFFICIENCY[min(extra, len(C.FATIGUE_EFFICIENCY) - 1)]

    def class_blocked(self, course: str) -> str | None:
        stage = self.stage_of(course)
        if stage is None:
            return "这一类已经大学毕业啦"
        if self.lessons[course] >= stage.lessons:
            return "这门学完了，还要学完同类的另外两门"
        weak = self.stats.too_weak("class")
        if weak:
            return weak
        if course not in self.partial and self.coins < stage.tuition:
            return f"学费要 {stage.tuition} 元宝，钱不够"
        return None

    def start_class(self, course: str, continuous: bool = False, auto: bool = False) -> str | None:
        blocked = self.class_blocked(course)
        if blocked:
            return blocked
        self.stop()
        self._begin_lesson(course)
        self.activity = Activity("class", course, continuous=continuous, auto=auto)
        self.last_course = course
        return None

    def _begin_lesson(self, course: str):
        if course not in self.partial:
            self.coins -= self.stage_of(course).tuition
            self.partial[course] = 0.0

    def auto_course(self) -> str | None:
        """番茄钟时上哪门课：优先上次那门，否则第一门能上的。"""
        for course in (self.last_course, *C.COURSES):
            if course in C.COURSES and not self.class_blocked(course):
                return course
        return None

    def _advance_class(self, dt: float):
        course = self.activity.key
        self.partial[course] += dt * self.stats.pace * self.fatigue(course)
        if self.partial[course] >= C.LESSON_SEC:
            self._finish_lesson(course)

    def _finish_lesson(self, course: str):
        info = C.COURSES[course]
        stage = self.stage_of(course)
        del self.partial[course]
        self.lessons[course] += 1
        self.abilities[info.ability] += stage.gain
        self.today_lessons[course] = self.today_lessons.get(course, 0) + 1
        ability = C.ABILITIES[info.ability]
        self._emit("lesson", f"{info.name}课下课啦，{ability} +{stage.gain}")

        finished = self.lessons[course] >= stage.lessons
        if finished:
            self.coins += stage.scholarship
            self._emit("course", f"{stage.name}{info.name}结业，奖学金 +{stage.scholarship}", diary=True)
            same = [c for c, v in C.COURSES.items() if v.ability == info.ability]
            if all(self.lessons[c] >= stage.lessons for c in same):
                self.diplomas[info.ability] += 1
                for c in same:
                    self.lessons[c] = 0
                self._emit("graduate", f"拿到{ability}类{stage.name}毕业证啦！", diary=True)

        keep_going = self.activity.continuous and not finished
        blocked = self.class_blocked(course) if keep_going else None
        if keep_going and not blocked:
            self._begin_lesson(course)
        else:
            self.activity = None
            if blocked:
                self._emit("stopped", f"不能接着上课了：{blocked}")

    # ---- 打工 ----

    def wage(self, job: str) -> int:
        """每小时工资（健康时）。"""
        info = C.JOBS[job]
        related = list(info.requires) or [info.bonus]
        ability = sum(self.abilities[a] for a in related) / len(related)
        return round(info.wage * (1 + C.WAGE_BONUS_MAX * ability / (ability + C.WAGE_BONUS_HALF)))

    def job_blocked(self, job: str) -> str | None:
        info = C.JOBS[job]
        for ability, level in info.requires.items():
            if self.diplomas[ability] < level:
                return f"需要{C.ABILITIES[ability]}类{C.STAGES[level - 1].name}毕业"
        return self.stats.too_weak("work", odd_job=not info.requires)

    def start_work(self, job: str) -> str | None:
        blocked = self.job_blocked(job)
        if blocked:
            return blocked
        self.stop()
        self.activity = Activity("work", job)
        return None

    def _advance_work(self, dt: float):
        act = self.activity
        step = min(dt, C.SHIFT_SEC - act.done)
        act.done += step
        act.earned += self.wage(act.key) * step / 3600.0 * self.stats.pace
        if act.done >= C.SHIFT_SEC:
            self.stop()

    # ---- 游乐 ----

    def _too_weak_to_play(self, play: str) -> str | None:
        return None if C.PLAYS[play].gentle else self.stats.too_weak("play")

    def play_blocked(self, play: str) -> str | None:
        info = C.PLAYS[play]
        if self.stats.sick and not info.gentle:
            return "生病了，先晒晒太阳或泡泡温泉吧"
        weak = self._too_weak_to_play(play)
        if weak:
            return weak
        if self.coins < info.price:
            return f"门票要 {info.price} 元宝，钱不够"
        return None

    def start_play(self, play: str) -> str | None:
        blocked = self.play_blocked(play)
        if blocked:
            return blocked
        self.stop()
        self.coins -= C.PLAYS[play].price
        self.activity = Activity("play", play)
        return None

    def _advance_play(self, dt: float):
        act = self.activity
        info = C.PLAYS[act.key]
        total = info.minutes * 60
        step = min(dt, total - act.done)
        act.done += step
        part = step / total
        self.stats.change(
            info.satiety * part, info.comfort * part, info.energy * part, info.health * part, info.mood * part
        )
        if act.done >= total:
            self._finish_play(act.key)

    def _finish_play(self, play: str):
        info = C.PLAYS[play]
        self.activity = None
        text = f"{info.name}回来啦，好开心！"
        if play == "fishing":
            fish = self.rng.choice(C.FISHING_CATCH)
            self.inventory["fish"] = self.count("fish") + fish
            text = f"钓鱼回来啦，带回 {fish} 条小鱼干！" if fish else "钓鱼回来啦，鱼都跑掉了，不过很开心！"
        self.plays[play] += 1
        if self.plays[play] == 1:
            self.note(f"第一次{info.name}")
        self._emit("played", text)

    # ---- 当前活动 ----

    def stop(self, reason: str = ""):
        """结束当前活动。打工按时间结算；课程进度保留；游玩提前回来不退门票。"""
        act, self.activity = self.activity, None
        if act is None:
            return
        if reason:
            self._emit("stopped", reason)
        if act.kind == "work":
            pay = int(act.earned + 1e-6)
            self.coins += pay
            name = C.JOBS[act.key].name
            self._emit("paid", f"{name}下班啦，挣到 {pay} 元宝")
            if pay and not self.worked:
                self.worked = True
                self.note(f"第一次打工：{name}，挣到 {pay} 元宝")

    def progress(self) -> tuple[float, float]:
        """当前活动的完成比例和预计剩余秒数。"""
        act = self.activity
        if act is None:
            return 0.0, 0.0
        if act.kind == "work":
            return act.done / C.SHIFT_SEC, C.SHIFT_SEC - act.done
        if act.kind == "play":
            total = C.PLAYS[act.key].minutes * 60
            return act.done / total, total - act.done
        done = self.partial.get(act.key, 0.0)
        speed = self.stats.pace * self.fatigue(act.key)
        return done / C.LESSON_SEC, (C.LESSON_SEC - done) / speed

    def tick(self, dt: float, sleeping: bool = False, paused: bool = False,
             today: datetime.date | None = None) -> list[Event]:
        """推进 dt 秒。睡觉或暂停时课和班原地不动。"""
        self.roll_day(today or datetime.date.today())
        running = self.activity if not (sleeping or paused) else None
        change = self.stats.tick(dt, running.kind if running else "idle", sleeping, self.rng)
        if change == "sick":
            self._emit("sick", f"生病了（{SICK_NAMES[self.stats.sick]}），做什么都慢吞吞的", diary=True)
        elif change == "worse":
            self._emit("sick", "病得更重了，快给它吃药吧", diary=True)
        elif change == "cured":
            self._emit("cured", "病好啦，又精神起来了", diary=True)

        if running:
            if running.kind == "class":
                self._advance_class(dt)
            elif running.kind == "work":
                self._advance_work(dt)
            else:
                self._advance_play(dt)
        act = self.activity
        if act is not None and not (sleeping or paused):
            if act.kind == "play":
                weak = self._too_weak_to_play(act.key)
            else:
                odd = act.kind == "work" and not C.JOBS[act.key].requires
                weak = self.stats.too_weak(act.kind, odd_job=odd)
            if weak:
                self.stop(weak)
        return self.drain()

    # ---- 商店与仓库 ----

    def buy(self, item: str, count: int = 1) -> str | None:
        cost = C.ITEMS[item].price * count
        if self.coins < cost:
            return f"元宝不够，还差 {cost - self.coins}"
        self.coins -= cost
        self.inventory[item] = self.inventory.get(item, 0) + count
        return None

    def count(self, item: str) -> int:
        return self.inventory.get(item, 0)

    def use_blocked(self, item: str) -> str | None:
        info = C.ITEMS[item]
        s = self.stats
        if self.count(item) <= 0 and not (item == "yogurt" and self.yogurt_left):
            return f"仓库里没有{info.name}了，去商店买吧"
        if info.kind == "food" and s.satiety >= 95:
            return "肚子圆滚滚的，吃不下啦"
        if info.kind == "comfort" and s.comfort >= 95:
            return "已经很舒服啦"
        if info.kind == "medicine":
            if info.cures == 0:
                return "健康满满，不用补啦" if s.health >= 100 else None
            if s.sick == 0:
                return "没生病，不用吃药"
            if s.sick > info.cures:
                return "病得太重，感冒药压不住，要用特效药"
        return None

    def use(self, item: str) -> str | None:
        """用掉一件（酸奶要一勺勺喂，走 eat_spoon）。"""
        blocked = self.use_blocked(item)
        if blocked:
            return blocked
        info = C.ITEMS[item]
        self.inventory[item] -= 1
        self.stats.change(info.satiety, info.comfort, info.energy, info.health)
        if info.cures and self.stats.sick:
            self.stats.sick = 0
            self.stats.health = max(self.stats.health, 70.0)
            self.note(f"吃了{info.name}，病好了")
        return None

    def yogurt_servings(self) -> int:
        """现在端出来的碗里有几勺；0 表示没有酸奶。"""
        if self.yogurt_left:
            return self.yogurt_left
        return C.YOGURT_SPOONS if self.count("yogurt") else 0

    def eat_spoon(self) -> bool:
        if not self.yogurt_left:
            if not self.count("yogurt"):
                return False
            self.inventory["yogurt"] -= 1
            self.yogurt_left = C.YOGURT_SPOONS
        self.yogurt_left -= 1
        info = C.ITEMS["yogurt"]
        n = C.YOGURT_SPOONS
        self.stats.change(satiety=info.satiety / n, energy=info.energy / n, mood=1)
        return True

    # ---- 每日奖励 ----

    def sign_in(self, today: datetime.date | None = None) -> int:
        self.roll_day(today or datetime.date.today())
        if self.signed:
            return 0
        self.signed = True
        self.coins += C.SIGN_IN_COINS
        return C.SIGN_IN_COINS

    def pomodoro_reward(self, today: datetime.date | None = None) -> int:
        self.roll_day(today or datetime.date.today())
        if self.pomodoros >= C.POMODORO_DAILY_CAP:
            return 0
        self.pomodoros += 1
        self.coins += C.POMODORO_COINS
        return C.POMODORO_COINS
