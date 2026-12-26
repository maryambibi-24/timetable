import copy
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import current_user
from clash import detect, identity, load, overlap
from database import get_db
from models import AvailableRoom, ExternalSchedule, Timetable
from settings import WEEK, cfg_from_data
from timetable import GRID, key, payload

router = APIRouter(prefix="/api/resolution", dependencies=[Depends(current_user)])
pinned_of = lambda e: e.get("pinned", e["room"].startswith("Hall"))  # older timetables did not record it


def classes_of(items, tid):
    """The classes of one timetable. A shared class listed under several departments counts once."""
    out = {}
    for e in items:
        if e["version"] == tid:
            c = out.setdefault(identity(e), {"entries": [], "sections": set()})
            c["entries"].append(e)
            c["sections"] |= {(e["department"], s) for s in e["sections"]}
    return out


def off_days_of(data):
    return {(o["department"], o["semester"]): {WEEK.index(d) for d in o["off_days"]} for o in data.get("off_summary", [])}


def valid(ident, cls, day, start, room, items, tid, off, cfg):
    """A move is allowed only if it creates no clash, keeps the university hours and respects the semester's off-days."""
    subject, teacher, _, _, s0, e0 = ident
    end = start + (e0 - s0)
    if not (day in cfg.days and start >= cfg.open and end <= cfg.close):
        return False
    for dep, label in cls["sections"]:
        found = re.search(r"Sem (\S+)", label)
        if found and day in off.get((dep, found[1]), ()):
            return False
    probe = {"day": day, "start": start, "end": end}
    for e in items:
        if e["version"] == tid and identity(e) == ident:
            continue
        shares_section = any((e["department"], s) in cls["sections"] for s in e["sections"])
        if overlap(probe, e) and (key(e["teacher"]) == key(teacher) or (room and e["room"] and key(room) == key(e["room"])) or shares_section):
            return False
        if e["version"] == tid and e["day"] == day and shares_section and key(e["subject"]) == key(subject):
            return False  # a subject's weekly classes stay on different days
    return True


def options(ident, cls, items, tid, off, rooms, cfg):
    subject, teacher, room, d0, s0, e0 = ident
    pinned = any(pinned_of(e) for e in cls["entries"])
    found = []
    for day in cfg.days:
        for start in range(cfg.open, cfg.close - (e0 - s0) + 1, GRID):
            for r in ([room] if pinned or not rooms else [room] + [x for x in rooms if x != room]):
                if (day, start, r) != (d0, s0, room) and valid(ident, cls, day, start, r, items, tid, off, cfg):
                    found.append((day != d0, abs(start - s0), r != room, day, start, r))
    found.sort()
    return [{"day": f[3], "start": f[4], "end": f[4] + (e0 - s0), "room": f[5], "same_room": not f[2]} for f in found[:5]]


def context(db, tid, with_ids=(), external_schedule_ids=None):
    row = db.get(Timetable, tid)
    if not row:
        raise HTTPException(404, "Timetable not found.")
    if external_schedule_ids is None:
        external_schedule_ids = list(db.scalars(select(ExternalSchedule.id).order_by(ExternalSchedule.id)))
    items, _ = load(db, sorted({tid, *with_ids}), external_schedule_ids)
    return row, items, external_schedule_ids


def room_choices(db, items, tid):
    saved = list(db.scalars(select(AvailableRoom.name)))
    return sorted({*saved, *(e["room"] for e in items if e["version"] == tid and e["room"] and not pinned_of(e))})


def involving(found, tid):
    return [f for f in found if any(c["version"] == tid for c in f["classes"])]


class Suggest(BaseModel):
    timetable_id: int
    with_ids: list[int] = []
    external_schedule_ids: list[int] | None = None


@router.post("/suggestions")
def suggestions(body: Suggest, db: Session = Depends(get_db)):
    row, items, external_ids = context(db, body.timetable_id, body.with_ids, body.external_schedule_ids)
    found, _ = detect(items)
    classes, off, cfg = classes_of(items, row.id), off_days_of(row.data), cfg_from_data(row.data)
    rooms = room_choices(db, items, row.id)
    out = []
    for f in involving(found, row.id):
        fixes, seen = [], set()
        for c, ident in zip(f["classes"], map(tuple, f["identities"])):
            if c["version"] != row.id or ident in seen:
                continue
            seen.add(ident)
            fixes.append({"class": {"subject": ident[0], "teacher": ident[1], "room": ident[2], "day": ident[3], "start": ident[4], "end": ident[5],
                                    "semester": c["semester"], "department": c["department"]},
                          "options": options(ident, classes[ident], items, row.id, off, rooms, cfg)})
        out.append({"classes": f["classes"], "categories": f["categories"], "day": f["day"], "start": f["start"], "end": f["end"], "explanation": f["explanation"],
                    "departments": f["departments"], "fixes": fixes})
    return {"timetable_id": row.id, "clashes": out}


class Apply(BaseModel):
    timetable_id: int
    with_ids: list[int] = []
    external_schedule_ids: list[int] | None = None
    subject: str
    teacher: str
    room: str
    day: int
    start: int
    end: int
    new_day: int
    new_start: int
    new_room: str


@router.post("/apply")
def apply(body: Apply, db: Session = Depends(get_db)):
    row, items, external_ids = context(db, body.timetable_id, body.with_ids, body.external_schedule_ids)
    ident = (body.subject, body.teacher, body.room, body.day, body.start, body.end)
    cls = classes_of(items, row.id).get(ident)
    if not cls:
        raise HTTPException(404, "That class is no longer in this timetable. Find the fixes again.")
    if any(pinned_of(e) for e in cls["entries"]) and body.new_room != body.room:
        raise HTTPException(409, "A class assigned to a hall through the hall file keeps its hall.")
    if not valid(ident, cls, body.new_day, body.new_start, body.new_room, items, row.id, off_days_of(row.data), cfg_from_data(row.data)):
        raise HTTPException(409, "This move would create a new problem, so it was not applied. Find the fixes again.")
    before = len(involving(detect(items)[0], row.id))
    data = copy.deepcopy(row.data)
    data.pop("placements", None)  # the exact positions changed, so this version is not re-adjusted for off-days
    data.pop("changes", None)
    for dep in data["departments"]:
        for e in dep["entries"]:
            if identity(e) == ident:
                e.update(day=body.new_day, start=body.new_start, end=body.new_start + (body.end - body.start), room=body.new_room)
        dep["entries"].sort(key=lambda x: (x["day"], x["start"]))
    new = Timetable(set_id=row.set_id, data={**data, "origin": "Clash resolved", "parent_id": row.id})
    db.add(new)
    db.flush()
    moved = (body.subject, body.teacher, body.new_room, body.new_day, body.new_start, body.new_start + (body.end - body.start))
    after_items, _ = load(db, sorted({new.id, *body.with_ids}), external_ids)  # check the corrected timetable again
    after = involving(detect(after_items)[0], new.id)
    still = [f for f in after if any(tuple(i) == moved for i in f["identities"])]
    new.data = {**new.data, "resolution": {"subject": body.subject, "from_day": body.day, "from_start": body.start, "from_room": body.room,
                                          "to_day": body.new_day, "to_start": body.new_start, "to_room": body.new_room}}
    db.commit()
    return {"id": new.id, "resolved": not still, "before": before, "after": len(after)}


class FixAll(BaseModel):
    timetable_id: int
    with_ids: list[int] = []  # other timetables to keep clear of (cross-department fixing)
    external_schedule_ids: list[int] | None = None


@router.post("/fix_all")
def fix_all(body: FixAll, db: Session = Depends(get_db)):
    """Moves classes one at a time to their best clash-free place until no clash can be fixed, then saves a corrected version."""
    row, items, _ = context(db, body.timetable_id, body.with_ids, body.external_schedule_ids)
    off, rooms, data, cfg = off_days_of(row.data), room_choices(db, items, row.id), copy.deepcopy(row.data), cfg_from_data(row.data)
    data.pop("placements", None)
    data.pop("changes", None)
    before, moves, skipped = len(involving(detect(items)[0], row.id)), [], set()
    for _ in range(500):
        classes, step = classes_of(items, row.id), None
        for f in involving(detect(items)[0], row.id):
            for c, ident in zip(f["classes"], map(tuple, f["identities"])):
                if c["version"] != row.id or ident in skipped:
                    continue
                found = options(ident, classes[ident], items, row.id, off, rooms, cfg)
                if found:
                    step = (ident, found[0])
                    break
                skipped.add(ident)
            if step:
                break
        if not step:
            break
        ident, o = step
        for e in items + [e for dep in data["departments"] for e in dep["entries"]]:
            if identity(e) == ident and e.get("version", row.id) == row.id:
                e.update(day=o["day"], start=o["start"], end=o["end"], room=o["room"])
        moves.append({"subject": ident[0], "teacher": ident[1], "from_day": ident[3], "from_start": ident[4], "from_room": ident[2],
                      "to_day": o["day"], "to_start": o["start"], "to_room": o["room"]})
    after = len(involving(detect(items)[0], row.id))
    if not moves:
        return {"id": None, "before": before, "after": after, "moves": []}
    for dep in data["departments"]:
        dep["entries"].sort(key=lambda x: (x["day"], x["start"]))
    new = Timetable(set_id=row.set_id, data={**data, "origin": "Clash resolved", "parent_id": row.id, "resolution": {"moves": moves}})
    db.add(new)
    db.commit()
    return {"id": new.id, "before": before, "after": after, "moves": moves}
