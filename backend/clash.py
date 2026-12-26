import itertools
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import current_user
from database import get_db
from models import ExternalSchedule, Timetable
from settings import WEEK, cfg_from_data, pretty
from timetable import key

router = APIRouter(prefix="/api/clash", dependencies=[Depends(current_user)])


class Check(BaseModel):
    timetable_ids: list[int] = Field(default_factory=list, max_length=10)
    external_schedule_ids: list[int] = Field(default_factory=list, max_length=10)
    all_departments: bool = False  # check the newest timetable of every department together


def overlap(a, b):  # same day and genuinely overlapping; one class ending as another starts is fine
    return a["day"] == b["day"] and a["start"] < b["end"] and b["start"] < a["end"]


def identity(e):
    return tuple(e[k] for k in ("subject", "teacher", "room", "day", "start", "end"))


def brief(e):
    return {k: e[k] for k in ("department", "semester", "subject", "teacher", "room", "version")}


def label(e):
    source = e.get("version_label", f"timetable #{e['version']}")
    return f"{e['subject']} in {e['department']} ({e['semester']}, {source})"


def make(category, a, b, why):
    return {"categories": [category], "severity": "High" if category != "Constraint violation" else "Medium",
            "day": WEEK[a["day"]], "start": max(a["start"], b["start"]), "end": min(a["end"], b["end"]),
            "classes": [brief(a)] if a is b else [brief(a), brief(b)], "versions": sorted({a["version"], b["version"]}),
            "departments": sorted({a["department"], b["department"]}), "explanation": why,
            "identities": [list(identity(a))] + ([] if a is b else [list(identity(b))])}


def select_ids(db, ids, all_departments):
    ids = list(dict.fromkeys(ids))
    if all_departments:  # the chosen timetable plus the newest timetable of every department it does not cover
        covered = set()
        for tid in ids:
            chosen = db.get(Timetable, tid)
            covered |= {d["name"] for d in chosen.data["departments"]} if chosen else set()
        for row in db.scalars(select(Timetable).order_by(Timetable.id.desc())):
            names = {d["name"] for d in row.data["departments"]}
            if names - covered:
                ids.append(row.id)
                covered |= names
        ids = sorted(set(ids))
    if not ids:
        raise HTTPException(422, "There is no timetable to check. Generate one first.")
    return ids


def load(db, ids, external_schedule_ids=()):
    items, sets = [], defaultdict(list)
    for tid in ids:
        row = db.get(Timetable, tid)
        if not row:
            raise HTTPException(404, f"Timetable #{tid} was not found.")
        sets[row.set_id].append(tid)
        cfg = cfg_from_data(row.data)
        for dep in row.data["departments"]:
            items += [{**e, "department": dep["name"], "version": tid, "sections": e.get("sections") or [e["semester"]],
                       "working": cfg.days, "open": cfg.open, "close": cfg.close,
                       "version_label": f"timetable #{tid}"} for e in dep["entries"]]
    external_ids = list(dict.fromkeys(external_schedule_ids))
    schedules = {s.id: s for s in db.scalars(select(ExternalSchedule).where(ExternalSchedule.id.in_(external_ids)))} if external_ids else {}
    missing = set(external_ids) - set(schedules)
    if missing:
        raise HTTPException(404, f"External timetable #{min(missing)} was not found.")
    for schedule in schedules.values():
        for entry in schedule.entries:
            items.append({**entry, "version": -schedule.id, "sections": [entry["semester"]],
                          "working": list(range(len(WEEK))), "open": 0, "close": 24 * 60 * 60,
                          "version_label": f"external timetable {schedule.filename}",
                          "source_schedule": schedule.filename})
    return items, sets


def detect(items):
    """Every clash between the given classes, as (list of clashes, counts per type)."""
    groups = {"Teacher clash": defaultdict(list), "Room clash": defaultdict(list), "Time clash": defaultdict(list)}
    for e in items:
        groups["Teacher clash"][key(e["teacher"])].append(e)
        if e["room"]:
            groups["Room clash"][key(e["room"])].append(e)
        for sec in e["sections"]:
            groups["Time clash"][(e["department"], sec)].append(e)

    merged, counts = {}, defaultdict(int)  # the same two classes clashing on teacher, room and time become one row
    for category, by in groups.items():
        for group in by.values():
            for a, b in itertools.combinations(group, 2):
                if not overlap(a, b) or identity(a) == identity(b):  # one class listed twice is not a clash
                    continue
                shared = a["department"] != b["department"]
                subject = {"Teacher clash": f"Teacher {a['teacher']} has {label(a)} and {label(b)} at the same time" + (", so this teacher is shared between departments" if shared else ""),
                           "Room clash": f"Room {a['room']} is booked for {label(a)} and {label(b)} at the same time",
                           "Time clash": f"{a['semester']} of {a['department']} has {label(a)} and {label(b)} at the same time"}[category]
                pair = tuple(sorted((identity(a), identity(b))))
                row = merged.setdefault(pair, make(category, a, b, ""))
                if row["explanation"].count(subject) == 0:
                    if category not in row["categories"]:
                        row["categories"].append(category)
                    row["explanation"] += subject + f" on {WEEK[a['day']]}. "
                    counts[category] += 1
    found = list(merged.values())
    for e in items:  # university rules
        if e["day"] not in e["working"] or e["start"] < e["open"] or e["end"] > e["close"]:
            found.append(make("Constraint violation", e, e, f"{label(e)} is outside the university timings ({pretty(e['open'])} to {pretty(e['close'])} on {', '.join(WEEK[d] for d in e['working'])})."))
            counts["Constraint violation"] += 1
    seen = set()
    for group in groups["Time clash"].values():
        for a, b in itertools.combinations(group, 2):
            pair = tuple(sorted((identity(a), identity(b))))
            if a["version"] == b["version"] and a["day"] == b["day"] and key(a["subject"]) == key(b["subject"]) and identity(a) != identity(b) and pair not in seen:
                seen.add(pair)
                found.append(make("Constraint violation", a, b, f"{a['subject']} is held twice on {WEEK[a['day']]} for {a['semester']} of {a['department']}; a subject's weekly classes must fall on different days."))
                counts["Constraint violation"] += 1
    for f in found:
        f["explanation"] = f["explanation"].strip()
    found.sort(key=lambda c: (WEEK.index(c["day"]), c["start"]))

    return found, counts


def report(items, found, counts, ids, sets):
    by_department, teachers, rooms = defaultdict(int), defaultdict(lambda: [set(), 0, 0]), defaultdict(set)
    for f in found:
        for d in f["departments"]:
            by_department[d] += 1  # a clash between two departments is reported for both
    for e in items:
        teachers[key(e["teacher"])][0].add(e["department"])
        teachers[key(e["teacher"])][1] = e["teacher"]
        if e["room"]:
            rooms[e["room"]].add(e["department"])
    clashing = defaultdict(int)
    for f in found:
        if "Teacher clash" in f["categories"]:
            clashing[key(f["classes"][0]["teacher"])] += 1
    shared_teachers = [{"teacher": v[1], "departments": sorted(v[0]), "clashes": clashing[k]} for k, v in teachers.items() if len(v[0]) > 1]
    notes = [f"Timetables {', '.join('#' + str(t) for t in v)} come from the same allocation. They are alternatives, so differences between them are reported as clashes."
             for v in sets.values() if len(v) > 1]
    return {"checked": ids, "departments": sorted({e["department"] for e in items}), "counts": counts, "clashes": found, "notes": notes,
            "external_schedules": sorted({e["source_schedule"] for e in items if e.get("source_schedule")}),
            "by_department": by_department, "shared_teachers": sorted(shared_teachers, key=lambda t: t["teacher"]),
            "shared_rooms": [{"room": r, "departments": sorted(d)} for r, d in sorted(rooms.items()) if len(d) > 1]}


@router.post("/check")
def check(body: Check, db: Session = Depends(get_db)):
    """Read-only: reads the chosen timetables and reports every conflict. Nothing is changed."""
    ids = select_ids(db, body.timetable_ids, body.all_departments)
    items, sets = load(db, ids, body.external_schedule_ids)
    found, counts = detect(items)
    return report(items, found, counts, ids, sets)


class Cross(BaseModel):
    timetable_ids: list[int] = Field(default_factory=list, max_length=10)
    external_schedule_ids: list[int] = Field(default_factory=list, max_length=10)


@router.post("/cross")
def cross(body: Cross, db: Session = Depends(get_db)):
    """Read-only: the clashes between the chosen timetables (for example two departments)."""
    ids = sorted(set(body.timetable_ids))
    external_ids = sorted(set(body.external_schedule_ids))
    if not ids or (len(ids) < 2 and not external_ids):
        raise HTTPException(422, "Choose at least one department timetable and either another timetable or an external schedule.")
    items, sets = load(db, ids, external_ids)
    found = [f for f in detect(items)[0] if len({c["version"] for c in f["classes"]}) > 1]
    counts = defaultdict(int)
    for f in found:
        for c in f["categories"]:
            counts[c] += 1
    return report(items, found, counts, ids, sets)
