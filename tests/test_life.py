import datetime
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet import config
from pet.core.life import catalog as C
from pet.core.life.life import Life

TODAY = datetime.date(2026, 12, 29)


def fresh(**stats) -> Life:
    life = Life(random.Random(1), TODAY)
    for key, value in stats.items():
        setattr(life.stats, key, value)
    return life


def run(life, seconds, step=60.0, **kw):
    events = []
    for _ in range(int(seconds / step)):
        life.stats.satiety = life.stats.comfort = life.stats.energy = 90  # 一直照顾得很好
        events += life.tick(step, today=TODAY, **kw)
    return events


class SchoolTest(unittest.TestCase):
    def test_one_lesson(self):
        life = fresh()
        self.assertIsNone(life.start_class("math"))
        events = run(life, C.LESSON_SEC)
        self.assertEqual([e.kind for e in events], ["lesson"])
        self.assertEqual((life.abilities["int"], life.lessons["math"], life.activity), (5, 1, None))

    def test_graduation_needs_all_three_courses(self):
        life = fresh()
        for course in ("pe", "martial", "craft"):
            self.assertEqual(life.diplomas["str"], 0)
            self.assertIsNone(life.start_class(course, continuous=True))
            events = []
            while life.activity:  # 同一天连上会变慢，所以一直跑到这门课上完
                events += run(life, C.LESSON_SEC)
            self.assertIn("course", [e.kind for e in events])
        self.assertIn("graduate", [e.kind for e in events])
        self.assertEqual(life.diplomas["str"], 1)
        self.assertEqual(life.abilities["str"], 120)
        self.assertEqual(life.lessons["pe"], 0)
        self.assertEqual(life.coins, C.START_COINS + 3 * 20)
        self.assertEqual(life.stage_of("pe").name, "初中")
        self.assertEqual(life.title(), "小学毕业生")

    def test_fatigue_slows_but_keeps_points(self):
        life = fresh()
        life.today_lessons["math"] = 4
        life.start_class("math")
        self.assertEqual(run(life, C.LESSON_SEC), [])
        self.assertEqual([e.kind for e in run(life, C.LESSON_SEC)], ["lesson"])
        self.assertEqual(life.abilities["int"], 5)

    def test_tuition_paid_once_and_progress_kept(self):
        life = fresh()
        life.diplomas["int"] = 2
        life.start_class("math")
        run(life, 600)
        life.stop()
        coins = life.coins
        self.assertEqual(coins, C.START_COINS - 8)
        life.start_class("math")
        self.assertEqual(life.coins, coins)
        self.assertEqual(life.partial["math"], 600)

    def test_no_money_no_class(self):
        life = fresh()
        life.diplomas["int"] = 3
        life.coins = 0
        self.assertIn("学费", life.start_class("math"))

    def test_pauses_while_sleeping_or_playing(self):
        life = fresh()
        life.start_class("math")
        life.tick(600, sleeping=True, today=TODAY)
        life.tick(600, paused=True, today=TODAY)
        self.assertEqual(life.partial["math"], 0)

    def test_stops_when_too_weak(self):
        life = fresh(satiety=15.05)
        life.start_class("math")
        events = life.tick(60, today=TODAY)
        self.assertEqual([e.kind for e in events], ["stopped"])
        self.assertIsNone(life.activity)
        self.assertIn("math", life.partial)


class WorkTest(unittest.TestCase):
    def test_full_and_partial_shift(self):
        life = fresh()
        self.assertIsNone(life.start_work("bricks"))
        events = run(life, C.SHIFT_SEC)
        self.assertEqual([e.kind for e in events], ["paid"])
        self.assertEqual(life.coins, C.START_COINS + 20)
        life.start_work("bricks")
        run(life, C.SHIFT_SEC / 2)
        life.stop()
        self.assertEqual(life.coins, C.START_COINS + 30)

    def test_requirements_and_bonus(self):
        life = fresh()
        self.assertIn("大学", life.start_work("architect"))
        life.diplomas.update(int=4, str=4)
        self.assertEqual(life.wage("architect"), 40)
        life.abilities.update(int=600, str=600)
        self.assertEqual(life.wage("architect"), 46)

    def test_sick_pays_less(self):
        life = fresh(health=40)
        life.stats.sick = 2
        life.start_work("bricks")
        for _ in range(60):
            life.stats.health = 40  # 保持病着
            life.tick(60, today=TODAY)
        self.assertEqual(life.coins, C.START_COINS + 10)

    def test_odd_job_never_deadlocks(self):
        life = fresh(satiety=0, comfort=0)
        life.coins = 0
        life.inventory.clear()
        self.assertIsNone(life.start_work("bricks"))
        for _ in range(60):
            life.tick(60, today=TODAY)
        self.assertGreater(life.coins, 0)


class PlayTest(unittest.TestCase):
    def test_play_costs_and_cheers_up(self):
        life = fresh(mood=20)
        self.assertIsNone(life.start_play("movie"))
        self.assertEqual(life.coins, C.START_COINS - 15)
        events = run(life, 30 * 60)
        self.assertEqual([e.kind for e in events], ["played"])
        self.assertAlmostEqual(life.stats.mood, 58)
        self.assertEqual((life.activity, life.plays["movie"], life.diary[-1][1]), (None, 1, "第一次看电影"))

    def test_early_return_keeps_part_of_the_fun(self):
        life = fresh(mood=20)
        life.start_play("movie")
        run(life, 15 * 60)
        life.stop()
        self.assertAlmostEqual(life.stats.mood, 39)
        self.assertEqual((life.coins, life.plays["movie"], life.drain()), (C.START_COINS - 15, 0, []))

    def test_limits(self):
        life = fresh()
        life.coins = 0
        self.assertIn("门票", life.start_play("beach"))
        self.assertIsNone(life.start_play("park"))
        life.stats.sick = 1
        self.assertIn("生病", life.start_play("park"))
        weak = fresh(satiety=0, comfort=0, energy=0)
        self.assertIn("累", weak.start_play("park"))
        self.assertIsNone(weak.start_play("sunbathe"))
        self.assertEqual([e.kind for e in weak.tick(600, today=TODAY)], ["played"])

    def test_fishing_brings_fish(self):
        life = fresh()
        for _ in range(10):
            life.coins = 100
            life.start_play("fishing")
            run(life, 20 * 60)
        self.assertGreater(life.count("fish"), C.START_ITEMS["fish"])

    def test_good_mood_is_a_bonus_and_bad_mood_no_penalty(self):
        life = fresh(mood=100)
        self.assertAlmostEqual(life.stats.pace, 1.1)
        life.stats.sick = 1
        self.assertAlmostEqual(life.stats.pace, 0.7)
        self.assertEqual(fresh(mood=0).stats.pace, 1.0)

    def test_save_in_the_middle(self):
        life = fresh()
        life.start_play("beach")
        run(life, 600)
        again = Life.from_dict(json.loads(json.dumps(life.to_dict())), today=TODAY)
        self.assertEqual(again.to_dict(), life.to_dict())
        self.assertEqual(again.activity.done, 600)


class HealthTest(unittest.TestCase):
    def test_neglect_makes_sick_never_dies(self):
        life = fresh(satiety=0, comfort=0)
        events = []
        for _ in range(200):
            events += life.tick(3600, today=TODAY)
        self.assertEqual(events[0].kind, "sick")
        self.assertEqual((life.stats.sick, life.stats.health), (2, 0))
        self.assertEqual(life.stats.efficiency, 0.5)
        self.assertEqual(life.abilities["int"], 0)

    def test_sleep_heals_without_money(self):
        life = fresh(health=20, satiety=0, comfort=40)
        life.stats.sick = 2
        for _ in range(100):
            life.tick(3600, sleeping=True, today=TODAY)
        self.assertEqual(life.stats.sick, 0)

    def test_medicine(self):
        life = fresh(health=20)
        life.stats.sick = 2
        life.coins = 100
        life.buy("cold_medicine")
        self.assertIn("特效药", life.use("cold_medicine"))
        life.buy("special_medicine")
        self.assertIsNone(life.use("special_medicine"))
        self.assertEqual((life.stats.sick, life.stats.health), (0, 70))


class ShopTest(unittest.TestCase):
    def test_buy_use_and_limits(self):
        life = fresh(satiety=50)
        self.assertIn("不够", life.buy("can", 100))
        life.buy("fish", 2)
        self.assertEqual((life.coins, life.count("fish")), (C.START_COINS - 14, 7))
        self.assertIsNone(life.use("fish"))
        self.assertEqual((life.count("fish"), life.stats.satiety), (6, 70))
        life.stats.satiety = 99
        self.assertIn("吃不下", life.use("fish"))
        self.assertEqual(life.count("fish"), 6)
        self.assertIn("没有", life.use("bath"))

    def test_yogurt_bowl_is_opened_on_first_spoon(self):
        life = fresh(satiety=40)
        self.assertEqual((life.yogurt_servings(), life.count("yogurt")), (6, 1))
        self.assertTrue(life.eat_spoon())
        self.assertEqual((life.count("yogurt"), life.yogurt_left), (0, 5))
        for _ in range(5):
            life.eat_spoon()
        self.assertFalse(life.eat_spoon())
        self.assertEqual((life.yogurt_servings(), round(life.stats.satiety)), (0, 70))


class DailyAndSaveTest(unittest.TestCase):
    def test_daily_rewards_reset(self):
        life = fresh()
        self.assertEqual((life.sign_in(TODAY), life.sign_in(TODAY)), (10, 0))
        got = [life.pomodoro_reward(TODAY) for _ in range(5)]
        self.assertEqual(got, [8, 8, 8, 8, 0])
        tomorrow = TODAY + datetime.timedelta(days=1)
        self.assertEqual((life.sign_in(tomorrow), life.pomodoro_reward(tomorrow)), (10, 8))

    def test_roundtrip_and_bad_data(self):
        life = fresh()
        life.diplomas["int"] = 2
        life.start_class("math", continuous=True)
        run(life, 300)
        life.note("测试")
        again = Life.from_dict(json.loads(json.dumps(life.to_dict())), today=TODAY)
        self.assertEqual(again.to_dict(), life.to_dict())
        bad = Life.from_dict(
            {"coins": "x", "stats": {"satiety": 1e9, "health": None}, "diplomas": {"int": 99}, "inventory": [],
             "activity": {"kind": "work", "key": "nope"}, "diary": [1, ["a"]]},
            today=TODAY,
        )
        self.assertEqual((bad.coins, bad.stats.satiety, bad.stats.health, bad.diplomas["int"]), (100, 100, 100, 4))
        self.assertIsNone(bad.activity)

    def test_file_migration_and_backup(self):
        with tempfile.TemporaryDirectory() as d:
            old = config.PET_FILE
            config.PET_FILE = Path(d) / "pet.json"
            try:
                settings = config.Settings(hunger=33, energy=44, affection=55, feeds=6, first_seen="2026-01-02")
                life = config.load_life(settings)
                self.assertEqual(
                    (life.stats.satiety, life.stats.energy, life.affection, life.feeds, life.first_seen, life.coins),
                    (33, 44, 55, 6, "2026-01-02", C.START_COINS),
                )
                life.coins = 7
                config.save_life(life)
                self.assertEqual(config.load_life(settings).coins, 7)
                config.PET_FILE.write_text("{oops", encoding="utf-8")
                self.assertEqual(config.load_life(settings).affection, 55)
                self.assertTrue(config.PET_FILE.with_suffix(".broken").exists())
            finally:
                config.PET_FILE = old


if __name__ == "__main__":
    unittest.main()
