"""窗口联动、惯性、作息与提醒的单元测试（假窗口数据，不需要桌面环境）。"""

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
from pet.core.companion import CompanionTracker
from pet.core.reminders import ReminderBook
from pet.platform.geometry import Rect, WindowInfo, has_fullscreen_window
from pet.platform.link import PetGeometry, WindowLink

SIDE = 144
SCREEN = Rect(70, 27, 1536, 960)
BOUNDS = Bounds(70, 1536 - SIDE, 960 - SIDE, 27)
A = WindowInfo(1, Rect(150, 420, 520, 800))
B = WindowInfo(2, Rect(620, 360, 1080, 760))


class LinkTest(unittest.TestCase):
    def make(self, windows, x=250, y=420 - SIDE + 5, gravity=False):
        self.windows = windows
        self.b = Behavior(BOUNDS, x, y, rng=random.Random(1))
        self.b.gravity = gravity
        self.link = WindowLink(self.b, lambda: self.windows, lambda: PetGeometry(SIDE, 14, 53, SCREEN, BOUNDS))
        return self.link

    def step(self, seconds, dt=0.016):
        for _ in range(int(seconds / dt)):
            prev = self.b.y
            self.b.update(dt)
            self.link.after_update(prev)

    def test_snap_follow_and_detach(self):
        link = self.make([A])
        self.assertTrue(link.snap())
        self.assertFalse(link.poll())  # 窗口没动
        x = self.b.x
        self.windows = [WindowInfo(1, Rect(200, 450, 570, 830))]
        self.assertTrue(link.poll())
        self.assertEqual((self.b.x, self.b.y), (x + 50, 450 - SIDE))
        self.windows = []
        link.poll()
        self.assertIsNone(link.anchor)
        self.assertEqual(self.b.bounds, BOUNDS)

    def test_nap_on_window_keeps_following(self):
        link = self.make([A])
        link.snap()
        self.b.nap()
        self.windows = [WindowInfo(1, Rect(200, 450, 570, 830))]
        link.poll()
        self.assertIs(self.b.state, State.SLEEP)
        self.assertEqual(self.b.y, 450 - SIDE)

    def test_jump_lands_on_other_window(self):
        link = self.make([A, B], x=370)
        link.snap()
        self.assertTrue(link.jump())
        self.step(1.0)
        self.assertEqual(link.anchor.wid, 2)
        self.assertEqual(self.b.y, 360 - SIDE)

    def test_jump_target_closed_midair(self):
        link = self.make([A, B], x=370)
        link.snap()
        link.jump()
        self.step(0.2)
        self.windows = [A]
        self.step(1.0)
        self.assertIsNone(link.anchor)
        self.assertEqual(self.b.bounds, BOUNDS)

    def test_cancel_midair_restores_bounds(self):
        link = self.make([A, B], x=370)
        link.snap()
        link.jump()
        self.step(0.2)
        link.cancel_jump()
        self.assertIs(self.b.state, State.IDLE)
        self.assertEqual(self.b.bounds, BOUNDS)
        self.step(1.0)
        self.assertIsNone(link.anchor)

    def test_thrown_pet_lands_on_window(self):
        link = self.make([B], x=300, y=200, gravity=True)
        self.b.start_drag()
        link.prepare_fall()
        self.b.release(vx=900, vy=-900)
        self.step(1.5)
        self.assertEqual(link.anchor.wid, 2)
        self.assertEqual(self.b.y, 360 - SIDE)


class LifeTest(unittest.TestCase):
    def test_throw_bounces_and_stays_on_screen(self):
        for vx, vy in ((9999, -9999), (-9999, -200), (800, 0)):
            b = Behavior(BOUNDS, 700, 400, gravity=True)
            b.start_drag()
            b.release(vx, vy)
            for _ in range(400):
                b.update(0.016)
                self.assertTrue(BOUNDS.left <= b.x <= BOUNDS.right and BOUNDS.top <= b.y <= BOUNDS.ground)
            self.assertIsNot(b.state, State.FALL)

    def test_throw_ignored_without_gravity(self):
        b = Behavior(BOUNDS, 700, 400)
        b.start_drag()
        b.release(1000, -1000)
        b.update(0.1)
        self.assertEqual((b.state, b.x, b.y), (State.IDLE, 700, 400))

    def test_wakes_up_by_itself_unless_disabled(self):
        for auto, expected in ((True, State.IDLE), (False, State.SLEEP)):
            b = Behavior(BOUNDS, 700, BOUNDS.ground)
            b.set_walking_enabled(False)
            b.auto_wake = auto
            b.nap()
            for _ in range(int(b.NAP_RANGE[1]) + 1):
                b.update(1.0)
                if b.state is State.IDLE:
                    break
            self.assertIs(b.state, expected)

    def test_energy_makes_pet_tired(self):
        ct = CompanionTracker(energy=60)
        self.assertFalse(ct.is_tired)
        ct.tick(3600, active=True)
        self.assertTrue(ct.is_tired)
        ct.feed("can")
        ct.tick(1200, sleeping=True)
        self.assertFalse(ct.is_tired)

    def test_break_message_uses_real_length(self):
        ct = CompanionTracker()
        ct.start_pomodoro(50, 10)
        self.assertIn("休息 10 分钟", ct.tick(3000)[0].message)

    def test_fullscreen_only_counts_when_on_top_of_this_screen(self):
        full = Rect(0, 0, 1536, 960)
        video = WindowInfo(1, full, is_fullscreen=True)
        self.assertTrue(has_fullscreen_window([A, video], full))
        self.assertFalse(has_fullscreen_window([video, WindowInfo(2, SCREEN)], full))
        self.assertFalse(has_fullscreen_window([WindowInfo(1, Rect(1536, 0, 3072, 960), is_fullscreen=True)], full))


class ReminderTest(unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 29, 12, 0)

    def later(self, **kw):
        return self.NOW + datetime.timedelta(**kw)

    def test_countdown_fires_once(self):
        book = ReminderBook()
        book.add_in(10, "  收\n衣服 ", self.NOW)
        self.assertEqual(book.pop_due(self.later(minutes=9)), [])
        self.assertEqual(book.pop_due(self.later(minutes=10)), ["收 衣服"])
        self.assertEqual(book.items, [])

    def test_clock_time_rolls_to_tomorrow_and_repeats(self):
        book = ReminderBook()
        book.add_at(datetime.time(9, 0), "站会", True, self.NOW)
        self.assertEqual(book.items[0].due, datetime.datetime(2026, 12, 30, 9, 0))
        # 关机好几天：只补一次，并排到下一个 9 点
        messages = book.pop_due(datetime.datetime(2027, 1, 3, 10, 0))
        self.assertEqual(len(messages), 1)
        self.assertIn("原定 12-30 09:00", messages[0])
        self.assertEqual(book.items[0].due, datetime.datetime(2027, 1, 4, 9, 0))

    def test_roundtrip_skips_broken_entries(self):
        book = ReminderBook()
        book.add_in(5, "喝水", self.NOW)
        data = json.loads(json.dumps(book.dump())) + [None, 3, {"due": "x", "message": "a"}, {"message": "b"}]
        self.assertEqual(ReminderBook.load(data).items, book.items)
        self.assertEqual(ReminderBook.load("oops").items, [])


class ConfigTest(unittest.TestCase):
    def test_broken_settings_are_backed_up(self):
        old = C.SETTINGS_FILE
        with tempfile.TemporaryDirectory() as d:
            try:
                C.SETTINGS_FILE = Path(d) / "settings.json"
                C.SETTINGS_FILE.write_text("{oops", encoding="utf-8")
                self.assertEqual(C.Settings.load(), C.Settings())
                self.assertEqual((Path(d) / "settings.broken").read_text(encoding="utf-8"), "{oops")
            finally:
                C.SETTINGS_FILE = old


if __name__ == "__main__":
    unittest.main()
