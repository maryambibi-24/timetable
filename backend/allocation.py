from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from auth import current_user
from database import get_db
from models import AllocationRow, AllocationSet, AvailableRoom, Timetable
from reader import apply_halls, read_allocation, read_halls

router = APIRouter(prefix="/api/allocation", dependencies=[Depends(current_user)])
# Vercel Hobby Functions have a 4.5 MB total request-body limit.
# Keep the uploaded file slightly below that to leave room for multipart fields.
MAX_BYTES = 4 * 1024 * 1024


def read_upload(file):
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, f"{file.filename} is larger than 10 MB.")
    return content


@router.post("/upload")
def upload(file: UploadFile = File(...), hall_file: UploadFile | None = File(None), department: str = Form("")):
    content = read_upload(file)
    try:
        result = read_allocation(file.filename or "", content, department.strip())
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "The department file could not be read. Check that it is a valid Excel, CSV or PDF file.")
    if not result["rows"]:
        raise HTTPException(400, " ".join(["No allocation rows were found in the department file.", *result["notes"]]))
    if hall_file and hall_file.filename:
        try:
            entries = read_halls(hall_file.filename, read_upload(hall_file), result["notes"])
            result["notes"] += apply_halls(result, entries)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(400, "The hall file could not be read. Check that it is a valid Excel, CSV or PDF file.")
    return {"filename": file.filename, **result}


class Rooms(BaseModel):
    rooms: list[str]


@router.get("/rooms")
def get_rooms(db: Session = Depends(get_db)):
    return {"rooms": list(db.scalars(select(AvailableRoom.name).order_by(AvailableRoom.id)))}


@router.put("/rooms")
def save_rooms(body: Rooms, db: Session = Depends(get_db)):
    names, seen = [], set()
    for raw in body.rooms:
        name = " ".join(raw.split())
        if len(name) > 60:
            raise HTTPException(422, "A room name can have at most 60 characters.")
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    if not names or len(names) > 200:
        raise HTTPException(422, "Enter between 1 and 200 rooms.")
    db.execute(delete(AvailableRoom))
    db.add_all(AvailableRoom(name=n) for n in names)
    db.commit()
    return {"rooms": names}


class RowIn(BaseModel):
    sheet: str = ""
    row: int = 0
    hall: bool = False
    cells: dict[str, str]
    hours: int = 0
    minutes: int = 0
    seconds: int = 0


class SaveIn(BaseModel):
    filename: str
    columns: list[str]
    core: dict[str, str]
    room: str
    rows: list[RowIn]


def row_problems(r, core):
    found = [f"{name} is empty" for name, col in core.items() if not r.cells.get(col, "").strip()]
    if min(r.hours, r.minutes, r.seconds) < 0 or r.minutes > 59 or r.seconds > 59 or r.hours > 12:
        found.append("class duration is invalid (minutes and seconds 0-59, hours 0-12)")
    elif r.hours + r.minutes + r.seconds == 0:
        found.append("class duration is missing")
    return found


@router.post("/save")
def save_allocation(body: SaveIn, db: Session = Depends(get_db)):
    if not body.rows or len(body.rows) > 5000:
        raise HTTPException(422, "There are no rows to save.")
    if body.room not in body.columns or any(c not in body.columns for c in body.core.values()):
        raise HTTPException(422, "The table columns are not valid. Upload the file again.")
    bad = [(i + 1, row_problems(r, body.core)) for i, r in enumerate(body.rows)]
    bad = [(n, p) for n, p in bad if p]
    if bad:
        shown = "; ".join(f"Row {n}: {', '.join(p)}" for n, p in bad[:3])
        raise HTTPException(422, f"{len(bad)} row(s) need fixing before saving. {shown}")
    rooms = list(db.scalars(select(AvailableRoom.name).order_by(AvailableRoom.id)))
    saved = AllocationSet(filename=body.filename, columns=body.columns, core=body.core, room=body.room, rooms=rooms)
    db.add(saved)
    db.flush()
    db.add_all(AllocationRow(set_id=saved.id, position=i, sheet=r.sheet, source_row=r.row, hall=r.hall, cells=r.cells,
                             hours=r.hours, minutes=r.minutes, seconds=r.seconds) for i, r in enumerate(body.rows))
    db.commit()
    return {"id": saved.id, "rows": len(body.rows), "created_at": saved.created_at}


@router.get("/saved")
def latest_saved(db: Session = Depends(get_db)):
    saved = db.scalar(select(AllocationSet).order_by(AllocationSet.id.desc()))
    if not saved:
        return {"saved": None}
    count = db.scalar(select(func.count()).select_from(AllocationRow).where(AllocationRow.set_id == saved.id))
    sheets = db.scalars(select(AllocationRow.sheet).where(AllocationRow.set_id == saved.id).distinct().order_by(AllocationRow.sheet))
    return {"saved": {"id": saved.id, "filename": saved.filename, "rows": count, "created_at": saved.created_at, "sheets": list(sheets)}}


@router.delete("/rooms")
def clear_rooms(db: Session = Depends(get_db)):
    db.execute(delete(AvailableRoom))
    db.commit()
    return {"ok": True}


@router.delete("/saved")
def clear_saved(db: Session = Depends(get_db)):
    """Removes every saved allocation and the timetables made from them."""
    db.execute(delete(Timetable))
    db.execute(delete(AllocationRow))
    db.execute(delete(AllocationSet))
    db.commit()
    return {"ok": True}
