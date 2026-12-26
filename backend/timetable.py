import random
import re
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from ortools.sat.python import cp_model
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import current_user
from database import get_db
from models import AllocationRow, AllocationSet, ExternalSchedule, Timetable
from settings import WEEK, cfg_from_data, cfg_to_dict, load_cfg

router = APIRouter(prefix="/api/timetable", dependencies=[Depends(current_user)])
GRID, DAY = 900, 86400  # classes start on a 15-minute grid inside the university timings
key = lambda text: " ".join(text.lower().split())


def build_units(saved, rows, cfg):
    core, room_col = saved.core, saved.room
    extra = [c for c in saved.columns if re.search(r"program|shift|section|batch", c, re.I) and c not in core.values()]
    credit_col = next((c for c in saved.columns if re.search(r"cred", c, re.I)), None)
    units, shared = [], {}
    for r in rows:
        c = {k: v.strip() for k, v in r.cells.items()}
        dep, sem, subject, teacher, room = c[core["Department"]], c[core["Semester"]], c[core["Subject"]], c[core["Teacher"]], c[room_col]
        dur = r.hours * 3600 + r.minutes * 60 + r.seconds
        if dur > cfg.close - cfg.open:
            raise HTTPException(409, f"Row {r.position + 1}: the class is longer than the university day.")
        found = re.search(r"\d+", c.get(credit_col, "")) if credit_col else None
        meetings = max(1, min(len(cfg.days), round(int(found[0]) * 3600 / dur))) if found else 1
        tags = [c[x] for x in extra if c[x]]
        label = f"Sem {sem}" + (f" ({', '.join(tags)})" if tags else "")
        section = (dep, sem, *[c[x] for x in extra])
        # a hall subject taught by one teacher in one hall is a single shared class for all its sections
        group = (key(subject), key(teacher), key(room), dur) if r.hall and room else r.id
        if group not in shared:
            shared[group] = dict(pinned=bool(r.hall and room), sections=set(), labels=defaultdict(set), teacher=teacher, room=room, subject=subject, dur=dur, meetings=meetings)
            units.append(shared[group])
        shared[group]["sections"].add(section)
        shared[group]["labels"][dep].add(label)
    return units


def groups_of(u):
    return {(s[0], s[1]) for s in u["sections"]}  # (department, semester)


def overload(units, cfg):
    """Finds a teacher, room or semester that needs more hours than the week has, to explain a failure."""
    capacity, load = len(cfg.days) * (cfg.close - cfg.open), defaultdict(int)
    for u in units:
        total = u["dur"] * u["meetings"]
        load[("Teacher", u["teacher"])] += total
        if u["room"]:
            load[("Room", u["room"])] += total
        for s in u["sections"]:
            load[("Semester " + s[1] + " of " + s[0], "")] += total
    for (kind, name), total in load.items():
        if total > capacity:
            return f" {kind} {name} needs {total / 3600:.1f} hours a week but only {capacity / 3600:.0f} are available."
    return ""


def off_reason(units, off, cfg):
    """Explains why a semester cannot fit into the days left after its off-days."""
    for u in units:
        for g in groups_of(u) & off.keys():
            left = len(cfg.days) - off[g]
            if u["meetings"] > left:
                return f" {u['subject']} (semester {g[1]}) meets {u['meetings']} times a week on different days, but only {left} day(s) remain after {off[g]} off-day(s)."
    for g, n in off.items():
        hours = max((sum(u["dur"] * u["meetings"] for u in units if s in u["sections"]) for s in {s for u in units for s in u["sections"] if (s[0], s[1]) == g}), default=0)
        if hours > (len(cfg.days) - n) * (cfg.close - cfg.open):
            return f" Semester {g[1]} has {hours / 3600:.1f} hours of classes, more than {len(cfg.days) - n} day(s) can hold."
    return ""


def solve(units, cfg, off=None, previous=None, fixed=(), avoid_plans=(), seed=0, allow_partial=False):
    """Returns, for every unit, its weekly classes as [(day, start second)]. `off` = {(department, semester): off-day count};
    `previous` = an earlier plan whose classes are kept in place whenever possible."""
    off = off or {}
    model = cp_model.CpModel()
    busy, slots, ks, moved, used = defaultdict(list), [], [], [], {}
    fixed_busy, plan_variables = defaultdict(list), []
    for entry in fixed:
        if entry["day"] not in cfg.days:
            continue
        day_position = cfg.days.index(entry["day"])
        start, end = day_position * DAY + entry["start"], day_position * DAY + entry["end"]
        resources = [("T", key(entry["teacher"]))]
        if entry["room"]:
            resources.append(("R", key(entry["room"])))
        for resource in resources:
            fixed_busy[resource].append((start, end))
    for resource, periods in fixed_busy.items():
        merged = []
        for start, end in sorted(periods):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        busy[resource].extend(model.NewFixedSizeIntervalVar(start, end - start, "") for start, end in merged)
    for ui, u in enumerate(units):
        kmax = (cfg.close - cfg.open - u["dur"]) // GRID
        days, mine = [], []
        for i in range(u["meetings"]):
            day, k, start = model.NewIntVar(0, len(cfg.days) - 1, ""), model.NewIntVar(0, kmax, ""), model.NewIntVar(0, len(cfg.days) * DAY, "")
            model.Add(start == day * DAY + cfg.open + GRID * k)  # `day` is the position among the working days
            interval = model.NewFixedSizeIntervalVar(start, u["dur"], "")
            for resource in [("T", key(u["teacher"]))] + ([("R", key(u["room"]))] if u["room"] else []) + [("S", s) for s in u["sections"]]:
                busy[resource].append(interval)
            for g in groups_of(u) & off.keys():  # a class on day d means the semester is not off on day d
                for d in range(len(cfg.days)):
                    on = model.NewBoolVar("")
                    model.Add(day == d).OnlyEnforceIf(on)
                    model.Add(day != d).OnlyEnforceIf(on.Not())
                    used.setdefault((g, d), model.NewBoolVar(""))
                    model.AddImplication(on, used[(g, d)])
            if previous:
                old_day, old_start = previous[ui][i]
                if old_day in cfg.days:
                    pos = cfg.days.index(old_day)
                    same = model.NewBoolVar("")
                    model.Add(start == pos * DAY + old_start).OnlyEnforceIf(same)
                    model.Add(start != pos * DAY + old_start).OnlyEnforceIf(same.Not())
                    moved.append(same.Not())
                    model.AddHint(day, pos)
                    model.AddHint(k, (old_start - cfg.open) // GRID)
            days.append(day)
            ks.append(k)
            mine.append((day, k))
            plan_variables.extend((day, k))
        model.AddAllDifferent(days)  # a subject's weekly classes fall on different days
        for a, b in zip(days, days[1:]):
            model.Add(a < b)
        slots.append(mine)
    if plan_variables:
        for plan in avoid_plans:
            values = []
            for meetings in plan:
                for day_name, start in meetings:
                    values.extend((cfg.days.index(day_name), (start - cfg.open) // GRID))
            model.AddForbiddenAssignments(plan_variables, [values])
    for g, n in off.items():
        model.Add(sum(used.setdefault((g, d), model.NewBoolVar("")) for d in range(len(cfg.days))) <= len(cfg.days) - n)
    for intervals in busy.values():
        model.AddNoOverlap(intervals)
    random_cost = 0
    if seed and not previous:
        rng = random.Random(seed)
        random_cost = sum(day * rng.randint(-5, 5) + k * rng.randint(-3, 3)
                          for day, k in zip(plan_variables[::2], plan_variables[1::2]))
    model.Minimize(sum(moved) * 1000 + sum(ks) + random_cost)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 20
    solver.parameters.num_workers = 4
    solver.parameters.random_seed = seed
    solver.parameters.randomize_search = bool(seed)
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if allow_partial:
            return None
        if status == cp_model.INFEASIBLE and fixed:
            why = "No timetable without clashes exists for this allocation and the uploaded external schedules."
        elif status == cp_model.INFEASIBLE:
            why = "No timetable without clashes exists for this allocation."
        else:
            why = "A timetable was not found in time."
        raise HTTPException(409, why + (off_reason(units, off, cfg) if off else "") + overload(units, cfg) + " Add rooms, shorten durations or change the off-days and retry.")
    return [sorted((cfg.days[solver.Value(d)], cfg.open + GRID * solver.Value(k)) for d, k in mine) for mine in slots]


def render(units, plan, cfg):
    by_department = defaultdict(list)
    for u, mine in zip(units, plan):
        for day, start in mine:
            for dep, labels in u["labels"].items():
                by_department[dep].append(dict(day=day, start=start, end=start + u["dur"], semester=", ".join(sorted(labels)),
                                               subject=u["subject"], teacher=u["teacher"], room=u["room"], sections=sorted(labels), pinned=u["pinned"]))
    seen = sorted({g for u in units for g in groups_of(u)}, key=lambda g: (g[0], int(re.search(r"\d+", g[1])[0]) if re.search(r"\d+", g[1]) else 99, g[1]))
    return {"days": WEEK, "working_days": cfg.days, "settings": cfg_to_dict(cfg), "groups": [{"department": d, "semester": s} for d, s in seen],
            "departments": [{"name": d, "entries": sorted(e, key=lambda x: (x["day"], x["start"]))} for d, e in sorted(by_department.items())],
            "placements": [[list(x) for x in mine] for mine in plan]}


def payload(row):
    return {"id": row.id, "set_id": row.set_id, "created_at": row.created_at, **{k: v for k, v in row.data.items() if k != "placements"}}


def saved_units(db, set_id, cfg, sheet=None):
    saved = db.get(AllocationSet, set_id)
    query = select(AllocationRow).where(AllocationRow.set_id == saved.id)
    if sheet is not None:
        query = query.where(AllocationRow.sheet == sheet)
    rows = list(db.scalars(query.order_by(AllocationRow.position)))
    if not rows:
        if sheet is not None:
            raise HTTPException(422, "The selected sheet is not part of the saved allocation. Refresh and choose a saved sheet.")
        raise HTTPException(409, "The saved allocation has no rows.")
    return build_units(saved, rows, cfg)


class GenerateRequest(BaseModel):
    sheet: str | None = None
    alternatives_count: int = Field(default=3, ge=1, le=4)


@router.post("/generate")
def generate(body: GenerateRequest | None = None, db: Session = Depends(get_db)):
    saved = db.scalar(select(AllocationSet).order_by(AllocationSet.id.desc()))
    if not saved:
        raise HTTPException(409, "Save an allocation first.")
    cfg = load_cfg(db)
    if not cfg:
        raise HTTPException(409, "Save the university settings (academic term, timings and working days) on the Allocation page first.")
    sheet = (body.sheet if body else None) or None
    units = saved_units(db, saved.id, cfg, sheet)
    schedules = list(db.scalars(select(ExternalSchedule).order_by(ExternalSchedule.id)))
    fixed = [entry for schedule in schedules for entry in schedule.entries]
    requested = body.alternatives_count if body else 3
    plans = []
    for index in range(requested):
        plan = solve(units, cfg, fixed=fixed, avoid_plans=plans, seed=index + 1, allow_partial=bool(plans))
        if plan is None:
            break
        plans.append(plan)
    created = []
    for index, plan in enumerate(plans, 1):
        row = Timetable(set_id=saved.id, data={**render(units, plan, cfg), "origin": "Generated", "parent_id": None,
                                               "source_sheet": sheet, "alternative_number": index,
                                               "alternative_count": len(plans)})
        db.add(row)
        db.flush()
        created.append(row.id)
    db.commit()
    return {"created": created, "requested": requested, "external_schedules": [schedule.filename for schedule in schedules]}


class OffDay(BaseModel):
    department: str
    semester: str
    days: int = Field(ge=0, le=6)


class Adjust(BaseModel):
    timetable_id: int
    off_days: list[OffDay]


@router.post("/adjust")
def adjust(body: Adjust, db: Session = Depends(get_db)):
    original = db.get(Timetable, body.timetable_id)
    if not original:
        raise HTTPException(404, "Timetable not found.")
    cfg = cfg_from_data(original.data)
    units = saved_units(db, original.set_id, cfg)
    before = original.data.get("placements")
    if not before or len(before) != len(units):
        raise HTTPException(409, "Generate the timetable again once, then adjust its off-days.")
    off = {(o.department, o.semester): o.days for o in body.off_days if o.days}
    known = {(g["department"], g["semester"]) for g in original.data["groups"]}
    if not off or not set(off) <= known:
        raise HTTPException(422, "Enter at least one off-day for a semester.")
    if max(off.values()) >= len(cfg.days):
        raise HTTPException(422, f"A semester needs at least one working day, so at most {len(cfg.days) - 1} off-day(s) are possible.")
    schedules = list(db.scalars(select(ExternalSchedule).order_by(ExternalSchedule.id)))
    fixed = [entry for schedule in schedules for entry in schedule.entries]
    plan = solve(units, cfg, off, [[tuple(x) for x in mine] for mine in before], fixed=fixed)
    changes = [dict(subject=u["subject"], semester="; ".join(sorted(x for ls in u["labels"].values() for x in ls)), teacher=u["teacher"],
                    room=u["room"], duration=u["dur"], from_day=a[0], from_start=a[1], to_day=b[0], to_start=b[1])
               for u, old, new in zip(units, before, plan) for a, b in zip(old, new) if tuple(a) != b]
    summary = []
    for g, n in sorted(off.items()):
        worked = {d for u, mine in zip(units, plan) if g in groups_of(u) for d, _ in mine}
        summary.append(dict(department=g[0], semester=g[1], requested=n, off_days=[WEEK[d] for d in cfg.days if d not in worked]))
    row = Timetable(set_id=original.set_id, data={**render(units, plan, cfg), "origin": "Off-day adjusted", "parent_id": original.id,
                                                  "off_summary": summary, "changes": changes})
    db.add(row)
    db.commit()
    return payload(row)


@router.get("/latest")
def latest(db: Session = Depends(get_db)):
    row = db.scalar(select(Timetable).order_by(Timetable.id.desc()))
    return {"timetable": row and payload(row)}


@router.get("/list")
def versions(db: Session = Depends(get_db)):
    rows = db.scalars(select(Timetable).order_by(Timetable.id.desc()))
    return {"versions": [{"id": r.id, "created_at": r.created_at, "origin": r.data.get("origin", "Generated"), "parent_id": r.data.get("parent_id"),
                          "departments": [d["name"] for d in r.data.get("departments", [])],
                          "term": (r.data.get("settings") or {}).get("term", "")} for r in rows]}


@router.get("/{timetable_id}")
def one(timetable_id: int, db: Session = Depends(get_db)):
    row = db.get(Timetable, timetable_id)
    if not row:
        raise HTTPException(404, "Timetable not found.")
    return payload(row)
