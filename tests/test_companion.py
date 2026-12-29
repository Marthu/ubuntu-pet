import datetime
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet import config as C
from pet.core.behavior import Behavior, Bounds, State
from pet.core.companion import (
    CompanionTracker,
    ContextLines,
    PettingDetector,
    SystemMonitor,
    classify_app,
    classify_file,
    time_bucket,
)
from pet.core.cursor import CursorController
from pet.platform.sound import SoundPlayer


class CompanionTest(unittest.TestCase):
    def test_petting_detector_requires_back_and_forth_and_cooldown(self):
        pd = PettingDetector()
        self.assertFalse(pd.feed(100, True, 0.0))
        self.assertFalse(pd.feed(120, True, 0.1))
        self.assertFalse(pd.feed(140, True, 0.2))
        self.assertFalse(pd.feed(115, True, 0.3))  # 折返 1
        self.assertFalse(pd.feed(145, True, 0.5))  # 折返 2
        self.assertTrue(pd.feed(115, True, 0.7))   # 折返 3 -> 触发
        # 冷却期内不重复触发
        for x, t in ((145, 1.0), (115, 1.2), (145, 1.4), (115, 1.6)):
            self.assertFalse(pd.feed(x, True, t))
        self.assertFalse(pd.feed(300, False, 5.0))
        self.assertFalse(pd.feed(100, True, 5.1))

    def test_system_monitor_streak_and_cooldown(self):
        mon = SystemMonitor()
        self.assertIsNone(mon.sample(10.0, cpu_override=85.0))
        self.assertIsNone(mon.sample(15.0, cpu_override=50.0))
        self.assertIsNone(mon.sample(20.0, cpu_override=90.0))
        self.assertIsNone(mon.sample(25.0, cpu_override=92.0))
        msg = mon.sample(30.0, cpu_override=88.0)
        self.assertIsNotNone(msg)
        for t in (35.0, 40.0, 45.0):
            self.assertIsNone(mon.sample(t, cpu_override=95.0))
        mon_real = SystemMonitor()
        mon_real.sample(0.0)
        mon_real.sample(1.0)
        self.assertTrue(0.0 <= mon_real.mem_percent <= 100.0)

    def test_context_lines_and_classifiers(self):
        self.assertEqual(classify_app("cursor"), "code")
        self.assertEqual(classify_app("wechat"), "chat")
        self.assertEqual(classify_app("Google-chrome"), "browser")
        self.assertEqual(classify_app("Evince"), "doc")
        self.assertIsNone(classify_app("unknown-app"))

        self.assertEqual(classify_file("/tmp/demo.py"), "code")
        self.assertEqual(classify_file("/tmp/cat.png"), "image")
        self.assertEqual(classify_file("/tmp/report.pdf"), "doc")
        self.assertEqual(classify_file("/tmp/archive.zip"), "archive")
        self.assertEqual(classify_file("/tmp/mystery.xyz"), "other")

        self.assertEqual(time_bucket(8, 0), "morning")
        self.assertEqual(time_bucket(12, 30), "noon")
        self.assertEqual(time_bucket(16, 0), "afternoon")
        self.assertEqual(time_bucket(23, 30), "night")
        self.assertIsNone(time_bucket(10, 30))

        cl = ContextLines(random.Random(1))
        pool = ["A", "B", "C"]
        picks = [cl.pick(pool) for _ in range(3)]
        self.assertEqual(set(picks), {"A", "B", "C"})
        chat = cl.random_chat("cursor", datetime.datetime(2026, 12, 29, 8, 30))
        self.assertTrue(isinstance(chat, str) and len(chat) > 0)

    def test_pomodoro_reminder_hunger_energy_and_feeding(self):
        ct = CompanionTracker(affection=0, hunger=50, energy=60, reminder_minutes=30, rng=random.Random(1))
        self.assertEqual(ct.mood(), "放松")
        line_fish = ct.feed("fish")
        self.assertTrue(len(line_fish) > 0)
        self.assertEqual((ct.feeds, ct.affection, ct.hunger_int, ct.mood()), (1, 3, 72, "超开心"))

        line_can = ct.feed("can")
        self.assertTrue(len(line_can) > 0)
        self.assertEqual((ct.feeds, ct.affection, ct.hunger_int), (2, 9, 100))

        # 轻度饱食/精力缓慢演变，不会饿死（下限 10）
        ct.tick(36000.0, sleeping=False, active=True)
        self.assertEqual(ct.hunger_int, 10)
        self.assertTrue(ct.is_hungry)
        self.assertEqual(ct.mood(), "有点饿")
        # 睡觉恢复精力
        before_e = ct.energy
        ct.tick(600.0, sleeping=True)
        self.assertGreater(ct.energy, before_e)

        # 文件拖放互动
        msg_one = ct.react_to_files(["/home/user/notes.py"])
        self.assertIn("notes.py", msg_one)
        msg_many = ct.react_to_files(["/a.png", "/b.png", "/c.png"])
        self.assertIn("3", msg_many)

        # 番茄钟 + 定时健康提醒
        ct.start_pomodoro(focus_minutes=1.0, break_minutes=0.5)
        self.assertIn("专注中", ct.pomodoro_label())
        self.assertEqual(ct.mood(), "专心陪你")
        self.assertEqual(ct.tick(30.0), [])
        evs = ct.tick(31.0)
        self.assertEqual([e.kind for e in evs], ["pomodoro_focus_done"])
        self.assertEqual(ct.pomodoro_phase, "break")
        evs2 = ct.tick(31.0)
        self.assertEqual([e.kind for e in evs2], ["pomodoro_break_done"])
        self.assertEqual(ct.pomodoro_phase, "off")

        evs3 = ct.tick(30 * 60.0)
        self.assertEqual([e.kind for e in evs3], ["health_reminder"])

    def test_parabolic_jump_walk_to_and_nap_wake(self):
        b1 = Bounds(0, 1000, 500, 0)
        b2 = Bounds(400, 900, 350, 0)
        beh = Behavior(b1, 200, 500)
        beh.nap()
        self.assertIs(beh.state, State.SLEEP)
        beh.wake()
        self.assertIs(beh.state, State.IDLE)

        beh.jump_to(480, 350, b2, duration=0.5, arc=80.0)
        self.assertIs(beh.state, State.JUMP)
        self.assertEqual(beh.facing, 1)
        beh.update(0.25)
        self.assertLess(beh.y, 400)
        beh.update(0.26)
        self.assertTrue(beh.just_landed_jump)
        self.assertIs(beh.state, State.IDLE)
        self.assertEqual((beh.x, beh.y), (480, 350))

        beh.walk_to(1200, speed_mult=2.0)
        self.assertIs(beh.state, State.WALK)
        self.assertEqual(beh.target_x, 900)

    def test_cursor_controller_chase_dodge_and_pet(self):
        cc = CursorController()
        beh = Behavior(Bounds(0, 1000, 500, 0), 400, 500)
        vis = (400, 540, 544, 644)
        # 追鼠标模式：光标在右侧 250px，小猫朝右快跑
        cc.update(beh, "chase", 720, 580, vis, 144, now=1.0, buttons_down=False)
        self.assertIs(beh.state, State.WALK)
        self.assertGreater(beh.target_x, 400)

        # 追上光标触发抓到事件
        beh2 = Behavior(Bounds(0, 1000, 500, 0), 400, 500)
        act = cc.update(beh2, "chase", 472, 580, vis, 144, now=10.0, buttons_down=False)
        self.assertIsNotNone(act)
        self.assertEqual(act.kind, "chase_caught")

        # 躲鼠标模式：光标靠近时小猫向反方向溜走
        beh3 = Behavior(Bounds(0, 1000, 500, 0), 400, 500)
        cc.update(beh3, "dodge", 495, 580, vis, 144, now=15.0, buttons_down=False)
        self.assertIs(beh3.state, State.WALK)
        self.assertLess(beh3.target_x, 400)

        # 按住鼠标键时不误触发抚摸
        beh4 = Behavior(Bounds(0, 1000, 500, 0), 400, 500)
        for x, t in ((420, 20.0), (470, 20.1), (420, 20.2), (470, 20.3), (420, 20.4)):
            self.assertIsNone(cc.update(beh4, "free", x, 580, vis, 144, now=t, buttons_down=True))

    def test_sound_player_synthesis_and_cleanup(self):
        sp = SoundPlayer(enabled=False)
        for name in ("meow", "purr", "feed", "chime"):
            wav = sp._files.get(name)
            self.assertIsNotNone(wav)
            self.assertTrue(wav.exists() and wav.stat().st_size > 100)
        wav_dir = sp._dir
        sp.close()
        self.assertFalse(wav_dir.exists())

    def test_settings_migration_and_v3_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            old_file = C.SETTINGS_FILE
            try:
                C.SETTINGS_FILE = Path(d) / "settings.json"
                # 旧版 v1 配置迁移
                C.SETTINGS_FILE.write_text(
                    json.dumps({"x": 100, "y": 200, "walking": False, "scale": 4}), encoding="utf-8"
                )
                loaded = C.Settings.load()
                self.assertEqual(loaded.mode, "still")
                self.assertEqual(loaded.scale, 4)
                self.assertEqual((loaded.hunger, loaded.energy, loaded.effects_enabled), (85, 90, True))

                loaded.mode = "dodge"
                loaded.reminder_minutes = 45
                loaded.affection = 18
                loaded.hunger = 64
                loaded.energy = 77
                loaded.sound_enabled = True
                loaded.effects_enabled = False
                loaded.window_jump = False
                loaded.save()

                loaded2 = C.Settings.load()
                self.assertEqual(
                    (
                        loaded2.mode,
                        loaded2.reminder_minutes,
                        loaded2.affection,
                        loaded2.hunger,
                        loaded2.energy,
                        loaded2.sound_enabled,
                        loaded2.effects_enabled,
                        loaded2.window_jump,
                    ),
                    ("dodge", 45, 18, 64, 77, True, False, False),
                )
            finally:
                C.SETTINGS_FILE = old_file


if __name__ == "__main__":
    unittest.main()
