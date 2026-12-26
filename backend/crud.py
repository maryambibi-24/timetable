from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, create_model, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models as m
from auth import current_user
from database import get_db

RESOURCES = {
    "departments": m.Department, "programs": m.Program, "terms": m.Term, "sections": m.Section,
    "teachers": m.Teacher, "courses": m.Course, "rooms": m.Room, "unavailability": m.Unavailability,
}
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
RULES = {
    "semester": Annotated[int, Field(ge=1, le=12)],
    "size": Annotated[int, Field(ge=0)],
    "capacity": Annotated[int, Field(ge=1)],
    "theory_hours": Annotated[int, Field(ge=0, le=12)],
    "lab_hours": Annotated[int, Field(ge=0, le=12)],
    "day": Annotated[int, Field(ge=0, le=6)],
    "kind": Literal["classroom", "lab"],
}


class Checked(BaseModel):
    @model_validator(mode="after")
    def check_times(self):
        if hasattr(self, "start"):
            if self.end <= self.start:
                raise ValueError("End time must be after start time.")
            if (self.teacher_id is None) == (self.room_id is None):
                raise ValueError("Choose either a teacher or a room, not both.")
        return self


def schema(model):
    fields = {}
    for col in model.__table__.columns:
        if col.name == "id":
            continue
        kind = col.type.python_type
        kind = RULES.get(col.name, Text if kind is str else kind)
        if col.nullable:
            fields[col.name] = (kind | None, None)
        else:
            fields[col.name] = (kind, col.default.arg if col.default else ...)
    return create_model(f"{model.__name__}In", __base__=Checked, **fields)


def to_dict(row):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


def commit(db, message):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, message)


def register(router, name, model):
    Body = schema(model)

    def find(item_id: int, db: Session):
        row = db.get(model, item_id)
        if not row:
            raise HTTPException(404, "Record not found. Refresh the page.")
        return row

    def list_items(db: Session = Depends(get_db)):
        return [to_dict(r) for r in db.scalars(select(model).order_by(model.id))]

    def add(body: Body, db: Session = Depends(get_db)):
        row = model(**body.model_dump())
        db.add(row)
        commit(db, "This record already exists, or a linked record is missing.")
        return to_dict(row)

    def update(item_id: int, body: Body, db: Session = Depends(get_db)):
        row = find(item_id, db)
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        commit(db, "This record already exists, or a linked record is missing.")
        return to_dict(row)

    def remove(item_id: int, db: Session = Depends(get_db)):
        db.delete(find(item_id, db))
        commit(db, "This record is used elsewhere. Delete the records linked to it first.")
        return {"ok": True}

    router.add_api_route(f"/{name}", list_items, methods=["GET"])
    router.add_api_route(f"/{name}", add, methods=["POST"])
    router.add_api_route(f"/{name}/{{item_id}}", update, methods=["PUT"])
    router.add_api_route(f"/{name}/{{item_id}}", remove, methods=["DELETE"])


router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
for name, model in RESOURCES.items():
    register(router, name, model)
