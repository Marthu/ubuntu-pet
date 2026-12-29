import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet.core.behavior import Behavior, Bounds, State

BOUNDS = Bounds(left=70, right=1440, ground=864, top=27)


def make(x=500.0, y=864.0, seed=1, gravity=True):
    return Behavior(BOUNDS, x, y, react_time=1.0, rng=random.Random(seed), gravity=gravity)


def run_until(b, state, limit=60.0, dt=0.05):
    t = 0.0
    while b.state is not state:
        b.update(dt)
        t += dt
        if t > limit:
            raise AssertionError(f"{limit} 秒内没有进入 {state}，停在 {b.state}")


class BehaviorTest(unittest.TestCase):
    def test_walks_then_returns_to_idle(self):
        b = make()
        self.assertIs(b.state, State.IDLE)
        run_until(b, State.WALK)
        target = b.target_x
        run_until(b, State.IDLE)
        self.assertEqual(b.x, target)

    def test_facing_matches_direction(self):
        for seed in range(20):
            b = make(seed=seed)
            run_until(b, State.WALK)
            before = b.x
            b.update(0.05)
            self.assertGreater((b.x - before) * b.facing, 0)

    def test_turns_away_from_edges(self):
        for x, facing in ((BOUNDS.left, 1), (BOUNDS.right, -1)):
            b = make(x=x)
            run_until(b, State.WALK)
            self.assertEqual(b.facing, facing)

    def test_no_walk_when_disabled(self):
        b = make()
        run_until(b, State.WALK)
        b.set_walking_enabled(False)
        self.assertIs(b.state, State.IDLE)
        x = b.x
        for _ in range(1000):
            b.update(0.1)
        self.assertEqual(b.x, x)

    def test_sleeps_and_wakes_on_click(self):
        b = make()
        run_until(b, State.SLEEP, limit=300)
        for _ in range(1000):
            b.update(0.1)
        self.assertIs(b.state, State.SLEEP)
        b.click()
        self.assertIs(b.state, State.IDLE)
        self.assertEqual(b.since_interaction, 0)

    def test_click_reacts_then_idle(self):
        b = make()
        b.click()
        self.assertIs(b.state, State.REACT)
        run_until(b, State.IDLE, limit=2)

    def test_drag_from_any_state_then_fall(self):
        for state in (State.IDLE, State.WALK, State.SLEEP):
            b = make()
            run_until(b, state, limit=300)
            b.start_drag()
            b.drag_to(300, 100)
            b.update(5)
            self.assertEqual((b.state, b.x, b.y), (State.DRAG, 300, 100))
            b.release()
            self.assertIs(b.state, State.FALL)
            run_until(b, State.IDLE, limit=5)
            self.assertEqual((b.x, b.y), (300, BOUNDS.ground))

    def test_release_outside_screen_is_clamped(self):
        b = make()
        b.start_drag()
        b.drag_to(-500, 5000)
        b.release()
        run_until(b, State.IDLE, limit=1)
        self.assertEqual((b.x, b.y), (BOUNDS.left, BOUNDS.ground))

    def test_bounds_change(self):
        b = make(x=1400)
        b.set_bounds(Bounds(0, 800, 500))
        self.assertEqual((b.x, b.y), (800, 500))
        b.set_bounds(Bounds(0, 800, 900))
        self.assertIs(b.state, State.FALL)

    def test_stays_where_dropped_without_gravity(self):
        b = make(gravity=False)
        b.start_drag()
        b.drag_to(300, 200)
        b.release()
        self.assertIs(b.state, State.IDLE)
        run_until(b, State.WALK)
        run_until(b, State.IDLE)
        self.assertNotEqual(b.x, 300)
        self.assertEqual(b.y, 200)
        b.start_drag()
        b.drag_to(300, -500)
        b.release()
        self.assertEqual(b.y, BOUNDS.top)

    def test_toggle_gravity(self):
        b = make(y=200, gravity=False)
        self.assertIs(b.state, State.IDLE)
        b.set_gravity(True)
        self.assertIs(b.state, State.FALL)
        b.update(0.05)
        b.set_gravity(False)
        self.assertIs(b.state, State.IDLE)
        self.assertLess(b.y, BOUNDS.ground)
        b.set_gravity(True)
        run_until(b, State.IDLE, limit=5)
        self.assertEqual(b.y, BOUNDS.ground)

    def test_long_run_stays_in_bounds(self):
        for seed in range(10):
            b = make(seed=seed)
            seen = set()
            for i in range(12000):  # 模拟 10 分钟
                b.update(0.05)
                if i % 2000 == 1999:
                    b.click()
                seen.add(b.state)
                self.assertTrue(BOUNDS.left <= b.x <= BOUNDS.right)
                self.assertLessEqual(b.y, BOUNDS.ground)
            self.assertLessEqual({State.IDLE, State.WALK, State.REACT}, seen)


if __name__ == "__main__":
    unittest.main()
