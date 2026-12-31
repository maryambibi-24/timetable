from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
PUBLIC = ROOT / "public"

# Install exactly the dependencies recorded in frontend/package-lock.json.
subprocess.run(["npm", "ci"], cwd=FRONTEND, check=True)
subprocess.run(["npm", "run", "build"], cwd=FRONTEND, check=True)

if PUBLIC.exists():
    shutil.rmtree(PUBLIC)
shutil.copytree(DIST, PUBLIC)
print("Frontend build copied to public/ for Vercel.")
