import unittest
from types import SimpleNamespace

from timetable import solve


class TimetableGenerationTests(unittest.TestCase):
    def setUp(self):
        self.cfg = SimpleNamespace(open=8 * 3600, close=10 * 3600, days=[0, 1])
        self.units = [{
            "meetings": 1,
            "dur": 3600,
            "teacher": "A. Teacher",
            "room": "",
            "sections": {("Computer Science", "1")},
            "subject": "Calculus",
        }]

    def test_generated_alternatives_are_distinct(self):
        first = solve(self.units, self.cfg, seed=1)
        second = solve(self.units, self.cfg, avoid_plans=[first], seed=2)

        self.assertNotEqual(first, second)

    def test_external_teacher_times_are_fixed_generation_constraints(self):
        external = [{"day": 0, "start": 8 * 3600, "end": 9 * 3600,
                     "teacher": "A. Teacher", "room": ""}]

        plan = solve(self.units, self.cfg, fixed=external, seed=1)

        self.assertFalse(plan[0][0][0] == 0 and plan[0][0][1] < 9 * 3600)


if __name__ == "__main__":
    unittest.main()
