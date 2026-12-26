import csv
import io
import re
from collections import defaultdict

import openpyxl
import xlrd

MAX_CELLS = 500_000
MAX_ROWS = 5_000
MAX_PDF_PAGES = 100
FORMATS = (".xlsx", ".xls", ".csv", ".pdf")
FORMAT_ERROR = "Upload an Excel (.xlsx, .xls), CSV (.csv) or PDF (.pdf) file."
CORE = {  # the four columns the timetable needs, matched by name in any file
    "Department": r"dept|department",
    "Semester": r"sem",
    "Subject": r"subject|course\s*(name|title)|^title$|^course$",
    "Teacher": r"teacher|instructor|faculty",
}


def clean(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else " ".join(str(v).split())


def read_csv(content):
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = content.decode("utf-16")
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:  # CSV saved by Excel on Windows is usually cp1252, not UTF-8
            text = content.decode("cp1252", "replace")
    lines = text.splitlines()[:40]
    delimiter = max(",;\t|", key=lambda d: sum(line.count(d) for line in lines))  # the one the table rows use most
    if not any(d in text for d in ",;\t|"):
        delimiter = ","
    return [[clean(c) for c in r] for r in csv.reader(io.StringIO(text), delimiter=delimiter)]


def read_pdf(content):
    """Reads a PDF into one grid of rows, in reading order. Table rows become rows of cells; text outside the tables (the
    'Department of ...' and 'Semester 1' title lines) becomes a one-cell row, so the title lines work exactly as in Excel."""
    import pdfplumber

    grid = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        if len(pdf.pages) > MAX_PDF_PAGES:
            raise ValueError(f"This PDF has more than {MAX_PDF_PAGES} pages.")
        for page in pdf.pages:
            tables = page.find_tables() or page.find_tables({"vertical_strategy": "text", "horizontal_strategy": "text"})
            boxes = [t.bbox for t in tables]

            def outside(obj):
                if obj.get("object_type") != "char":
                    return True
                x, y = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
                return not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)

            items = [(t.bbox[1], [[clean(c) for c in row] for row in t.extract()]) for t in tables]
            items += [(line["top"], [[clean(line["text"])]]) for line in page.filter(outside).extract_text_lines()]
            for _, rows in sorted(items, key=lambda item: item[0]):
                grid += [r for r in rows if any(r)]
    if not grid:
        raise ValueError("This PDF has no selectable text (it looks like a scan). Upload the Excel or CSV file, or a PDF exported from Excel or Word.")
    return grid


def read_book(name, content):
    """Returns ({sheet name: rows of cell text}, notes). Every cell is copied as written. Hidden sheets are left out because the
    person cannot see them in the file, so their rows would look invented in the preview."""
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    notes = []
    if ext == "csv":
        sheets = {"CSV": read_csv(content)}
    elif ext == "pdf":
        sheets = {"PDF": read_pdf(content)}
        notes.append("PDF rows are numbered in reading order, page after page, and only text the PDF holds as real text is read.")
    elif ext == "xls":
        book = xlrd.open_workbook(file_contents=content)
        sheets = {}
        for s in book.sheets():
            if s.visibility:
                notes.append(f"Hidden sheet '{s.name.strip()}' was not read.")
            else:
                sheets[s.name] = [[clean(c) for c in s.row_values(i)] for i in range(s.nrows)]
    elif ext == "xlsx":
        sheets = {}
        for ws in openpyxl.load_workbook(io.BytesIO(content), data_only=True).worksheets:
            if ws.sheet_state != "visible":
                notes.append(f"Hidden sheet '{ws.title.strip()}' was not read.")
                continue
            grid = [[clean(c) for c in r] for r in ws.iter_rows(values_only=True)]
            sheets[ws.title] = grid
    else:
        raise ValueError(FORMAT_ERROR)
    if sum(len(r) for g in sheets.values() for r in g) > MAX_CELLS:
        raise ValueError("This file is too large to read.")
    return sheets, notes


def read_sheets(name, content):
    return read_book(name, content)[0]


HEADERS = {"course code": "Course Code", "course name": "Subject", "course title": "Subject", "subject": "Subject",
           "cred hr": "Credit Hours", "credit hours": "Credit Hours", "credit hour": "Credit Hours", "cr hr": "Credit Hours",
           "pre req": "Pre Req", "teacher name": "Teacher", "teachers name": "Teacher", "teacher": "Teacher", "no": "No"}


def header_columns(row):
    """The table's own columns on a header row: the ones reachable from 'Course Code' with gaps of at most one empty cell.
    Returns ({column name: position}, marker) where the marker is a short label such as R+S in front of the table."""
    at = [c.lower() for c in row].index("course code")
    spots, group = [i for i, c in enumerate(row) if c], []
    for i in spots:
        if group and i - group[-1] > 2:
            if at in group:
                break
            group = []
        group.append(i)
    marker = ""
    if len(group) > 3 and row[group[0]].lower() not in HEADERS and len(row[group[0]]) <= 6 and " " not in row[group[0]]:
        marker = row[group.pop(0)]
    return {HEADERS.get(row[i].lower(), row[i]): i for i in group}, marker


DEGREE = r"(?:BS|BSc|BBA|BA|BE|BEd|MS|MSc|MBA|MA|MPhil|PhD|ADP|LLB|PharmD|DPT)"
PROGRAM = re.compile(rf"\b{DEGREE}(?:[A-Z]{{1,3}})?(?=[\s.,:\-(]|$).*")  # BS Computer Science, MS Physics, BSCS, ADP Chemistry ...
PROGRAM_END = re.compile(r"\s*[-,:]?\s*(?:\(|\bsemester\b|\bsem\b|\b\d{1,2}(?:st|nd|rd|th)\b|\b(?:fall|spring|summer|winter)\b|\b(?:19|20)\d\d\b).*", re.I)
DEPARTMENT = re.compile(rf"Department of ([^,\n(]+?)(?=\s*(?:,|\(|\n|\bsemester\b|\b(?:fall|spring|summer|winter)\b|\b(?:19|20)\d\d\b|(?-i:\b{DEGREE}(?:[A-Z]{{1,3}})?\b)|$))", re.I)
WORDS = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)}
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
SEMESTER = (  # 'Semester 3', 'Sem-3', '3rd Semester', 'Third Semester', 'Semester III'
    (re.compile(r"\bsem(?:ester)?\b\W*(\d{1,2})(?!\d)", re.I), lambda g: int(g)),
    (re.compile(r"\b(\d{1,2})\s*(?:st|nd|rd|th)\W*sem(?:ester)?\b", re.I), lambda g: int(g)),
    (re.compile(r"\b(" + "|".join(WORDS) + r")\W+sem(?:ester)?\b", re.I), lambda g: WORDS[g.lower()]),
    (re.compile(r"\bsem(?:ester)?\b\W*(" + "|".join(sorted(ROMAN, key=len, reverse=True)) + r")\b", re.I), lambda g: ROMAN[g.lower()]),
)


COURSE_CODE = re.compile(r"(?!total|sem|fall|spring|summer|winter|dept|department|page|year)[A-Za-z]{2,8}[-_ ]?\d{2,5}[A-Za-z]{0,2}(?:[-/ ]?[A-Za-z0-9]{1,4})?", re.I)


def title_values(row):
    """What the title lines of a table say, read only from the cells themselves: department, program, semester (with its shift and
    session). Anything the cells do not say is simply missing, never guessed."""
    found = {}
    for cell in row[:9]:
        if "department" not in found and (m := DEPARTMENT.search(cell)):
            found["department"] = m[1].strip()
        if "program" not in found and (m := PROGRAM.search(cell)) and not ((d := DEPARTMENT.search(cell)) and d.start(1) <= m.start() < d.end(1)):
            program = PROGRAM_END.sub("", m[0]).strip(" -,:")
            if len(program) >= 3:
                found["program"] = program
        if "semester" not in found:
            for pattern, number in SEMESTER:
                if m := pattern.search(cell):
                    rest = cell[m.end():]
                    inside = re.search(r"\(([^)]*)\)", rest) or re.search(r"\(([^)]*)\)", cell)
                    word = re.search(r"\b(regular|self|reg|ss)\b", rest, re.I) or re.search(r"\b(regular|self|reg|ss)\b", cell, re.I)
                    year = re.search(r"((?:fall|spring|summer)?\s*\d{4}(?:\s*-\s*\d{2,4})?)", rest, re.I)
                    found.update(semester=str(number(m[1])), shift=inside[1].strip() if inside else word[1] if word else "",
                                 session=year[1].strip() if year else "")
                    break
    return found


def blocks(grid):
    """The university layout: course rows grouped under 'Semester N' lines, with the department and program named in title lines.
    Every value is copied as written. A title line only ever applies to the course rows below it: when a different department or
    program is named, the semester, shift and session of the earlier block are dropped instead of being carried into the new one."""
    out, cols, order, notes, dropped = [], {}, [], [], []
    department = program = semester = shift = session = marker = ""
    for number, row in enumerate(grid, 1):
        if "course code" in [c.lower() for c in row]:
            found, label = header_columns(row)
            cols.update(found)
            order += [n for n in found if n not in order]
            marker = label or marker
            continue
        get = lambda name: row[cols[name]] if name in cols and cols[name] < len(row) else ""
        code = get("Course Code") if cols.get("Course Code") is not None else ""
        if code and COURSE_CODE.fullmatch(code):
            out.append((number, {"Department": department, "Program": program, "Semester": semester, "Shift": shift or marker,
                                 "Session": session, **{n: get(n) for n in order}, "Room": ""}))
            continue
        found = title_values(row)
        if "department" in found:
            if found["department"] != department:
                program = semester = shift = session = ""
            department = found["department"]
        if "program" in found:
            if found["program"] != program:
                semester = shift = session = ""
            program = found["program"]
        if "semester" in found:
            semester, shift, session, marker = found["semester"], found["shift"], found["session"], ""
        subject = get("Subject")
        if not found and subject and not re.match(r"total\b", subject, re.I):
            dropped.append(f"row {number} ({subject[:30]})")
    if dropped:
        notes.append(f"Not read because they have no course code: {', '.join(dropped[:4])}{' and more' if len(dropped) > 4 else ''}.")
    synthetic = [c for c in ("Program", "Shift", "Session") if any(r[c] for _, r in out)]  # a title column the file never fills is not shown
    for _, r in out:
        for c in ("Program", "Shift", "Session"):
            if c not in synthetic:
                del r[c]
    head = ["Department"] + (["Program"] if "Program" in synthetic else []) + ["Semester"] + [c for c in synthetic if c != "Program"]
    return [*head, *order, "Room"], out, notes


def flat(grid):
    """Ordinary table: the first row followed by another multi-cell row is the header."""
    filled = [(n, r) for n, r in enumerate(grid, 1) if any(r)]
    full = lambda r: sum(map(bool, r)) >= 2
    start = next((k for k in range(len(filled) - 1) if full(filled[k][1]) and full(filled[k + 1][1])), None)
    if start is None:
        return [], [], []
    body = filled[start + 1:]
    width = max([max((i for i, c in enumerate(r) if c), default=-1) for _, r in [filled[start]] + body]) + 1
    head, seen = [], set()
    for i in range(width):
        h = (filled[start][1][i] if i < len(filled[start][1]) else "") or f"Column {i + 1}"
        while h in seen:
            h += " (2)"
        seen.add(h)
        head.append(h)
    rows = [(n, {h: (r[i] if i < len(r) else "") for i, h in enumerate(head)}) for n, r in body]
    return head, rows, [f"{start} line(s) above the table header were not part of the table."] if start else []


def is_allocation_table(head):
    return any(re.search(CORE[k], c, re.I) for c in head for k in ("Subject", "Teacher"))


def read_allocation(name, content, department):
    sheets, book_notes = read_book(name, content)
    used = [s for s, g in sheets.items() if any(any(r) for r in g)]
    for strict in (True, False):  # first read only the sheets that are allocation tables; if there are none, read whatever is there
        columns, rows, notes = [], [], list(book_notes)
        for sheet, grid in sheets.items():
            sheet = sheet.strip() or "Sheet"
            if not any(any(r) for r in grid):
                continue
            if any("course code" in [c.lower() for c in r] for r in grid):
                head, found, sheet_notes = blocks(grid)
            else:
                head, found, sheet_notes = flat(grid)
                if strict and len(used) > 1 and not is_allocation_table(head):
                    notes.append(f"Sheet '{sheet}' was not read because it has no Course Code table and no Subject or Teacher column.")
                    continue
            notes += [f"Sheet '{sheet}': {n}" for n in sheet_notes]
            if not found:
                notes.append(f"Sheet '{sheet}': no allocation rows found.")
            columns += [c for c in head if c not in columns]
            rows += [{"sheet": sheet, "row": n, "cells": cells} for n, cells in found]
        if rows:
            break
    if len(rows) > MAX_ROWS:
        raise ValueError(f"This file has more than {MAX_ROWS} rows.")
    core = {}
    for canonical, pattern in CORE.items():
        match = next((c for c in columns if re.search(pattern, c, re.I)), None)
        if not match:
            columns.insert(len(core), canonical)
            match = canonical
        core[canonical] = match
    room = next((c for c in columns if re.search(r"^room|hall|venue", c, re.I)), None)
    if not room:
        columns.append("Room")
        room = "Room"
    for r in rows:
        r["hall"] = False
        r["cells"] = {c: r["cells"].get(c, "") for c in columns}
        if department and not r["cells"][core["Department"]]:  # only the department the person typed in the upload form
            r["cells"][core["Department"]] = department
    return {"columns": columns, "core": core, "room": room, "rows": rows, "notes": notes}


def norm(text):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", text.lower()))


def abbreviation(program):
    """'BS Computer Science' -> 'cs', 'MS Physics' -> 'p', 'BSCS' -> 'cs': the way the hall file writes programs (CS-1, SE-3)."""
    first = re.match(rf"\s*{DEGREE}([A-Z]{{1,3}})?(?=[\s.,:\-(]|$)", program)
    if first and first[1]:
        return first[1].lower()
    words = [w for w in (program[first.end():] if first else program).split() if w[0].isalpha() and w.lower() not in ("of", "and")]
    return "".join(w[0] for w in words).lower()


def read_halls(name, content, notes=None):
    """Reads the hall file into entries, one per course row, with every value as written. `classes` holds the (program abbreviation,
    semester) pairs the hall file names for that row (for example CS-1), or is empty when it does not say."""
    sheets, book_notes = read_book(name, content)
    if notes is not None:
        notes += [f"Hall file: {n}" for n in book_notes]
    names = {}  # hall number -> the hall's name as the file writes it, e.g. 'Allama Iqbal Hall (H-1)'
    for grid in sheets.values():
        for row in grid:
            for cell in row:
                if found := re.search(r"\(H-(\d+)\)", cell):
                    names.setdefault(int(found[1]), cell)
    label = lambda n: names.get(int(n), f"Hall {int(n)}")
    entries = []

    def add(subject, hall, code="", classes=(), **extra):
        if norm(subject):
            entries.append({"subject": subject.strip(), "key": norm(subject), "code": re.sub(r"\s", "", code.upper()), "code_raw": code.strip(),
                            "hall": hall, "classes": set(classes), **extra})

    for sheet, grid in sheets.items():
        header = next((i for i, r in enumerate(grid) if "LOCATIONS" in r), None)
        if header is not None:  # the university's common-course layout: slot codes such as D1-H2-S3
            cols = grid[header]
            find = lambda test: next((i for i, c in enumerate(cols) if test(c.lower())), None)
            title, who, no = find(lambda c: c in ("course title", "course name", "subject")), find(lambda c: c.startswith("name of")), find(lambda c: c.startswith("sr"))
            credit, teacher, at = find(lambda c: c in ("cr hr", "cred hr", "credit hours", "credit hour")), find(lambda c: "teacher" in c), cols.index("LOCATIONS")
            if title is None:
                continue
            for number, r in enumerate(grid[header + 1:], header + 2):
                get = lambda i: r[i] if i is not None and i < len(r) else ""
                if not get(title):
                    continue
                halls = re.findall(r"D\d-H(\d+)-S\d", get(at)) or re.findall(r"Hall\s*#?\s*(\d+)", get(at), re.I)
                subject, _, code = get(title).partition(";")
                classes = [(a.lower(), int(n)) for a, n in re.findall(r"([A-Za-z&]+)\s*-\s*(\d+)", get(who))]
                if everyone := re.match(r"All ([^a-z]*?) classes", get(who)):
                    classes = [(a.lower(), None) for a in re.findall(r"[A-Za-z&]+", everyone[1])]
                add(subject, ", ".join(label(h) for h in dict.fromkeys(halls)), code, classes, no=get(no), programs=get(who), credit=get(credit),
                    teacher=get(teacher), location=get(at), sheet=sheet.strip(), row=number)
        else:
            head, rows, _ = flat(grid)
            subject = next((c for c in head if re.search(CORE["Subject"], c, re.I)), None)
            hall = next((c for c in head if re.search(r"hall|room|venue|location", c, re.I)), None)
            if subject and hall:
                for number, cells in rows:
                    if cells[subject] and cells[hall]:
                        add(cells[subject], cells[hall], no="", programs="", credit="", teacher="", location=cells[hall], sheet=sheet.strip(), row=number)
    if not entries:
        raise ValueError("No subjects with halls were found in the hall file. It needs a Subject column and a Hall column.")
    return entries


def apply_halls(result, entries):
    """Combines the hall file into the department table. A hall row that matches a department row (same subject, and the same program and
    semester when the hall file names its classes) is joined into that row: it sets the Room and the hall location, and fills the Teacher
    only where the department file left it blank. Every other hall row is added as its own row, with its values as written."""
    cols, rows = result["columns"], result["rows"]
    core, room = result["core"], result["room"]

    def column(pattern, canonical):
        found = next((c for c in cols if re.search(pattern, c, re.I)), None)
        if not found:
            cols.append(canonical)
            found = canonical
        return found

    program_col, credit_col, code_col = column(r"program", "Program"), column(r"cred", "Credit Hours"), column(r"code", "Course Code")
    no_col, location_col = column(r"^(no|sr)\b", "No"), column("^hall location$", "Hall Location")
    subject_col, semester_col, teacher_col = core["Subject"], core["Semester"], core["Teacher"]
    for r in rows:
        r["cells"] = {c: r["cells"].get(c, "") for c in cols}
    by_key, by_code = defaultdict(list), defaultdict(list)
    for e in entries:
        by_key[e["key"]].append(e)
        if e["code"]:
            by_code[e["code"]].append(e)
    used, joined, teachers = set(), 0, 0
    for r in rows:
        cells = r["cells"]
        found = re.search(r"\d+", cells[semester_col])
        sem, program = int(found[0]) if found else None, cells[program_col]
        code = re.sub(r"\s", "", cells[code_col].upper())
        for e in by_key.get(norm(cells[subject_col]), []) + (by_code.get(code, []) if code else []):
            ab = abbreviation(program) if program else ""
            fits = (not e["classes"] or (ab and ((ab, sem) in e["classes"] or (ab, None) in e["classes"]))
                    or (not ab and sem is not None and any(s == sem for _, s in e["classes"])))
            if fits:
                if e["hall"]:
                    cells[room], r["hall"] = e["hall"], True
                cells[location_col] = e["location"]
                if e["teacher"] and not cells[teacher_col]:
                    cells[teacher_col] = e["teacher"]
                    teachers += 1
                used.add(id(e))
                joined += 1
                break
    added = 0
    for e in entries:
        if id(e) in used:
            continue
        cells = {c: "" for c in cols}
        cells.update({subject_col: e["subject"], code_col: e["code_raw"], no_col: e["no"], program_col: e["programs"], credit_col: e["credit"],
                      teacher_col: e["teacher"], room: e["hall"], location_col: e["location"]})
        rows.append({"sheet": f"Hall file: {e['sheet']}", "row": e["row"], "hall": bool(e["hall"]), "cells": cells})
        added += 1
    notes = [f"Both files combined into one table: {joined} department row(s) were joined with their hall (Room in blue), "
             f"and {added} hall file row(s) that match no department row were added at the end (sheet filter: 'Hall file')."]
    if teachers:
        notes.append(f"{teachers} blank Teacher cell(s) were filled from the hall file. Nothing already written was changed.")
    return notes
