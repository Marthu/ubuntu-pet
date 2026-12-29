"""课程、工作、商品和全部数值。调平衡只改这个文件，改完用 tools/simulate_life.py 验证。"""

from dataclasses import dataclass, field

ABILITIES = {"int": "智力", "str": "力量", "cha": "魅力"}

# ---- 学校 ----

LESSON_SEC = 45 * 60


@dataclass(frozen=True)
class Stage:
    name: str
    lessons: int  # 每门课的节数
    gain: int  # 每节课增加的能力
    tuition: int  # 每节课学费
    scholarship: int  # 学完一门的奖学金


STAGES = (
    Stage("小学", 8, 5, 0, 20),
    Stage("初中", 14, 7, 0, 35),
    Stage("高中", 20, 9, 8, 50),
    Stage("大学", 40, 12, 12, 100),
)


@dataclass(frozen=True)
class Course:
    name: str
    ability: str


COURSES = {
    "chinese": Course("语文", "int"),
    "math": Course("数学", "int"),
    "science": Course("科学", "int"),
    "pe": Course("体育", "str"),
    "martial": Course("武术", "str"),
    "craft": Course("劳技", "str"),
    "music": Course("音乐", "cha"),
    "art": Course("美术", "cha"),
    "manners": Course("礼仪", "cha"),
}

# 同一门课当天已经上过这么多节之后，效率依次下降
FATIGUE_FREE_LESSONS = 3
FATIGUE_EFFICIENCY = (0.85, 0.70)

# ---- 打工 ----

SHIFT_SEC = 60 * 60
WAGE_BONUS_MAX = 0.30
WAGE_BONUS_HALF = 600  # 能力达到这个值时拿到一半的加成


@dataclass(frozen=True)
class Job:
    name: str
    wage: int  # 每小时基础工资
    prop: str  # 桌面道具：bricks / flyers / flowers / laptop
    requires: dict[str, int] = field(default_factory=dict)  # 能力类别 -> 需要毕业到第几阶段（1 = 小学）
    bonus: str = ""  # 没有学历要求时，按哪项能力算加成


JOBS = {
    "bricks": Job("搬砖", 20, "bricks", bonus="str"),
    "flyers": Job("发传单", 20, "flyers", bonus="cha"),
    "florist": Job("花匠", 24, "flowers", {"cha": 1}),
    "carpenter": Job("木匠", 25, "bricks", {"str": 1}),
    "reporter": Job("记者", 26, "laptop", {"int": 1}),
    "guard": Job("保安", 28, "bricks", {"str": 2}),
    "actor": Job("演员", 29, "flowers", {"cha": 2}),
    "gardener": Job("园艺师", 30, "flowers", {"int": 2}),
    "coach": Job("教练", 32, "bricks", {"str": 3}),
    "singer": Job("歌手", 33, "flowers", {"cha": 3}),
    "paralegal": Job("律师助理", 34, "laptop", {"int": 3}),
    "editor": Job("编辑", 38, "laptop", {"int": 4}),
    "architect": Job("建筑师", 40, "laptop", {"int": 4, "str": 4}),
    "conductor": Job("指挥家", 42, "flowers", {"cha": 4, "str": 4}),
}

# ---- 商品 ----


@dataclass(frozen=True)
class Item:
    name: str
    kind: str  # food / comfort / medicine
    price: int
    satiety: int = 0
    comfort: int = 0
    energy: int = 0
    health: int = 0
    cures: int = 0  # 能治好的最重病情：1 小病，2 大病
    affection: int = 1


ITEMS = {
    "milk": Item("热牛奶", "food", 5, satiety=14, energy=4, affection=2),
    "fish": Item("小鱼干", "food", 7, satiety=20, energy=5, affection=3),
    "yogurt": Item("酸奶", "food", 11, satiety=30, energy=6),
    "can": Item("猫罐头", "food", 16, satiety=45, energy=12, affection=6),
    "comb": Item("梳毛刷", "comfort", 3, comfort=12, affection=2),
    "blanket": Item("小毛毯", "comfort", 9, comfort=25, energy=15, affection=2),
    "bath": Item("沐浴露", "comfort", 10, comfort=40, affection=2),
    "paste": Item("营养膏", "medicine", 12, health=20),
    "cold_medicine": Item("感冒药", "medicine", 20, health=20, cures=1),
    "special_medicine": Item("特效药", "medicine", 60, health=50, cures=2),
}

YOGURT_SPOONS = 6

# ---- 新手礼包与奖励 ----

START_COINS = 100
START_ITEMS = {"fish": 5, "can": 2, "yogurt": 1}
SIGN_IN_COINS = 10
POMODORO_COINS = 8
POMODORO_DAILY_CAP = 4
DIARY_LIMIT = 80
