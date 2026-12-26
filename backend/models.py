from datetime import datetime

from sqlalchemy import JSON, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)  # holds the email address
    password_hash: Mapped[str]


class LoginSession(Base):
    __tablename__ = "login_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime]


class AvailableRoom(Base):
    __tablename__ = "available_rooms"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)


class AllocationSet(Base):
    """One saved allocation. The newest one is what timetable generation uses."""
    __tablename__ = "allocation_sets"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str]
    columns: Mapped[list] = mapped_column(JSON)
    core: Mapped[dict] = mapped_column(JSON)  # which column holds Department, Semester, Subject and Teacher
    room: Mapped[str]  # name of the Room column
    rooms: Mapped[list] = mapped_column(JSON)  # the available rooms at the time of saving
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AllocationRow(Base):
    __tablename__ = "allocation_rows"
    id: Mapped[int] = mapped_column(primary_key=True)
    set_id: Mapped[int] = mapped_column(ForeignKey("allocation_sets.id"))
    position: Mapped[int]
    sheet: Mapped[str]
    source_row: Mapped[int]
    hall: Mapped[bool]  # room came from the hall file and must never be replaced
    cells: Mapped[dict] = mapped_column(JSON)
    hours: Mapped[int]
    minutes: Mapped[int]
    seconds: Mapped[int]


class Timetable(Base):
    __tablename__ = "timetables"
    id: Mapped[int] = mapped_column(primary_key=True)
    set_id: Mapped[int] = mapped_column(ForeignKey("allocation_sets.id"))  # the saved allocation it was built from
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    data: Mapped[dict] = mapped_column(JSON)


class ExternalSchedule(Base):
    __tablename__ = "external_schedules"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str]
    entries: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AcademicSettings(Base):
    """University timings, working days and the academic term the timetable is generated for (one row)."""
    __tablename__ = "academic_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    term: Mapped[str]
    open_seconds: Mapped[int]
    close_seconds: Mapped[int]
    days: Mapped[list] = mapped_column(JSON)  # 0 = Monday
