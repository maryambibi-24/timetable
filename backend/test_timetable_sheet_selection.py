import unittest
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from database import Base
from models import AllocationRow, AllocationSet
from timetable import saved_units


class TimetableSheetSelectionTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.saved = AllocationSet(
            filename="allocation.xlsx",
            columns=["Department", "Semester", "Subject", "Teacher", "Room"],
            core={"Department": "Department", "Semester": "Semester", "Subject": "Subject", "Teacher": "Teacher"},
            room="Room",
            rooms=[],
        )
        self.db.add(self.saved)
        self.db.flush()
        for position, (sheet, subject) in enumerate((("CS", "CS101"), ("IT", "IT101"))):
            self.db.add(AllocationRow(
                set_id=self.saved.id,
                position=position,
                sheet=sheet,
                source_row=position + 1,
                hall=False,
                cells={"Department": "Computing", "Semester": "1", "Subject": subject,
                       "Teacher": "A. Teacher", "Room": ""},
                hours=1,
                minutes=0,
                seconds=0,
            ))
        self.db.commit()
        self.cfg = SimpleNamespace(open=0, close=28800)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_selected_sheet_includes_only_its_classes(self):
        units = saved_units(self.db, self.saved.id, self.cfg, "CS")

        self.assertEqual([unit["subject"] for unit in units], ["CS101"])

    def test_missing_sheet_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            saved_units(self.db, self.saved.id, self.cfg, "Biology")

        self.assertEqual(error.exception.status_code, 422)

    def test_no_sheet_selection_keeps_all_classes(self):
        units = saved_units(self.db, self.saved.id, self.cfg)

        self.assertEqual({unit["subject"] for unit in units}, {"CS101", "IT101"})


if __name__ == "__main__":
    unittest.main()
