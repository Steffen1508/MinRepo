"""Persistens: brugere med API-nøgler (hashet) og per-bruger rate limit, plus en log over alle requests."""
import hashlib
import secrets
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _make_engine(url: str):
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")   # læsere blokerer ikke skrivere (mange samtidige requests)
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()
    return eng


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    key_prefix: Mapped[str] = mapped_column(String(12))          # vises i lister, så nøgler kan genkendes
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    rate_limit: Mapped[int] = mapped_column(Integer)              # requests pr. vindue (per-bruger "tier")
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ApiRequest(Base):
    __tablename__ = "api_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    method: Mapped[str] = mapped_column(String(8))
    endpoint: Mapped[str] = mapped_column(String(100))
    status_code: Mapped[int] = mapped_column(Integer)
    latency_ms: Mapped[float] = mapped_column(Float)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def init_db() -> None:
    Base.metadata.create_all(engine)


def create_user(name: str, rate_limit: int | None = None) -> str:
    key = "sw-" + secrets.token_urlsafe(32)
    with SessionLocal() as db:
        db.add(User(name=name, key_prefix=key[:10], key_hash=hash_key(key),
                    rate_limit=rate_limit or settings.default_rate_limit))
        db.commit()
    return key
