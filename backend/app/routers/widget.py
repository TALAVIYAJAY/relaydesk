import json
import uuid
from urllib.parse import urlparse

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models import Conversation, Inbox, Message
from app.redis_client import get_redis
from app.schemas import (
    MessageCreate,
    MessageOut,
    PreChatField,
    WidgetConfigOut,
    WidgetSessionCreate,
    WidgetSessionOut,
)
from app.security import check_rate_limit, create_visitor_token, decode_visitor_token, get_client_ip
from app.services.assignment import assign_conversation_round_robin
from app.services.messaging import persist_message

router = APIRouter(prefix="/api/widget", tags=["widget"])
settings = get_settings()


def _extract_request_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.strip().rstrip("/").lower()
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}".lower()
    return None


def _enforce_origin(request: Request, inbox: Inbox) -> None:
    allowed = [o.strip().rstrip("/").lower() for o in (inbox.allowed_origins or []) if o.strip()]
    if "*" in allowed:
        return
    req_origin = _extract_request_origin(request)
    if not req_origin or req_origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin not allowed for this widget",
        )


def _validate_prechat(inbox: Inbox, answers: dict[str, str]) -> tuple[str | None, str | None, dict[str, str]]:
    if not inbox.prechat_enabled:
        return None, None, {}

    cleaned: dict[str, str] = {}
    visitor_name: str | None = None
    visitor_email: str | None = None

    for raw_field in inbox.prechat_fields or []:
        f = PreChatField(**raw_field)
        val = (answers.get(f.id) or answers.get(f.label) or "").strip()

        if f.required and not val:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Field '{f.label}' is required",
            )
        if val:
            if len(val) > 1000:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Field '{f.label}' is too long",
                )
            if f.type == "email":
                try:
                    val = validate_email(val, check_deliverability=False).normalized
                except EmailNotValidError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Field '{f.label}' must be a valid email",
                    ) from exc
                if not visitor_email:
                    visitor_email = val
            elif f.type == "phone":
                digits = [c for c in val if c.isdigit()]
                if len(digits) < 7 or len(digits) > 15:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Field '{f.label}' must be a valid phone number",
                    )
            elif f.type == "dropdown" and f.options and val not in f.options:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Invalid option for '{f.label}'",
                )
            elif f.type == "text" and not visitor_name:
                visitor_name = val[:120]

            cleaned[f.label] = val

    return visitor_name, visitor_email, cleaned


def _get_visitor_claims(
    authorization: str | None = Header(default=None),
    x_visitor_token: str | None = Header(default=None),
) -> dict:
    token = x_visitor_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing visitor token")
    return decode_visitor_token(token)


@router.get("/config", response_model=WidgetConfigOut)
async def get_widget_config(
    request: Request,
    widget_key: str = Query(..., min_length=8, max_length=64),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Inbox).where(Inbox.widget_key == widget_key))
    inbox = res.scalar_one_or_none()
    if not inbox:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Widget not found")
    _enforce_origin(request, inbox)
    return WidgetConfigOut(
        inbox_id=inbox.id,
        name=inbox.name,
        greeting_message=inbox.greeting_message,
        theme_color=inbox.theme_color,
        is_enabled=inbox.is_enabled,
        prechat_enabled=inbox.prechat_enabled,
        prechat_fields=[PreChatField(**f) for f in (inbox.prechat_fields or [])],
    )


@router.post("/session", response_model=WidgetSessionOut, status_code=status.HTTP_201_CREATED)
async def create_widget_session(
    payload: WidgetSessionCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    ip = get_client_ip(request)
    await check_rate_limit(f"rl:widget_sess:{ip}", limit=60, window_seconds=60)

    # Lock the Inbox row first (before inserting Conversation) to avoid FK share->exclusive deadlocks under concurrency.
    res = await db.execute(select(Inbox).where(Inbox.widget_key == payload.widget_key).with_for_update())
    inbox = res.scalar_one_or_none()
    if not inbox:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Widget not found")

    _enforce_origin(request, inbox)
    if not inbox.is_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inbox is currently disabled")

    visitor_name, visitor_email, cleaned_answers = _validate_prechat(inbox, payload.answers)
    visitor_session_id = uuid.uuid4()

    conv = Conversation(
        inbox_id=inbox.id,
        visitor_session_id=visitor_session_id,
        visitor_name=visitor_name,
        visitor_email=visitor_email,
        prechat_answers=cleaned_answers,
        status="open",
    )
    db.add(conv)
    await db.flush()

    chosen, sys_msg = await assign_conversation_round_robin(db, conv.id, inbox.id)
    await db.commit()
    await db.refresh(conv)

    try:
        r = get_redis()
        event = {
            "type": "conversation.created",
            "conversation": {
                "id": str(conv.id),
                "inbox_id": str(conv.inbox_id),
                "assigned_agent_id": str(chosen.id) if chosen else None,
                "assigned_agent_name": chosen.name if chosen else None,
                "visitor_name": conv.visitor_name,
                "visitor_email": conv.visitor_email,
                "prechat_answers": conv.prechat_answers,
                "status": conv.status,
                "last_seq": conv.last_seq,
                "unread_staff_count": conv.unread_staff_count,
                "created_at": conv.created_at.isoformat(),
                "updated_at": conv.updated_at.isoformat(),
            },
        }
        if sys_msg:
            event["system_message"] = {
                "id": str(sys_msg.id),
                "seq": sys_msg.seq,
                "sender_type": "system",
                "sender_name": sys_msg.sender_name,
                "body": sys_msg.body,
                "event_type": sys_msg.event_type,
                "created_at": sys_msg.created_at.isoformat(),
            }
        await r.publish(f"staff:inbox:{inbox.id}", json.dumps(event))
    except RedisError:
        pass

    token = create_visitor_token(conv.id, inbox.id, visitor_session_id)
    return WidgetSessionOut(
        visitor_token=token,
        conversation_id=conv.id,
        inbox_id=inbox.id,
        greeting_message=inbox.greeting_message,
    )


@router.get("/messages", response_model=list[MessageOut])
async def get_visitor_messages(
    after_seq: int = Query(default=0, ge=0),
    claims: dict = Depends(_get_visitor_claims),
    db: AsyncSession = Depends(get_db),
):
    conv_id = uuid.UUID(claims["conversation_id"])
    rows = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id == conv_id,
                Message.seq > after_seq,
                Message.sender_type != "system",
            )
            .order_by(Message.seq.asc())
        )
    ).scalars().all()
    return [MessageOut.model_validate(m) for m in rows]


@router.post("/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def send_visitor_message(
    payload: MessageCreate,
    claims: dict = Depends(_get_visitor_claims),
    db: AsyncSession = Depends(get_db),
):
    conv_id = uuid.UUID(claims["conversation_id"])
    inbox_id = uuid.UUID(claims["inbox_id"])
    await check_rate_limit(f"rl:visitor_msg:{conv_id}", limit=60, window_seconds=60)

    conv = await db.get(Conversation, conv_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    msg, _, created = await persist_message(
        db=db,
        conversation_id=conv_id,
        sender_type="visitor",
        sender_id=conv.visitor_session_id,
        sender_name=conv.visitor_name or "Visitor",
        body=payload.body,
        client_msg_id=payload.client_msg_id,
    )
    await db.commit()
    await db.refresh(msg)

    if created:
        msg_out = MessageOut.model_validate(msg).model_dump(mode="json")
        try:
            r = get_redis()
            await r.publish(f"conv:{conv_id}", json.dumps({"type": "message.new", "message": msg_out}))
            await r.publish(
                f"staff:inbox:{inbox_id}",
                json.dumps({"type": "message.new", "inbox_id": str(inbox_id), "message": msg_out}),
            )
        except RedisError:
            pass

    return MessageOut.model_validate(msg)
