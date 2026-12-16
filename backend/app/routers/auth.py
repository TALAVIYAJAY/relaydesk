from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import AgentInboxAccess, User
from app.schemas import LoginRequest, TokenResponse, UserOut
from app.security import (
    check_login_lockout,
    check_rate_limit,
    clear_failed_login,
    create_staff_token,
    get_client_ip,
    get_current_user,
    record_failed_login,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def _user_to_out(db: AsyncSession, user: User) -> UserOut:
    inbox_ids = []
    if user.role == "agent" and not user.all_inboxes:
        rows = await db.execute(select(AgentInboxAccess.inbox_id).where(AgentInboxAccess.user_id == user.id))
        inbox_ids = list(rows.scalars().all())
    return UserOut(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        is_active=user.is_active,
        all_inboxes=user.all_inboxes,
        status=user.status,
        max_open_chats=user.max_open_chats,
        inbox_ids=inbox_ids,
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    ip = get_client_ip(request)
    await check_rate_limit(f"rl:login_ip:{ip}", limit=20, window_seconds=60)
    await check_login_lockout(payload.email)

    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        await record_failed_login(payload.email)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    await clear_failed_login(payload.email)
    token = create_staff_token(user)
    return TokenResponse(access_token=token, user=await _user_to_out(db, user))


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _user_to_out(db, user)
