TIMETABLE OPTIMIZER — VERCEL + NEON DEPLOYMENT PATCH

1. Extract these files into the ROOT of your existing timetable repository.
   The paths backend/main.py and backend/allocation.py should overwrite the
   matching files in your project. Keep all your other source files.

2. Commit and push the changes to GitHub. Do NOT upload backend/venv,
   frontend/node_modules, .env, or any local .db/.sqlite3 files.

3. Create a Neon PostgreSQL project on the Free plan. Copy the POOLED
   connection string (the hostname normally contains -pooler).

4. Import the GitHub repository into Vercel. Use the Hobby plan. Keep the
   project root at the repository root. Do not set a separate frontend root.

5. In Vercel Project Settings > Environment Variables, add:
   DATABASE_URL = your Neon pooled PostgreSQL connection string
   COOKIE_SECURE = 1
   Add both to Production (and Preview too if you want preview deployments).

6. Redeploy. Test the homepage, signup, login, settings, allocation upload,
   timetable generation, clash detection, version history and downloads.

IMPORTANT LIMITS
- Vercel Hobby Functions have a 4.5 MB total request-body limit. This patch
  lowers the app's individual uploaded-file limit to 4 MB to leave room for
  multipart form data.
- The Vercel Hobby plan is for personal/non-commercial use and has monthly
  usage limits.
- Neon Free has usage limits (including 1 GB database storage and 100
  compute-hours per project each month).
- The database is persistent on Neon. Do not use SQLite on Vercel for live
  users because serverless local files are not persistent.
- Never commit your Neon connection string or passwords to GitHub.
