import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models import AgentInboxAccess, User
from app.redis_client import get_redis

settings = get_settings()
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_staff_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "type": "staff",
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_staff_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        if payload.get("type") != "staff":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
        return payload
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc


def create_visitor_token(conversation_id: uuid.UUID, inbox_id: uuid.UUID, visitor_session_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(visitor_session_id),
        "conversation_id": str(conversation_id),
        "inbox_id": str(inbox_id),
        "type": "visitor",
        "iat": now,
        "exp": now + timedelta(days=7),
    }
    return jwt.encode(payload, settings.visitor_token_secret, algorithm="HS256")


def decode_visitor_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.visitor_token_secret, algorithms=["HS256"])
        if payload.get("type") != "visitor":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid visitor token")
        return payload
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired visitor token") from exc


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not creds:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing authorization header")
    payload = decode_staff_token(creds.credentials)
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token") from exc

    user = await db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or not found")
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user


async def get_accessible_inbox_ids(db: AsyncSession, user: User) -> set[uuid.UUID] | None:
    """Returns None if user can access all inboxes, otherwise a set of allowed inbox UUIDs."""
    if user.role == "admin" or user.all_inboxes:
        return None
    rows = await db.execute(select(AgentInboxAccess.inbox_id).where(AgentInboxAccess.user_id == user.id))
    return set(rows.scalars().all())


async def user_can_access_inbox(db: AsyncSession, user: User, inbox_id: uuid.UUID) -> bool:
    if user.role == "admin" or user.all_inboxes:
        return True
    row = await db.execute(
        select(AgentInboxAccess.inbox_id).where(
            AgentInboxAccess.user_id == user.id,
            AgentInboxAccess.inbox_id == inbox_id,
        )
    )
    return row.scalar_one_or_none() is not None


async def check_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    """Fixed-window Redis rate limiter. Fails open gracefully if Redis is restarting."""
    try:
        r = get_redis()
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, window_seconds)
        if count > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please slow down.",
            )
    except RedisError:
        pass


async def check_login_lockout(email: str) -> None:
    try:
        r = get_redis()
        attempts = await r.get(f"rl:login_fail:{email.lower()}")
        if attempts and int(attempts) >= settings.login_max_attempts:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Account temporarily locked due to repeated failed logins. Try again later.",
            )
    except RedisError:
        pass


async def record_failed_login(email: str) -> None:
    try:
        r = get_redis()
        key = f"rl:login_fail:{email.lower()}"
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, settings.login_lockout_seconds)
    except RedisError:
        pass


async def clear_failed_login(email: str) -> None:
    try:
        r = get_redis()
        await r.delete(f"rl:login_fail:{email.lower()}")
    except RedisError:
        pass


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
