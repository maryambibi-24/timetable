import sys
from pathlib import Path

# Vercel imports this module from the repository root. Add backend/ so the
# existing absolute imports (allocation, auth, database, etc.) keep working.
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import allocation
import auth
import clash
import external_schedules
import history
import resolution
import settings
import timetable
import models  # noqa: F401  (registers the tables)
from database import Base, engine

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

Base.metadata.create_all(engine)
app = FastAPI(title="TimeTableOptimizer")
app.include_router(auth.router)
app.include_router(allocation.router)
app.include_router(timetable.router)
app.include_router(clash.router)
app.include_router(external_schedules.router)
app.include_router(history.router)
app.include_router(resolution.router)
app.include_router(settings.router)


# On a host the backend also serves the built website (frontend/dist), so the site and /api share one address.
PROJECT_DIR = Path(__file__).resolve().parent.parent
# Vercel's build script copies the Vite output into public/. Keep the local
# frontend/dist fallback so the existing local workflow still works.
DIST = PROJECT_DIR / "public"
if not DIST.is_dir():
    DIST = PROJECT_DIR / "frontend" / "dist"
if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        file = (DIST / path).resolve()
        return FileResponse(file if file.is_file() and DIST in file.parents else DIST / "index.html")
