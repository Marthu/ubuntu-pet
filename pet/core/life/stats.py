"""饱食、舒适、健康、精力、心情和生病。不会死亡：最坏是大病，效率降低。"""

from dataclasses import dataclass

# 每小时消耗：饱食、舒适、精力、心情
RATES = {
    "idle": (6.0, 4.0, 2.0, 1.0),
    "class": (8.0, 5.0, 6.0, 5.0),
    "work": (12.0, 8.0, 10.0, 7.0),
    "play": (6.0, 4.0, 2.0, 0.0),
}
SLEEP_ENERGY = 30.0

NEGLECT_LINE = 20.0  # 饱食或舒适低于它，健康下降
CARED_LINE = 50.0  # 两者都高于它，健康恢复
NEGLECT_DAMAGE = 4.0
CARED_HEAL = 3.0
SLEEP_HEAL = 6.0
SLEEP_MIN_HEAL = 1.0  # 再怎么饿，睡觉时健康也在慢慢回升，没钱也能好起来

SICK_BELOW = 50.0  # 健康低于它才可能生病
SICK_RATE = 0.6  # 健康为 0 时每小时的发病概率
SEVERE_BELOW = 25.0
CURE_AT = 70.0

SICK_NAMES = ("健康", "小病", "大病")
SICK_EFFICIENCY = (1.0, 0.7, 0.5)

HAPPY_LINE = 70.0  # 心情高于它，学习和挣钱更快；心情差没有惩罚
HAPPY_BONUS = 1.1

MIN_ENERGY = 10.0
MIN_SATIETY = 15.0
MIN_COMFORT = 15.0


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


@dataclass
class Stats:
    satiety: float = 85.0
    comfort: float = 85.0
    health: float = 100.0
    energy: float = 90.0
    mood: float = 60.0
    sick: int = 0

    @property
    def efficiency(self) -> float:
        return SICK_EFFICIENCY[self.sick]

    @property
    def happy(self) -> bool:
        return self.mood >= HAPPY_LINE

    @property
    def bored(self) -> bool:
        return self.mood < 30.0

    @property
    def pace(self) -> float:
        """上课和打工的速度：生病变慢，没病又心情好时更快。"""
        return self.efficiency * (HAPPY_BONUS if self.happy and not self.sick else 1.0)

    @property
    def hungry(self) -> bool:
        return self.satiety < 30.0

    @property
    def uncomfortable(self) -> bool:
        return self.comfort < 30.0

    @property
    def tired(self) -> bool:
        return self.energy < 40.0

    def change(self, satiety=0.0, comfort=0.0, energy=0.0, health=0.0, mood=0.0):
        self.satiety = _clamp(self.satiety + satiety)
        self.comfort = _clamp(self.comfort + comfort)
        self.energy = _clamp(self.energy + energy)
        self.health = _clamp(self.health + health)
        self.mood = _clamp(self.mood + mood)

    def too_weak(self, kind: str, odd_job: bool = False) -> str | None:
        """现在能不能上课、打工或出去玩。零工不看饱食和舒适，保证饿着也能挣到饭钱。"""
        if self.energy < MIN_ENERGY:
            return "太累了，先让它睡一会儿"
        if kind == "work" and odd_job:
            return None
        if self.satiety < MIN_SATIETY:
            return "饿得没力气了，先喂点吃的"
        if self.comfort < MIN_COMFORT:
            return "浑身不舒服，先给它打理一下"
        return None

    def tick(self, dt: float, doing: str, sleeping: bool, rng) -> str | None:
        """推进 dt 秒。病情变化时返回 "sick"、"worse"、"better" 或 "cured"。"""
        hours = dt / 3600.0
        satiety, comfort, energy, mood = RATES["idle" if sleeping else doing]
        self.change(
            -satiety * hours,
            -comfort * hours,
            (SLEEP_ENERGY if sleeping else -energy) * hours,
            mood=0.0 if sleeping else -mood * hours,
        )

        lows = (self.satiety < NEGLECT_LINE) + (self.comfort < NEGLECT_LINE)
        if lows:
            health = -NEGLECT_DAMAGE * lows
        elif self.satiety > CARED_LINE and self.comfort > CARED_LINE:
            health = CARED_HEAL
        else:
            health = 0.0
        if sleeping:
            health = max(SLEEP_MIN_HEAL, health + SLEEP_HEAL)
        self.change(health=health * hours)
        return self._update_sickness(hours, rng)

    def _update_sickness(self, hours: float, rng) -> str | None:
        if self.sick == 0:
            if self.health >= SICK_BELOW:
                return None
            per_hour = SICK_RATE * (SICK_BELOW - self.health) / SICK_BELOW
            if rng.random() >= 1.0 - (1.0 - per_hour) ** hours:
                return None
            self.sick = 2 if self.health < SEVERE_BELOW else 1
            return "sick"
        if self.health >= CURE_AT:
            self.sick = 0
            return "cured"
        if self.sick == 1 and self.health < NEGLECT_LINE:
            self.sick = 2
            return "worse"
        if self.sick == 2 and self.health >= SICK_BELOW:
            self.sick = 1
            return "better"
        return None
