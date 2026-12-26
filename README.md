# TimeTableOptimizer: login and sign up

Needs Python 3.10+ and Node.js 18+. Use two terminals.

## Backend
    cd backend
    python -m venv venv
    venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
    pip install -r requirements.txt
    uvicorn main:app --reload

## Frontend
    cd frontend
    npm install
    npm run dev

Open http://localhost:5173, click "Create account", then sign in any time with the same email and password.

