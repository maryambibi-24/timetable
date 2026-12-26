import re
from datetime import datetime
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import select
from sqlalchemy.orm import Session
from xlrd.biffh import XLRDError

from auth import current_user
from database import get_db
from models import ExternalSchedule
from reader import read_book
from settings import WEEK

router = APIRouter(prefix="/api/external-schedules", dependencies=[Depends(current_user)])
MAX_BYTES = 10 * 1024 * 1024
DAY = 24 * 60 * 60
ALIASES = {
    "teacher": {"teacher", "teacher name", "instructor", "faculty"},
    "day": {"day", "weekday"},
    "start": {"start", "start time", "from"},
    "end": {"end", "end time", "to"},
    "subject": {"subject", "course", "course name", "course title"},
    "room": {"room", "location", "venue"},
    "department": {"department", "dept"},
    "semester": {"semester", "sem"},
}
DAYS = {name.lower(): i for i, name in enumerate(WEEK)}
DAYS.update({name[:3].lower(): i for i, name in enumerate(WEEK)})


def parse_clock(value):
    text = str(value).strip()
    if re.fullmatch(r"\d*\.?\d+", text):
        fraction = float(text)
        if 0 <= fraction < 1:
            return round(fraction * DAY)
    for pattern in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p"):
        try:
            parsed = datetime.strptime(text.upper(), pattern)
            return parsed.hour * 3600 + parsed.minute * 60 + parsed.second
        except ValueError:
            pass
    raise ValueError(f"Invalid time '{text}'. Use a time such as 09:00 or 2:30 PM.")


def parse_schedule(filename, content):
    if not filename.lower().endswith((".xlsx", ".xls", ".csv")):
        raise ValueError("Upload an Excel (.xlsx, .xls) or CSV (.csv) timetable.")
    try:
        sheets, _ = read_book(filename, content)
    except (BadZipFile, InvalidFileException, XLRDError) as error:
        raise ValueError("The external timetable file could not be read. Check that it is a valid Excel or CSV file.") from error
    entries = []
    headers_found = False

    for sheet_name, grid in sheets.items():
        header_row = None
        columns = {}
        for row_index, row in enumerate(grid):
            found = {}
            for column_index, value in enumerate(row):
                header = " ".join(value.lower().split())
                for field, aliases in ALIASES.items():
                    if header in aliases and field not in found:
                        found[field] = column_index
            if {"teacher", "day", "start", "end", "subject"} <= found.keys():
                header_row, columns = row_index, found
                headers_found = True
                break
        if header_row is None:
            continue

        for row_index, row in enumerate(grid[header_row + 1:], header_row + 2):
            values = {field: row[index] if index < len(row) else "" for field, index in columns.items()}
            if not any(values.values()):
                continue
            teacher, subject = values["teacher"].strip(), values["subject"].strip()
            day_name = values["day"].strip().lower()
            if not teacher or not subject:
                raise ValueError(f"Sheet '{sheet_name}', row {row_index}: Teacher and Subject are required.")
            if day_name not in DAYS:
                raise ValueError(f"Sheet '{sheet_name}', row {row_index}: Day must be a weekday name, such as Monday.")
            try:
                start, end = parse_clock(values["start"]), parse_clock(values["end"])
            except ValueError as error:
                raise ValueError(f"Sheet '{sheet_name}', row {row_index}: {error}") from error
            if end <= start:
                raise ValueError(f"Sheet '{sheet_name}', row {row_index}: End must be later than Start.")
            department = values.get("department", "").strip() or f"{filename} / {sheet_name}"
            semester = values.get("semester", "").strip() or "External"
            entries.append({
                "day": DAYS[day_name],
                "start": start,
                "end": end,
                "department": department,
                "semester": semester,
                "subject": subject,
                "teacher": teacher,
                "room": values.get("room", "").strip(),
            })
            if len(entries) > 5000:
                raise ValueError("The external timetable has more than 5,000 class rows.")

    if not headers_found:
        raise ValueError("No class table found. Include Teacher, Day, Start, End and Subject columns.")
    if not entries:
        raise ValueError("No scheduled class rows were found below the required headers.")
    return entries


def public_schedule(schedule):
    return {"id": schedule.id, "filename": schedule.filename, "rows": len(schedule.entries), "created_at": schedule.created_at}


@router.get("")
def list_schedules(db: Session = Depends(get_db)):
    schedules = db.scalars(select(ExternalSchedule).order_by(ExternalSchedule.id.desc()))
    return [public_schedule(schedule) for schedule in schedules]


@router.post("")
def upload_schedule(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "The external timetable is larger than 10 MB.")
    filename = file.filename or ""
    try:
        entries = parse_schedule(filename, content)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    schedule = ExternalSchedule(filename=filename, entries=entries)
    db.add(schedule)
    db.commit()
    return public_schedule(schedule)


@router.delete("/{schedule_id}")
def delete_schedule(schedule_id: int, db: Session = Depends(get_db)):
    schedule = db.get(ExternalSchedule, schedule_id)
    if not schedule:
        raise HTTPException(404, "External timetable not found.")
    db.delete(schedule)
    db.commit()
    return {"ok": True}
