"""API-nøgler, rate limiting og logning af requests."""
import secrets
import time
import uuid
from datetime import timedelta

from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select

from .config import settings
from .db import ApiRequest, SessionLocal, User, hash_key, utcnow

bearer = HTTPBearer(auto_error=False, description="API-nøgle: Authorization: Bearer sw-...")
UNMETERED = {"/v1/usage"}  # endpoints der ikke bruger af kvoten


def require_user(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    if cred is None:
        raise HTTPException(401, "Mangler API-nøgle. Send headeren 'Authorization: Bearer <nøgle>'.",
                            headers={"WWW-Authenticate": "Bearer"})
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.key_hash == hash_key(cred.credentials)))
    if user is None or not user.is_active:
        raise HTTPException(401, "Ugyldig eller deaktiveret API-nøgle.", headers={"WWW-Authenticate": "Bearer"})
    request.state.user_id = user.id
    return user


def requests_in_window(db, user_id: int):
    since = utcnow() - timedelta(seconds=settings.rate_window_s)
    return db.scalars(
        select(ApiRequest.created_at)
        .where(ApiRequest.user_id == user_id, ApiRequest.created_at >= since,
               ApiRequest.status_code != 429, ApiRequest.endpoint.not_in(UNMETERED))
        .order_by(ApiRequest.created_at)
    ).all()


def rate_limit(request: Request, user: User = Depends(require_user)) -> User:
    """Sliding window over de sidste RATE_WINDOW_SECONDS, med per-bruger grænse (users.rate_limit)."""
    with SessionLocal() as db:
        recent = requests_in_window(db, user.id)
    used = len(recent)
    request.state.rate_headers = {
        "X-RateLimit-Limit": str(user.rate_limit),
        "X-RateLimit-Remaining": str(max(0, user.rate_limit - used - 1)),
        "X-RateLimit-Window": f"{settings.rate_window_s}s",
    }
    if used >= user.rate_limit:
        oldest = recent[0]
        retry = int((oldest + timedelta(seconds=settings.rate_window_s) - utcnow()).total_seconds()) + 1
        request.state.rate_headers["X-RateLimit-Remaining"] = "0"
        raise HTTPException(429, f"Rate limit nået: {user.rate_limit} requests pr. {settings.rate_window_s}s.",
                            headers={"Retry-After": str(max(1, retry)), **request.state.rate_headers})
    return user


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if not settings.admin_token:
        raise HTTPException(404, "Not Found")  # admin-API findes ikke, hvis der ikke er sat et token
    if not x_admin_token or not secrets.compare_digest(x_admin_token, settings.admin_token):
        raise HTTPException(403, "Forkert admin-token")


async def logging_middleware(request: Request, call_next):
    """Request-id + tidsmåling på alle svar; DB-log for alle autentificerede requests (også fejl)."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    status = 500
    response = None
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        ms = (time.perf_counter() - t0) * 1000
        if response is not None:
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Process-Time-ms"] = f"{ms:.1f}"
            for k, v in getattr(request.state, "rate_headers", {}).items():
                response.headers.setdefault(k, v)
        uid = getattr(request.state, "user_id", None)
        if uid is not None:
            with SessionLocal() as db:
                db.add(ApiRequest(user_id=uid, method=request.method, endpoint=request.url.path,
                                  status_code=status, latency_ms=round(ms, 2),
                                  model=getattr(request.state, "model", None)))
                db.commit()


def usage_for(user: User) -> dict:
    with SessionLocal() as db:
        q = select(ApiRequest).where(ApiRequest.user_id == user.id).subquery()
        total = db.scalar(select(func.count()).select_from(q)) or 0
        by_ep = dict(db.execute(select(q.c.endpoint, func.count()).group_by(q.c.endpoint)).all())
        status_rows = db.execute(
            select(q.c.status_code, func.count()).group_by(q.c.status_code)
        ).all()
        by_status = {str(status): count for status, count in status_rows}
        avg = db.scalar(select(func.avg(q.c.latency_ms)).where(q.c.status_code == 200))
        used = len(requests_in_window(db, user.id))
    return {"user": user.name, "rate_limit": f"{user.rate_limit}/{settings.rate_window_s}s",
            "remaining_in_window": max(0, user.rate_limit - used), "total_requests": total,
            "by_endpoint": by_ep, "by_status": by_status, "avg_latency_ms": round(avg, 1) if avg else None}
