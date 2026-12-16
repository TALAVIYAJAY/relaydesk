import secrets
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models import Inbox, User
from app.schemas import InboxCreate, InboxOut, InboxUpdate, PreChatField
from app.security import get_accessible_inbox_ids, get_current_user, require_admin

router = APIRouter(prefix="/api/inboxes", tags=["inboxes"])
settings = get_settings()


def _normalize_origins(origins: list[str]) -> list[str]:
    return [o.strip().rstrip("/").lower() for o in origins if o.strip()]


def _to_out(inbox: Inbox) -> InboxOut:
    snippet = (
        f'<script src="{settings.widget_host}/widget.js" '
        f'data-widget-key="{inbox.widget_key}" '
        f'data-api-url="{settings.api_host}" async></script>'
    )
    fields = [PreChatField(**f) for f in (inbox.prechat_fields or [])]
    return InboxOut(
        id=inbox.id,
        name=inbox.name,
        website_url=inbox.website_url,
        allowed_origins=inbox.allowed_origins or [],
        greeting_message=inbox.greeting_message,
        theme_color=inbox.theme_color,
        auto_assign=inbox.auto_assign,
        is_enabled=inbox.is_enabled,
        prechat_enabled=inbox.prechat_enabled,
        prechat_fields=fields,
        widget_key=inbox.widget_key,
        snippet=snippet,
        created_at=inbox.created_at,
    )


@router.get("/accessible", response_model=list[InboxOut])
async def list_accessible_inboxes(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    allowed = await get_accessible_inbox_ids(db, user)
    stmt = select(Inbox).order_by(Inbox.created_at.desc())
    if allowed is not None:
        if not allowed:
            return []
        stmt = stmt.where(Inbox.id.in_(allowed))
    inboxes = (await db.execute(stmt)).scalars().all()
    return [_to_out(i) for i in inboxes]


@router.get("", response_model=list[InboxOut])
async def list_inboxes(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Inbox).order_by(Inbox.created_at.desc()))).scalars().all()
    return [_to_out(i) for i in rows]


@router.post("", response_model=InboxOut, status_code=status.HTTP_201_CREATED)
async def create_inbox(
    payload: InboxCreate, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    inbox = Inbox(
        name=payload.name,
        website_url=payload.website_url,
        allowed_origins=_normalize_origins(payload.allowed_origins),
        greeting_message=payload.greeting_message,
        theme_color=payload.theme_color,
        auto_assign=payload.auto_assign,
        is_enabled=payload.is_enabled,
        prechat_enabled=payload.prechat_enabled,
        prechat_fields=[f.model_dump() for f in payload.prechat_fields],
        widget_key=secrets.token_urlsafe(24),
    )
    db.add(inbox)
    await db.commit()
    await db.refresh(inbox)
    return _to_out(inbox)


@router.patch("/{inbox_id}", response_model=InboxOut)
async def update_inbox(
    inbox_id: uuid.UUID,
    payload: InboxUpdate,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    inbox = await db.get(Inbox, inbox_id)
    if not inbox:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inbox not found")

    data = payload.model_dump(exclude_unset=True)
    if "allowed_origins" in data and data["allowed_origins"] is not None:
        data["allowed_origins"] = _normalize_origins(data["allowed_origins"])
    if "prechat_fields" in data and data["prechat_fields"] is not None:
        data["prechat_fields"] = [
            f.model_dump() if hasattr(f, "model_dump") else f for f in payload.prechat_fields or []
        ]
    for k, v in data.items():
        setattr(inbox, k, v)

    await db.commit()
    await db.refresh(inbox)
    return _to_out(inbox)


@router.delete("/{inbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_inbox(
    inbox_id: uuid.UUID, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    inbox = await db.get(Inbox, inbox_id)
    if not inbox:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inbox not found")
    await db.delete(inbox)
    await db.commit()
