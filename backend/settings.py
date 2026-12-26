import re
from dataclasses import dataclass, field

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import current_user
from database import get_db
from models import AcademicSettings

router = APIRouter(prefix="/api/settings", dependencies=[Depends(current_user)])
WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
clock = lambda sec: f"{sec // 3600:02d}:{sec // 60 % 60:02d}"  # 24-hour, used for the time pickers


def pretty(sec):
    """12-hour clock for people: 1:00 PM, 8:45:30 AM (seconds only when they are not zero)."""
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h % 12 or 12}:{m:02d}" + (f":{s:02d}" if s else "") + (" AM" if h < 12 else " PM")


@dataclass
class Cfg:
    open: int = 8 * 3600
    close: int = 17 * 3600
    days: list = field(default_factory=lambda: [0, 1, 2, 3, 4])
    term: str = ""


def cfg_to_dict(c):
    return {"open": c.open, "close": c.close, "days": c.days, "term": c.term}


def cfg_from_data(data):
    """The settings a timetable was generated with. Older timetables fall back to 08:00-17:00, Monday to Friday."""
    return Cfg(**{**cfg_to_dict(Cfg()), **(data.get("settings") or {})})


def load_cfg(db):
    row = db.scalar(select(AcademicSettings))
    return row and Cfg(row.open_seconds, row.close_seconds, row.days, row.term)


class SettingsIn(BaseModel):
    term: str
    open: str
    close: str
    days: list[int]


def seconds(text, name):
    found = re.fullmatch(r"(\d\d):(\d\d)", text.strip())
    if not found or int(found[1]) > 23 or int(found[2]) > 59:
        raise HTTPException(422, f"Enter the {name} time as hours and minutes.")
    return int(found[1]) * 3600 + int(found[2]) * 60


@router.get("")
def read(db: Session = Depends(get_db)):
    c = load_cfg(db)
    return {"settings": c and {"term": c.term, "open": clock(c.open), "close": clock(c.close), "days": c.days}}


@router.put("")
def write(body: SettingsIn, db: Session = Depends(get_db)):
    term, start, end = " ".join(body.term.split()), seconds(body.open, "opening"), seconds(body.close, "closing")
    if not term or len(term) > 60:
        raise HTTPException(422, "Enter the academic term, for example Fall 2026.")
    if end - start < 3600:
        raise HTTPException(422, "The university must be open for at least one hour a day.")
    days = sorted(set(body.days))
    if not days or any(d not in range(len(WEEK)) for d in days):
        raise HTTPException(422, "Choose at least one working day.")
    row = db.scalar(select(AcademicSettings))
    if not row:
        row = AcademicSettings(term=term, open_seconds=start, close_seconds=end, days=days)
        db.add(row)
    row.term, row.open_seconds, row.close_seconds, row.days = term, start, end, days
    db.commit()
    return {"settings": {"term": term, "open": clock(start), "close": clock(end), "days": days}}
