import re
from datetime import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

import models as m
import scheduler
import settings
from auth import current_user
from database import get_db
from parser import MEETING, key

router = APIRouter(prefix="/api/timetable", dependencies=[Depends(current_user)])
CREDIT = re.compile(r"(\d+)\s*\(\s*(\d+)\s*[-+]\s*(\d+)\s*\)")
PROGRAMS = {"CS": "BS Computer Science", "SE": "BS Software Engineering", "IT": "BS Information Technology"}


class Request(BaseModel):
    term: str = "Fall 2026"


def get(db, model, find, **extra):
    row = db.scalar(select(model).filter_by(**find))
    if not row:
        row = model(**find, **extra)
        db.add(row)
        db.flush()
    return row


def build_units(db, snap, term_name, cfg):
    dept = get(db, m.Department, {"code": "CS"}, name="Computer Science")
    term = get(db, m.Term, {"name": term_name})
    settings.sync_rooms(db, cfg)
    rooms = {r.name: r for r in db.scalars(select(m.Room))}
    groups, skipped = {}, 0
    for i, r in enumerate(snap.data):
        credit = CREDIT.search(r["credit"])
        if not credit:
            skipped += 1  # non-credit courses are not timetabled
            continue
        theory, lab = int(credit[2]), int(credit[3])
        prog = get(db, m.Program, {"code": r["program"]}, department_id=dept.id, name=PROGRAMS.get(r["program"], r["program"]))
        sec = get(db, m.Section, {"program_id": prog.id, "term_id": term.id, "semester": int(r["semester"]), "name": r["shift"] or "Main"})
        teacher = get(db, m.Teacher, {"code": re.sub(r"\W", "", r["teacher"].lower())}, department_id=dept.id, name=r["teacher"])
        course = get(db, m.Course, {"code": r["code"] or "T-" + key(r["title"])[:20]}, department_id=dept.id,
                     title=r["title"], theory_hours=theory, lab_hours=lab)
        fixed = MEETING.findall(r["fixed_times"])
        for h in {x[3] for x in fixed}:
            rooms.setdefault(f"Hall {h}", get(db, m.Room, {"name": f"Hall {h}"}, kind="classroom", capacity=150))
        group = (key(r["title"]), teacher.id, r["fixed_times"]) if fixed else i
        if group not in groups:
            chosen = rooms.get(r["room"])
            classrooms = [chosen.id] if chosen else [x.id for x in rooms.values() if x.kind == "classroom" and not x.name.startswith("Hall")]
            labs = [chosen.id] if chosen else [x.id for x in rooms.values() if x.kind == "lab"]
            if fixed:
                meetings = [{"kind": "fixed", "fixed": (scheduler.DAYS.index(d), a, b, rooms[f"Hall {h}"].id)} for d, a, b, h in fixed]
            else:
                kind = "long" if theory >= 3 else "short"
                meetings = [{"kind": kind, "fixed": None}] * cfg["theory_meetings"].get(str(min(theory, 4)), 0)
                meetings += [{"kind": "lab", "fixed": None}] * (1 if lab else 0)
            groups[group] = dict(id=len(groups), sections=[], teacher=teacher.id, course=course.id, meetings=meetings,
                                 rooms=(classrooms, labs), label=f"{r['title']} ({r['program']}-{r['semester']})")
        groups[group]["sections"].append(sec.id)
    return list(groups.values()), {x.id: x.capacity for x in rooms.values()}, skipped


def save(db, snap, placed, working):
    value, details = scheduler.score(placed, working)
    version = m.TimetableVersion(snapshot_id=snap.id, origin="generated", score=value, score_details=details)
    db.add(version)
    db.flush()
    for p in placed:
        u = p["unit"]
        db.add_all(m.Entry(version_id=version.id, section_id=s, course_id=u["course"], teacher_id=u["teacher"],
                           room_id=p["room"], day=p["day"], start=time.fromisoformat(p["start"]),
                           end=time.fromisoformat(p["end"]), fixed=p["fixed"]) for s in u["sections"])
    return version


def blocked(db):
    teachers, rooms = set(), set()
    for x in db.scalars(select(m.Unavailability)):
        for s in scheduler.overlapped(grid, x.day, x.start.strftime("%H:%M"), x.end.strftime("%H:%M")) :
            (teachers if x.teacher_id else rooms).add(((x.teacher_id or x.room_id), x.day, s))
    return teachers, rooms


@router.post("/generate")
def generate(body: Request, db: Session = Depends(get_db)):
    snap = db.scalar(select(m.Snapshot).order_by(m.Snapshot.id.desc()))
    if not snap:
        raise HTTPException(409, "Confirm an allocation first.")
    cfg = settings.load(db)
    grid = settings.grid(cfg)
    units, rooms, skipped = build_units(db, snap, body.term, cfg)
    sizes = {s.id: s.size for s in db.scalars(select(m.Section))}
    block_t, block_r = blocked(db)
    seen, versions, reason = set(), [], ""
    for seed in range(6):
        placed, reason = scheduler.solve(units, rooms, sizes, block_t, block_r, seed, seed > 0, 8, grid, cfg["lab_periods"])
        if not placed:
            break
        sig = frozenset((p["unit"]["id"], p["day"], p["start"], p["room"]) for p in placed)
        if sig not in seen:
            seen.add(sig)
            versions.append(save(db, snap, placed, cfg["working_days"]))
        if len(versions) == 3:
            break
    if not versions:
        db.rollback()
        raise HTTPException(409, reason)
    db.commit()
    return {"created": [v.id for v in versions], "skipped_non_credit_rows": skipped}


def brief(v):
    return {"id": v.id, "origin": v.origin, "saved": v.saved, "parent_id": v.parent_id, "score": v.score,
            "score_details": v.score_details, "created_at": v.created_at}


@router.get("/versions")
def versions(db: Session = Depends(get_db)):
    return [brief(v) for v in db.scalars(select(m.TimetableVersion).order_by(m.TimetableVersion.id.desc()))]


@router.get("/versions/{version_id}")
def version(version_id: int, db: Session = Depends(get_db)):
    v = db.get(m.TimetableVersion, version_id)
    if not v:
        raise HTTPException(404, "Timetable not found.")
    prog = {p.id: p.code for p in db.scalars(select(m.Program))}
    sections = {s.id: f"{prog[s.program_id]}-{s.semester} {s.name}" for s in db.scalars(select(m.Section))}
    names = {t: {r.id: getattr(r, f) for r in db.scalars(select(model))}
             for t, model, f in (("teacher", m.Teacher, "name"), ("course", m.Course, "title"), ("room", m.Room, "name"))}
    rows = db.scalars(select(m.Entry).where(m.Entry.version_id == v.id).order_by(m.Entry.day, m.Entry.start))
    return {**brief(v), "entries": [dict(id=e.id, day=e.day, start=e.start.strftime("%H:%M"), end=e.end.strftime("%H:%M"),
            section=sections[e.section_id], course=names["course"][e.course_id], teacher=names["teacher"][e.teacher_id],
            room=names["room"][e.room_id], fixed=e.fixed) for e in rows]}


@router.post("/versions/{version_id}/select")
def select_version(version_id: int, db: Session = Depends(get_db)):
    v = db.get(m.TimetableVersion, version_id)
    if not v or v.origin != "generated":
        raise HTTPException(404, "Choose one of the generated alternatives.")
    copy = m.TimetableVersion(snapshot_id=v.snapshot_id, parent_id=v.id, origin="selected", saved=True,
                              score=v.score, score_details=v.score_details)
    db.add(copy)
    db.flush()
    for e in db.scalars(select(m.Entry).where(m.Entry.version_id == v.id)):
        db.add(m.Entry(**{**{c.name: getattr(e, c.name) for c in e.__table__.columns if c.name != "id"}, "version_id": copy.id}))
    db.commit()
    return {"id": copy.id}


def meeting_group(db, entry):
    """All rows of one class meeting (combined sections move together)."""
    return list(db.scalars(select(m.Entry).where(
        m.Entry.version_id == entry.version_id, m.Entry.course_id == entry.course_id,
        m.Entry.teacher_id == entry.teacher_id, m.Entry.day == entry.day,
        m.Entry.start == entry.start, m.Entry.room_id == entry.room_id)))


def free_options(db, entry):
    group = meeting_group(db, entry)
    if entry.fixed:
        raise HTTPException(409, "This class has a fixed time from the hall file and cannot be moved.")
    ids = {g.id for g in group}
    sections = {g.section_id for g in group}
    block_t, block_r = blocked(db)
    others = [e for e in db.scalars(select(m.Entry).where(m.Entry.version_id == entry.version_id)) if e.id not in ids]
    busy_t, busy_s, busy_r, course_days = set(block_t), set(), set(block_r), set()
    for e in others:
        slots = scheduler.overlapped(e.day, e.start.strftime("%H:%M"), e.end.strftime("%H:%M"))
        for c in slots:
            if e.teacher_id == entry.teacher_id:
                busy_t.add((entry.teacher_id, e.day, c))
            if e.section_id in sections:
                busy_s.add((e.section_id, e.day, c))
            busy_r.add((e.room_id, e.day, c))
        if e.course_id == entry.course_id and e.section_id in sections:
            course_days.add(e.day)
    a, b = entry.start.strftime("%H:%M"), entry.end.strftime("%H:%M")
    span = scheduler.overlapped(entry.day, a, b)
    kind = "lab" if len(span) > 1 else scheduler.GRID[entry.day][span[0]][2]
    room = db.get(m.Room, entry.room_id)
    wanted = "lab" if kind == "lab" else "classroom"
    rooms = [r for r in db.scalars(select(m.Room)) if r.kind == wanted and (r.id == room.id or not r.name.startswith("Hall"))]
    size = sum(db.get(m.Section, x).size for x in sections)
    found = []
    for d, s, start, end, _ in scheduler.options(kind):
        cells = [s, s + 1] if kind == "lab" else [s]
        if d in course_days or any((entry.teacher_id, d, c) in busy_t or any((x, d, c) in busy_s for x in sections) for c in cells):
            continue
        for r in rooms:
            if r.capacity >= size and not any((r.id, d, c) in busy_r for c in cells) and (d, start, r.id) != (entry.day, a, entry.room_id):
                found.append(dict(day=d, start=start, end=end, room_id=r.id, room=r.name))
    return group, found


@router.get("/versions/{version_id}/entries/{entry_id}/options")
def move_options(version_id: int, entry_id: int, db: Session = Depends(get_db)):
    entry = db.get(m.Entry, entry_id)
    if not entry or entry.version_id != version_id:
        raise HTTPException(404, "Class not found.")
    return free_options(db, entry)[1]


class Move(BaseModel):
    entry_id: int
    day: int
    start: str
    end: str
    room_id: int


@router.post("/versions/{version_id}/move")
def move(version_id: int, body: Move, db: Session = Depends(get_db)):
    v = db.get(m.TimetableVersion, version_id)
    entry = db.get(m.Entry, body.entry_id)
    if not v or not entry or entry.version_id != v.id:
        raise HTTPException(404, "Class not found.")
    group, free = free_options(db, entry)
    if not any((o["day"], o["start"], o["end"], o["room_id"]) == (body.day, body.start, body.end, body.room_id) for o in free):
        raise HTTPException(409, "That time or room is no longer free. Choose another option.")
    copy = m.TimetableVersion(snapshot_id=v.snapshot_id, parent_id=v.id, origin="manual", saved=True)
    db.add(copy)
    db.flush()
    moved = {g.id for g in group}
    for e in db.scalars(select(m.Entry).where(m.Entry.version_id == v.id)):
        values = {c.name: getattr(e, c.name) for c in e.__table__.columns if c.name != "id"}
        if e.id in moved:
            values.update(day=body.day, start=time.fromisoformat(body.start), end=time.fromisoformat(body.end), room_id=body.room_id)
        db.add(m.Entry(**{**values, "version_id": copy.id}))
    value, details = scheduler.score(placements(db, copy))
    copy.score, copy.score_details = value, details
    db.commit()
    return {"id": copy.id}


def placements(db, version):
    """Rebuild score input from stored entries."""
    groups = {}
    for e in db.scalars(select(m.Entry).where(m.Entry.version_id == version.id)):
        a, b = e.start.strftime("%H:%M"), e.end.strftime("%H:%M")
        g = groups.setdefault((e.course_id, e.teacher_id, e.day, a, e.room_id),
                              dict(unit={"sections": []}, day=e.day, start=a, end=b, room=e.room_id,
                                   slots=scheduler.overlapped(e.day, a, b), fixed=e.fixed, shortened=False))
        g["unit"]["sections"].append(e.section_id)
    return list(groups.values())
