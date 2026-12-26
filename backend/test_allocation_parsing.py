import io
import unittest

import openpyxl

from parser import parse_common, parse_department
from reader import read_allocation


class AllocationParsingTests(unittest.TestCase):
    def test_merged_cells_are_not_repeated_into_preview_rows(self):
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(["Department of Computing"])
        sheet.append(["BS Computer Science"])
        sheet.append(["Semester 1"])
        sheet.append(["Course Code", "Course Name", "Credit Hours", "Teacher"])
        sheet.append(["CS101", "Intro to Computing", "3(2-1)", "A. Teacher"])
        sheet.append(["CS102", None, "3(2-1)", "B. Teacher"])
        sheet.merge_cells("B5:B6")
        content = io.BytesIO()
        workbook.save(content)

        result = read_allocation("allocation.xlsx", content.getvalue(), "")

        self.assertEqual(len(result["rows"]), 2)
        self.assertEqual(
            [row["cells"]["Subject"] for row in result["rows"]],
            ["Intro to Computing", ""],
        )
        self.assertEqual(
            {row["cells"]["Program"] for row in result["rows"]},
            {"BS Computer Science"},
        )

    def test_common_course_programs_come_from_the_file(self):
        grid = [
            ["LOCATIONS", "Course Title", "Cr Hr", "Teachers Name", "Name of Program"],
            ["", "Biology; BIO101", "3", "A. Teacher", "BIO-1"],
        ]

        rows = parse_common("allocation.xlsx", "Common", grid, {})

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["program"], "BIO")
        self.assertEqual(rows[0]["data"]["semester"], "1")

    def test_department_program_is_read_from_its_title(self):
        grid = [
            ["BS Computer Science"],
            ["Semester 1"],
            ["Course Code", "Course Name", "Credit Hours", "Teacher"],
            ["CS101", "Intro to Computing", "3(2-1)", "A. Teacher"],
        ]

        rows = parse_department("allocation.xlsx", "Department", grid)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["program"], "BS Computer Science")


if __name__ == "__main__":
    unittest.main()
