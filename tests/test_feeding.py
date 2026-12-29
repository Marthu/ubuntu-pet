import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet.core.companion import CompanionTracker
from pet.core.feeding import SpoonFeeding

BOWL = (200, 100, 300, 140)
MOUTH = (100, 60)


class SpoonTest(unittest.TestCase):
    def scoop(self, s):
        s.move((210, 120), BOWL, MOUTH, 20)
        return s.move((250, 120), BOWL, MOUTH, 20)

    def test_needs_a_stroke_inside_bowl(self):
        s = SpoonFeeding()
        self.assertIsNone(s.move((250, 120), BOWL, MOUTH, 20))
        self.assertIsNone(s.move((255, 120), BOWL, MOUTH, 20))
        self.assertIsNone(s.move((400, 300), BOWL, MOUTH, 20))
        self.assertFalse(s.loaded)
        self.assertEqual(self.scoop(SpoonFeeding()), "scooped")

    def test_empty_spoon_or_far_mouth_does_not_feed(self):
        s = SpoonFeeding()
        self.assertIsNone(s.move(MOUTH, BOWL, MOUTH, 20))
        self.scoop(s)
        self.assertIsNone(s.move((130, 60), BOWL, MOUTH, 20))
        self.assertIsNone(s.move(MOUTH, BOWL, None, 20))  # 猫没站好
        self.assertEqual(s.move((110, 60), BOWL, MOUTH, 20), "eaten")
        self.assertIsNone(s.move(MOUTH, BOWL, MOUTH, 20))

    def test_put_down_returns_yogurt(self):
        s = SpoonFeeding()
        self.scoop(s)
        self.assertLess(s.level, 1.0)
        s.put_down()
        self.assertEqual((s.level, s.loaded), (1.0, False))

    def test_whole_bowl(self):
        s = SpoonFeeding()
        ct = CompanionTracker(hunger=50)
        for _ in range(s.SERVINGS):
            self.assertEqual(self.scoop(s), "scooped")
            self.assertEqual(s.move(MOUTH, BOWL, MOUTH, 20), "eaten")
            ct.eat_yogurt(s.finished)
        self.assertTrue(s.finished)
        self.assertEqual(s.level, 0)
        self.assertIsNone(self.scoop(s))
        self.assertEqual((ct.feeds, ct.hunger_int), (1, 80))


if __name__ == "__main__":
    unittest.main()
