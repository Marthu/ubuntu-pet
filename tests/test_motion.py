import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet.core.motion import DragTrail, PlayArea, RollingBall, YarnChase

AREA = PlayArea(0, 0, 1000, 600)


def ball_at(x, y, vx=0.0, vy=0.0):
    b = RollingBall(20)
    b.x, b.y = x, y
    b.throw(vx, vy)
    return b


def settle(ball, area=AREA, limit=20.0):
    t = 0.0
    while not ball.resting(area) and t < limit:
        ball.update(0.016, area)
        t += 0.016
    return t


class TrailTest(unittest.TestCase):
    def test_velocity_and_pause(self):
        trail = DragTrail()
        for i in range(6):
            trail.add(i * 0.016, i * 10, 0)
        vx, vy = trail.velocity(0.08)
        self.assertAlmostEqual(vx, 625)
        self.assertEqual(vy, 0)
        self.assertEqual(trail.velocity(0.5), (0.0, 0.0))


class BallTest(unittest.TestCase):
    def test_bounces_then_rests_on_floor(self):
        b = ball_at(500, 100)
        seen_up = False
        for _ in range(100):
            b.update(0.016, AREA)
            seen_up = seen_up or b.vy < 0
        self.assertTrue(seen_up)
        self.assertLess(settle(b), 10)
        self.assertEqual((b.x, b.y), (500, 580))

    def test_hard_throws_stay_inside_and_stop(self):
        for vx, vy in ((9000, -9000), (-9000, 0), (1500, 1500)):
            b = ball_at(500, 300, vx, vy)
            for _ in range(1500):
                b.update(0.05, AREA)
                self.assertTrue(20 <= b.x <= 980 and 20 <= b.y <= 580)
            self.assertTrue(b.resting(AREA), (vx, vy))

    def test_wall_bounces_back(self):
        b = ball_at(970, 580, 600)
        b.update(0.05, AREA)
        self.assertLess(b.vx, 0)

    def test_floor_can_move(self):
        b = ball_at(500, 580)
        lower, higher = PlayArea(0, 0, 1000, 700), PlayArea(0, 0, 1000, 500)
        self.assertFalse(b.resting(lower))
        settle(b, lower)
        self.assertEqual(b.y, 680)
        b.update(0.016, higher)
        self.assertEqual(b.y, 480)


class ChaseTest(unittest.TestCase):
    def test_run_catch_then_wait_for_next_throw(self):
        c, b = YarnChase(), ball_at(900, 580)
        self.assertIsNone(c.step(b, 100, 100, AREA))  # 还没扔
        c.thrown()
        self.assertEqual(c.step(b, 100, 100, AREA), "run")
        self.assertIsNone(c.step(b, 880, 100, AREA))  # 刚松手
        b.age = 1.0
        self.assertEqual(c.step(b, 880, 100, AREA), "caught")
        self.assertIsNone(c.step(b, 100, 100, AREA))

    def test_cannot_catch_fast_or_high_ball(self):
        c = YarnChase()
        c.thrown()
        for b in (ball_at(500, 580, 900), ball_at(500, 200)):
            b.age = 1.0
            self.assertIsNone(c.step(b, 500, 100, AREA))

    def test_ball_against_wall_is_reachable(self):
        c = YarnChase()
        c.thrown()
        b = ball_at(20, 580)
        b.age = 1.0
        self.assertEqual(c.step(b, 50, 100, AREA), "caught")


if __name__ == "__main__":
    unittest.main()
