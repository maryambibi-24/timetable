import random
from collections import defaultdict

from ortools.sat.python import cp_model

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def overlapped(grid, d, start, end):
    return [s for s, (a, b, _) in enumerate(grid.get(d, [])) if a < end and start < b]


def options(grid, kind, lab_periods):
    for d in sorted(grid):
        for s, (a, b, t) in enumerate(grid[d]):
            if kind == "lab":  # a lab is several back-to-back periods
                if s + lab_periods <= len(grid[d]):
                    yield d, s, a, grid[d][s + lab_periods - 1][1], 0
            elif t == kind:
                yield d, s, a, b, 0
            elif kind == "long":  # no long period left: allowed, but penalised and reported
                yield d, s, a, b, 8


def solve(units, rooms, sizes, block_teacher, block_room, seed, randomize, seconds, grid, lab_periods):
    """Returns (placements, None) or (None, reason). Every placement respects all hard rules."""
    rnd = random.Random(seed)
    busy_t, busy_s, busy_r, placed = set(block_teacher), set(), set(block_room), []
    for u in units:
        for m in u["meetings"]:
            if m["fixed"]:
                d, a, b, r = m["fixed"]
                slots = overlapped(grid, d, a, b)
                for s in slots:
                    busy_t.add((u["teacher"], d, s))
                    busy_r.add((r, d, s))
                    busy_s.update((sec, d, s) for sec in u["sections"])
                placed.append(dict(unit=u, day=d, start=a, end=b, room=r, slots=slots, fixed=True, shortened=False))
    model, cell, choices, cost = cp_model.CpModel(), defaultdict(list), [], []
    for u in units:
        by_day = defaultdict(list)
        for m in u["meetings"]:
            if m["fixed"]:
                continue
            opts, lab = [], m["kind"] == "lab"
            for d, s, a, b, extra in options(grid, m["kind"], lab_periods):
                span = list(range(s, s + lab_periods)) if lab else [s]
                if any((u["teacher"], d, c) in busy_t or any((x, d, c) in busy_s for x in u["sections"]) for c in span):
                    continue
                for r in u["rooms"][lab]:
                    if any((r, d, c) in busy_r for c in span) or sum(sizes[x] for x in u["sections"]) > rooms[r]:
                        continue
                    v = model.NewBoolVar("")
                    opts.append(v)
                    by_day[d].append(v)
                    choices.append((v, u, d, a, b, r, span, extra > 0))
                    cost.append(v * (extra + s + (3 if a >= "14:00" else 0) + (rnd.randint(0, 4) if randomize else 0)))
                    for c in span:
                        cell[("T", u["teacher"], d, c)].append(v)
                        cell[("R", r, d, c)].append(v)
                        for x in u["sections"]:
                            cell[("S", x, d, c)].append(v)
            if not opts:
                return None, f"There is no free time or room for {u['label']}."
            model.AddExactlyOne(opts)
        for vs in by_day.values():  # a course's meetings fall on different days
            model.AddAtMostOne(vs)
    for vs in cell.values():
        if len(vs) > 1:
            model.AddAtMostOne(vs)
    model.Minimize(sum(cost))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = 4
    solver.parameters.random_seed = seed
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        why = "proved impossible" if status == cp_model.INFEASIBLE else "not found in time"
        return None, f"A valid timetable was {why}. Add rooms, free up teacher times or remove courses, then try again."
    for v, u, d, a, b, r, span, short in choices:
        if solver.Value(v):
            placed.append(dict(unit=u, day=d, start=a, end=b, room=r, slots=span, fixed=False, shortened=short))
    return placed, None


def score(placed, working):
    days, per = defaultdict(set), defaultdict(lambda: [0] * 6)
    for p in placed:
        for sec in p["unit"]["sections"]:
            days[(sec, p["day"])].update(p["slots"])
            per[sec][p["day"]] += 1
    gaps = sum(max(s) - min(s) + 1 - len(s) for s in days.values())
    late = sum(1 for p in placed if p["start"] >= "14:00")
    spread = sum(max(v[d] for d in working) - min(v[d] for d in working) for v in per.values())
    short = sum(p["shortened"] for p in placed)
    n = max(len(per), 1)
    value = max(0, 100 - 4 * gaps / n - 1.5 * late / n - 3 * spread / n - 2 * short / n)
    return round(value, 1), {"gaps": gaps, "late_classes": late, "uneven_days": spread, "shortened_classes": short}
