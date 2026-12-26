from getpass import getpass

from sqlalchemy import select

import models
from auth import hash_password
from database import Base, SessionLocal, engine

Base.metadata.create_all(engine)
username = input("Admin username: ").strip()
password = getpass("Password (8+ characters, hidden while typing): ")
if not username or len(password) < 8:
    raise SystemExit("Enter a username and a password of at least 8 characters.")
with SessionLocal() as db:
    if db.scalar(select(models.User).where(models.User.username == username)):
        raise SystemExit("That username already exists.")
    db.add(models.User(username=username, password_hash=hash_password(password)))
    db.commit()
print("Admin created.")
