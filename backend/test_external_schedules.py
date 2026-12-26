import unittest
from datetime import time
from io import BytesIO

import openpyxl
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from clash import detect, load
from database import Base
from external_schedules import parse_schedule
from models import AllocationSet, ExternalSchedule, Timetable
from resolution import context


class ExternalScheduleTests(unittest.TestCase):
    def test_reads_teacher_schedule_rows_from_csv(self):
        content = (
            "Teacher,Day,Start,End,Subject,Department,Room\n"
            "A. Teacher,Monday,9:00 AM,10:15 AM,Calculus,Engineering,Room 12\n"
        ).encode("utf-8")

        entries = parse_schedule("external.csv", content)

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["day"], 0)
        self.assertEqual(entries[0]["start"], 9 * 3600)
        self.assertEqual(entries[0]["end"], 10 * 3600 + 15 * 60)
        self.assertEqual(entries[0]["teacher"], "A. Teacher")
        self.assertEqual(entries[0]["department"], "Engineering")
        self.assertEqual(entries[0]["room"], "Room 12")

    def test_reads_external_schedule_from_excel(self):
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(["Teacher", "Day", "Start", "End", "Subject"])
        sheet.append(["A. Teacher", "Tuesday", time(13), time(14), "Physics"])
        content = BytesIO()
        workbook.save(content)

        entries = parse_schedule("external.xlsx", content.getvalue())

        self.assertEqual(entries[0]["day"], 1)
        self.assertEqual(entries[0]["start"], 13 * 3600)
        self.assertEqual(entries[0]["end"], 14 * 3600)

    def test_rejects_rows_with_invalid_time_ranges(self):
        content = (
            "Teacher,Day,Start,End,Subject\n"
            "A. Teacher,Monday,11:00,10:00,Calculus\n"
        ).encode("utf-8")

        with self.assertRaisesRegex(ValueError, "End must be later than Start"):
            parse_schedule("external.csv", content)

    def test_external_schedule_is_checked_against_department_timetable(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        try:
            with Session(engine) as db:
                allocation = AllocationSet(filename="allocation.xlsx", columns=[], core={}, room="Room", rooms=[])
                db.add(allocation)
                db.flush()
                timetable = Timetable(set_id=allocation.id, data={
                    "settings": {"open": 8 * 3600, "close": 17 * 3600, "days": [0]},
                    "departments": [{"name": "Computing", "entries": [{
                        "day": 0, "start": 9 * 3600, "end": 10 * 3600, "semester": "Sem 1",
                        "subject": "Databases", "teacher": "A. Teacher", "room": "", "sections": ["Sem 1"],
                    }]}],
                })
                external = ExternalSchedule(filename="engineering.csv", entries=[{
                    "day": 0, "start": 9 * 3600, "end": 10 * 3600, "department": "Engineering",
                    "semester": "External", "subject": "Physics", "teacher": "A. Teacher", "room": "",
                }])
                db.add_all([timetable, external])
                db.flush()

                items, _ = load(db, [timetable.id], [external.id])
                clashes, _ = detect(items)
                _, fixed_items, fixed_schedule_ids = context(db, timetable.id)

                self.assertTrue(any("Teacher clash" in clash["categories"] for clash in clashes))
                self.assertEqual(fixed_schedule_ids, [external.id])
                self.assertEqual(sum(item.get("source_schedule") == external.filename for item in fixed_items), 1)
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
