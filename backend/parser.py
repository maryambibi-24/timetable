import csv
import io
import re

import openpyxl
import xlrd

from reader import abbreviation, title_values

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
MEETING = re.compile(r"(Mon|Tue|Wed|Thu|Fri|Sat) (\d\d:\d\d)-(\d\d:\d\d) Hall (\d+)")
TIMES = re.compile(r"(\d\d:\d\d)\s*-\s*(\d\d:\d\d)")


def clean(v):
    return "" if v is None else " ".join(str(v).split())


def read_sheets(name, content):
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "csv":
        return {"CSV": [[clean(c) for c in r] for r in csv.reader(io.StringIO(content.decode("utf-8-sig", "replace")))]}
    if ext == "xls":
        book = xlrd.open_workbook(file_contents=content)
        return {s.name: [[clean(c) for c in s.row_values(i)] for i in range(s.nrows)] for s in book.sheets()}
    if ext != "xlsx":
        raise ValueError("Upload .xlsx, .xls or .csv files only.")
    sheets = {}
    for ws in openpyxl.load_workbook(io.BytesIO(content), data_only=True):
        grid = [[clean(c) for c in r] for r in ws.iter_rows(values_only=True)]
        sheets[ws.title] = grid
    return sheets


def record(file, sheet, row, source, **values):
    data = dict(program="", semester="", shift="", code="", title="", credit="", teacher="", room="", fixed_times="")
    data.update(values, file=file, source=source)
    return {"sheet": sheet, "row_number": row, "data": data}


def parse_department(file, sheet, grid):
    out, cols = [], {}
    program = semester = shift = ""
    for number, row in enumerate(grid, 1):
        low = [c.lower() for c in row]
        if "course code" in low:
            cols["code"] = low.index("course code")
            for key, word in (("credit", "cred"), ("teacher", "teacher")):
                found = next((i for i, c in enumerate(low) if word in c), None)
                if found is not None:
                    cols[key] = found
            continue
        at = cols.get("code")
        if at is not None and at < len(row) and re.match(r"[A-Z]{2,5}-?\d{2,4}$", row[at]):
            get = lambda i: row[i] if i is not None and i < len(row) else ""
            out.append(record(file, sheet, number, "department", program=program, semester=semester, shift=shift,
                              code=row[at], title=get(at + 1).rstrip("* "),
                              credit=get(cols.get("credit", at + 2)), teacher=get(cols.get("teacher"))))
            continue
        found = title_values(row)
        if "program" in found:
            program = found["program"]
        if "semester" in found:
            semester, shift = found["semester"], found["shift"]
    return out


def slot_map(grid):
    slots, header = {}, []
    for row in grid:
        if "HALLS" in row:
            header = row
            continue
        for col, cell in enumerate(row):
            code = re.match(r"D(\d)-H(\d)-S\d", cell)
            if code and col < len(header):
                times = TIMES.search(cell) or TIMES.search(header[col])
                if times:
                    day, hall = int(code[1]), int(code[2])
                    slots[code[0]] = f"{DAYS[day - 1]} {times[1]}-{times[2]} Hall {hall}"
    return slots


def parse_common(file, sheet, grid, slots):
    out, head = [], None
    for number, row in enumerate(grid, 1):
        if "LOCATIONS" in row:
            head = [row.index(k) for k in ("LOCATIONS", "Course Title", "Cr Hr", "Teachers Name")]
            names = next(i for i, c in enumerate(row) if c.startswith("Name of"))
            continue
        if not head or len(row) <= max(head):
            continue
        location, title, credit, teacher = (row[i] for i in head)
        classes = {(p.upper(), s): "R/SS" if r else "" for p, s, r in
                   re.findall(r"\b([A-Z][A-Z0-9&]{0,7})\s*-\s*(\d{1,2})\s*(\(R/SS\))?", row[names], re.I)}
        everyone = re.match(r"All ([A-Z0-9& /]+?) classes", row[names], re.I)
        if everyone:
            classes = {(p.upper(), ""): "" for p in re.findall(r"[A-Z][A-Z0-9&]{0,7}", everyone[1], re.I)}
        title, _, code = (p.strip() for p in title.partition(";"))
        codes = re.findall(r"D\d-H\d-S\d", location)
        times = "; ".join(slots.get(c, c) for c in codes) if codes else location
        for (program, semester), shift in classes.items():
            out.append(record(file, sheet, number, "common", program=program, semester=semester, shift=shift,
                              code=code, title=title, credit=credit, teacher=teacher, fixed_times=times))
    return out


def key(text):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", text.lower()))


def parse(files, term):
    """files: [(name, bytes)] -> combined rows and notes."""
    books = [(name, read_sheets(name, content)) for name, content in files]
    slots = {}
    for _, sheets in books:
        for grid in sheets.values():
            slots.update(slot_map(grid))
    department, common, notes = [], [], []
    for name, sheets in books:
        is_common = any("LOCATIONS" in r for g in sheets.values() for r in g)
        for sheet, grid in sheets.items():
            if is_common:
                common += parse_common(name, sheet, grid, slots)
                continue
            top = " ".join(c for r in grid[:6] for c in r)
            session = re.search(r"(Spring|Fall)\D{0,12}(20\d\d)", top, re.I)
            if session and f"{session[1]} {session[2]}".lower() != term.strip().lower():
                notes.append(f"Skipped sheet '{sheet.strip()}' because it is for {session[1]} {session[2]}.")
                continue
            department += parse_department(name, sheet.strip(), grid)
    combined = list(department)
    for c in common:
        d = c["data"]
        matches = [r["data"] for r in department
                   if (abbreviation(r["data"]["program"]).upper(), r["data"]["semester"]) == (d["program"], d["semester"])
                   and (key(r["data"]["title"]) == key(d["title"]) or (d["code"] and r["data"]["code"] == d["code"]))]
        for m in matches:
            m.update(source="combined", fixed_times=d["fixed_times"], teacher=d["teacher"] or m["teacher"])
        if not matches:
            combined.append(c)
    return combined, notes


def validate(rows):
    """rows: list of data dicts -> list of error lists, in the same order."""
    errors = [[] for _ in rows]
    seen, busy = set(), []
    for i, d in enumerate(rows):
        for field in ("program", "semester", "title", "teacher", "credit"):
            if not d[field].strip():
                errors[i].append(f"Missing {field}")
        if d["credit"] and not re.match(r"\s*(\d+\s*\(\s*\d+\s*[-+]\s*\d+\s*\)|N-?C)", d["credit"], re.I):
            errors[i].append("Credit must look like 3(2-1) or N-C")
        identity = (d["program"], d["semester"], d["shift"], key(d["title"]))
        if identity in seen:
            errors[i].append("Duplicate course for this class")
        seen.add(identity)
        meetings = MEETING.findall(d["fixed_times"])
        if d["fixed_times"].strip() and len(meetings) != len(d["fixed_times"].split(";")):
            errors[i].append("Write times like: Mon 08:00-09:30 Hall 1; Wed 08:00-09:30 Hall 1")
        for day, start, end, hall in meetings:
            for j, day2, start2, end2, hall2 in busy:
                o = rows[j]
                if day != day2 or start >= end2 or start2 >= end:
                    continue
                same_class = (key(o["title"]), o["teacher"], hall2, start2) == (key(d["title"]), d["teacher"], hall, start)
                if not same_class and (hall == hall2 or (d["teacher"] and d["teacher"] == o["teacher"])):
                    what = "Hall" if hall == hall2 else "Teacher"
                    errors[i].append(f"{what} clash on {day} {start} with {o['title']}")
            busy.append((i, day, start, end, hall))
    return errors
