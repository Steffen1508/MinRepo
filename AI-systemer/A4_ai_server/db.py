"""Database-lag (SQLAlchemy 2.0) – brugere, API-nøgler og request-log i SQLite.

Nøgler gemmes som SHA-256-hash: hvis databasen lækker, kan nøglerne ikke bruges direkte
(samme idé som password-hashing; nøgler har høj entropi, så salt/bcrypt er ikke nødvendigt).
"""
import hashlib
import os
import secrets
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///ai_api.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    requests: Mapped[list["ApiRequest"]] = relationship(back_populates="user")


class ApiRequest(Base):
    __tablename__ = "api_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    endpoint: Mapped[str] = mapped_column(String(100))
    status_code: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    user: Mapped[User] = relationship(back_populates="requests")


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def init_db() -> None:
    Base.metadata.create_all(engine)


def create_user(name: str) -> str:
    """Opret bruger og returnér den RÅ nøgle (vises kun én gang)."""
    key = "sk-" + secrets.token_urlsafe(24)
    with Session(engine) as db:
        db.add(User(name=name, key_hash=hash_key(key)))
        db.commit()
    return key
