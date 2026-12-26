import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Local development uses the SQLite file. On a host, set DATABASE_URL to a hosted PostgreSQL database (e.g. Neon or Supabase).
url = os.environ.get("DATABASE_URL", "sqlite:///timetable.db")
for old in ("postgres://", "postgresql://"):
    if url.startswith(old):
        url = "postgresql+psycopg://" + url[len(old):]
sqlite = url.startswith("sqlite")
engine = create_engine(url, connect_args={"check_same_thread": False} if sqlite else {}, pool_pre_ping=True)

if sqlite:
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")


SessionLocal = sessionmaker(engine)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as db:
        yield db
