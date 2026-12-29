"""模拟几种玩家，检查数值是否合理：.venv/bin/python -E tools/simulate_life.py [天数]

每天开机 8 小时，关机期间养成暂停。空闲时小猫约六成时间在睡觉。
"""

import datetime
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet.core.life import catalog as C
from pet.core.life.life import Life

STEP = 60
DAY_MINUTES = 8 * 60
START = datetime.date(2027, 1, 1)

# 每天的安排：(分钟, 做什么)
PLAYERS = {
    "普通（学 4h、打工 2h）": {"plan": [(240, "class"), (120, "work"), (120, "idle")], "care_every": 1, "categories": ("int",)},
    "只专心读书": {"plan": [(480, "class")], "care_every": 1, "categories": ("int", "str", "cha")},  # 没钱时才去打工,
    "只打工": {"plan": [(480, "work")], "care_every": 1, "categories": ()},
    "均衡发展": {"plan": [(240, "class"), (120, "work"), (120, "idle")], "care_every": 1, "categories": ("int", "str", "cha")},
    "劳逸结合": {"plan": [(60, "play"), (240, "class"), (120, "work"), (60, "idle")], "care_every": 1, "categories": ("int", "str", "cha")},
    "经常忘喂": {"plan": [(240, "class"), (120, "work"), (120, "idle")], "care_every": 3 * DAY_MINUTES, "categories": ("int",)},
}


def cheapest(life: Life, kind: str, need: float) -> str:
    """挑能补上缺口、又不太浪费的那一种。"""
    items = [(k, v) for k, v in C.ITEMS.items() if v.kind == kind and k != "yogurt"]
    value = lambda v: v.satiety if kind == "food" else v.comfort
    fitting = [(k, v) for k, v in items if value(v) <= need + 5]
    return max(fitting or items[:1], key=lambda kv: value(kv[1]))[0]


def care(life: Life, spent: list):
    s = life.stats
    if s.sick:
        item = "cold_medicine" if s.sick == 1 else "special_medicine"
        if life.count(item) or not life.buy(item):
            life.use(item)
    for kind, level in (("food", s.satiety), ("comfort", s.comfort)):
        tries = 0
        while (s.satiety if kind == "food" else s.comfort) < 50 and tries < 8:
            tries += 1
            stock = [k for k, v in C.ITEMS.items() if v.kind == kind and k != "yogurt" and life.count(k)]
            item = stock[0] if stock else cheapest(life, kind, 90 - (s.satiety if kind == "food" else s.comfort))
            if not life.count(item):
                before = life.coins
                if life.buy(item):
                    break
                spent[0] += before - life.coins
            if life.use(item):
                break


def pick_course(life: Life, categories) -> str | None:
    options = [c for c, v in C.COURSES.items() if v.ability in categories and not life.class_blocked(c)]
    return min(options, key=lambda c: (life.today_lessons.get(c, 0), categories.index(C.COURSES[c].ability)), default=None)


def best_job(life: Life) -> str | None:
    options = [j for j in C.JOBS if not life.job_blocked(j)]
    return max(options, key=life.wage, default=None)


def pick_play(life: Life) -> str | None:
    """留够 100 元宝过日子，其余挑最贵的玩。"""
    options = [p for p, v in C.PLAYS.items() if not life.play_blocked(p) and (not v.price or life.coins - v.price >= 100)]
    return max(options, key=lambda p: C.PLAYS[p].price, default=None)


def simulate(name: str, player: dict, days: int, seed: int = 1) -> dict:
    life = Life(random.Random(seed), START)
    result = {"first": None, "all": None, "sick": 0, "sick_min": 0, "earned": 0, "spent": [0], "min_coins": life.coins,
              "happy_min": 0, "coins_at": {}}
    wanted = player["categories"]
    for day in range(days):
        today = START + datetime.timedelta(days=day)
        life.roll_day(today)
        if day * DAY_MINUTES % player["care_every"] == 0:
            life.sign_in(today)
        schedule = [what for minutes, what in player["plan"] for _ in range(minutes)]
        for minute in range(DAY_MINUTES):
            if (day * DAY_MINUTES + minute) % player["care_every"] == 0:
                care(life, result["spent"])
            what = schedule[minute]
            if player["care_every"] == 1 and life.coins < 30 and what != "idle":
                what = "work"  # 上心的玩家钱不够时会先去挣钱
            tired = life.stats.energy < 25
            if life.activity and life.activity.kind != what:
                life.stop()
            if not life.activity and not tired:
                if what == "class":
                    course = pick_course(life, wanted)
                    if course:
                        life.start_class(course)
                    elif wanted:
                        job = best_job(life)  # 没钱交学费时先去打工
                        if job and not all(life.diplomas[a] == len(C.STAGES) for a in wanted):
                            life.start_work(job)
                elif what == "play" and (play := pick_play(life)):
                    life.start_play(play)
                elif what == "work" and (job := best_job(life)):
                    life.start_work(job)
            sleeping = not life.activity and (tired or minute % 7 < 4)
            coins = life.coins
            events = life.tick(STEP, sleeping=sleeping, today=today)
            result["sick"] += sum(e.kind == "sick" for e in events)
            result["sick_min"] += life.stats.sick > 0
            result["happy_min"] += life.stats.happy
            result["earned"] += life.coins - coins if any(e.kind == "paid" for e in events) else 0
            result["min_coins"] = min(result["min_coins"], life.coins)
        if result["first"] is None and any(v == len(C.STAGES) for v in life.diplomas.values()):
            result["first"] = day + 1
        if result["all"] is None and all(v == len(C.STAGES) for v in life.diplomas.values()):
            result["all"] = day + 1
        if day + 1 in (3, 14, 30, 60, days):
            result["coins_at"][day + 1] = life.coins
    result["life"] = life
    return result


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 180
    for name, player in PLAYERS.items():
        r = simulate(name, player, days)
        life = r["life"]
        print(f"\n== {name}（{days} 天）")
        print(f"   首个大学毕业：第 {r['first']} 天；三类全部毕业：第 {r['all']} 天")
        print(f"   元宝余额：{'，'.join(f'第{d}天 {c}' for d, c in r['coins_at'].items())}；最低 {r['min_coins']}")
        print(f"   打工累计挣 {r['earned']}，商店花掉 {r['spent'][0]}")
        print(f"   生病 {r['sick']} 次，带病时间占 {r['sick_min'] / (days * DAY_MINUTES):.1%}")
        print(f"   玩了 {sum(life.plays.values())} 次，心情好的时间占 {r['happy_min'] / (days * DAY_MINUTES):.0%}")
        print(f"   学历 {life.diplomas}，能力 {life.abilities}")


if __name__ == "__main__":
    main()
