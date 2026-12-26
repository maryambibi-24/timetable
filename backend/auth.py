import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import get_db
from models import LoginSession, User

router = APIRouter(prefix="/api/auth")
LIFETIME = timedelta(hours=8)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(session: str | None = Cookie(None), db: Session = Depends(get_db)) -> User:
    """Add this as a dependency to every protected route."""
    row = session and db.scalar(select(LoginSession).where(LoginSession.token_hash == token_hash(session)))
    if not row or row.expires_at < datetime.now():
        raise HTTPException(401, "Please sign in.")
    return db.get(User, row.user_id)


class Credentials(BaseModel):
    username: str
    password: str


def start_session(user, response, db):
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=token_hash(token), user_id=user.id, expires_at=datetime.now() + LIFETIME))
    db.commit()
    response.set_cookie("session", token, httponly=True, samesite="strict", secure=os.environ.get("COOKIE_SECURE") == "1", max_age=int(LIFETIME.total_seconds()))
    return {"username": user.username}


class SignUp(BaseModel):
    email: str = Field(max_length=120)
    password: str = Field(min_length=8, max_length=128)


@router.post("/signup", status_code=201)
def signup(body: SignUp, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter a valid email address.")
    if db.scalar(select(User).where(User.username == email)):
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    user = User(username=email, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return start_session(user, response, db)


@router.post("/login")
def login(body: Credentials, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username.strip().lower()))
    if not user or not hmac.compare_digest(
        user.password_hash, hash_password(body.password, bytes.fromhex(user.password_hash.split(":")[0]))
    ):
        raise HTTPException(401, "Incorrect username or password.")
    return start_session(user, response, db)


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"username": user.username}


@router.post("/logout")
def logout(response: Response, session: str | None = Cookie(None), db: Session = Depends(get_db)):
    if session:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash(session)))
        db.commit()
    response.delete_cookie("session")
    return {"ok": True}
